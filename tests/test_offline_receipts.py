"""Expose the approved R8 offline fixture to the repository test job."""
import unittest

from offline.receipts import test_r7, test_r8


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    for module in (test_r7, test_r8):
        suite.addTests(loader.loadTestsFromModule(module))
    if suite.countTestCases() != 208:
        raise AssertionError("Unexpected R8 receipt test count")
    return suite
