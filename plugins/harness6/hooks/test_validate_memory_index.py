"""Unit tests for the memory-index-skill check in validate.py."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

import validate

PLUGIN_ROOT = Path(__file__).resolve().parent.parent


class MemoryIndexSkillCheckTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="harness6_memory_index_test_"))
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.skill = self.root / "skills" / "memory-index" / "SKILL.md"

    def write_skill(self, text: str) -> None:
        self.skill.parent.mkdir(parents=True)
        self.skill.write_text(text)

    def test_passes_on_real_plugin(self):
        passed, message = validate.check_memory_index_skill(PLUGIN_ROOT)
        self.assertTrue(passed, message)

    def test_missing_skill_fails(self):
        passed, message = validate.check_memory_index_skill(self.root)
        self.assertFalse(passed)
        self.assertIn("missing", message)

    def test_wrong_name_fails(self):
        self.write_skill("---\nname: something-else\n---\nbody\n")
        passed, _ = validate.check_memory_index_skill(self.root)
        self.assertFalse(passed)

    def test_name_outside_frontmatter_fails(self):
        self.write_skill("# Title\n\nname: memory-index\n")
        passed, _ = validate.check_memory_index_skill(self.root)
        self.assertFalse(passed)

    def test_check_is_registered(self):
        self.assertIn(
            ("memory-index-skill", validate.check_memory_index_skill), validate.CHECKS
        )


if __name__ == "__main__":
    unittest.main()
