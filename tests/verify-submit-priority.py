"""Host queue selection: ready code is independent of source/form reads."""
import tempfile
from pathlib import Path
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server

with tempfile.TemporaryDirectory(prefix="xcpc-priority-") as temporary:
    jobs = [
        {"id": "1" * 32, "action": "source", "status": "queued", "created_at_ms": 1},
        {"id": "2" * 32, "action": "inspect", "status": "queued", "created_at_ms": 2},
        {"id": "3" * 32, "action": "send", "status": "queued", "created_at_ms": 3,
         "session_id": "session-1", "inspect_id": "4" * 32},
    ]
    with patch.object(server, "DATA", Path(temporary)), patch.object(server, "expire_lan_submit_jobs", return_value=jobs), \
            patch.object(server, "session", return_value={"session_id": "session-1"}), \
            patch.object(server, "get_submission_details", return_value={"details": {"source": "saved source"}}):
        send = server.claim_lan_submit("send")["job"]
        assert send["id"] == "3" * 32 and send["source"] == "saved source"
        assert send["inspect_id"] == "4" * 32
        assert server.claim_lan_submit("send")["job"] is None
        assert server.claim_lan_submit("read")["job"]["action"] == "inspect"
        assert server.claim_lan_submit("read")["job"]["action"] == "source"
        assert server.claim_lan_submit()["job"] is None
        try:
            server.claim_lan_submit("invalid")
        except ValueError:
            pass
        else:
            raise AssertionError("invalid queue lane was accepted")
print("PASS: separate send/read claims, inspect priority, saved-source handoff, private preparation reference and invalid-lane refusal")
