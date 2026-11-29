"""Exercise the real Windows launchers in temporary copies on unrelated ports."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server_runtime import available_port as select_port


def available_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def identity(port):
    try:
        with opener.open(f"http://127.0.0.1:{port}/api/host-info?identity=1", timeout=1) as response:
            return json.load(response)
    except (OSError, urllib.error.URLError):
        return None


def run_script(shell, folder, name, port=None, success=True, extra=()):
    arguments = [str(shell), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(folder / name)]
    if port is not None:
        arguments += ["-Port", str(port)]
    result = subprocess.run(
        arguments + list(extra),
        cwd=folder.parent, stdin=subprocess.DEVNULL, capture_output=True, timeout=30,
        creationflags=subprocess.CREATE_NO_WINDOW,
    )
    output = (result.stdout + result.stderr).decode("utf-8", errors="replace")
    assert (result.returncode == 0) == success, output
    return output


def verify(shell):
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="xcpc silent ") as temporary:
        folder = Path(temporary).resolve() / "scoreboard 中文 with spaces"
        folder.mkdir()
        for name in ("server.py", "stable_clock.py", "contest_formats.py", "server_runtime.py",
                     "start-silent.ps1", "start-silent.cmd", "stop-silent.ps1"):
            shutil.copy2(root / name, folder / name)
        port = available_port()
        pid_file = folder / "data" / f"server-windows-{port}.pid"
        launched_ports = {port}
        record_file = folder / "data/server-windows.json"
        try:
            # A stale PID must not prevent launching a fresh service.
            pid_file.parent.mkdir()
            pid_file.write_text("99999999", encoding="ascii")
            started = time.monotonic()
            run_script(shell, folder, "start-silent.ps1", port)
            live = identity(port)
            assert live and live["project_root"] == str(folder)
            assert int(pid_file.read_text().strip()) == live["process_id"]
            assert time.monotonic() - started < 25, "launcher waited for its server to stop"

            # The shell is already gone. Continued requests exercise direct log handles.
            time.sleep(1)
            assert identity(port) == live, "server stopped after its launching shell exited"
            error_log = folder / "data/logs" / f"server-windows-{port}.error.log"
            assert "/api/host-info?identity=1" in error_log.read_text(encoding="utf-8")
            run_script(shell, folder, "start-silent.ps1", port)
            assert identity(port) == live, "repeated launch replaced a working service"
            pid_file.unlink()
            run_script(shell, folder, "start-silent.ps1")
            assert identity(port) == live and pid_file.exists(), "missing PID caused a duplicate service"

            # A PID record in a different project must not authorize stopping this service.
            other = Path(temporary).resolve() / "other project"
            other.mkdir()
            shutil.copy2(folder / "stop-silent.ps1", other / "stop-silent.ps1")
            (other / "data").mkdir()
            (other / "data" / pid_file.name).write_text(str(live["process_id"]), encoding="ascii")
            shutil.copy2(record_file, other / "data/server-windows.json")
            run_script(shell, other, "stop-silent.ps1", port)
            assert identity(port) == live, "stop script terminated another project's server"
            run_script(shell, folder, "stop-silent.ps1", port)
            assert not pid_file.exists() and identity(port) is None

            # A busy port must fail without leaving a recorded server or disturbing its owner.
            with socket.socket() as occupied:
                occupied.bind(("127.0.0.1", port))
                occupied.listen()
                output = run_script(shell, folder, "start-silent.ps1", port, success=False)
                assert not pid_file.exists()
                assert "unavailable" in output or "AutoPort" in output
                assert occupied.getsockname()[1] == port

                # Double-click failures remain visible and return a failing exit code.
                failed = subprocess.run(
                    ["cmd.exe", "/d", "/c", str(folder / "start-silent.cmd"), "-Port", str(port)],
                    stdin=subprocess.DEVNULL, capture_output=True, timeout=30,
                    creationflags=subprocess.CREATE_NO_WINDOW,
                )
                assert failed.returncode != 0 and b"kept visible" in failed.stdout, failed.stdout + failed.stderr

                started = time.monotonic()
                output = run_script(shell, folder, "start-silent.ps1", port, extra=("-AutoPort",))
                assert "window will close in 5 seconds" in output
                assert time.monotonic() - started >= 5, "alternate port notice closed too soon"
                record = json.loads(record_file.read_text(encoding="utf-8-sig"))
                fallback = record["port"]
                launched_ports.add(fallback)
                assert fallback != port and record["project_root"] == str(folder)
                assert identity(fallback)["process_id"] == record["process_id"]
                assert occupied.getsockname()[1] == port, "auto start disturbed an occupied port"

                # A running alternate service is reused, with a visible five-second notice.
                (folder / "data" / f"server-windows-{fallback}.pid").unlink()
                live = identity(fallback)
                started = time.monotonic()
                output = run_script(shell, folder, "start-silent.ps1")
                assert identity(fallback) == live
                assert f"Open http://127.0.0.1:{fallback}/" in output
                assert time.monotonic() - started >= 5

                # Stop follows the recorded port. A fresh start tries 8770 again,
                # rather than allowing a stale launch record to select its old port.
                (folder / "data" / f"server-windows-{fallback}.pid").unlink()
                run_script(shell, folder, "stop-silent.ps1")
                assert identity(fallback) is None
                expected_port = select_port(8770, automatic=True)
                started = time.monotonic()
                run_script(shell, folder, "start-silent.ps1")
                fresh_port = json.loads(record_file.read_text(encoding="utf-8-sig"))["port"]
                launched_ports.add(fresh_port)
                assert fresh_port == expected_port, "fresh launch did not prefer 8770"
                if fresh_port != 8770:
                    assert time.monotonic() - started >= 5
                assert identity(fresh_port)["project_root"] == str(folder)
                run_script(shell, folder, "stop-silent.ps1")
                assert identity(fresh_port) is None
        finally:
            if record_file.exists():
                launched_ports.add(json.loads(record_file.read_text(encoding="utf-8-sig"))["port"])
            for candidate in launched_ports:
                live = identity(candidate)
                if live and live.get("project_root") == str(folder):
                    os.kill(live["process_id"], 15)
            time.sleep(.2)
    print(f"PASS: {shell.name}, parent exit, logs, missing/stale PID, project isolation, preferred 8770, fallback notice >=5s, duplicate reuse and stop")


if __name__ == "__main__":
    if sys.platform != "win32":
        raise SystemExit("This regression check requires Windows.")
    shells = [Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"]
    if current := shutil.which("pwsh"):
        shells.append(Path(current))
    for shell in shells:
        verify(shell)
