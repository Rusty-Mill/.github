from dataclasses import replace
import time
import unittest
from unittest.mock import Mock, patch

from canary import hive as h
from canary.target_broker import TargetBroker


class SignerTests(unittest.TestCase):
    def setUp(self):
        c = h.admission
        self.enterContext(patch.multiple(c, HOST_PROVIDER=c.Provider("reader", "first", "v1"),
                                         TARGET_PROVIDER=c.Provider("writer", "second", "v2")))
        def channel(value):
            return Mock(side_effect=lambda req: c.SigningReply(req, int(time.time())+90, value))
        self.host = h.AppSigner(100, 45, c.HOST_PROVIDER, "e"*40, channel("host-jwt"))
        self.private = h.AppSigner(200, 46, c.TARGET_PROVIDER, "e"*40, channel("target-jwt"))
        self.operation = "g"*24
        self.target = c.TargetClient(200, 46, c.TARGET_PROVIDER, "e"*40, self.operation,
                                     lambda msg: TargetBroker(self.private, "test", self.operation,
                                                              lambda _: True).exchange(msg))
        self.reader = h.admission.AppIdentity(100, 45, "observer-host", h.HOST_ID)
        self.writer = h.admission.AppIdentity(200, 46, "target-test", 10)
        self.enterContext(patch.multiple(h.admission, HOST_IDENTITY=self.reader,
                                         TARGET_IDENTITY=self.writer))
        self.api = self.enterContext(patch.object(h.admission, "request", side_effect=self.inspect))
        self.edit = {}

    def inspect(self, method, path, token, body=None):
        if method == "POST":
            if token == "host-jwt":
                return 201, dict(token="host-fixture")
            return 201, dict(token="target-fixture", permissions=body["permissions"],
                             repositories=[dict(id=10, full_name="Rusty-Mill/test")],
                             expires_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time()+900)))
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
        return (lambda: h.admission.mint(self.host, h.HOST_ID, h.HOST_READ, host_installation=45)[1]["token"],
                self.target_read)

    def target_read(self):
        with patch.object(h.admission, "revoke"), h.admission.token(self.target, "test", 10, h.admission.READ) as lease:
            return lease.current()

    def test_clock_during_signing(self):
        with patch.object(time, "time", return_value=1000) as wall, patch.object(time, "perf_counter", return_value=10) as mono:
            def sign(req):
                wall.return_value, mono.return_value = 950, 14
                return h.admission.SigningReply(req, 1009, "synthetic")
            self.private.sign.side_effect = sign
            with self.assertRaises(ValueError):
                self.pair()[1]()
            self.api.assert_not_called()

    def test_clock_during_qualification(self):
        for after, elapsed, allowed in ((948, 8.5, False), (1004, 1, False),
                                        (1001, 1, True), (948, 3, False)):
            with self.subTest(after=after, elapsed=elapsed), patch.object(time, "time", return_value=1000) as wall, \
                    patch.object(time, "perf_counter", return_value=1001) as mono:
                self.private.sign.side_effect = lambda r: h.admission.SigningReply(r, 1008, "synthetic")
                def transport(method, *args):
                    if method == "GET":
                        wall.return_value, mono.return_value = after, 1001 + elapsed
                    return self.inspect(method, *args)
                self.api.reset_mock()
                self.api.side_effect = transport
                if allowed:
                    self.assertEqual(self.pair()[1](), "target-fixture")
                else:
                    with self.assertRaises(ValueError):
                        self.pair()[1]()
                self.assertEqual(self.api.call_count, 2 if allowed else 1)

    def test_clock_before_receipt_and_cleanup(self):
        c = h.admission
        for expires, receipt, valid in ((4600, 1000, True), (1038, 980, False), (1040, 1010, False)):
            with self.subTest(expires=expires), patch.object(time, "time", return_value=1000) as wall, \
                    patch.object(time, "perf_counter", return_value=10) as mono, patch.object(c, "revoke") as revoke:
                def transport(method, *args):
                    if method == "GET":
                        return self.inspect(method, *args)
                    wall.return_value, mono.return_value = receipt, 18
                    return 201, dict(token="fixture", permissions=c.READ,
                                     repositories=[dict(id=10, full_name="Rusty-Mill/test")],
                                     expires_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(expires)))
                self.api.side_effect = transport
                entered = False
                with self.assertRaises(ValueError):
                    with c.token(self.target, "test", 10, c.READ) as lease:
                        entered = True
                        self.assertEqual(lease.current(), "fixture")
                        self.assertEqual(lease.deadline, 3602)  # 3592 left at broker, less eight in transit
                        wall.return_value, mono.return_value = 4592, 3610.1
                        lease.current()
                self.assertEqual(entered, valid)
                revoke.assert_called_once_with("fixture")

    def test_repeated_host_and_target_use_after_rollback(self):
        c = h.admission
        for role in ("host", "read", "write"):
            host = role == "host"
            permissions = h.HOST_READ if host else (c.READ if role == "read" else c.WRITE)
            repo = dict(id=h.HOST_ID, full_name="Rusty-Mill/.github") if host else dict(
                id=10, full_name="Rusty-Mill/test")

            def transport(method, *args):
                if method == "GET":
                    return self.inspect(method, *args)
                mono.return_value = 18
                return 201, dict(token="fixture", permissions=permissions, repositories=[repo],
                                 expires_at="1970-01-01T01:16:40Z")

            self.api.side_effect = transport
            with self.subTest(role=role), patch.object(time, "time", return_value=1000) as wall, \
                    patch.object(time, "perf_counter", return_value=10) as mono, \
                    patch.object(h if host else c, "revoke") as revoke, \
                    patch.object(h, "request", return_value=(200, {})) as api:
                context = (h.host_reader(45, self.host, self.host.revision) if host else
                           c.token(self.target, "test", 10, permissions))
                accepted = False
                with self.assertRaises(ValueError):
                    with context as handle:
                        use = (lambda: handle(h.ROOT)) if host else handle.current
                        mono.return_value, wall.return_value = 20, 4593
                        self.assertEqual(use(), {} if host else "fixture")
                        accepted = True
                        mono.return_value, wall.return_value = 28, 1003
                        use()
                self.assertTrue(accepted)
                revoke.assert_called_once_with("fixture")
                if host:
                    api.assert_called_once_with("GET", h.ROOT, "fixture")

    def test_broker_returns_only_scoped_lease_and_rejects_fresh_nonce_replay(self):
        c = h.admission
        consume = Mock(return_value=True)
        broker = TargetBroker(self.private, "test", self.operation, consume)
        req = c.BrokerRequest(self.writer, c.TARGET_PROVIDER, "e"*40, self.operation, "write", "a"*64)
        reply = broker.exchange(req)
        self.assertEqual(reply.bearer, "target-fixture")
        self.assertNotIn("target-fixture", repr(reply))
        self.assertNotIn("target-jwt", str(vars(reply)))
        self.assertEqual(self.api.call_args.args[-1], dict(repository_ids=[10], permissions=c.WRITE))
        for nonce in ("a", "b"):
            with self.assertRaises(ValueError):
                broker.exchange(replace(req, nonce=nonce*64))
        consume.assert_called_once_with(req)
        self.private.sign.assert_called_once()
        self.assertEqual(self.api.call_count, 2)

    def test_broker_policy_and_authority_before_signing(self):
        c = h.admission
        consume = Mock(return_value=1)
        broker = TargetBroker(self.private, "test", self.operation, consume)
        req = c.BrokerRequest(self.writer, c.TARGET_PROVIDER, "e"*40, self.operation, "read", "a"*64)
        for edit in (dict(role="admin"), dict(identity=self.reader), dict(provider=c.HOST_PROVIDER),
                     dict(nonce=""), dict(operation="z"*24), dict(revision="d"*40)):
            with self.assertRaises(ValueError):
                broker.exchange(replace(req, **edit))
        consume.assert_not_called()
        with self.assertRaises(ValueError):
            broker.exchange(req)
        with self.assertRaises(ValueError):
            c.mint(self.private, 10, c.READ)
        with self.assertRaises(ValueError):
            h.validate_pair(self.host, self.private, 45)
        self.private.sign.assert_not_called()
        self.api.assert_not_called()

    def test_ambiguous_broker_post_burns_role_and_redacts_failure(self):
        c = h.admission
        def transport(method, *args):
            if method == "POST":
                raise TimeoutError("target-jwt")
            return self.inspect(method, *args)
        self.api.side_effect = transport
        req = c.BrokerRequest(self.writer, c.TARGET_PROVIDER, "e"*40, self.operation, "verify", "a"*64)
        broker = TargetBroker(self.private, "test", self.operation, lambda _: True)
        for _ in range(2):
            with self.assertRaises(ValueError) as error:
                broker.exchange(req)
            self.assertIsNone(error.exception.__context__)
            self.assertNotIn("target-jwt", str(error.exception))
        self.assertEqual(self.api.call_count, 2)

    def test_client_rejects_unbound_or_short_reply_with_cleanup(self):
        c = h.admission
        for mismatch, remaining in ((True, 600.0), (False, 30.0)):
            def exchange(message):
                if mismatch:
                    message = replace(message, role="write")
                expiry = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time()+900))
                return c.BrokerReply(message, "test", expiry, remaining, "fixture")
            with patch.object(c, "revoke") as revoke, self.assertRaises(ValueError):
                with c.token(replace(self.target, exchange=exchange), "test", 10, c.READ):
                    self.fail()
            revoke.assert_called_once_with("fixture")

    def test_qualification_is_lazy_and_repeated(self):
        host, target = self.pair()
        self.api.assert_not_called()
        self.assertEqual((host(), target(), target()), ("host-fixture", "target-fixture", "target-fixture"))
        self.assertEqual(self.api.call_count, 6)
        self.assertNotIn("host-jwt", repr(self.host))

    def test_aliased_or_wrong_identity(self):
        for change in (dict(app_id=100), dict(installation=45), dict(exchange=self.host.sign),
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
                with c.token(self.target, "test", 10, c.WRITE):
                    self.fail()
        self.private.sign.assert_not_called()
        self.api.assert_not_called()

    def test_repository_and_host_grant_cannot_redirect_signers(self):
        c = h.admission
        for permissions in (c.READ, c.WRITE):
            with self.assertRaises(ValueError):
                with c.token(self.target, "test", 11, permissions):
                    self.fail()
        with self.assertRaises(ValueError):
            c.mint(replace(self.host, installation=47), h.HOST_ID, h.HOST_READ, host_installation=47)
        self.host.sign.assert_not_called()
        self.private.sign.assert_not_called()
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

    def test_provider_mismatch_before_call(self):
        c = h.admission
        for bad in (None, c.HOST_PROVIDER, replace(c.TARGET_PROVIDER, key_version="v3"),
                    replace(c.TARGET_PROVIDER, service="reader")):
            with patch.object(c, "TARGET_PROVIDER", bad), self.assertRaises(ValueError):
                self.pair()
        self.private.sign.assert_not_called()
        self.api.assert_not_called()

    def test_challenge_replay_and_wrong_role(self):
        _, target = self.pair()
        target()
        prior = self.private.sign.call_args.args[0]
        self.assertEqual(prior.role, "target-read")
        for bad in (prior, replace(prior, role="host"), replace(prior, revision="d"*40)):
            self.private.sign.side_effect = lambda req: h.admission.SigningReply(bad, int(time.time())+90, "hidden")
            with self.assertRaises(ValueError):
                target()
        self.assertEqual(self.api.call_count, 2)

    def test_expired_or_long_reply(self):
        with patch.object(time, "time", return_value=1000):
            for expiry in (999, 1005, 1121, True):
                self.private.sign.side_effect = lambda r: h.admission.SigningReply(r, expiry, "private")
                with self.assertRaises(ValueError):
                    self.pair()[1]()
        self.api.assert_not_called()

    def test_no_leak_no_retry(self):
        self.private.sign.side_effect = RuntimeError("private")
        with self.assertRaisesRegex(ValueError, "^Target broker refused or outcome unknown$"):
            self.pair()[1]()
        self.private.sign.assert_called_once()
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
        self.assertIsNone(h.admission.HOST_PROVIDER)
        self.assertIsNone(h.admission.TARGET_PROVIDER)
        self.assertIs(h.LIVE_ENABLED, False)


class ExpiryTests(unittest.TestCase):
    def test_deadline_only_tightens(self):
        c = h.admission
        with patch.object(time, "time", return_value=1000) as wall, patch.object(time, "perf_counter", return_value=18) as mono:
            lease = c.installation_lease("fixture", dict(expires_at="1970-01-01T01:16:40Z"), c.Clock(10, 1000))
            self.assertEqual(lease.deadline, 3610)
            for tick, utc, deadline in ((19, 1001, 3610), (20, 4593, 27), (21, 1003, 27)):
                mono.return_value, wall.return_value = tick, utc
                self.assertEqual(lease.current(), "fixture")
                self.assertEqual(lease.deadline, deadline)
            for tick in (20.5, 22, 28):
                mono.return_value = tick
                with self.assertRaises(ValueError):
                    lease.current()

    def test_utc_bounds_and_clock_changes(self):
        c = h.admission
        with patch.object(time, "time", return_value=0) as wall, patch.object(time, "perf_counter", return_value=1) as mono:
            for stamp in (None, False, "1970-01-01T00:00:30Z", "1970-01-01T01:00:01Z",
                          "1970-01-01T01:00:00+00:00", "1970-02-31T00:00:00Z"):
                with self.assertRaises(ValueError):
                    c.installation_lease("sensitive", dict(expires_at=stamp), c.Clock.sample())
            lease = c.installation_lease("sensitive", dict(expires_at="1970-01-01T01:00:00Z"), c.Clock.sample())
            self.assertEqual(lease.current(), "sensitive")
            self.assertNotIn("sensitive", repr(lease))
            wall.return_value = 3595
            with self.assertRaises(ValueError):
                lease.current()
            wall.return_value = 10
            mono.return_value = 3596
            with self.assertRaises(ValueError):
                lease.current()
