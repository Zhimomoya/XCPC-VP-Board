"""Local launch discovery and conservative port selection; no network services."""
import json
import os
from pathlib import Path
import socket
import sys

ROOT = Path(__file__).resolve().parent
RECORD_NAME = "server-windows.json"
LINUX_RECORD_NAME = "server-ubuntu.json"


def launch_record(root=ROOT, platform="win32"):
    root = Path(root).resolve()
    filename = RECORD_NAME if platform == "win32" else LINUX_RECORD_NAME if platform == "linux" else None
    if filename is None:
        return None
    try:
        value = json.loads((root / "data" / filename).read_text(encoding="utf-8-sig"))
        if (not isinstance(value, dict) or Path(value.get("project_root", "")).resolve() != root
                or type(value.get("port")) is not int or not 0 < value["port"] < 65536
                or type(value.get("process_id")) is not int or value["process_id"] <= 0):
            return None
        return value
    except (OSError, ValueError, TypeError):
        return None


def default_server_url(root=ROOT, platform=None, environment=None):
    environment = os.environ if environment is None else environment
    if "XCPC_BOARD_URL" in environment:
        return environment["XCPC_BOARD_URL"]
    record = launch_record(root, platform or sys.platform)
    return f"http://127.0.0.1:{record['port'] if record else 8770}"


def available_port(requested, automatic=False):
    if not 1 <= requested <= 65535:
        raise ValueError("Port must be between 1 and 65535.")
    candidates = range(requested, min(65535, requested + 1000) + 1) if automatic else (requested,)
    last_error = None
    for port in candidates:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
                if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                    probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
                else:
                    probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                probe.bind(("0.0.0.0", port))
            return port
        except OSError as error:
            last_error = error
    if automatic:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            probe.bind(("0.0.0.0", 0))
            return probe.getsockname()[1]
    raise RuntimeError(f"Port {requested} is unavailable (occupied or restricted by the system): {last_error}")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", required=True, type=int)
    parser.add_argument("--auto", action="store_true")
    args = parser.parse_args()
    try:
        print(available_port(args.port, args.auto))
    except (OSError, RuntimeError, ValueError) as error:
        print(str(error), file=sys.stderr)
        raise SystemExit(1)
