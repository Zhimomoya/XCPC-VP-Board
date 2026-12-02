"""Replay adapter, import integrity and host-only API regression tests."""
import base64
import copy
import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import contest_formats as formats
import server


def xcpcio():
    return {"config": {"contest_name": "The 49th ICPC Adapter fixture", "start_time": "2024-01-02T08:00:00+08:00", "end_time": "2024-01-02T13:00:00+08:00", "problems": [{"id": "p", "label": "A"}], "options": {"submission_timestamp_unit": "millisecond"}},
            "team": {"t": {"team_name": {"fallback": "Team"}, "organization_id": "org", "official": True}},
            "run": {"wa": {"team_id": "t", "problem_id": "p", "timestamp": 60000, "status": "WA"}, "ac": {"team_id": "t", "problem_id": "p", "timestamp": 120123, "status": "AC"}},
            "organizations": {"org": {"name": "University"}}}


def upload(value, name="contest.json"):
    data = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode()
    return {"name": name, "data": base64.b64encode(data).decode()}


def srk():
    return {"type": "general", "version": "0.3.13", "contest": {"title": "The 10th CCPC Test", "startAt": "2024-01-02T08:00:00+08:00", "duration": [5, "h"], "frozenDuration": [1, "h"]}, "problems": [{"alias": "A", "style": {"backgroundColor": "#123456"}}],
            "rows": [{"user": {"id": "t", "name": {"fallback": "Team"}, "official": False}, "score": {"value": 1}, "statuses": [{"result": "AC", "time": [2, "min"], "tries": 2, "solutions": [{"result": "WA", "time": [1, "min"]}, {"result": "CE", "time": [90, "s"]}, {"result": "AC", "time": [120, "s"]}]}]}], "sorter": {"algorithm": "ICPC", "config": {}}}


def iccpc():
    return {"contest": {"contest_id": 10, "title": "2026 CCPC Fixture", "start_time": "2026-10-18 09:00:00", "end_time": "2026-10-18 14:00:00", "frozen_minute": 60, "award_ratio": 30020010, "flg_award_base": 1},
            "time_context": {"schema_version": 1, "encoding": "naive_app_wall", "wall_clock_timezone": "Asia/Shanghai"},
            "team": [{"team_id": "#cpc10_t_1", "name": "Team", "school": "University", "tkind": 0}, {"team_id": "f", "name": "Female", "tkind": 1}, {"team_id": "u", "name": "Star", "tkind": 2}, {"team_id": "i", "name": "Idle"}, {"team_id": "j", "name": "Jury", "privilege": "admin"}],
            "problem": [{"problem_id": 20, "num": 0, "title": "Problem", "color": "#123456"}],
            "solution": [{"solution_id": 1, "team_id": "t_1", "problem_id": 20, "result": 6, "in_date": "2026-10-18 09:01:00"}, {"solution_id": 2, "team_id": "t_1", "problem_id": 20, "result": 11, "in_date": "2026-10-18 09:01:20"}, {"solution_id": 3, "team_id": "t_1", "problem_id": 20, "result": 4, "in_date": "2026-10-18 09:02:03"}, {"solution_id": 4, "team_id": "f", "problem_id": 20, "result": 11, "in_date": "2026-10-18 09:01:00"}, {"solution_id": 5, "team_id": "u", "problem_id": 20, "result": 4, "in_date": "2026-10-18 09:01:00"}, {"solution_id": 6, "team_id": "j", "problem_id": 20, "result": 4, "in_date": "2026-10-18 09:01:00"}]}


