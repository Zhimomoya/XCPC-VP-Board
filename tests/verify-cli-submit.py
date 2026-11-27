"""Host CLI permissions, deadlines, durable delivery and platform launchers; no real QOJ."""
import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
import urllib.error
import urllib.request
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server
import submit as cli

ROOT = Path(__file__).resolve().parents[1]
INFO = {"ready": True, "handle": "host_team", "problem_id": "10", "selected": "C++20",
        "languages": [{"value": value, "label": label} for value, label in
                      [("C11", "GNU C11"), ("C++17", "GNU C++17"), ("C++20", "GNU C++20"),
                       ("Java17", "Java 17"), ("Python3", "Python 3"), ("PyPy3", "PyPy 3")]]}
SOURCE = '// UTF-8 fixture: 中文\r\nint main() { return 0; }\r\n'


with tempfile.TemporaryDirectory(prefix="xcpc-cli-") as directory:
    server.DATA = Path(directory) / "data"
    for name, filename in {"SESSION_FILE": "session.json", "SUBMISSION_FILE": "submissions.json",
                           "SUBMISSION_SYNC_STATUS_FILE": "sync.json", "VP_OBSERVATION_FILE": "vp.json"}.items():
        setattr(server, name, server.DATA / filename)
    server.HISTORY_DIR = server.DATA / "history"
    server.LAN_ENABLED = False
    clock = [1_800_000_000_000]
    server.now_ms = lambda: clock[0]
    start = clock[0] - 60_000
    active = {"session_id": f"{start}-deadbeef", "path": "test", "name": "Host CLI fixture", "mode": "icpc",
              "scenario": "original", "timing_source": "manual", "start_at_ms": start, "created_at_ms": start,
              "qoj_url": "https://qoj.ac/contest/123", "qoj_contest_id": "123", "own_name": "Team",
              "cli_submit_enabled": True, "language_defaults": {"cpp": "C++17"}}
    server.write_json(server.SESSION_FILE, active)
    server.write_json(server.SUBMISSION_FILE, [])
    server.write_json(server.DATA / "contests/test/config.json", {"contest_name": "Fixture", "start_time": 0,
                      "end_time": 18000, "problems": [{"label": "A"}, {"label": "B"}]})
    server.write_json(server.DATA / "contests/test/team.json", [])
    server.write_json(server.DATA / "contests/test/run.json", [])

    class FixtureHandler(server.Handler):
        def _local_client(self):
            return self.headers.get("X-Fixture-LAN") != "1"

        def _permissions(self):
            return server.client_permissions(self._local_client(), "192.0.2.2")

        def log_message(self, *args):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), FixtureHandler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def request(path, body=None, remote=False, status=200):
        headers = {"Content-Type": "application/json", **({"X-Fixture-LAN": "1"} if remote else {})}
        req = urllib.request.Request(base + path, data=None if body is None else json.dumps(body).encode(), headers=headers)
        try:
            with opener.open(req, timeout=3) as response:
                assert response.status == status, (path, response.status, status)
                return json.load(response)
        except urllib.error.HTTPError as error:
            assert error.code == status, (path, error.code, error.read())
            return json.load(error)

    def queue(action="inspect", **extra):
        return {"session_id": active["session_id"], "request_id": str(uuid.uuid4()), "token": str(uuid.uuid4()),
                "action": action, "problem": "A", **extra}

    def reference(job):
        return {"relay_job_id": job["id"], "relay_claim": job["claim"]}

    def form():
        payload = queue()
        request("/api/cli-submit/queue", payload)
        job = request("/api/submit-relay/claim", {})["job"]
        assert job["id"] == payload["request_id"]
        request("/api/submit-relay/finish", {**reference(job), "info": INFO})
        return {"form_key": payload["request_id"], "form_token": payload["token"]}

    def send(**extra):
        return queue("send", source=SOURCE, filename="A.cpp", language="C++", qoj_language="C++17", **extra)

    def write_active(**extra):
        server.write_json(server.SESSION_FILE, {**active, **extra})

    try:
        # New/legacy sessions are opt-in. Both modes preserve the user's choice.
        for mode, enabled, expected in [("icpc", None, False), ("icpc", True, True), ("ccpc", True, True), ("ccpc", False, False)]:
            server.SESSION_FILE.unlink()
            body = {"path": "test", "qoj_url": active["qoj_url"], "mode": mode, "start_at_ms": start}
            if enabled is not None:
                body["cli_submit_enabled"] = enabled
            result = request("/api/session/start", body)
            assert result["cli_submit_enabled"] is expected
        write_active(cli_submit_enabled=False)
        request("/api/cli-submit/context", status=403)
        write_active(mode="ccpc", cli_submit_enabled=False)
        request("/api/cli-submit/queue", queue(), status=403)
        write_active(mode="ccpc")
        assert request("/api/cli-submit/context")["problems"] == ["A", "B"]
        write_active()

        # Host-only independently of Home/LAN Submit permissions, even with forged bodies.
        assert request("/api/cli-submit/context")["problems"] == ["A", "B"]
        server.LAN_ENABLED = True
        request("/api/lan-settings", {"home": True, "submit": True})
        for endpoint, body in [("context", None), ("status?id=" + str(uuid.uuid4()), None),
                               ("queue", queue()), ("cancel", {"id": str(uuid.uuid4()), "token": str(uuid.uuid4())})]:
            request("/api/cli-submit/" + endpoint, body, remote=True, status=403)
        request("/api/lan-settings", {"home": False})
        server.LAN_ENABLED = False
        assert request("/api/cli-submit/context")["language_defaults"]["cpp"] == "C++17"

        # Exact [start, end) bounds are controlled by the host clock, never CLI time.
        for at, status in [(start - 1, 400), (start, 200), (start + 17_999_999, 200), (start + 18_000_000, 400)]:
            clock[0] = at
            request("/api/cli-submit/context", status=status)
            if status == 400:
                request("/api/cli-submit/queue", queue(), status=status)
        clock[0] = start + 60_000

        inspected = form()
        clock[0] = start + 18_000_000
        request("/api/cli-submit/queue", send(**inspected), status=400)
        assert server.read_json(server.SUBMISSION_FILE, []) == []
        clock[0] = start + 60_000

        # Save once; repeated request IDs reuse the same row. A gate is one-use only.
        payload = send(**form())
        request("/api/cli-submit/queue", payload)
        request("/api/cli-submit/queue", payload)
        assert len(server.read_json(server.SUBMISSION_FILE, [])) == 1
        job = request("/api/submit-relay/claim", {})["job"]
        identity = {"qoj_handle": "host_team", "qoj_language": "C++17", "qoj_problem_id": "10"}
        gate = request("/api/submit-relay/begin", {**reference(job), **identity})
        assert gate["source"] == SOURCE
        details = server.read_json(server.submission_details_file(active["session_id"]), {})
        assert details["submit-" + job["id"]]["source"] == SOURCE
        request("/api/submit-relay/begin", {**reference(job), **identity}, status=400)
        request("/api/submit-relay/finish", {**reference(job), "outcome": "accepted", "qoj_id": "7654300"})

        # Expiry/disabled settings/session switches between claim and send never send code.
        for reason in ("deadline", "disabled", "session"):
            inspected = form()
            request("/api/cli-submit/queue", send(**inspected))
            job = request("/api/submit-relay/claim", {})["job"]
            if reason == "deadline":
                clock[0] = start + 18_000_000
            elif reason == "disabled":
                write_active(cli_submit_enabled=False)
            else:
                write_active(session_id=f"{start}-cafebabe")
            request("/api/submit-relay/begin", {**reference(job), **identity}, status=400)
            assert server.read_json(server.lan_submit_file(job["id"]), {})["status"] == "failed"
            clock[0] = start + 60_000
            write_active()

        # An inspected CLI form cannot be reused to bypass the normal LAN entry policy.
        inspected = form()
        server.LAN_ENABLED = True
        request("/api/lan-settings", {"submit": True})
        request("/api/submit-relay/queue", send(**inspected), remote=True, status=400)
        server.LAN_ENABLED = False
        request("/api/lan-settings", {"home": False})

        # A temporary extension simulator uses the real HTTP claim/begin/finish contract.
        stopped = threading.Event()
        delivered, worker_errors = [], []
        def relay():
            try:
                while not stopped.wait(.025):
                    job = request("/api/submit-relay/claim", {})["job"]
                    if not job:
                        continue
                    if job["action"] == "inspect":
                        request("/api/submit-relay/finish", {**reference(job), "info": INFO})
                    else:
                        assert job["language"] == "C++17" and job["handle"] == "host_team"
                        gate = request("/api/submit-relay/begin", {**reference(job), **identity})
                        assert gate["source"] == SOURCE, (repr(gate["source"]), repr(SOURCE))
                        delivered.append(job["id"])
                        request("/api/submit-relay/finish", {**reference(job), "outcome": "accepted",
                                                            "qoj_id": str(7654400 + len(delivered))})
            except BaseException as error:
                worker_errors.append(error)
        worker = threading.Thread(target=relay, daemon=True)
        worker.start()
        folder = Path(directory) / "source files 中文"
        folder.mkdir()
        source_path = folder / "a.CPP"
        source_path.write_bytes(SOURCE.encode("utf-8"))
        env = {**os.environ, "PYTHONUTF8": "1", "PYTHONDONTWRITEBYTECODE": "1", "XCPC_BOARD_URL": base}
        commands = [[sys.executable, "-X", "utf8", "-B", str(ROOT / "submit.py")]]
        commands.append(["cmd.exe", "/d", "/c", str(ROOT / "submit.cmd")] if os.name == "nt"
                        else ["sh", str(ROOT / "submit")])
        for index, command in enumerate(commands):
            write_active(mode="ccpc" if index else "icpc")
            result = subprocess.run([*command, str(source_path), "--yes", "--timeout", "10"], cwd=folder, env=env,
                                    capture_output=True, text=True, encoding="utf-8", timeout=35)
            assert result.returncode == 0, (command, result.stdout, result.stderr, worker_errors)
            assert "Language: GNU C++17" in result.stdout and "Submitted successfully: #" in result.stdout
        assert len(delivered) == 2 and not worker_errors
        write_active()

        # Lost enqueue replies are resolved with the same ID, never a second source POST.
        class LostEnqueueClient(cli.BoardClient):
            def __init__(self, base):
                super().__init__(base)
                self.posts = []
            def request(self, path, body=None):
                result = super().request(path, body)
                if path == "/api/cli-submit/queue":
                    self.posts.append(body["request_id"])
                    raise cli.SubmitError("fixture lost enqueue reply")
                return result
        client = LostEnqueueClient(base)
        args = argparse.Namespace(file=str(source_path), yes=True, problem=None, language=None, timeout=10)
        with contextlib.redirect_stdout(io.StringIO()):
            assert cli.run(args, client) == 0
        assert len(client.posts) == 2 and len(set(delivered)) == len(delivered) == 3
        assert not worker_errors
        stopped.set()
        worker.join(timeout=5)

        # No running extension: timeout is explicit, no source row or code is created.
        before = len(server.read_json(server.SUBMISSION_FILE, []))
        result = subprocess.run([sys.executable, "-B", str(ROOT / "submit.py"), str(source_path), "--yes", "--timeout", ".1"],
                                env=env, capture_output=True, text=True, encoding="utf-8", timeout=10)
        assert result.returncode == 1 and "Code was not sent" in result.stderr
        assert len(server.read_json(server.SUBMISSION_FILE, [])) == before

        for family, label in [("C", "c"), ("C++17", "cpp"), ("GNU C++20", "cpp"), ("PyPy 3", "python3"), ("Java17", "java")]:
            assert cli.language_family(family) == label
        assert cli.select_language(INFO, "cpp", {"cpp": "C++17"})["value"] == "C++17"
        assert cli.select_language(INFO, "cpp", {}, "C++17")["value"] == "C++17"
        assert cli.select_language(INFO, "python3", {})["value"] == "PyPy3"
        assert cli.select_language(INFO, "python3", {"python3": "PyPy3"}, "python3")["value"] == "PyPy3"
        for invalid in ["http://192.0.2.2:8770", "https://qoj.ac", "http://127.0.0.1:8770/path", "http://x@localhost"]:
            try:
                cli.local_server_url(invalid)
            except cli.SubmitError:
                pass
            else:
                raise AssertionError("accepted a nonlocal server: " + invalid)
        try:
            cli.select_language(INFO, "cpp", {}, "C++14")
        except cli.SubmitError:
            pass
        else:
            raise AssertionError("silently replaced an explicitly requested compiler")

        # A receipt can arrive at the exact instant the CLI cancels its wait.
        class LastMomentClient(cli.BoardClient):
            def request(self, path, body=None):
                assert path == "/api/cli-submit/queue"
                return {"status": "queued"}
            def cancel_pending(self):
                return {"status": "done", "result": {"qoj_id": "7654599"}}
        client = LastMomentClient(base)
        result, _ = client.queue_and_wait("send", active["session_id"], "A", 0)
        assert result["result"]["qoj_id"] == "7654599" and client.pending is None
        print("PASS: host-only CLI, user opt-in in both modes, exact deadlines, one-use send gate, saved UTF-8 source, "
              "permission/session changes, Python and platform launcher, compiler defaults, lost receipt without duplicate POST, extension timeout.")
    finally:
        httpd.shutdown()
        httpd.server_close()
