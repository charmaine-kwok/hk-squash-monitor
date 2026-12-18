import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import monitor
import player_matches


class SeasonTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        old_directory = os.getcwd()
        os.chdir(self.directory.name)
        self.addCleanup(os.chdir, old_directory)

    def test_new_season_starts_separately_and_retains_archive(self):
        archive_data = Path("data", "2026-2027")
        archive_site = Path("docs", "seasons", "2026-2027")
        archive_data.mkdir(parents=True)
        archive_site.mkdir(parents=True)
        (archive_data / "results.json").write_text('{"old": "result"}', encoding="utf-8")
        (archive_data / "player_state.json").write_text('{"old": "state"}', encoding="utf-8")
        for name in ("schedule.json", "player_matches.json", "players.json"):
            (archive_site / name).write_text('{"old": "website"}', encoding="utf-8")

        new_data = Path("data", "2027-2028")
        new_site = Path("docs", "seasons", "2027-2028")
        fixture = {"week": "1", "date": "01/01/2028", "team1": "A", "team2": "B",
                   "venue": "Centre", "time": "19:00", "result": ""}

        def save_players(_):
            player_matches.save_json(str(new_site / "players.json"), {"divisions": {"L4": {"teams": {}}}})

        with (
            patch.object(monitor, "ACTIVE_YEAR", "2027-2028"),
            patch.object(monitor, "RESULTS_FILE", str(new_data / "results.json")),
            patch.object(monitor, "PLAYER_MATCHES_FILE", str(new_data / "player_matches.json")),
            patch.object(monitor, "WEBSITE_MATCHES_FILE", str(new_site / "player_matches.json")),
            patch.object(monitor, "WEBSITE_SCHEDULE_FILE", str(new_site / "schedule.json")),
            patch.dict(monitor.LEAGUES, {"L4": {"positions": 4}}, clear=True),
            patch.object(monitor, "BOT_COMMAND", ""),
            patch.object(monitor, "results_url", return_value="unused"),
            patch.object(monitor, "get_matches", return_value={"new": fixture}),
            patch.object(monitor, "save_players_for_website", side_effect=save_players),
        ):
            monitor.main()

        self.assertEqual(json.loads((new_data / "results.json").read_text(encoding="utf-8")), {"L4": {"new": fixture}})
        self.assertEqual(json.loads((new_site / "player_matches.json").read_text(encoding="utf-8")), {})
        self.assertFalse((new_data / "player_state.json").exists())
        self.assertEqual((archive_data / "results.json").read_text(encoding="utf-8"), '{"old": "result"}')
        self.assertEqual((archive_data / "player_state.json").read_text(encoding="utf-8"), '{"old": "state"}')
        self.assertEqual((archive_site / "players.json").read_text(encoding="utf-8"), '{"old": "website"}')
        manifest = json.loads(Path("docs", "seasons.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest, {"current": "2027-2028", "seasons": ["2027-2028", "2026-2027"]})

    def test_incomplete_season_is_not_listed(self):
        site = Path("docs", "seasons", monitor.ACTIVE_YEAR)
        site.mkdir(parents=True)
        (site / "schedule.json").write_text("{}", encoding="utf-8")
        monitor.publish_seasons()
        manifest = json.loads(Path("docs", "seasons.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["seasons"], [])


if __name__ == "__main__":
    unittest.main()
