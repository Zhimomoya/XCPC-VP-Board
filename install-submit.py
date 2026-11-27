#!/usr/bin/env python3
"""Install the host-only submit command for the current Windows/Linux user."""
import argparse
import ctypes
import os
from pathlib import Path
import shlex
import subprocess
import sys

START = "# >>> XCPC Board submit >>>"
END = "# <<< XCPC Board submit <<<"
OWNER = "XCPC Board submit launcher"


def profile_text(path):
    if not path.exists():
        return "", "utf-8-sig" if os.name == "nt" else "utf-8"
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16"), "utf-16"
    try:
        return raw.decode("utf-8-sig"), "utf-8-sig" if raw.startswith(b"\xef\xbb\xbf") or os.name == "nt" else "utf-8"
    except UnicodeError:
        if os.name != "nt":
            raise
        return raw.decode("mbcs"), "mbcs"


def update_profile(path, block):
    text, encoding = profile_text(path)
    newline = "\r\n" if "\r\n" in text else "\n"
    if text.count(START) != text.count(END) or text.count(START) > 1:
        raise ValueError(f"Unrecognized submit block in {path}; left unchanged.")
    if START in text:
        before, rest = text.split(START, 1)
        _, after = rest.split(END, 1)
        text = before + (block.replace("\n", newline) if block else "") + after
    elif block:
        text += ("" if not text or text.endswith(("\n", "\r")) else newline) + block.replace("\n", newline) + newline
    else:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(text.encode(encoding))


def powershell_documents():
    result = subprocess.run(["powershell.exe", "-NoLogo", "-NoProfile", "-NonInteractive", "-Command",
                             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; [Environment]::GetFolderPath('MyDocuments')"],
                            capture_output=True, timeout=10, check=True)
    location = result.stdout.decode("utf-8-sig").strip()
    if not location:
        raise ValueError("Cannot locate the current user's Documents folder.")
    return Path(location)


def windows_path_change(directory, remove=False):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
        try:
            text, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            text, kind = "", winreg.REG_EXPAND_SZ
        entries = text.split(";") if text else []
        same = lambda value: os.path.normcase(os.path.expandvars(value.strip().strip('"')).rstrip("\\/")) == os.path.normcase(str(directory).rstrip("\\/"))
        if remove:
            entries = [entry for entry in entries if not same(entry)]
        elif not any(same(entry) for entry in entries):
            entries.append(str(directory))
        updated = ";".join(entries)
        if updated != text:
            winreg.SetValueEx(key, "Path", 0, kind, updated)
    # Explorer and newly launched terminals can refresh the user environment.
    result = ctypes.c_size_t()
    notify = ctypes.windll.user32.SendMessageTimeoutW
    notify.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_size_t, ctypes.c_wchar_p,
                       ctypes.c_uint, ctypes.c_uint, ctypes.POINTER(ctypes.c_size_t)]
    notify.restype = ctypes.c_size_t
    notify(0xFFFF, 0x1A, 0, "Environment", 2, 2000, ctypes.byref(result))


def install(project, *, home=None, windows=None, documents=None, local_appdata=None, python=None,
            path_update=None, remove=False):
    project = Path(project).resolve()
    windows = os.name == "nt" if windows is None else windows
    home = Path.home() if home is None else Path(home)
    python = str(Path(python or sys.executable).resolve())
    source = project / "submit.py"
    if not source.is_file() and not remove:
        raise ValueError(f"Cannot find {source}.")
    if windows:
        documents = Path(documents) if documents is not None else powershell_documents()
        base = Path(local_appdata or os.environ.get("LOCALAPPDATA") or home / "AppData/Local")
        directory = base / "XCPCBoard/bin"
        launcher = directory / "submit.cmd"
        profiles = [documents / name / "profile.ps1" for name in ("WindowsPowerShell", "PowerShell")]
        quote = lambda value: '"' + str(value).replace("%", "%%") + '"'
        content = f"@echo off\r\nrem {OWNER}\r\nsetlocal DisableDelayedExpansion\r\n{quote(python)} {quote(source)} %*\r\nexit /b %errorlevel%\r\n"
        target = str(launcher).replace("'", "''")
        block = f"{START}\nSet-Alias -Name submit -Value '{target}' -Scope Global\n{END}"
    else:
        directory = home / ".local/bin"
        launcher = directory / "submit"
        profiles = [home / ".bashrc"]
        if (home / ".zshrc").exists() or "zsh" in os.environ.get("SHELL", ""):
            profiles.append(home / ".zshrc")
        content = f"#!/bin/sh\n# {OWNER}\nexec {shlex.quote(python)} {shlex.quote(str(source))} \"$@\"\n"
        block = f'{START}\nexport PATH={shlex.quote(str(directory))}:"$PATH"\n{END}'
    if launcher.exists() and OWNER not in launcher.read_text(encoding="utf-8-sig"):
        raise FileExistsError(f"{launcher} belongs to another command; left unchanged.")
    # Validate every profile before modifying any of them.
    for profile in profiles:
        text, _ = profile_text(profile)
        if text.count(START) != text.count(END) or text.count(START) > 1:
            raise ValueError(f"Unrecognized submit block in {profile}; left unchanged.")
    if not remove:
        directory.mkdir(parents=True, exist_ok=True)
        launcher.write_bytes(content.encode("utf-8"))
        if not windows:
            launcher.chmod(0o755)
    for profile in profiles:
        update_profile(profile, "" if remove else block)
    if windows:
        (path_update or windows_path_change)(directory, remove=remove)
    if remove:
        launcher.unlink(missing_ok=True)
    return {"launcher": str(launcher), "profiles": [str(profile) for profile in profiles], "removed": remove}


def main():
    parser = argparse.ArgumentParser(description="Permanently install submit for the current user; no administrator needed.")
    parser.add_argument("--uninstall", action="store_true", help="remove only the installer-managed command and profile blocks")
    args = parser.parse_args()
    if sys.version_info < (3, 10):
        print("Installation failed: Python 3.10 or newer is required.", file=sys.stderr)
        return 1
    try:
        result = install(Path(__file__).resolve().parent, remove=args.uninstall)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"Installation failed: {error}", file=sys.stderr)
        return 1
    print(("Removed" if args.uninstall else "Installed") + ": " + result["launcher"])
    if not args.uninstall:
        print("Open a new PowerShell/terminal, then run: submit A.cpp")
        print("Use submit --help to check the command without sending code.")
        print("On another computer, or after moving this project, run the installer there again.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
