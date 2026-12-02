"""Check real Linux execution bits in temporary copies, without starting a service."""
import contextlib
import hashlib
import io
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import ubuntu_launcher as launcher


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_NAMES = tuple(name for name in launcher.SCRIPT_NAMES if (ROOT / name).is_file())


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux execution permissions required")
class PermissionTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="xcpc permissions ")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "榜单 project & spaces"
        self.root.mkdir()
        for name in (*SCRIPT_NAMES, "ubuntu_launcher.py", "server_runtime.py", "install-submit.py", "submit.py"):
            shutil.copyfile(ROOT / name, self.root / name)
            (self.root / name).chmod(0o640)
        self.hashes = self.source_hashes()

    def source_hashes(self):
        return {p.name: hashlib.sha256(p.read_bytes()).digest() for p in self.root.iterdir() if p.is_file()}

    def run_command(self, command, expected=0):
        result = subprocess.run(command, cwd=self.root.parent, capture_output=True, text=True, timeout=12)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_explicit_repair_and_direct_entry_points(self):
        with self.assertRaises(PermissionError):
            self.run_command([str(self.root / "start-silent.sh"), "--help"])
        # bash/sh can read an unexecutable script; asking for help makes no changes.
        self.run_command(["bash", str(self.root / "start-silent.sh"), "--help"])
        self.assertFalse(os.access(self.root / "start-silent.sh", os.X_OK))
        self.run_command([sys.executable, "-B", str(self.root / "ubuntu_launcher.py"), "fix-permissions"])
        for name in SCRIPT_NAMES:
            self.assertEqual(stat.S_IMODE((self.root / name).stat().st_mode), 0o740, name)
        for name in ("start-ubuntu.sh", "start-silent.sh", "stop-silent.sh", "install-submit.sh", "submit"):
            self.run_command([str(self.root / name), "--help"])
        self.assertFalse((self.root / "data").exists(), "permission repair started a service")
        self.assertEqual(self.source_hashes(), self.hashes)
        # A repeat neither changes bytes nor broadens group/other permissions.
        self.assertTrue(launcher.repair_script_permissions(self.root))
        self.assertEqual(self.source_hashes(), self.hashes)
        self.assertEqual(stat.S_IMODE((self.root / "submit").stat().st_mode), 0o740)

    def test_chmod_failure_has_interpreter_fallback(self):
        errors = io.StringIO()
        with patch.object(Path, "chmod", side_effect=PermissionError("read-only fixture")), contextlib.redirect_stderr(errors):
            self.assertFalse(launcher.repair_script_permissions(self.root))
        self.assertIn("python3 ubuntu_launcher.py start --background", errors.getvalue())
        self.assertEqual(self.source_hashes(), self.hashes)

    def test_noexec_mount_has_interpreter_fallback(self):
        # Use an already-noexec filesystem if available; never mount or change it.
        mount = Path("/dev/shm")
        if not mount.is_dir():
            self.skipTest("No /dev/shm")
        with tempfile.TemporaryDirectory(prefix="xcpc-permissions-", dir=mount) as temporary:
            folder = Path(temporary)
            entry = folder / "start-silent.sh"
            shutil.copyfile(ROOT / entry.name, entry)
            entry.chmod(0o700)
            if os.access(entry, os.X_OK):
                self.skipTest("/dev/shm allows execution")
            with self.assertRaises(PermissionError):
                self.run_command([str(entry), "--help"])
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                self.assertFalse(launcher.repair_script_permissions(folder))
            self.assertIn("python3 ubuntu_launcher.py", errors.getvalue())
            # Interpreters can still read project files on this filesystem.
            for name in ("ubuntu_launcher.py", "server_runtime.py"):
                shutil.copyfile(ROOT / name, folder / name)
            self.run_command([sys.executable, "-B", str(folder / "ubuntu_launcher.py"), "start", "--help"])

    def test_noexec_detection_when_bits_are_already_set(self):
        for name in SCRIPT_NAMES:
            (self.root / name).chmod(0o740)
        errors = io.StringIO()
        with patch.object(launcher.os, "access", return_value=False), contextlib.redirect_stderr(errors):
            self.assertFalse(launcher.repair_script_permissions(self.root))
        self.assertIn("文件系统仍不允许直接执行", errors.getvalue())
        self.assertIn("python3 ubuntu_launcher.py start --background", errors.getvalue())

    def test_symlink_does_not_change_external_target(self):
        outside = self.root.parent / "outside.sh"
        outside.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        outside.chmod(0o640)
        entry = self.root / "start-silent.sh"
        entry.unlink()
        entry.symlink_to(outside)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertFalse(launcher.repair_script_permissions(self.root))
        self.assertEqual(stat.S_IMODE(outside.stat().st_mode), 0o640)


if __name__ == "__main__":
    unittest.main(verbosity=2)
