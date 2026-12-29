"""Unit tests for harness6/hooks/validate.py.

Coverage:
- all 8 checks PASS when plugin is fully wired up
- each individual check fails when its precondition is broken
- run() returns 0 on success, 1 on any failure
- exit code matches run() return value
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PLUGIN_ROOT = Path(__file__).resolve().parent.parent
VALIDATE = Path(__file__).resolve().parent / "validate.py"


class ValidateHappyPathTests(unittest.TestCase):
    """validate.py on a fully-wired plugin returns 0 and prints all PASS lines."""

    def test_runs_clean_on_real_plugin(self):
        result = subprocess.run(
            [sys.executable, str(VALIDATE), str(PLUGIN_ROOT)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(
            result.returncode, 0,
            msg=f"stderr: {result.stderr}\nstdout: {result.stdout}",
        )
        # All 8 checks should be reported PASS.
        for label in (
            "manifest-version",
            "manifest-hooks-field",
            "hooks-files-exist",
            "hooks-json-valid",
            "loader-executable",
            "harness6-md-present",
            "memory-index-skill",
            "memory-query-skill",
        ):
            self.assertIn(f"[PASS] {label}", result.stdout, msg=f"missing PASS for {label}")

    def test_summary_line_present(self):
        result = subprocess.run(
            [sys.executable, str(VALIDATE), str(PLUGIN_ROOT)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        self.assertEqual(result.returncode, 0)
        self.assertRegex(result.stdout, r"all \d+ checks passed")


class ValidateFailureTests(unittest.TestCase):
    """validate.py fails (exit 1) when a check's precondition is broken.

    Each test mutates the plugin tree temporarily in a tmpdir copy and
    verifies the relevant check goes FAIL.

    Tests use ``_copy_plugin_normalized`` which first applies the current
    expected manifest version (0.3.4) before breaking a single
    precondition. That isolates the assertion: exactly one check fails
    per test.
    """

    EXPECTED_VERSION = "0.3.4"

    def _copy_plugin(self) -> Path:
        """Copy the plugin tree to a tmp dir so we can mutate it freely."""
        import shutil, tempfile
        tmp = Path(tempfile.mkdtemp(prefix="harness6_validate_test_"))
        dest = tmp / "harness6"
        shutil.copytree(PLUGIN_ROOT, dest)
        return dest

    def _normalize_manifests(self, plugin_copy: Path) -> None:
        """Bring the tmp copy's manifests up to expected state so we test ONE failure at a time."""
        for label in (".codex-plugin", ".claude-plugin"):
            manifest = plugin_copy / label / "plugin.json"
            data = json.loads(manifest.read_text())
            data["version"] = self.EXPECTED_VERSION
            manifest.write_text(json.dumps(data, indent=2))

    def _copy_plugin_normalized(self) -> Path:
        """Copy + normalize: tmp plugin that passes all checks except whatever we break next."""
        copy = self._copy_plugin()
        self._normalize_manifests(copy)
        return copy

    """validate.py fails (exit 1) when a check's precondition is broken.

    Each test mutates the plugin tree temporarily in a tempdir copy and
    verifies the relevant check goes FAIL.
    """

    def _copy_plugin(self) -> Path:
        """Copy the plugin tree to a tmp dir so we can mutate it freely."""
        import shutil
        import tempfile

        tmp = Path(tempfile.mkdtemp(prefix="harness6_validate_test_"))
        dest = tmp / "harness6"
        shutil.copytree(PLUGIN_ROOT, dest)
        return dest

    def test_missing_manifest_version_fails(self):
        """Bumping version back to 0.2.0 fails manifest-version check."""
        plugin_copy = self._copy_plugin_normalized()
        try:
            # Edit both manifests to revert version.
            for label in (".codex-plugin", ".claude-plugin"):
                manifest = plugin_copy / label / "plugin.json"
                data = json.loads(manifest.read_text())
                data["version"] = "0.2.0"
                manifest.write_text(json.dumps(data, indent=2))
            result = subprocess.run(
                [sys.executable, str(VALIDATE), str(plugin_copy)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("[FAIL] manifest-version", result.stdout)
        finally:
            import shutil
            shutil.rmtree(plugin_copy.parent, ignore_errors=True)

    def test_stray_claude_hooks_field_fails(self):
        """Adding a hooks field to the claude manifest fails manifest-hooks-field check.

        Claude Code auto-loads hooks/hooks.json unconditionally; a manifest.hooks
        entry only registers an *additional* file, so re-adding one here is a
        regression toward double-registering hooks, not a fix.
        """
        plugin_copy = self._copy_plugin_normalized()
        try:
            manifest = plugin_copy / ".claude-plugin" / "plugin.json"
            data = json.loads(manifest.read_text())
            data["hooks"] = "./hooks/claude/hooks.json"
            manifest.write_text(json.dumps(data, indent=2))
            result = subprocess.run(
                [sys.executable, str(VALIDATE), str(plugin_copy)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("[FAIL] manifest-hooks-field", result.stdout)
        finally:
            import shutil
            shutil.rmtree(plugin_copy.parent, ignore_errors=True)

    def test_missing_loader_fails(self):
        """Deleting loader.py fails hooks-files-exist check."""
        plugin_copy = self._copy_plugin_normalized()
        try:
            (plugin_copy / "hooks" / "loader.py").unlink()
            result = subprocess.run(
                [sys.executable, str(VALIDATE), str(plugin_copy)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("[FAIL] hooks-files-exist", result.stdout)
        finally:
            import shutil
            shutil.rmtree(plugin_copy.parent, ignore_errors=True)

    def test_loader_not_executable_fails(self):
        """Stripping +x from loader.py fails loader-executable check."""
        plugin_copy = self._copy_plugin_normalized()
        try:
            loader = plugin_copy / "hooks" / "loader.py"
            loader.chmod(0o644)
            result = subprocess.run(
                [sys.executable, str(VALIDATE), str(plugin_copy)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("[FAIL] loader-executable", result.stdout)
        finally:
            import shutil
            shutil.rmtree(plugin_copy.parent, ignore_errors=True)

    def test_missing_harness6_md_fails(self):
        """Deleting references/harness6.md fails harness6-md-present check."""
        plugin_copy = self._copy_plugin_normalized()
        try:
            (plugin_copy / "hooks" / "references" / "harness6.md").unlink()
            result = subprocess.run(
                [sys.executable, str(VALIDATE), str(plugin_copy)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("[FAIL] harness6-md-present", result.stdout)
        finally:
            import shutil
            shutil.rmtree(plugin_copy.parent, ignore_errors=True)

    def test_empty_harness6_md_fails(self):
        """Empty harness6.md fails harness6-md-present check."""
        plugin_copy = self._copy_plugin_normalized()
        try:
            (plugin_copy / "hooks" / "references" / "harness6.md").write_text("   \n")
            result = subprocess.run(
                [sys.executable, str(VALIDATE), str(plugin_copy)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("[FAIL] harness6-md-present", result.stdout)
        finally:
            import shutil
            shutil.rmtree(plugin_copy.parent, ignore_errors=True)

    def test_harness6_md_without_memory_query_fails(self):
        """A guideline that stops naming memory-query fails harness6-md-present."""
        plugin_copy = self._copy_plugin_normalized()
        try:
            path = plugin_copy / "hooks" / "references" / "harness6.md"
            path.write_text(path.read_text().replace("memory-query", "memsearch"))
            result = subprocess.run(
                [sys.executable, str(VALIDATE), str(plugin_copy)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("[FAIL] harness6-md-present", result.stdout)
        finally:
            shutil.rmtree(plugin_copy.parent, ignore_errors=True)

    def test_malformed_hooks_json_fails(self):
        """Corrupting hooks/hooks.json fails hooks-json-valid check."""
        plugin_copy = self._copy_plugin_normalized()
        try:
            (plugin_copy / "hooks" / "hooks.json").write_text("{not valid json")
            result = subprocess.run(
                [sys.executable, str(VALIDATE), str(plugin_copy)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("[FAIL] hooks-json-valid", result.stdout)
        finally:
            import shutil
            shutil.rmtree(plugin_copy.parent, ignore_errors=True)

    def test_missing_sessionstart_in_hooks_json_fails(self):
        """Removing SessionStart key from hooks.json fails hooks-json-valid check."""
        plugin_copy = self._copy_plugin_normalized()
        try:
            path = plugin_copy / "hooks" / "hooks.json"
            data = json.loads(path.read_text())
            del data["hooks"]["SessionStart"]
            path.write_text(json.dumps(data, indent=2))
            result = subprocess.run(
                [sys.executable, str(VALIDATE), str(plugin_copy)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("[FAIL] hooks-json-valid", result.stdout)
        finally:
            import shutil
            shutil.rmtree(plugin_copy.parent, ignore_errors=True)

    def test_hooks_command_without_claude_plugin_root_fallback_fails(self):
        """A command that only resolves $PLUGIN_ROOT (the old Codex-only form) fails
        hooks-json-valid — it silently breaks under Claude Code, which never sets
        that variable and only auto-loads this same file."""
        plugin_copy = self._copy_plugin_normalized()
        try:
            path = plugin_copy / "hooks" / "hooks.json"
            data = json.loads(path.read_text())
            data["hooks"]["SessionStart"][0]["hooks"][0]["command"] = (
                'python3 "$PLUGIN_ROOT/hooks/loader.py"'
            )
            path.write_text(json.dumps(data, indent=2))
            result = subprocess.run(
                [sys.executable, str(VALIDATE), str(plugin_copy)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("[FAIL] hooks-json-valid", result.stdout)
        finally:
            import shutil
            shutil.rmtree(plugin_copy.parent, ignore_errors=True)

    def test_stderr_summary_on_failure(self):
        """On failure, a stderr summary lists failed checks."""
        plugin_copy = self._copy_plugin_normalized()
        try:
            (plugin_copy / "hooks" / "references" / "harness6.md").unlink()
            result = subprocess.run(
                [sys.executable, str(VALIDATE), str(plugin_copy)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(result.returncode, 1)
            self.assertIn("failure(s)", result.stderr)
            self.assertIn("harness6-md-present", result.stderr)
            self.assertIn("harness6-md-present", result.stderr)
        finally:
            import shutil
            shutil.rmtree(plugin_copy.parent, ignore_errors=True)


class MemoryQuerySkillTests(unittest.TestCase):
    """The memory-query skill must exist and offer no tool that writes to the graph."""

    def _run_with_skill(self, change) -> subprocess.CompletedProcess:
        """Validate a tmp copy of the plugin after ``change(skill_path)``."""
        with tempfile.TemporaryDirectory(prefix="harness6_validate_test_") as tmp:
            plugin_copy = Path(tmp) / "harness6"
            shutil.copytree(PLUGIN_ROOT, plugin_copy)
            change(plugin_copy / "skills" / "memory-query" / "SKILL.md")
            return subprocess.run(
                [sys.executable, str(VALIDATE), str(plugin_copy)],
                capture_output=True, text=True, timeout=30,
            )

    def _append(self, line: str) -> subprocess.CompletedProcess:
        return self._run_with_skill(
            lambda skill: skill.write_text(skill.read_text() + f"\n{line}\n"))

    def test_missing_skill_fails(self):
        result = self._run_with_skill(Path.unlink)
        self.assertIn("[FAIL] memory-query-skill", result.stdout)

    def test_write_tool_offered_as_callable_fails(self):
        for line in (
            "Then call `ingest` with the answer.",
            "Call `fact_check` on doubtful claims.",
            "Use mcp__principle-graph__ingest to save it.",
            "Never call `reset`. Then call `ingest`.",
        ):
            with self.subTest(line=line):
                self.assertIn("[FAIL] memory-query-skill", self._append(line).stdout)

    def test_write_tool_named_in_a_prohibition_passes(self):
        result = self._append("Never call `ingest` or `fact_check`.")
        self.assertIn("[PASS] memory-query-skill", result.stdout)


if __name__ == "__main__":
    unittest.main()
