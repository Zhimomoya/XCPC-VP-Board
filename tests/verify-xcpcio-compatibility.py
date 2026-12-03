"""Regressions derived from the full public XCPCIO snapshot audit."""
import copy
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from contest_formats import normalize_xcpcio
import server


def fixture():
    return {"config": {"contest_name": "Official compatibility fixture", "start_time": 1700000000,
                       "end_time": 1700018000, "frozen_time": 3600,
                       "problems": [{"id": "0", "label": "A"}]},
            "team": [{"id": "t", "name": "Team", "group": ["official"]}],
            "run": [{"team_id": "t", "problem_id": "0", "timestamp": 60, "status": "AC"}]}


class CompatibilityTests(unittest.TestCase):
    def test_missing_ids_do_not_collide_with_real_ids(self):
        raw = fixture()
        raw["run"] = [{**raw["run"][0], "submission_id": "1"},
                      {**raw["run"][0], "timestamp": 120},
                      {**raw["run"][0], "id": "row:1", "timestamp": 180}]
        original = copy.deepcopy(raw)
        normalized = normalize_xcpcio(raw)
        self.assertEqual([r["id"] for r in normalized["run"]], ["1", "row:row:1", "row:1"])
        self.assertEqual(len(normalized["run"]), 3)
        self.assertEqual(normalize_xcpcio(normalized), normalized)
        self.assertEqual(raw, original)
        raw["run"][1]["id"] = "1"
        with self.assertRaisesRegex(ValueError, "重复"):
            normalize_xcpcio(raw, public_export=True)

    def test_unlisted_accounts_only_relaxed_for_official_exports(self):
        raw = fixture()
        raw["run"].append({**raw["run"][0], "team_id": "unknown-numeric-account"})
        with self.assertRaisesRegex(ValueError, "不存在"):
            normalize_xcpcio(raw)
        normalized = normalize_xcpcio(raw, public_export=True)
        self.assertEqual(len(normalized["run"]), 1)
        self.assertIn("1 条", normalized["config"]["replay_warnings"][0])
        self.assertEqual(normalize_xcpcio(normalized, public_export=True), normalized)
        raw["run"][0]["problem_id"] = "missing"
        with self.assertRaisesRegex(ValueError, "不存在"):
            normalize_xcpcio(raw, public_export=True)

    def test_xian_millisecond_freeze_is_narrow_and_idempotent(self):
        raw = fixture()
        raw["config"].update(start_time=1760835600000, end_time=1760853600000, frozen_time=3600000,
                             options={"submission_timestamp_unit": "millisecond"})
        raw["run"][0]["timestamp"] = 60000
        with self.assertRaisesRegex(ValueError, "封榜"):
            normalize_xcpcio(raw)
        normalized = normalize_xcpcio(raw, public_export=True)
        self.assertEqual(normalized["config"]["frozen_time"], 3600)
        self.assertEqual(normalized["config"]["options"]["submission_tie_break"], "accepted_first")
        self.assertEqual(normalized["run"][0]["timestamp"], 60)
        self.assertEqual(normalize_xcpcio(normalized, public_export=True), normalized)
        raw["config"]["frozen_time"] = 18000001
        with self.assertRaisesRegex(ValueError, "封榜"):
            normalize_xcpcio(raw, public_export=True)

    def test_legacy_custom_groups_roles_and_explicit_false(self):
        raw = fixture()
        raw["config"]["group"] = {"Stars": "打星队伍", "undergraduate": "本科组", "2": "打星", "girls": "女队"}
        raw["team"] = [{"id": "t", "group": [], "undergraduate": 1, "girl": True, "missing_photo": True},
                       {"id": "s", "group": ["Stars"]}, {"id": "n", "group": ["2"]},
                       {"id": "f", "group": [], "official": False, "unofficial": False}]
        normalized = normalize_xcpcio(raw)
        teams = {t["id"]: t for t in normalized["team"]}
        self.assertEqual(teams["t"]["group"], ["undergraduate", "girl"])
        self.assertEqual(teams["s"]["group"], ["Stars", "unofficial"])
        self.assertEqual(teams["n"]["group"], ["2", "unofficial"])
        self.assertEqual(teams["f"]["group"], [])
        self.assertEqual(normalize_xcpcio(normalized), normalized)

    def test_large_online_json_and_both_size_guards(self):
        payload = b'{"valid":true}' + b' ' * 20_000_000
        response = io.BytesIO(payload)
        response.headers = {"Content-Length": str(len(payload))}
        with patch.object(server.urllib.request, "urlopen", return_value=response):
            self.assertEqual(server.fetch_json(server.BASE + "large/run.json"), {"valid": True})
        response = io.BytesIO(b'{}')
        response.headers = {"Content-Length": str(server.MAX_REMOTE_JSON + 1)}
        with patch.object(server.urllib.request, "urlopen", return_value=response), self.assertRaisesRegex(ValueError, "过大"):
            server.fetch_json(server.BASE + "large/run.json")
        response = io.BytesIO(b' ' * 17)
        response.headers = {}
        with patch.object(server, "MAX_REMOTE_JSON", 16), patch.object(server.urllib.request, "urlopen", return_value=response), self.assertRaisesRegex(ValueError, "过大"):
            server.fetch_json(server.BASE + "large/run.json")

    def test_cached_online_exports_and_strict_import_paths(self):
        with tempfile.TemporaryDirectory() as temporary, patch.object(server, "DATA", Path(temporary)):
            raw = fixture()
            raw["run"].append({**raw["run"][0], "team_id": "numeric-extra"})
            for name in ("icpc/48th/test", "imports/2026/test"):
                folder = server.DATA / "contests" / name
                for key, value in raw.items():
                    server.write_json(folder / (key + ".json"), value)
                if name.startswith("imports"):
                    server.write_json(folder / "source.json", {"kind": "import"})
            self.assertEqual(len(server.load_contest("icpc/48th/test")["run"]), 1)
            server.write_json(server.DATA / "contests/icpc/48th/test/source.json", [])
            self.assertEqual(len(server.load_contest("icpc/48th/test")["run"]), 1)
            with self.assertRaisesRegex(ValueError, "不存在"):
                server.load_contest("imports/2026/test")


if __name__ == "__main__":
    unittest.main(verbosity=2)
