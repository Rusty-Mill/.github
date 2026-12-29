"""Discover the synthetic containment tests without loading production code."""
from offline.containment import test_workflow


def load_tests(loader, tests, pattern):
    return loader.loadTestsFromModule(test_workflow)
