"""Exercise the real Linux launch scripts in temporary copies, never the active project."""
import contextlib
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from server_runtime import available_port, default_server_url

ROOT = Path(__file__).resolve().parents[1]
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
FILES = ("server.py", "stable_clock.py", "contest_formats.py", "server_runtime.py", "ubuntu_launcher.py",
         "start-ubuntu.sh", "start-silent.sh", "stop-silent.sh", "submit.py")


def identity(port):
    try:
        with OPENER.open(f"http://127.0.0.1:{port}/api/host-info?identity=1", timeout=.5) as response:
            return json.load(response)
    except (OSError, ValueError):
        return None


def record(folder):
    try:
        return json.loads((folder / "data/server-ubuntu.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def run(folder, name, *arguments, success=True, env=None):
    began = time.monotonic()
    result = subprocess.run(["sh", str(folder / name), *map(str, arguments)], cwd=folder.parent,
                            env=env, capture_output=True, text=True, encoding="utf-8", timeout=35)
    assert (result.returncode == 0) == success, result.stdout + result.stderr
    return result.stdout + result.stderr, time.monotonic() - began


def folder_copy(parent, name):
    folder = parent / name
    folder.mkdir()
    for filename in FILES:
        shutil.copy2(ROOT / filename, folder / filename)
    return folder


def next_free_port():
    with socket.socket() as source:
        source.bind(("0.0.0.0", 0))
        return source.getsockname()[1]


def cleanup(folder, env):
    value = record(folder)
    if value:
        live = identity(value["port"])
        if live and live.get("project_root") == str(folder) and live.get("process_id") == value["process_id"]:
            run(folder, "stop-silent.sh", env=env)


def main():
    if sys.platform != "linux":
        raise SystemExit("Run this check on Ubuntu / Linux.")
    # Inheriting a real user's custom paths could overwrite their PID or log.
    env = {key: value for key, value in os.environ.items() if key not in ("XCPC_PID_FILE", "XCPC_LOG_FILE", "XCPC_BOARD_URL")}
    with tempfile.TemporaryDirectory(prefix="xcpc ubuntu ") as temporary:
        parent = Path(temporary).resolve()
        folder = folder_copy(parent, "榜单 project with spaces")
        for name in ("start-ubuntu.sh", "start-silent.sh", "stop-silent.sh"):
            (folder / name).chmod(0o644)
        failed = folder_copy(parent, "failed fixture")
        foreground = None
        try:
            port = next_free_port()
            (folder / "data").mkdir()
            target = folder / "data" / f"server-ubuntu-{port}.pid"
            target.write_text("99999999\n", encoding="ascii")
            # Concurrent starts must reuse one live server, after the shells exit.
            launchers = [subprocess.Popen(["sh", str(folder / "start-silent.sh"), "--port", str(port)],
                                         cwd=parent, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                         text=True, encoding="utf-8") for _ in range(2)]
            for launcher in launchers:
                output = launcher.communicate(timeout=35)[0]
                assert launcher.returncode == 0, output
            first = record(folder)
            for name in ("start-ubuntu.sh", "start-silent.sh", "stop-silent.sh"):
                assert os.access(folder / name, os.X_OK), "first sh launch did not repair " + name
            direct = subprocess.run([str(folder / "start-silent.sh"), "--help"], capture_output=True, text=True, timeout=10)
            assert direct.returncode == 0, direct.stdout + direct.stderr
            assert first["port"] == port and first["project_root"] == str(folder)
            assert identity(port)["process_id"] == first["process_id"]
            assert int(target.read_text()) == first["process_id"]
            assert os.getsid(first["process_id"]) == first["process_id"], "background server retained terminal session"
            time.sleep(.3)
            assert identity(port)["process_id"] == first["process_id"]
            assert default_server_url(folder, "linux", {}) == f"http://127.0.0.1:{port}"
            # Invoke the actual CLI without --server/environment overrides. With
            # no active contest it must refuse before any code can be queued.
            (folder / "A.cpp").write_text("int main() {}\n", encoding="utf-8")
            client = subprocess.run([sys.executable, "-B", str(folder / "submit.py"), str(folder / "A.cpp"), "--yes"],
                                    cwd=parent, env=env, capture_output=True, text=True, timeout=10)
            assert client.returncode == 1 and "当前没有比赛" in client.stderr, client.stdout + client.stderr
            assert not (folder / "data/submit_queue").exists()

            target.unlink()
            output, elapsed = run(folder, "start-silent.sh", env=env)
            assert record(folder)["process_id"] == first["process_id"]
            if port != 8770:
                assert "5 秒" in output and elapsed >= 5
            # Legacy PID-only records survive an upgrade without creating a second writer.
            (folder / "data/server-ubuntu.json").unlink()
            run(folder, "start-silent.sh", env=env)
            assert record(folder)["process_id"] == first["process_id"]

            other = folder_copy(parent, "other project")
            (other / "data").mkdir()
            shutil.copy2(folder / "data/server-ubuntu.json", other / "data/server-ubuntu.json")
            shutil.copy2(target, other / "data" / target.name)
            run(other, "stop-silent.sh", port, env=env)
            assert identity(port)["process_id"] == first["process_id"], "copied PID killed another project"
            target.unlink()
            run(folder, "stop-silent.sh", env=env)
            assert identity(port) is None
            print("PASS: concurrent launch, stale/missing/legacy PID, terminal independence, project isolation and CLI discovery", flush=True)

            with socket.socket() as occupied:
                occupied.bind(("0.0.0.0", 0))
                occupied.listen()
                busy = occupied.getsockname()[1]
                output, _ = run(folder, "start-silent.sh", "--port", busy, success=False, env=env)
                assert "unavailable" in output and record(folder)["process_id"] == first["process_id"]
                output, elapsed = run(folder, "start-silent.sh", f"--port={busy}", "--auto-port", env=env)
                selected = record(folder)
                assert selected["port"] != busy
                assert f"http://127.0.0.1:{selected['port']}/" in output
                assert "5 秒" in output and elapsed >= 5
                assert identity(selected["port"])["process_id"] == selected["process_id"]
                assert default_server_url(folder, "linux", {}) == f"http://127.0.0.1:{selected['port']}"
                run(folder, "stop-silent.sh", env=env)
                assert identity(selected["port"]) is None

            # Fresh launches ignore the old alternate port, then retry 8770.
            expected = available_port(8770, automatic=True)
            output, elapsed = run(folder, "start-silent.sh", env=env)
            fresh = record(folder)
            assert fresh["port"] == expected, (fresh, expected)
            if expected != 8770:
                assert "5 秒" in output and elapsed >= 5
            assert identity(expected)["process_id"] == fresh["process_id"]
            run(folder, "stop-silent.sh", env=env)

            # Explicitly occupy the default port if it is not already in use.
            with contextlib.ExitStack() as stack:
                guard = socket.socket()
                guard.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    guard.bind(("0.0.0.0", 8770))
                except OSError:
                    guard.close()
                else:
                    stack.enter_context(guard)
                    guard.listen()
                output, elapsed = run(folder, "start-silent.sh", env=env)
                alternate = record(folder)
                assert alternate["port"] != 8770 and "5 秒" in output and elapsed >= 5, (alternate, output, elapsed)
                run(folder, "stop-silent.sh", env=env)
            print("PASS: occupied explicit/default ports, automatic fallback, visible >=5s notice, actual-port stop and fresh preference for 8770", flush=True)

            # The foreground entry uses the same state and remains Ctrl+C stoppable.
            log = folder / "foreground.log"
            foreground_port = next_free_port()
            with log.open("w", encoding="utf-8") as output:
                foreground = subprocess.Popen(["sh", str(folder / "start-ubuntu.sh"), "--port", str(foreground_port), "--debug"],
                                              cwd=parent, env=env, stdout=output, stderr=subprocess.STDOUT, start_new_session=True)
            deadline = time.monotonic() + 25
            while time.monotonic() < deadline:
                live = identity(foreground_port)
                value = record(folder)
                if live and value and value["process_id"] == live["process_id"]:
                    break
                assert foreground.poll() is None, log.read_text(encoding="utf-8")
                time.sleep(.1)
            else:
                raise AssertionError(log.read_text(encoding="utf-8"))
            assert default_server_url(folder, "linux", {}) == f"http://127.0.0.1:{foreground_port}"
            os.killpg(foreground.pid, signal.SIGINT)
            foreground.wait(timeout=10)
            assert identity(foreground_port) is None
            foreground = None

            custom_env = {**env, "XCPC_PID_FILE": "data/custom.pid", "XCPC_LOG_FILE": "data/custom.log"}
            custom_port = next_free_port()
            run(folder, "start-silent.sh", "--port", custom_port, env=custom_env)
            assert (folder / "data/custom.pid").exists() and (folder / "data/custom.log").exists()
            run(folder, "stop-silent.sh", "--port", custom_port, env=custom_env)
            assert not (folder / "data/custom.pid").exists()
            (failed / "server.py").write_text("raise SystemExit('fixture startup failure')\n", encoding="utf-8")
            output, _ = run(failed, "start-silent.sh", "--port", next_free_port(), success=False, env=env)
            assert "fixture startup failure" in output and record(failed) is None
            for value in ("0", "-1", "65536", "bad"):
                run(failed, "start-silent.sh", "--port", value, success=False, env=env)
            print("PASS: real foreground server, Ctrl+C cleanup, custom PID/log paths, startup failure and invalid ports", flush=True)
        finally:
            if foreground is not None and foreground.poll() is None:
                os.killpg(foreground.pid, signal.SIGTERM)
                foreground.wait(timeout=10)
            cleanup(folder, env)
            cleanup(failed, env)


if __name__ == "__main__":
    main()
