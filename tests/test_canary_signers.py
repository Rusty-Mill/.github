from dataclasses import replace
import unittest
from unittest.mock import Mock, patch

from canary import hive as h


class SignerTests(unittest.TestCase):
    def setUp(self):
        self.host = h.AppSigner(100, 45, Mock(return_value="host-jwt"))
        self.target = h.AppSigner(200, 46, Mock(return_value="target-jwt"))
        self.reader = h.admission.AppIdentity(100, 45, "observer-host", h.HOST_ID)
        self.writer = h.admission.AppIdentity(200, 46, "target-test", 10)
        self.enterContext(patch.multiple(h.admission, HOST_IDENTITY=self.reader,
                                         TARGET_IDENTITY=self.writer))
        self.api = self.enterContext(patch.object(h.admission, "request", side_effect=self.inspect))
        self.edit = {}

    def inspect(self, method, path, token, body=None):
        if method == "POST":
            return 201, token
        self.assertEqual(method, "GET")
        host = token == "host-jwt"
        item = self.host if host else self.target
        self.assertEqual(path, f"/app/installations/{item.installation}")
        permissions = h.HOST_READ if host else h.admission.READ | h.admission.WRITE
        policy = h.admission.policy
        result = dict(id=item.installation, app_id=item.app_id, suspended_at=None,
                      app_slug="observer-host" if host else "target-test",
                      account=dict(id=policy.OWNER_ID, login=policy.OWNER),
                      target_type="Organization", target_id=policy.OWNER_ID,
                      repository_selection="selected", permissions=dict(permissions, metadata="read"))
        return 200, result | self.edit

    def pair(self):
        h.validate_pair(self.host, self.target, 45)
        return (lambda: h.admission.mint(self.host, h.HOST_ID, h.HOST_READ, host_installation=45)[1],
                lambda: h.admission.mint(self.target, 10, h.admission.READ)[1])

    def test_qualification_is_lazy_and_repeated(self):
        host, target = self.pair()
        self.api.assert_not_called()
        self.assertEqual((host(), target(), target()), ("host-jwt", "target-jwt", "target-jwt"))
        self.assertEqual(self.api.call_count, 6)
        self.assertNotIn("host-jwt", repr(self.host))

    def test_aliased_or_wrong_identity(self):
        for change in (dict(app_id=100), dict(installation=45), dict(sign=self.host.sign),
                       dict(installation=42), dict(app_id=True)):
            with self.assertRaises(ValueError):
                h.validate_pair(self.host, replace(self.target, **change), 45)
        with self.assertRaises(ValueError):
            h.validate_pair(replace(self.host, installation=195236441), self.target, 195236441)
        self.api.assert_not_called()

    def test_drift_aborts_next_signature(self):
        host, target = self.pair()
        target()
        for edit in (dict(app_id=999), dict(id=999), dict(target_id=999), dict(account={}),
                     dict(repository_selection="all"), dict(suspended_at="now"),
                     dict(permissions={}), dict(permissions={"contents":"write"})):
            self.edit = edit
            for signer in (host, target):
                with self.assertRaises(ValueError):
                    signer()
        self.edit = dict(app_slug="wrong")
        with self.assertRaises(ValueError):
            target()

        with self.assertRaises(ValueError):
            host()

    def test_invalid_pair_rejected_even_for_standalone_mint(self):
        c = h.admission
        for key, pin, other in (("HOST_IDENTITY", self.reader, self.writer),
                                ("TARGET_IDENTITY", self.writer, self.reader)):
            for change in (dict(app_id=5980572), dict(app_id=6312250), dict(app_id=True),
                           dict(installation=195236441), dict(installation=187201990),
                           dict(slug=c.policy.APP_SLUG), dict(slug="invalid/slug"),
                           dict(app_id=other.app_id), dict(installation=other.installation),
                           dict(slug=other.slug), dict(repository=other.repository)):
                with self.subTest(key=key, change=change), patch.object(c, key, replace(pin, **change)):
                    with self.assertRaises(ValueError):
                        c.identity(False)
            with patch.object(c, key, None), self.assertRaises(ValueError):
                c.mint(self.target, 10, c.WRITE)
        self.target.sign.assert_not_called()
        self.api.assert_not_called()

    def test_repository_and_host_grant_cannot_redirect_signers(self):
        c = h.admission
        for permissions in (c.READ, c.WRITE):
            with self.assertRaises(ValueError):
                c.mint(self.target, 11, permissions)
        with self.assertRaises(ValueError):
            c.mint(replace(self.host, installation=47), h.HOST_ID, h.HOST_READ, host_installation=47)
        self.host.sign.assert_not_called()
        self.target.sign.assert_not_called()
        self.api.assert_not_called()

    def test_inventory_write_access_rejected_before_post(self):
        c = h.admission
        self.edit = dict(permissions=c.READ | c.WRITE | dict(contents="write", pull_requests="write"))
        with self.assertRaises(ValueError):
            self.pair()[1]()
        self.api.assert_called_once_with("GET", "/app/installations/46", "target-jwt")

    def test_observer_still_requires_pilot_identity(self):
        policy = h.admission.policy
        with self.assertRaises(policy.Refused):
            policy.verify_scope(self.api, "test", {}, dict(INSTALLATION_ID="46", APP_SLUG="target-test"))
        self.api.assert_not_called()

    def test_no_leak_no_retry(self):
        self.target.sign.side_effect = RuntimeError("private")
        with self.assertRaisesRegex(ValueError, "^App signer qualification failed$"):
            self.pair()[1]()
        self.target.sign.assert_called_once()
        self.api.assert_not_called()

    def test_permission_expansion_rejected(self):
        host, target = self.pair()
        for signer, expected in ((host, h.HOST_READ), (target, h.admission.READ | h.admission.WRITE)):
            self.edit = dict(permissions=dict(expected, administration="write"))
            with self.assertRaises(ValueError):
                signer()
        self.edit = dict(permissions=h.admission.READ)
        with self.assertRaises(ValueError):
            target()


class DisabledPolicyTests(unittest.TestCase):
    def test_release_has_no_enrollment(self):
        self.assertIsNone(h.admission.HOST_IDENTITY)
        self.assertIsNone(h.admission.TARGET_IDENTITY)
        self.assertIs(h.LIVE_ENABLED, False)
