import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import monitor


class LastCheckedTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        old_directory = os.getcwd()
        os.chdir(self.directory.name)
        self.addCleanup(os.chdir, old_directory)
        Path("docs").mkdir()
        self.output = Path("github_output")
        self.output.write_text("", encoding="utf-8")
        environment = patch.dict(os.environ, {"GITHUB_OUTPUT": str(self.output.resolve())})
        environment.start()
        self.addCleanup(environment.stop)
        self.fixture = {
            "week": "week 1",
            "date": "01/01/2027",
            "team1": "A",
            "team2": "B",
            "venue": "Centre",
            "time": "19:00:00",
            "result": "",
        }

    def run_check(self, fixtures, previous=None):
        with (
            patch.dict(monitor.LEAGUES, {"L4": {"positions": 4}}, clear=True),
            patch.object(monitor, "BOT_COMMAND", ""),
            patch.object(monitor, "results_url", return_value="unused"),
            patch.object(monitor, "get_matches", return_value=fixtures),
            patch.object(monitor, "load_previous_results", return_value=previous or {}),
            patch.object(monitor, "audit_and_reopen_corrections", return_value=False),
            patch.object(monitor, "retry_unresolved_fixtures", return_value=(0, [])),
            patch.object(monitor, "save_players_for_website"),
        ):
            monitor.main()

    def timestamp(self):
        output = self.output.read_text(encoding="utf-8").strip()
        return output.removeprefix("last_checked=") if output else None

    def test_successful_check_without_results_updates_timestamp(self):
        fixtures = {"id": self.fixture}
        self.run_check(fixtures, {"L4": fixtures})
        self.assertIsNotNone(self.timestamp())
        self.assertTrue(self.timestamp().endswith("+00:00"))
        self.assertEqual(json.loads(Path(monitor.WEBSITE_SCHEDULE_FILE).read_text(encoding="utf-8")), {"L4": fixtures})

    def test_first_successful_check_writes_schedule_and_timestamp(self):
        self.run_check({"id": self.fixture})
        self.assertIsNotNone(self.timestamp())
        self.assertTrue(Path(monitor.WEBSITE_SCHEDULE_FILE).exists())

    def test_empty_or_invalid_fetch_does_not_update_timestamp(self):
        self.run_check({})
        self.assertIsNone(self.timestamp())
        self.run_check({"id": {**self.fixture, "result": "bad"}})
        self.assertIsNone(self.timestamp())

    def test_failed_fetch_does_not_update_timestamp(self):
        with (
            patch.dict(monitor.LEAGUES, {"L4": {"positions": 4}}, clear=True),
            patch.object(monitor, "BOT_COMMAND", ""),
            patch.object(monitor, "results_url", return_value="unused"),
            patch.object(monitor, "get_matches", side_effect=RuntimeError("fetch failed")),
            self.assertRaisesRegex(RuntimeError, "fetch failed"),
        ):
            monitor.main()
        self.assertIsNone(self.timestamp())

    def test_one_empty_division_does_not_update_timestamp(self):
        with (
            patch.dict(monitor.LEAGUES, {"L4": {"positions": 4}, "D15B": {"positions": 5}}, clear=True),
            patch.object(monitor, "BOT_COMMAND", ""),
            patch.object(monitor, "results_url", return_value="unused"),
            patch.object(monitor, "get_matches", side_effect=[{"id": self.fixture}, {}]),
            patch.object(monitor, "load_previous_results", return_value={}),
        ):
            monitor.main()
        self.assertIsNone(self.timestamp())

    def test_local_run_does_not_create_timestamp_file(self):
        with patch.dict(os.environ):
            os.environ.pop("GITHUB_OUTPUT", None)
            self.run_check({"id": self.fixture})
        self.assertIsNone(self.timestamp())
        self.assertFalse(Path("docs", "last_checked.json").exists())


if __name__ == "__main__":
    unittest.main()
