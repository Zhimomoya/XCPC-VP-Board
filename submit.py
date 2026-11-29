#!/usr/bin/env python3
"""Submit a source file through the local XCPC Board host extension."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from server_runtime import default_server_url


class SubmitError(Exception):
    def __init__(self, message, status=None, exit_code=1):
        super().__init__(message)
        self.status = status
        self.exit_code = exit_code


class LocalRequestsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, url):
        raise SubmitError("The local scoreboard API redirected unexpectedly. Check --server.")


LANGUAGES = {"c": "C", "cpp": "C++", "java": "Java", "python3": "Python 3"}
EXTENSIONS = {".c": "c", ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp", ".c++": "cpp",
              ".java": "java", ".py": "python3"}


def language_family(value):
    value = str(value).lower().replace("_", " ")
    if re.search(r"c\s*\+\+|cpp|g\+\+|clang\+\+", value):
        return "cpp"
    if re.search(r"pypy\s*3|python\s*3|python3|^py$", value):
        return "python3"
    if re.search(r"\bjava(?:\s|\d|$)", value) and "javascript" not in value:
        return "java"
    if re.search(r"(?:^|\s)(?:gnu\s*)?c(?:\s*\d|\d|\s|$)", value):
        return "c"
    return ""


def select_language(form, family, defaults, explicit=None):
    options = [option for option in form["languages"]
               if language_family(option["label"] + " " + option["value"]) == family]
    if not options:
        raise SubmitError(f"QOJ does not offer {LANGUAGES[family]} for this problem.")
    if explicit and explicit.lower() not in ("c", "cpp", "c++", "java", "python3", "python 3", "py"):
        exact = next((option for option in options if explicit.lower() in
                      (option["value"].lower(), option["label"].lower())), None)
        if exact:
            return exact
        raise SubmitError("QOJ does not offer the requested compiler. Available: " +
                          ", ".join(option["label"] for option in options))
    configured = next((option for option in options if option["value"] == defaults.get(family)), None)
    if configured:
        return configured

    versions = {"cpp": ["20", "17", "23", "14", "11"], "java": ["21", "17", "11", "8"],
                "c": ["11", "17", "99"]}.get(family, [])

    def preference(option):
        label = (option["label"] + " " + option["value"]).lower()
        score = int(option["value"] == form.get("selected"))
        for index, version in enumerate(versions):
            if re.search(version + r"(?:\D|$)", label):
                score += 100 - index * 10
                break
        if family == "python3" and re.search(r"pypy\s*3", label):
            score += 100
        return score

    return max(options, key=preference)


def local_server_url(value):
    try:
        parsed = urllib.parse.urlsplit(value)
        host = parsed.hostname or ""
        loopback = host.lower() == "localhost"
        if not loopback:
            loopback = ipaddress.ip_address(host).is_loopback
        if (not loopback or parsed.scheme not in ("http", "https") or parsed.username or parsed.password
                or parsed.path not in ("", "/") or parsed.query or parsed.fragment):
            raise ValueError
        if parsed.port is not None and not 0 < parsed.port < 65536:
            raise ValueError
    except ValueError:
        raise SubmitError("--server must be the host's loopback address, for example http://127.0.0.1:8770.") from None
    return value.rstrip("/")


class BoardClient:
    def __init__(self, base):
        self.base = local_server_url(base)
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), LocalRequestsOnly())
        self.pending = None

    def request(self, path, body=None):
        payload = None if body is None else json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(self.base + path, data=payload,
                                         headers={"Content-Type": "application/json", "Accept": "application/json"})
        try:
            with self.opener.open(request, timeout=10) as response:
                raw = response.read(1_000_001)
                if len(raw) > 1_000_000:
                    raise SubmitError("The scoreboard response is too large.")
                return json.loads(raw)
        except urllib.error.HTTPError as error:
            try:
                message = json.loads(error.read(65536)).get("error", str(error))
            except (ValueError, UnicodeError):
                message = str(error)
            raise SubmitError(message, error.code) from None
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise SubmitError(f"Cannot reach the host scoreboard: {error}") from None
        except (ValueError, UnicodeError):
            raise SubmitError("The server did not return a scoreboard API response.") from None

    def cancel_pending(self):
        if not self.pending:
            return None
        try:
            return self.request("/api/cli-submit/cancel", self.pending)
        except SubmitError:
            return None

    def queue_and_wait(self, action, session_id, problem, timeout, **extra):
        ident, token = str(uuid.uuid4()), str(uuid.uuid4())
        self.pending = {"id": ident, "token": token}
        payload = {"action": action, "session_id": session_id, "problem": problem,
                   "request_id": ident, "token": token, **extra}
        try:
            job = self.request("/api/cli-submit/queue", payload)
        except SubmitError as error:
            if error.status is not None and error.status < 500:
                self.pending = None
                raise
            # An enqueue response can be lost after the job was saved. Read the
            # same request ID; issuing another source POST could submit twice.
            job = {"status": "unknown"}
        deadline = time.monotonic() + timeout
        query = urllib.parse.urlencode(self.pending)
        while job["status"] not in ("done", "failed", "uncertain"):
            if time.monotonic() >= deadline:
                cancelled = self.cancel_pending()
                if action == "inspect":
                    raise SubmitError("Reading the QOJ form timed out. Code was not sent. Check the host browser and extension.")
                if cancelled and cancelled.get("status") in ("done", "failed", "uncertain"):
                    self.pending = None
                    return cancelled, {"form_key": ident, "form_token": token}
                raise SubmitError(f"No receipt for request {ident}. Check Home and QOJ before submitting again.", exit_code=2)
            time.sleep(.5)
            try:
                job = self.request("/api/cli-submit/status?" + query)
            except SubmitError as error:
                if error.status is not None and error.status < 500:
                    self.cancel_pending()
                    raise SubmitError(f"Cannot confirm request {ident}: {error}. Check Home before trying again.",
                                      exit_code=2 if action == "send" else 1) from None
        self.pending = None
        return job, {"form_key": ident, "form_token": token}


def choose_problem(filename, labels, supplied, interactive):
    problem = (supplied or filename.stem).upper()
    if problem not in labels and not supplied and interactive:
        problem = input("Problem [" + "/".join(labels) + "]: ").strip().upper()
    if problem not in labels:
        raise SubmitError("Cannot identify the problem. Use -p with one of: " + ", ".join(labels))
    return problem


def run(args, client):
    source_path = Path(args.file)
    try:
        with source_path.open("rb") as source_file:
            raw = source_file.read(262145)
        if len(raw) > 262144:
            raise SubmitError("Source files must not exceed 256 KiB.")
        source = raw.decode("utf-8-sig")
    except (OSError, UnicodeError) as error:
        raise SubmitError(f"Cannot read a UTF-8 source file: {error}") from None
    if not source.strip():
        raise SubmitError("The source file is empty.")

    context = client.request("/api/cli-submit/context")
    interactive = sys.stdin.isatty() and not args.yes
    problem = choose_problem(source_path, context["problems"], args.problem, interactive)
    family = language_family(args.language) if args.language else EXTENSIONS.get(source_path.suffix.lower(), "")
    if not family and interactive:
        family = language_family(input("Language [C/C++/Java/Python 3]: ").strip())
    if family not in LANGUAGES:
        raise SubmitError("Cannot identify the language. Use -l c, cpp, java or python3.")

    print("Reading QOJ submission form...", flush=True)
    job, reference = client.queue_and_wait("inspect", context["session_id"], problem, min(args.timeout, 25))
    if job["status"] != "done":
        raise SubmitError(job.get("result", {}).get("message", "The host could not read the QOJ form. Code was not sent."))
    form = job["result"]
    language = select_language(form, family, context["language_defaults"], args.language)
    print(f"Contest: {context['name']}\nProblem: {problem}\nLanguage: {language['label']}\n"
          f"QOJ account: {form['handle']}\nSource: {source_path}", flush=True)
    if not args.yes:
        if not sys.stdin.isatty():
            raise SubmitError("Interactive confirmation requires a terminal. Use --yes for scripted submissions.")
        if input("Submit [y/N]? ").strip().lower() != "y":
            print("Cancelled.")
            return 0

    print("Submitting...", flush=True)
    job, _ = client.queue_and_wait("send", context["session_id"], problem, args.timeout,
                                   source=source, filename=source_path.name, language=LANGUAGES[family],
                                   qoj_language=language["value"], **reference)
    result = job.get("result", {})
    if job["status"] == "done" and result.get("qoj_id"):
        print(f"Submitted successfully: #{result['qoj_id']}. Results will appear in Home.")
        return 0
    print(result.get("message", "No QOJ receipt was confirmed."), file=sys.stderr)
    return 2 if job["status"] == "uncertain" else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description="Submit code through XCPC Board on this host during an enabled match.")
    parser.add_argument("file", help="source file, for example A.cpp")
    parser.add_argument("-p", "--problem", help="problem label; defaults to the source filename")
    parser.add_argument("-l", "--language", help="C, C++, Java or Python 3; defaults to the source extension")
    parser.add_argument("-y", "--yes", action="store_true", help="submit without the final confirmation prompt")
    parser.add_argument("--server", default=default_server_url(),
                        help="local scoreboard URL; also configurable with XCPC_BOARD_URL")
    parser.add_argument("--timeout", type=float, default=150, help="maximum receipt wait in seconds (default: 150)")
    args = parser.parse_args(argv)
    client = None
    try:
        if not 0 < args.timeout <= 300:
            raise SubmitError("--timeout must be greater than 0 and at most 300 seconds.")
        client = BoardClient(args.server)
        return run(args, client)
    except KeyboardInterrupt:
        cancelled = client.cancel_pending() if client else None
        message = "Cancelled."
        if client and client.pending and (not cancelled or cancelled.get("status") != "failed"):
            message = "Interrupted. Check Home and QOJ before submitting again."
        print(message, file=sys.stderr)
        return 130
    except SubmitError as error:
        prefix = "Delivery unconfirmed" if error.exit_code == 2 else "Submit failed"
        print(f"{prefix}: {error}", file=sys.stderr)
        return error.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
