"""Synthetic single-owner custody cases. No live artifacts or provider I/O."""
from dataclasses import replace
import unittest

from offline.custody import review as r


def fixture(domain):
    p = r.Plan(domain, 1, 2, 3, 10, 20, 30, 32, 40, 45, 50, 101, 102, 103)
    evidence = tuple(r.Evidence(p, source, name, 11, 38, True)
                     for source in ("control", "audit") for name in r.controls(domain))
    history = (r.Record(p, r.Event.EXPOSURE, "Nano", 13),
               r.Record(p, r.Event.DISPOSAL_REPORTED, "Nano", 14),
               r.Record(p, r.Event.PUBLIC_RECORD_REVIEWED, "Dottius", 15))
    return p, evidence, history


def read(p, evidence, history=(), now=16, watermark=10):
    return r.assess(p, evidence, history, now=now, watermark=watermark, prior=())


STOP = r.Result.STOP_AND_RECONCILE
DEFER = r.Result.DEFER


class CustodyTests(unittest.TestCase):
    def test_only_review_results(self):
        for domain in ("Host", "Target"):
            p, e, h = fixture(domain)
            self.assertIs(read(p, e), r.Result.OWNER_REVIEW_ONLY)
            self.assertIs(read(p, e[::-1], h), r.Result.DISPOSAL_REVIEW_ONLY)
        for result in r.Result:
            with self.assertRaises(TypeError):
                bool(result)

    def test_mandatory_controls(self):
        for domain in ("Host", "Target"):
            names = set(r.controls(domain))
            self.assertLessEqual({"contain-key", "contain-bearer", "contain-service",
                                  "contain-network", "key-policy-hold", "scp-hold",
                                  "rcp-hold", "agent-exclusion", "last-key-containment",
                                  "complete-selection", "owner-unavailable-stop",
                                  "launcher-manifest", "service-manifest"}, names)
            self.assertEqual("host-read-only" in names, domain == "Host")
        self.assertLessEqual({"exclusive-broker", "read-fence", "write-fence",
                              "verify-fence"}, set(r.controls("Target")))

    def test_every_missing_duplicate_and_adverse_report(self):
        for domain in ("Host", "Target"):
            p, e, h = fixture(domain)
            for i, row in enumerate(e):
                rest = e[:i] + e[i+1:]
                with self.subTest(domain=domain, source=row.source, control=row.control):
                    for bad in (rest, e + (row,), rest + (replace(row, confirmed=False),),
                                rest + (replace(row, confirmed=None),)):
                        self.assertIs(read(p, bad), DEFER)
                        self.assertIs(read(p, bad, h), STOP)

    def test_scope_substitution(self):
        p, e, h = fixture("Host")
        for change in (dict(domain="Target"), dict(version=2), dict(policy=4),
                       dict(release=3), dict(material_end=51), dict(version=True)):
            other = replace(p, **change)
            bad = (replace(e[0], plan=other),) + e[1:]
            self.assertIs(read(p, bad), DEFER)
            self.assertIs(read(p, e, h[:2] + (replace(h[2], plan=other),)), STOP)
        target, rows, trace = fixture("Target")
        self.assertIs(read(target, e), DEFER)
        self.assertIs(read(target, rows, h), STOP)
        self.assertIs(read(p, e, trace), STOP)

    def test_no_backup_alternate_or_substitute_owner(self):
        p, e, h = fixture("Host")
        for change in (dict(owner="Codex"), dict(owner="Dottius"), dict(backup=True),
                       dict(backup=0), dict(alternate=True), dict(domain="Other")):
            self.assertFalse(r.valid(replace(p, **change)))
        for i, actor in ((0, "Dottius"), (0, "Codex"), (1, "Dottius"), (2, "Nano")):
            self.assertIs(read(p, e, h[:i] + (replace(h[i], actor=actor),) + h[i+1:]), STOP)

    def test_explicit_deadlines(self):
        p, e, h = fixture("Target")
        self.assertIs(read(p, e, now=19), r.Result.OWNER_REVIEW_ONLY)
        self.assertIs(read(p, e, now=20), DEFER)
        self.assertIs(read(p, e, h, now=29), r.Result.DISPOSAL_REVIEW_ONLY)
        for t in (30, 32, 40, 45, 49):
            self.assertIs(read(p, e, h, now=t), STOP)
        for key in ("exception_end", "release_end", "material_end"):
            self.assertFalse(r.valid(replace(p, **{key: 32})))
        for key in ("review_due", "replacement_due"):
            early = replace(p, **{key: 21})
            self.assertIs(read(early, tuple(replace(x, plan=early) for x in e),
                               tuple(replace(x, plan=early) for x in h), now=21), STOP)

    def test_time_and_evidence_freshness(self):
        p, e, h = fixture("Host")
        for now, mark in ((16, 17), (16, 9), (True, 10), (16, None), (16.0, 10)):
            self.assertIs(read(p, e, h, now, mark), STOP)
        for change in (dict(expires=16), dict(observed=17), dict(observed=9),
                       dict(confirmed=1), dict(source="other"), dict(control="unknown")):
            self.assertIs(read(p, (replace(e[0], **change),) + e[1:]), DEFER)
        for observed in (13, 14):
            late = (replace(e[0], observed=observed),) + e[1:]
            self.assertIs(read(p, late, h), STOP)

    def test_interruption_replay_and_disposal(self):
        p, e, h = fixture("Host")
        for bad in (h[:1], h[:2], h[::-1], h[1:], h + h, h + h[:1],
                    h[:2] + (replace(h[2], tick=20),),
                    h[:2] + (replace(h[2], tick=14),),
                    h[:2] + (replace(h[2], event=r.Event.UNKNOWN),)):
            self.assertIs(read(p, e, bad, now=21), STOP)
        self.assertIs(read(p, e, h, now=14), STOP)

    def test_loss_and_expiry_never_restore(self):
        for domain in ("Host", "Target"):
            p, e, h = fixture(domain)
            loss = r.Record(p, r.Event.MATERIAL_LOST, "Nano", 16)
            for trace in ((loss,), h + (loss,), (loss,) + h):
                self.assertIs(read(p, (), trace), r.Result.RETIRE_VERSION)
            self.assertIs(read(p, e, h, now=50), r.Result.RETIRE_VERSION)
            self.assertIs(read(p, e, h, watermark=50), r.Result.RETIRE_VERSION)
            new = replace(p, version=2)
            self.assertIs(read(new, e), STOP)
            self.assertIs(read(new, e, h), STOP)

    def test_replacement_requires_new_identity_and_fresh_evidence(self):
        for domain in ("Host", "Target"):
            p, e, _ = fixture(domain)
            prev = replace(p, start=8, app_key_ref=81, kms_ref=82, manifest_ref=83)
            first = replace(p, start=7, app_key_ref=71, kms_ref=72, manifest_ref=73)
            second = replace(prev, version=2)
            new = replace(p, version=3)
            fresh = tuple(replace(item, plan=new) for item in e)

            def review(prior, reports=fresh):
                return r.assess(new, reports, (), now=16, watermark=10, prior=prior)

            self.assertIs(review((first, second)), r.Result.OWNER_REVIEW_ONLY)
            self.assertIs(review((first, second), e), DEFER)
            for bad in ((), (second,), (second, first), (first, first),
                        (first, replace(second, start=6)),
                        (first, replace(second, domain="Other"))):
                self.assertIs(review(bad), STOP)
            for name in ("app_key_ref", "kms_ref", "manifest_ref"):
                for old in (first, second):
                    reused = replace(old, **{name: getattr(new, name)})
                    prior = (reused, second) if old is first else (first, reused)
                    self.assertIs(review(prior), STOP)

    def test_malformed_records(self):
        p, e, h = fixture("Host")
        for bad in (None, list(e), (None,), (p,)):
            self.assertIs(read(p, bad), DEFER)
        for bad in (None, list(h), (None,), (p,)):
            self.assertIs(read(p, e, bad), STOP)
