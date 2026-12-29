"""Discover disposable recovery and fencing cases."""
from offline.recovery import test_coordinator


def load_tests(loader, tests, pattern):
    return loader.loadTestsFromModule(test_coordinator)
