"""Discover the synthetic readback and drift tests without loading production code."""
from offline.stateful import test_drift, test_readback


def load_tests(loader, tests, pattern):
    tests.addTests(loader.loadTestsFromModule(test_readback))
    tests.addTests(loader.loadTestsFromModule(test_drift))
    return tests
