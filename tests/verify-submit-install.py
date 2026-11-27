"""Current-user command install in temporary profiles only. Never submits code."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("submit_install", ROOT / "install-submit.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)

with tempfile.TemporaryDirectory(prefix="xcpc-install-") as temp:
    home = Path(temp) / "home space 中文"
    home.mkdir()
    project = Path(temp) / "project space 中文 & tests"
    project.mkdir()
    (project / "submit.py").write_text("import sys\nprint('INSTALL_FIXTURE', repr(sys.argv[1:]))\n", encoding="utf-8")
    relocated = Path(temp) / "relocated project 中文"
    relocated.mkdir()
    (relocated / "submit.py").write_text("import sys\nprint('RELOCATED_FIXTURE', repr(sys.argv[1:]))\n", encoding="utf-8")

    # Exercise the real OS entry script against a fake installer, so this
    # test cannot modify the real user's profile, PATH or installed command.
    entry_name = "install-submit.cmd" if os.name == "nt" else "install-submit.sh"
    entry = project / entry_name
    shutil.copyfile(ROOT / entry_name, entry)
    (project / "install-submit.py").write_text(
        "import json, sys\nprint(json.dumps({'script': __file__, 'args': sys.argv[1:]}))\n"
        "sys.exit(7 if '--fail' in sys.argv else 0)\n", encoding="utf-8")

    def run_entry(*arguments):
        if os.name == "nt":
            literal = lambda value: "'" + str(value).replace("'", "''") + "'"
            command = "& " + literal(entry) + " " + " ".join(literal(arg) for arg in arguments) + "; exit $LASTEXITCODE"
            invocation = ["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", command]
        else:
            invocation = ["sh", str(entry), *arguments]
        return subprocess.run(invocation, cwd=home, capture_output=True, timeout=20)

    boot = run_entry("--uninstall", "A space.cpp")
    assert boot.returncode == 0, (boot.stdout, boot.stderr)
    payload = json.loads(boot.stdout.decode("utf-8-sig").splitlines()[-1])
    assert Path(payload["script"]).resolve() == (project / "install-submit.py").resolve()
    assert payload["args"] == ["--uninstall", "A space.cpp"], payload
    assert run_entry("--fail").returncode == 7, "installer entry hid a failure"
    profile = home / "docs/PowerShell/profile.ps1"
    profile.parent.mkdir(parents=True)
    profile.write_bytes(b"\xff\xfe" + "# existing settings\r\n$env:XCPC_INSTALL_FIXTURE='keep'\r\n".encode("utf-16-le"))
    calls = []
    kwargs = dict(home=home, windows=True, documents=home / "docs", local_appdata=home / "AppData/Local",
                  python=sys.executable, path_update=lambda directory, **options: calls.append((directory, options)))
    result = installer.install(project, **kwargs)
    first = profile.read_bytes()
    installer.install(project, **kwargs)
    assert profile.read_bytes() == first
    assert "existing settings" in profile.read_text(encoding="utf-16")
    assert profile.read_text(encoding="utf-16").count(installer.START) == 1
    launcher = Path(result["launcher"])
    assert installer.OWNER in launcher.read_text(encoding="utf-8")
    if os.name == "nt":
        literal = str(profile).replace("'", "''")
        result = subprocess.run(["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                 "-Command", f". '{literal}'; submit 'A space.cpp' --help"], capture_output=True, timeout=15)
        assert result.returncode == 0 and b"INSTALL_FIXTURE" in result.stdout and b"A space.cpp" in result.stdout, (result.stdout, result.stderr)
    installer.install(relocated, **kwargs)
    assert str((relocated / "submit.py").resolve()) in launcher.read_text(encoding="utf-8")
    assert profile.read_bytes() == first, "relocation duplicated or altered the managed profile block"
    if os.name == "nt":
        result = subprocess.run(["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                 "-Command", f". '{literal}'; submit 'A space.cpp' --help"], capture_output=True, timeout=15)
        assert result.returncode == 0 and b"RELOCATED_FIXTURE" in result.stdout, (result.stdout, result.stderr)
    installer.install(project, remove=True, **kwargs)
    assert not launcher.exists()
    assert installer.START not in profile.read_text(encoding="utf-16") and "existing settings" in profile.read_text(encoding="utf-16")

    bashrc = home / ".bashrc"
    bashrc.write_text("# keep Linux settings\n", encoding="utf-8")
    (home / ".zshrc").write_text("# keep zsh settings\n", encoding="utf-8")
    result = installer.install(project, home=home, windows=False, python=sys.executable)
    first = bashrc.read_bytes()
    installer.install(project, home=home, windows=False, python=sys.executable)
    assert bashrc.read_bytes() == first and bashrc.read_text(encoding="utf-8").count(installer.START) == 1
    if os.name != "nt":
        result = subprocess.run(["bash", "--noprofile", "--rcfile", str(bashrc), "-ic", "submit 'A space.cpp' --help"],
                                env={**os.environ, "HOME": str(home)}, capture_output=True, timeout=15)
        assert result.returncode == 0 and b"INSTALL_FIXTURE" in result.stdout and b"A space.cpp" in result.stdout, (result.stdout, result.stderr)
    installer.install(relocated, home=home, windows=False, python=sys.executable)
    assert str((relocated / "submit.py").resolve()) in (home / ".local/bin/submit").read_text(encoding="utf-8")
    assert bashrc.read_bytes() == first, "relocation duplicated or altered the managed shell block"
    if os.name != "nt":
        result = subprocess.run(["bash", "--noprofile", "--rcfile", str(bashrc), "-ic", "submit 'A space.cpp' --help"],
                                env={**os.environ, "HOME": str(home)}, capture_output=True, timeout=15)
        assert result.returncode == 0 and b"RELOCATED_FIXTURE" in result.stdout, (result.stdout, result.stderr)
    installer.install(project, home=home, windows=False, remove=True)
    assert "keep Linux settings" in bashrc.read_text(encoding="utf-8") and installer.START not in bashrc.read_text(encoding="utf-8")
    foreign = home / ".local/bin/submit"
    foreign.write_text("another tool\n", encoding="utf-8")
    try:
        installer.install(project, home=home, windows=False)
    except FileExistsError:
        pass
    else:
        raise AssertionError("overwrote another tool's submit")
    assert foreign.read_text(encoding="utf-8") == "another tool\n"
print("PASS: native installer entry and exit codes, persistent command, relocation/reinstall, UTF-16 preservation, spaces/Chinese paths, fresh shell, safe uninstall and collision guard.")
