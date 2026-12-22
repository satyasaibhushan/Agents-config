#!/usr/bin/env python3
"""Keep the instructions that every session loads small."""

import unittest
from pathlib import Path


BASE = Path(__file__).resolve().parents[1] / "Instructions" / "fragments" / "base.md"
MAX_BYTES = 14 * 1024


class InstructionSizeTest(unittest.TestCase):
    def test_base_fragment_stays_small(self):
        size = len(BASE.read_bytes())
        self.assertLessEqual(
            size, MAX_BYTES,
            "base.md loads in every session: move rules for one tool, repo, or "
            "task into the matching skill or repository",
        )


if __name__ == "__main__":
    unittest.main()
