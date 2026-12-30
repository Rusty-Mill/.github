"""Discover offline evidence reconciliation cases."""
from offline.evidence import test_collection


def load_tests(loader, tests, pattern):
    return loader.loadTestsFromModule(test_collection)
