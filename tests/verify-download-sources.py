"""XCPCIO source migration, coherent fallback and safe download regression."""
import copy
import json
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server


PATH = "ccpc/10th/harbin"
FIXTURE = {
    "config": {"contest_name": "Harbin fixture", "start_time": 1729387200, "end_time": 1729405200,
               "problems": [{"id": "0", "label": "A"}]},
    "team": [{"id": "t", "name": "Team", "organization_id": "o"}],
    "run": [{"id": "1", "team_id": "t", "problem_id": "0", "timestamp": 60, "status": "correct"}],
}


def missing(url):
    return urllib.error.HTTPError(url, 404, "Not Found", None, None)


class DownloadSources(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="xcpc-download-")
        self.root = Path(self.temp.name)
        self.patches = [patch.object(server, "DATA", self.root),
                        patch.object(server, "SESSION_FILE", self.root / "session.json"),
                        patch.object(server, "HISTORY_DIR", self.root / "history"),
                        patch.object(server, "CATALOG_FILE", self.root / "catalog.json")]
        for item in self.patches:
            item.start()

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def test_primary_and_legacy_urls(self):
        for base in (*server.DATA_BASES, server.LEGACY_BASE):
            self.assertEqual(server.safe_contest_path(base + PATH + "/config.json"), PATH)
        with patch.object(server, "fetch_json", side_effect=lambda url: copy.deepcopy(FIXTURE[url.rsplit('/', 1)[1][:-5]])) as fetch:
            result = server.download_contest(server.LEGACY_BASE + PATH + "/config.json")
        self.assertEqual((result["teams"], result["runs"]), (1, 1))
        self.assertTrue(all(call.args[0].startswith(server.BASE) for call in fetch.call_args_list))
        self.assertEqual(len(fetch.call_args_list), 3)

    def test_partial_primary_restarts_complete_backup_snapshot(self):
        backup = copy.deepcopy(FIXTURE)
        backup["config"]["contest_name"] = "Backup snapshot"

        def fetch(url):
            if url.startswith(server.BASE) and url.endswith("team.json"):
                raise missing(url)
            values = FIXTURE if url.startswith(server.BASE) else backup
            return copy.deepcopy(values[url.rsplit('/', 1)[1][:-5]])

        with patch.object(server, "fetch_json", side_effect=fetch) as mocked:
            result = server.download_contest(PATH)
        self.assertEqual(result["name"], "Backup snapshot")
        urls = [call.args[0] for call in mocked.call_args_list]
        self.assertEqual(urls, [server.BASE + PATH + "/config.json", server.BASE + PATH + "/team.json"] +
                         [server.DATA_BASES[1] + PATH + "/" + name + ".json" for name in ("config", "team", "run")])
        source = json.loads((self.root / "contests" / PATH / "source.json").read_text(encoding="utf-8"))
        self.assertTrue(source["source_url"].startswith(server.DATA_BASES[1]))
        before = (self.root / "contests" / PATH / "run.json").read_bytes()
        with patch.object(server, "fetch_json", side_effect=lambda url: (_ for _ in ()).throw(missing(url))):
            with self.assertRaisesRegex(ValueError, "config.json.*HTTP 404"):
                server.download_contest(PATH)
        self.assertEqual((self.root / "contests" / PATH / "run.json").read_bytes(), before)

    def test_catalog_fallback_and_cache_migration(self):
        index = {"ccpc": {"10th": {"harbin": {"config": FIXTURE["config"]}}}}

        def fetch(url):
            if url == server.CATALOG_URL:
                raise missing(url)
            return copy.deepcopy(index)

        with patch.object(server, "fetch_json", side_effect=fetch):
            result = server.contest_catalog(force=True)
        self.assertFalse(result["stale"])
        self.assertEqual(result["contests"][0]["path"], PATH)
        self.assertEqual(result["source"], server.DATA_BASES[1] + "index/contest_list.json")
        server.write_json(server.CATALOG_FILE, {**result, "schema_version": 6})
        with patch.object(server, "fetch_json", return_value=index) as mocked:
            migrated = server.contest_catalog()
        mocked.assert_called_once_with(server.CATALOG_URL)
        self.assertEqual(migrated["schema_version"], server.CATALOG_SCHEMA_VERSION)

    def test_legacy_organization_address_is_mapped_to_current_source(self):
        values = copy.deepcopy(FIXTURE)
        values["config"]["organizations"] = {"url": server.LEGACY_BASE + "organizations/university.json"}

        def fetch(url):
            if url.endswith("organizations/university.json"):
                self.assertEqual(url, server.BASE + "organizations/university.json")
                return [{"id": "o", "name": "University"}]
            return values[url.rsplit('/', 1)[1][:-5]]

        with patch.object(server, "fetch_json", side_effect=fetch):
            server.download_contest(PATH)
        self.assertEqual(server.load_contest(PATH)["organizations"][0]["name"], "University")


if __name__ == "__main__":
    unittest.main(verbosity=2)
