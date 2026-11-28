#!/usr/bin/env python3
"""Run the whole test suite:  python3 tests/run_tests.py"""
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)

if __name__ == "__main__":
    suite = unittest.TestLoader().discover(HERE, pattern="test_*.py",
                                           top_level_dir=HERE)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    sys.exit(0 if result.wasSuccessful() else 1)