def feed():
    return [{"type": "contest", "data": {"id": "c", "name": "DOMjudge Test", "start_time": "2024-01-02T00:00:00Z", "duration": "5:00:00", "scoreboard_type": "pass-fail", "penalty_time": 20}},
            {"type": "teams", "data": [{"id": "t", "name": "Team", "organization_id": "o", "group_ids": []}]},
            {"type": "organizations", "id": "o", "data": {"id": "o", "name": "University"}},
            {"type": "problems", "data": [{"id": "p", "label": "A", "ordinal": 0, "rgb": "#abcdef"}]},
            {"type": "judgement-types", "data": [{"id": "AC", "solved": True, "penalty": False}, {"id": "WA", "solved": False, "penalty": True}]},
            {"type": "submissions", "data": {"id": "s", "team_id": "t", "problem_id": "p", "contest_time": "0:02:00.123"}},
            {"type": "judgements", "data": {"id": "j1", "submission_id": "s", "start_time": "2024-01-02T00:02:01Z", "judgement_type_id": "WA"}},
            {"type": "judgements", "data": {"id": "j2", "submission_id": "s", "start_time": "2024-01-02T00:03:00Z", "judgement_type_id": "AC"}}]


class AdapterTests(unittest.TestCase):
    def test_srk_explicit_medal_quotas(self):
        raw = srk()
        raw["series"] = [{"rule": {"preset": "ICPC", "options": {"count": {"value": [30, 60, 90]}}}, "segments": [{"style": key} for key in ("gold", "silver", "bronze")]}]
        result = formats.convert_srk(raw)
        self.assertEqual(result["config"]["medal"], {"official": {"gold": 30, "silver": 60, "bronze": 90}})
        raw["series"][0]["rule"]["options"]["count"]["value"] = [0, 0, 0]
        self.assertEqual(formats.convert_srk(raw)["config"]["medal"]["official"]["gold"], 0)
        raw["series"][0]["rule"]["options"]["count"]["value"][0] = -1
        with self.assertRaisesRegex(ValueError, "奖牌名额"):
            formats.convert_srk(raw)

    def test_iccpc_real_shape_time_and_roles(self):
        raw = iccpc()
        result, summary = formats.prepare_import({"files": [upload(raw, "rank.json")]})
        self.assertEqual(raw, iccpc(), "adapter changed the public source")
        self.assertEqual(summary["format"], "iccpc")
        self.assertEqual((summary["teams"], summary["runs"]), (4, 5))
        self.assertEqual(result["config"]["start_time"], 1792285200)
        self.assertEqual(result["run"][2]["timestamp"], 123)
        self.assertEqual(result["run"][1]["status"], "COMPILATION_ERROR")
        self.assertEqual(result["team"][0]["id"], "t_1")
        self.assertIn("unofficial", result["team"][2]["group"])
        self.assertIn("official", result["team"][1]["group"])
        self.assertEqual(result["config"]["medal"]["official"], {"gold": 1, "silver": 0, "bronze": 1}, "CE-only team must count; idle and starred teams must not")
        self.assertEqual(result["config"]["problems"][0]["label"], "A")
        self.assertTrue(summary["warnings"])
        # Explicit UTC instants work without the naive-time context.
        raw.pop("time_context")
        raw["contest"].update(start_time="2026-10-18T01:00:00Z", end_time="2026-10-18T06:00:00Z")
        for solution in raw["solution"]:
            solution["in_date"] = solution["in_date"].replace(" 09:", "T01:") + "Z"
        self.assertEqual(formats.convert_iccpc(raw)["run"], result["run"])

    def test_iccpc_rejects_incomplete_and_ambiguous_exports(self):
        cases = []
        raw = iccpc(); raw.pop("solution"); cases.append((raw, "逐次提交"))
        raw = iccpc(); raw.pop("time_context"); cases.append((raw, "时区"))
        raw = iccpc(); raw["is_multi_group"] = 1; cases.append((raw, "多赛事组"))
        raw = iccpc(); raw["solution"][0]["result"] = 12; cases.append((raw, "判题码"))
        raw = iccpc(); raw["solution"][0]["contest_id"] = 99; cases.append((raw, "其他比赛"))
        raw = iccpc(); raw["solution"][0]["team_id"] = "missing"; cases.append((raw, "不存在"))
        raw = iccpc(); raw["solution"][0]["problem_id"] = 99; cases.append((raw, "不存在"))
        raw = iccpc(); raw["problem"].append(copy.deepcopy(raw["problem"][0])); cases.append((raw, "num"))
        raw = iccpc(); raw["problem"][0]["submit"] = 7; cases.append((raw, "明细可能不完整"))
        raw = iccpc(); raw["problem"][0]["accepted"] = 99; cases.append((raw, "明细可能不完整"))
        for raw, message in cases:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                formats.prepare_import({"files": [upload(raw)]})
        raw = iccpc(); raw["solution"][0]["result"] = -4
        _, summary = formats.prepare_import({"files": [upload(raw)]})
        self.assertTrue(any("待判" in message for message in summary["warnings"]))
        raw = iccpc(); raw["problem"][0].update(submit=6, accepted=3)
        self.assertEqual(len(formats.convert_iccpc(raw)["run"]), 5, "source totals include the excluded jury submission")
        raw = iccpc(); raw["contest"]["flg_award_qty_mode"] = 1; raw["contest"]["award_ratio"] = 9003002
        self.assertEqual(formats.convert_iccpc(raw)["config"]["medal"]["official"], {"gold": 2, "silver": 0, "bronze": 0})

    def test_xcpcio_current_and_legacy_shapes(self):
        original = xcpcio()
        result = formats.normalize_xcpcio(original)
        self.assertEqual(result["team"][0]["id"], "t")
        self.assertEqual(result["team"][0]["name"], "Team")
        self.assertEqual(result["organizations"][0]["id"], "org")
        self.assertEqual(result["run"][1]["id"], "ac")
        self.assertEqual(result["run"][1]["timestamp"], 120.123)
        self.assertEqual(result["config"]["end_time"]-result["config"]["start_time"], 18000)
        self.assertEqual(original, xcpcio(), "adapter changed the input")
        for unit, value in (("second", 120.123), ("millisecond", 120123), ("microsecond", 120123000), ("nanosecond", 120123000000)):
            raw = xcpcio()
            raw["config"]["options"]["submission_timestamp_unit"] = unit
            raw["run"]["ac"]["timestamp"] = value
            self.assertAlmostEqual(formats.normalize_xcpcio(raw)["run"][1]["timestamp"], 120.123)
        raw = xcpcio()
        raw["config"]["problem_id"] = ["A"]
        del raw["config"]["problems"]
        for r in raw["run"].values():
            r["problem_id"] = "0"
        self.assertEqual(formats.normalize_xcpcio(raw)["config"]["problems"][0]["id"], "0")
        raw["config"]["problem_id"] = ["1", "2"]
        for r in raw["run"].values():
            r["problem_id"] = "1"
        with self.assertRaisesRegex(ValueError, "歧义"):
            formats.normalize_xcpcio(raw)

    def test_legacy_team_group_flags(self):
        cases = [
            ({"official": 1}, ["official"]),
            ({"official": " 1 "}, ["official"]),
            ({"official": "TRUE"}, ["official"]),
            ({"official": 0}, ["unofficial"]),
            ({"official": "0"}, ["unofficial"]),
            ({"official": "false"}, ["unofficial"]),
            ({"unofficial": 1}, ["unofficial"]),
            ({"unofficial": "true"}, ["unofficial"]),
            ({"unofficial": 0}, []),
            ({"unofficial": "false"}, []),
            ({"official": 2}, []),
            ({"official": "unknown"}, []),
            ({"official": 1, "unofficial": 1}, ["unofficial"]),
            ({"official": True, "group": ["official", "unofficial", "girl", "unofficial"]}, ["girl", "unofficial"]),
            ({"official": False, "group": ["official", "girl"]}, ["girl", "unofficial"]),
            ({"official": 1, "group": ["vocation"]}, ["vocation", "official"]),
        ]
        for flags, expected in cases:
            with self.subTest(flags=flags):
                raw = xcpcio()
                raw["team"]["t"].pop("official", None)
                raw["team"]["t"].update(flags)
                before = copy.deepcopy(raw)
                result = formats.normalize_xcpcio(raw)
                self.assertEqual(result["team"][0]["group"], expected)
                self.assertEqual(formats.normalize_xcpcio(result)["team"][0]["group"], expected)
                self.assertEqual(raw, before, "normalizer modified source flags")

    def test_status_flags_references_and_validation(self):
        raw = xcpcio()
        raw["team"]["t"].update(official=False, group=["official", "girl"])
        raw["run"]["ac"]["is_ignore"] = True
        raw["run"]["wa"]["status"] = "FROZEN"
        result = formats.normalize_xcpcio(raw)
        self.assertEqual(result["run"][0]["status"], "PENDING")
        self.assertEqual(result["run"][1]["status"], "IGNORED")
        self.assertNotIn("official", result["team"][0]["group"])
        self.assertIn("unofficial", result["team"][0]["group"])
        raw = xcpcio()
        raw["run"]["ac"]["team_id"] = "missing"
        with self.assertRaisesRegex(ValueError, "不存在"):
            formats.normalize_xcpcio(raw)
        collision = xcpcio(); collision["team"] = {"__vp_team__": {"name": "Collision"}}
        with self.assertRaisesRegex(ValueError, "保留"):
            formats.normalize_xcpcio(collision)
        raw["run"]["ac"]["team_id"] = "domjudge"
        self.assertEqual(len(formats.normalize_xcpcio(raw)["run"]), 1)
        for mutate in (lambda x: x["config"].update(end_time=x["config"]["start_time"]), lambda x: x["run"]["ac"].update(timestamp=float("nan")), lambda x: x["run"]["ac"].update(status="UNKNOWN")):
            raw = xcpcio(); mutate(raw)
            with self.assertRaises(ValueError):
                formats.normalize_xcpcio(raw)

    def test_ignore_flag_encodings(self):
        for value, ignored in ((True, True), (1, True), ("1", True), (" TRUE ", True),
                               (False, False), (0, False), ("0", False), ("false", False),
                               (None, False)):
            with self.subTest(value=value):
                raw = xcpcio()
                raw["run"]["ac"]["is_ignore"] = value
                before = copy.deepcopy(raw)
                normalized = formats.normalize_xcpcio(raw)
                self.assertEqual(normalized["run"][1]["status"], "IGNORED" if ignored else "CORRECT")
                self.assertEqual(formats.normalize_xcpcio(normalized), normalized)
                self.assertEqual(raw, before)

    def test_srk_requires_complete_timeline(self):
        result = formats.convert_srk(srk())
        self.assertEqual([r["timestamp"] for r in result["run"]], [60, 90, 120])
        self.assertEqual(result["team"][0]["group"], ["unofficial"])
        for mutate in (lambda x: x["rows"][0]["statuses"][0].pop("solutions"), lambda x: x["rows"][0]["statuses"][0].update(tries=3), lambda x: x["rows"][0]["statuses"][0].update(result="RJ"), lambda x: x["rows"][0]["statuses"][0].update(time=[3, "min"]), lambda x: x["sorter"].update(algorithm="OI")):
            raw = srk(); mutate(raw)
            with self.assertRaises(ValueError):
                formats.convert_srk(raw)
        # A second active cell without details must reject the entire import.
        raw = srk(); raw["problems"].append({"alias": "B"}); raw["rows"][0]["statuses"].append({"result": "RJ", "tries": 1})
        with self.assertRaisesRegex(ValueError, "只有最终汇总"):
            formats.convert_srk(raw)
        raw = srk(); raw["rows"][0]["score"]["time"] = [22, "min"]
        formats.convert_srk(raw)
        raw["rows"][0]["score"]["time"] = [30, "min"]
        with self.assertRaisesRegex(ValueError, "总罚时"):
            formats.convert_srk(raw)

    def test_domjudge_updates_deletes_and_judgement_policy(self):
        events = feed()
        # A late update to an older judgement must not undo a newer rejudge.
        events.append({"id": "event-999", "type": "judgements", "op": "update", "data": {"id": "j1", "submission_id": "s", "start_time": "2024-01-02T00:02:01Z", "judgement_type_id": "WA"}})
        result = formats.convert_domjudge(events)
        self.assertEqual(result["run"][0]["status"], "CORRECT")
        self.assertEqual(result["run"][0]["timestamp"], 120.123)
        events.append({"type": "judgements", "id": "j2", "data": None})
        self.assertEqual(formats.convert_domjudge(events)["run"][0]["status"], "INCORRECT")
        events.append({"type": "judgements", "data": {"id": "j3", "submission_id": "s", "start_time": "2024-01-02T00:04:00Z"}})
        self.assertEqual(formats.convert_domjudge(events)["run"][0]["status"], "PENDING")
        with self.assertRaisesRegex(ValueError, "多场比赛"):
            formats.convert_domjudge(feed()+[{"type": "contest", "data": {"id": "other"}}])

    def test_packages_preview_and_rejected_files(self):
        raw = xcpcio()
        snapshot, meta = formats.prepare_import({"files": [upload(raw)]})
        self.assertEqual(meta["format"], "xcpcio")
        self.assertEqual(meta["season_year"], 2024)
        zipped = io.BytesIO()
        with zipfile.ZipFile(zipped, "w") as archive:
            for key, value in raw.items():
                archive.writestr("contest/"+key+".json", json.dumps(value))
        self.assertEqual(formats.prepare_import({"files": [upload(zipped.getvalue(), "data.zip")]})[0], snapshot)
        _, srk_meta = formats.prepare_import({"files": [upload(srk(), "round.srk.json")]})
        self.assertEqual(srk_meta["series"], "ccpc")
        self.assertEqual(srk_meta["season_year"], 2024)
        year_boundary = srk(); year_boundary["contest"].update(title="New Year Cup", startAt="2024-01-01T00:00:00+08:00")
        self.assertEqual(formats.prepare_import({"files": [upload(year_boundary)]})[1]["season_year"], 2024)
        ndjson = b'\n'.join(json.dumps(e).encode() for e in feed())
        self.assertEqual(formats.prepare_import({"files": [upload(ndjson, "event-feed.ndjson")]})[1]["format"], "domjudge")
        for files in ([upload({"rows": []})], [upload(b"not JSON")], [upload(raw), upload(raw)], [upload(b"data", "bad.zip")], [upload(raw, "data.exe")]):
            with self.assertRaises(ValueError):
                formats.prepare_import({"files": files})
        zipped = io.BytesIO()
        with zipfile.ZipFile(zipped, "w") as archive:
            archive.writestr("../contest.json", json.dumps(raw))
        with self.assertRaisesRegex(ValueError, "路径"):
            formats.prepare_import({"files": [upload(zipped.getvalue(), "data.zip")]})
        with patch.object(formats, "MAX_UPLOAD", 1), self.assertRaisesRegex(ValueError, "32 MiB"):
            formats.prepare_import({"files": [upload(raw)]})


class StorageTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.patch = patch.multiple(server, DATA=self.root, SESSION_FILE=self.root/"session.json", HISTORY_DIR=self.root/"history")
        self.patch.start()

    def tearDown(self):
        self.patch.stop(); self.temp.cleanup()

    def test_preview_commit_reimport_and_active_contest(self):
        body = {"files": [upload(xcpcio())]}
        preview = server.import_contest(body, preview=True)
        self.assertFalse((self.root/"contests").exists())
        result = server.import_contest({**body, "expected_sha256": preview["sha256"]})
        self.assertEqual(result["path"], preview["path"])
        selected = next(c for c in server.list_contests() if c["path"] == result["path"])
        self.assertEqual(selected["kind"], "import")
        self.assertEqual(selected["season_year"], 2024)
        server.write_json(server.SESSION_FILE, {"session_id": "active", "path": result["path"]})
        server.import_contest(body)
        modified = xcpcio(); modified["run"]["ac"]["timestamp"] += 1
        snapshot, source = formats.prepare_import({"files": [upload(modified)]})
        with self.assertRaisesRegex(ValueError, "不能覆盖"):
            server.store_contest(result["path"], snapshot, source)
        self.assertEqual(server.load_contest(result["path"])["run"][1]["timestamp"], 120.123)
        with self.assertRaisesRegex(ValueError, "预览不一致"):
            server.import_contest({**body, "expected_sha256": "wrong"})

    def test_download_is_validated_before_install(self):
        raw = xcpcio(); raw["config"]["organizations"] = [{"id": "org", "name": "Inline University"}]
        with patch.object(server, "fetch_json", side_effect=[raw["config"], raw["team"], raw["run"]]):
            result = server.download_contest("icpc/49th/test")
        self.assertEqual(server.load_contest(result["path"])["organizations"][0]["name"], "Inline University")
        original = (self.root/"contests"/result["path"]/"run.json").read_bytes()
        with patch.object(server, "fetch_json", side_effect=[raw["config"], raw["team"], {"invalid": {}}]), self.assertRaises(ValueError):
            server.download_contest(result["path"])
        self.assertEqual((self.root/"contests"/result["path"]/"run.json").read_bytes(), original)
        raw["config"]["organizations"] = {"url": "assets/institutions.json"}
        with patch.object(server, "fetch_json", side_effect=[raw["config"], raw["team"], raw["run"], [{"id": "org", "name": "Linked University"}]]) as fetch:
            server.download_contest("icpc/49th/linked")
        self.assertTrue(fetch.call_args.args[0].endswith("/icpc/49th/linked/assets/institutions.json"))
        self.assertEqual(server.load_contest("icpc/49th/linked")["organizations"][0]["name"], "Linked University")

    def test_failed_install_rolls_back_and_legacy_empty_board_loads(self):
        body = {"files": [upload(xcpcio())]}
        result = server.import_contest(body)
        destination = self.root/"contests"/result["path"]
        original = (destination/"run.json").read_bytes()
        changed = xcpcio(); changed["run"]["ac"]["timestamp"] += 1
        snapshot, source = formats.prepare_import({"files": [upload(changed)]})
        replace = Path.replace
        def failing_replace(path, target):
            if path.name == "snapshot" and target == destination:
                raise OSError("fixture install failure")
            return replace(path, target)
        with patch.object(Path, "replace", failing_replace), self.assertRaisesRegex(OSError, "install failure"):
            server.store_contest(result["path"], snapshot, source)
        self.assertEqual((destination/"run.json").read_bytes(), original)
        server.write_json(self.root/"contests/legacy/config.json", {"start_time": 0, "end_time": 18000, "problems": [{"label": "A"}]})
        server.write_json(self.root/"contests/legacy/team.json", [])
        server.write_json(self.root/"contests/legacy/run.json", [])
        self.assertEqual(server.load_contest("legacy")["config"]["contest_name"], "legacy")

    def test_host_only_http_import(self):
        class Handler(server.Handler):
            def _local_client(self):
                return self.headers.get("X-Test-LAN") != "1"
            def log_message(self, *args):
                pass
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        worker = threading.Thread(target=httpd.serve_forever, daemon=True); worker.start()
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            for endpoint in ("/api/contests/import-preview", "/api/contests/import"):
                data = json.dumps({"files": [upload(srk())]}).encode()
                url = f"http://127.0.0.1:{httpd.server_port}"+endpoint
                request = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
                with opener.open(request) as response:
                    self.assertEqual(json.load(response)["format"], "srk")
                request.add_header("X-Test-LAN", "1")
                with self.assertRaises(urllib.error.HTTPError) as failure:
                    opener.open(request)
                self.assertEqual(failure.exception.code, 403)
        finally:
            httpd.shutdown(); httpd.server_close(); worker.join()


if __name__ == "__main__":
    unittest.main(verbosity=2)
