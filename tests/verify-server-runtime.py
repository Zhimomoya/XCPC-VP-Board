"""Port conflicts and per-project CLI discovery without modifying real launch state."""
import json
from pathlib import Path
import socket
import tempfile
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server_runtime as runtime


with tempfile.TemporaryDirectory(prefix="xcpc runtime ") as temporary:
    root = Path(temporary).resolve()
    (root / "data").mkdir()
    record_file = root / "data" / runtime.RECORD_NAME
    default = "http://127.0.0.1:8770"
    assert runtime.default_server_url(root, "win32", {}) == default
    record = {"project_root": str(root), "port": 9058, "process_id": 12345}
    record_file.write_text(json.dumps(record), encoding="utf-8-sig")
    assert runtime.launch_record(root) == record
    assert runtime.default_server_url(root, "win32", {}) == "http://127.0.0.1:9058"
    assert runtime.default_server_url(root, "linux", {}) == default
    linux_file = root / "data" / runtime.LINUX_RECORD_NAME
    linux_record = {**record, "port": 8871}
    linux_file.write_text(json.dumps(linux_record), encoding="utf-8")
    assert runtime.launch_record(root, "linux") == linux_record
    assert runtime.default_server_url(root, "linux", {}) == "http://127.0.0.1:8871"
    assert runtime.default_server_url(root, "win32", {}) == "http://127.0.0.1:9058"
    assert runtime.default_server_url(root, "linux", {"XCPC_BOARD_URL": "http://localhost:9999"}) == "http://localhost:9999"
    assert runtime.default_server_url(root, "win32", {"XCPC_BOARD_URL": "http://localhost:9999"}) == "http://localhost:9999"
    for invalid in [[], {}, {**record, "project_root": str(root / "another copy")},
                    {**record, "port": True}, {**record, "port": 65536}, {**record, "process_id": -1}]:
        record_file.write_text(json.dumps(invalid), encoding="utf-8")
        assert runtime.launch_record(root) is None, invalid
        assert runtime.default_server_url(root, "win32", {}) == default
        linux_file.write_text(json.dumps(invalid), encoding="utf-8")
        assert runtime.launch_record(root, "linux") is None
        assert runtime.default_server_url(root, "linux", {}) == default
    record_file.write_text("broken JSON", encoding="utf-8")
    assert runtime.launch_record(root) is None

with socket.socket() as occupied:
    occupied.bind(("0.0.0.0", 0))
    occupied.listen()
    port = occupied.getsockname()[1]
    try:
        runtime.available_port(port)
    except RuntimeError:
        pass
    else:
        raise AssertionError("An explicitly occupied port must fail")
    assert runtime.available_port(port, automatic=True) != port
    assert occupied.getsockname()[1] == port

# Deterministically reproduce Windows' reserved-port error on either OS.
class ReservedPorts:
    def __init__(self, *unused):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *unused):
        pass

    def setsockopt(self, *unused):
        pass

    def bind(self, address):
        self.port = address[1]
        if self.port in (8770, 8771):
            raise PermissionError(10013, "reserved by Windows")

    def getsockname(self):
        return ("0.0.0.0", self.port or 49152)


with patch.object(runtime.socket, "socket", ReservedPorts):
    assert runtime.available_port(8770, automatic=True) == 8772
    try:
        runtime.available_port(8770)
    except RuntimeError as error:
        assert "reserved" in str(error)
    else:
        raise AssertionError("Reserved explicit port was accepted")

print("PASS: occupied/restricted ports, project/BOM validation, separate Windows/Linux CLI discovery and overrides")
