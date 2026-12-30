"""Run with python3 -B -m unittest discover -s tests -p 'test_offline_custody*.py'."""
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from offline.custody import manifest as m
from offline.custody.review import Event, Evidence, Record, Result, controls


def case(domain="Host", version=1):
    plan = m.exercise(domain, version)
    start = plan.start
    body = m.reference(plan)
    evidence = tuple(Evidence(plan, source, name, start + 2, start + 18, True)
                     for name in controls(domain) for source in ("control", "audit"))
    return dict(plan=plan, prior=() if version == 1 else (m.exercise(domain, 1),),
                history=(), now=start + 6, watermark=start, evidence=evidence,
                launcher=m.Reading("launcher", body, start, start + 12),
                service=m.Reading("service", body, start + 1, start + 13))


def trace(plan):
    return (Record(plan, Event.EXPOSURE, "Nano", plan.start + 3),
            Record(plan, Event.DISPOSAL_REPORTED, "Nano", plan.start + 4),
            Record(plan, Event.PUBLIC_RECORD_REVIEWED, "Dottius", plan.start + 5))


def encode(doc):
    return json.dumps(doc, sort_keys=True, separators=(",", ":")).encode()


class ManifestTests(unittest.TestCase):
    def refuse(self, data, body):
        for sides in (("launcher",), ("service",), ("launcher", "service")):
            altered = {side: replace(data[side], body=body) for side in sides}
            with self.subTest(sides=sides):
                self.assertIs(m.assess(**(data | altered)), Result.DEFER)

    def test_both_domains_and_replacements(self):
        for domain in ("Host", "Target"):
            for version in (1, 2):
                data = case(domain, version)
                self.assertIs(m.assess(**data), Result.OWNER_REVIEW_ONLY)
                data["history"] = trace(data["plan"])
                self.assertIs(m.assess(**data), Result.DISPOSAL_REVIEW_ONLY)
                data["launcher"] = None
                self.assertIs(m.assess(**data), Result.STOP_AND_RECONCILE)

    def test_scope_against_expected_fixture(self):
        host, target = [json.loads(case(d)["launcher"].body) for d in ("Host", "Target")]
        self.assertEqual((host["app"], host["installation"], host["repository"]),
                         (6422073, 198304298, 1311273707))
        self.assertEqual((target["app"], target["installation"], target["repository"]),
                         (6422121, 198304596, 1347460591))
        self.assertEqual(host["roles"], {"host": {"contents": "read", "variables": "read"}})
        read = dict.fromkeys(("actions", "checks", "contents", "pull_requests",
                              "merge_queues"), "read")
        self.assertEqual(target["roles"], dict(read=read, write={"merge_queues": "write"},
                                               verify=read))
        for key in ("account", "service", "issuer", "provider_version", "key_identity",
                    "fingerprint"):
            self.assertNotEqual(host[key], target[key])

    def test_each_required_field_on_either_or_both_sides(self):
        for domain in ("Host", "Target"):
            data = case(domain)
            doc = json.loads(data["service"].body)
            for scope in (doc, doc["plan"], doc["roles"]):
                for name in list(scope):
                    with self.subTest(scope=domain, field=name):
                        value = scope.pop(name)
                        self.refuse(data, encode(doc))
                        scope[name] = None
                        self.refuse(data, encode(doc))
                        scope[name] = value

    def test_substitution_and_extra_authority(self):
        data = case("Target")
        doc = json.loads(data["service"].body)
        for change in (dict(key_identity="alias/current"), dict(origin="AWS_KMS"),
                       dict(usage="ENCRYPT_DECRYPT"), dict(provider_version=doc["key_identity"]),
                       dict(plan=doc["plan"] | {"version": True}),
                       dict(plan=doc["plan"] | {"material_end": 51}),
                       dict(roles=doc["roles"] | {"verify": {"merge_queues": "write"}}),
                       dict(fallback=True)):
            self.refuse(data, encode(doc | change))

    def test_strict_wire_format(self):
        data = case()
        raw = data["launcher"].body
        for bad in (None, raw.decode(), bytearray(raw), b"", raw + b"\n", b"\xff",
                    b'{"app":6422073,' + raw[1:], raw[:-1], raw + raw):
            self.refuse(data, bad)

    def test_cross_scope_and_superseded_version(self):
        for domain in ("Host", "Target"):
            data = case(domain, 2)
            self.refuse(data, case(domain)["service"].body)
            other = "Target" if domain == "Host" else "Host"
            self.refuse(data, case(other, 2)["launcher"].body)
            data["prior"] = (replace(data["prior"][0], policy=9),)
            self.assertIs(m.assess(**data), Result.STOP_AND_RECONCILE)

    def test_observation_provenance_and_deadlines(self):
        data = case()
        for side in ("launcher", "service"):
            row = data[side]
            for bad in (None, data["service" if side == "launcher" else "launcher"],
                        replace(row, observed=9), replace(row, observed=13),
                        replace(row, expires=16), replace(row, observed=10.0),
                        replace(row, expires=True)):
                self.assertIs(m.assess(**(data | {side: bad})), Result.DEFER)
            current = replace(row, observed=12, expires=17)
            self.assertIs(m.assess(**(data | {side: current})), Result.OWNER_REVIEW_ONLY)

    def test_earliest_report_controls_each_cutoff(self):
        data = case()
        for i, row in enumerate(data["evidence"]):
            if row.control == "service-manifest":
                changed = list(data["evidence"])
                changed[i] = replace(row, observed=10)
                self.assertIs(m.assess(**(data | dict(evidence=tuple(changed)))), Result.DEFER)

    def test_no_upgrade_of_original_result(self):
        data = case()
        for change, result in [(dict(evidence=()), Result.DEFER),
                               (dict(watermark=17), Result.STOP_AND_RECONCILE),
                               (dict(history=trace(data["plan"])[:1]), Result.STOP_AND_RECONCILE),
                               (dict(now=50, service=None), Result.RETIRE_VERSION),
                               (dict(history=(Record(data["plan"], Event.MATERIAL_LOST,
                                                     "Nano", 15),), launcher=None),
                                Result.RETIRE_VERSION)]:
            self.assertIs(m.assess(**(data | change)), result)

    def test_matching_bad_reference_is_refused(self):
        data = case()
        wrong = data["service"].body + b" "
        with patch.object(m, "reference", return_value=wrong):
            for side in ("launcher", "service"):
                data[side] = replace(data[side], body=wrong)
            self.assertIs(m.assess(**data), Result.STOP_AND_RECONCILE)
