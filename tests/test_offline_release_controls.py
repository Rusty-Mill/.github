"""Discover B2 and B4 offline plan checks."""
from offline.release_controls import test_boundary


def load_tests(loader, tests, pattern):
    return loader.loadTestsFromModule(test_boundary)
