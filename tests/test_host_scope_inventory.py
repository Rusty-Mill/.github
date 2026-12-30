"""Synthetic Host installation inventory evidence for the #43 scope model.

Run python3 -m unittest discover -s tests -p 'test_host*.py' -v.
No provider calls. Two full-selection sources, authenticated provenance,
a common non-repeating selection generation and a trusted logical clock
are hypotheses. Source labels cannot establish actual independence.
A generation must advance even across a change followed by restoration.
The comparison brackets a synthetic read only. It provides no lock,
atomic snapshot, durable replay protection or issuance authority.
"""
from dataclasses import dataclass, replace
import unittest

if __package__:
    from . import test_host_federation as host
else:
    import test_host_federation as host


@dataclass(frozen=True)
class Binding:
    owner: int
    app: int
    client: str
    installation: int
    repository: int
    release: str
    attempt: str


@dataclass(frozen=True)
class Observation:
    binding: Binding
    source: str
    phase: str
    sampled: int
    received: int
    generation: int
    selection: str
    total: int
    repositories: tuple
    first_page: int
    has_next: bool


# The pins and time bounds are independent fixture inputs, never derived
# from a candidate response. One page suffices for a singleton selection.
EXPECTED = Binding(host.OWNER, 100, host.CLIENT, 45, host.HOST, "fixture-v1", "run-1")
SOURCES = ("administrative-inventory", "independent-selection-readback")
WINDOWS = {"before": (100, 102), "after": (104, 106)}


def inventory(rows, *, now):
    """Return the sole selected repository tuple or no usable evidence.

    The synthetic read is at tick 103. Only the same decision window may
    consume both pairs. Refuse partial, nonterminal or mixed observations.
    """
    if type(now) is not int or not 106 <= now <= 107 or type(rows) is not tuple:
        return None
    pending = {(source, phase) for source in SOURCES for phase in WINDOWS}
    generation = None
    for row in rows:
        if type(row) is not Observation or type(row.binding) is not Binding:
            return None
        if row.binding != EXPECTED or any(
                type(value) is not type(getattr(EXPECTED, name))
                for name, value in vars(row.binding).items()):
            return None
        if type(row.source) is not str or type(row.phase) is not str:
            return None
        pair = (row.source, row.phase)
        if pair not in pending:
            return None
        pending.remove(pair)
        start, end = WINDOWS[row.phase]
        if (type(row.sampled) is not int or type(row.received) is not int
                or not start <= row.sampled <= row.received <= end):
            return None
        if type(row.generation) is not int or row.generation <= 0:
            return None
        if generation is not None and generation != row.generation:
            return None
        generation = row.generation
        if (type(row.selection) is not str or row.selection != "selected" or type(row.first_page) is not int
                or row.first_page != 1 or row.has_next is not False
                or type(row.total) is not int or row.total != 1
                or type(row.repositories) is not tuple or len(row.repositories) != 1
                or type(row.repositories[0]) is not int
                or row.repositories != (EXPECTED.repository,)):
            return None
    return None if pending else (EXPECTED.repository,)


def fixture(repos=(host.HOST,)):
    return tuple(Observation(EXPECTED, source, phase, start, end, 7, "selected",
                             len(repos), repos, 1, False)
                 for phase, (start, end) in WINDOWS.items() for source in SOURCES)


class InventoryTests(unittest.TestCase):
    def setUp(self):
        self.rows = fixture()

    def refuse_each(self, **change):
        for index, row in enumerate(self.rows):
            with self.subTest(index=index, change=change):
                altered = self.rows[:index] + (replace(row, **change),) + self.rows[index+1:]
                self.assertIsNone(inventory(altered, now=106))

    def test_existing_scope_model(self):
        for path in host.PATHS:
            # Other #43 prerequisites remain explicit assumptions.
            doc = host.lookup(path, (host.HOST,))
            for rows, expected in [(self.rows, True), (self.rows[::-1], True),
                                   (fixture((host.HOST, 10)), False), ((), False)]:
                selected = inventory(rows, now=107)
                self.assertIs(host.hypothetical_scope(
                    doc, inventory=selected, complete=selected is not None,
                    policies=((host.WORKFLOW,),), alternate=False,
                    fresh=selected is not None, exclusive=True,
                    issued_repos=(host.HOST,), issued_permissions=host.READ), expected)

    def test_no_filtered_substitute(self):
        for source in ("workflow", "user-visible", "narrowed-result", "lookup", None):
            self.refuse_each(source=source)
        for path in host.PATHS:
            self.assertEqual(host.lookup(path, (host.HOST,)),
                             host.lookup(path, (host.HOST, 10)))
        self.assertIsNone(inventory(fixture((host.HOST, 10)), now=106))

    def test_missing_duplicate_and_extra_observations(self):
        for index, row in enumerate(self.rows):
            self.assertIsNone(inventory(self.rows[:index] + self.rows[index+1:], now=106))
            self.assertIsNone(inventory(self.rows + (row,), now=106))
        self.assertIsNone(inventory(self.rows[:2] * 2, now=106))
        self.assertIsNone(inventory(self.rows[::2] * 2, now=106))
        self.refuse_each(phase="unknown")

    def test_binding_drift_and_prior_attempt(self):
        for name, value in dict(owner=10, app=200, client="different", installation=46,
                                repository=10, release="old", attempt="run-0").items():
            changed = replace(EXPECTED, **{name: value})
            self.refuse_each(binding=changed)
            self.assertIsNone(inventory(tuple(replace(row, binding=changed)
                                              for row in self.rows), now=106))
        self.refuse_each(binding=replace(EXPECTED, app=100.0))

    def test_counts_pages_and_ambiguity(self):
        for change in [dict(total=0), dict(total=2), dict(total=True),
                       dict(first_page=2), dict(first_page=True), dict(has_next=True),
                       dict(has_next=None), dict(has_next=0), dict(selection="all"),
                       dict(repositories=()), dict(repositories=(10,)),
                       dict(repositories=(host.HOST, host.HOST)),
                       dict(repositories=(host.HOST, 10)),
                       dict(repositories=(float(host.HOST),))]:
            self.refuse_each(**change)

    def test_time_bounds_and_expiry(self):
        for now in (105, 108, 106.0, None):
            self.assertIsNone(inventory(self.rows, now=now))
        for i, row in enumerate(self.rows):
            for sample, delivery in [(row.sampled - 1, row.received),
                                     (row.sampled, row.received + 1),
                                     (row.received, row.sampled), (True, row.received)]:
                bad = replace(row, sampled=sample, received=delivery)
                self.assertIsNone(inventory(self.rows[:i] + (bad,) + self.rows[i+1:], now=106))

    def test_change_then_restore(self):
        for value in (0, -1, True, 7.0, 8, None):
            self.refuse_each(generation=value)
        restored = tuple(replace(row, generation=9) for row in self.rows[2:])
        self.assertIsNone(inventory(self.rows[:2] + restored, now=106))

    def test_one_source_reports_extra_repository(self):
        self.refuse_each(repositories=(host.HOST, 10), total=2)
        self.assertIsNone(inventory(fixture((10,)), now=106))

    def test_common_omission_is_indistinguishable(self):
        # Deliberate limit: a shared upstream hiding the second repository
        # gives the same evidence as a genuine singleton. No live GO.
        actual = (host.HOST, 10)
        filtered = fixture(actual[:1])
        self.assertEqual(filtered, self.rows)
        self.assertEqual(inventory(filtered, now=106), (host.HOST,))
        self.assertIsNone(inventory(fixture(actual), now=106))
