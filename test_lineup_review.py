import copy
import unittest
from unittest.mock import patch

import player_matches as pm


def player(name):
    return {
        "name": name,
        "hks_no": name,
        "average": 27,
        "matches_played_before": 0,
    }


class LineupReviewTests(unittest.TestCase):
    def setUp(self):
        self.reviewed = {
            "date": "13/11/2026",
            "team1": "Reviewed",
            "team2": "Unreviewed",
            "individual_matches": [],
            "lineup_review": [1],
        }
        self.matches = {"L4": {"old": self.reviewed}}
        self.update = {
            "league": "L4",
            "match_id": "new",
            "date": "11/12/2026",
            "team1": "Unreviewed",
            "team2": "Opponent",
            "result": "1-0(3-0)",
        }

    def test_review_blocks_only_flagged_side(self):
        self.assertEqual(
            pm.teams_pending_lineup_review(self.matches, {}, ("L4",)),
            {("L4", "Reviewed")},
        )

    def test_new_fixtures_reconstruct_both_teams_despite_review(self):
        second = {**self.update, "match_id": "second", "team1": "Reviewed"}
        original_review = copy.deepcopy(self.reviewed)
        with (
            patch.object(pm, "load_json", side_effect=[self.matches, {}]),
            patch.object(pm, "save_json"),
            patch.object(pm, "get_players", return_value={}),
            patch.object(pm, "save_roster_snapshot", return_value={}),
            patch.object(pm, "get_historical_team_players", side_effect=lambda league, team, *args: team),
            patch.object(pm, "solve_team_lineup", side_effect=lambda league, team, *args: {1: player(team)}),
            patch.object(pm.os, "makedirs"),
        ):
            result = pm.process_result_updates([self.update, second])

        self.assertEqual(self.reviewed, original_review)
        self.assertEqual(result[("L4", "new")]["individual_matches"][0]["status"], "confirmed")
        match = result[("L4", "second")]["individual_matches"][0]
        self.assertEqual(match["player1"], "Reviewed")
        self.assertEqual(match["player2"], "Opponent")
        self.assertEqual(match["status"], "confirmed")

    def test_retry_resolves_both_sides_without_touching_reviewed_fixture(self):
        fixture = {
            "date": "11/12/2026",
            "team1": "Reviewed",
            "team2": "Opponent",
            "individual_matches": [
                {"position": 1, "score": "3-0", "player1": None, "player2": None, "status": "unresolved"}
            ],
        }
        self.matches["L4"]["new"] = fixture
        original_review = copy.deepcopy(self.reviewed)
        with (
            patch.object(pm, "load_json", side_effect=[self.matches, {}, {}]),
            patch.object(pm, "save_json"),
            patch.object(pm, "get_players", return_value={}),
            patch.object(pm, "save_roster_snapshot", return_value={}),
            patch.object(pm, "get_historical_team_players", return_value={"opponent": {}}),
            patch.object(
                pm, "solve_missing_positions", side_effect=lambda league, team, *args, **kwargs: {1: player(team)}
            ) as solve,
            patch.object(pm.os, "makedirs"),
        ):
            count, notifications = pm.retry_unresolved_fixtures(
                {"L4": {"new": {"result": "1-0(3-0)"}}}
            )

        self.assertEqual(count, 1)
        self.assertEqual(len(notifications), 1)
        self.assertEqual(self.reviewed, original_review)
        self.assertEqual(solve.call_count, 2)
        self.assertEqual(fixture["individual_matches"][0]["player1"], "Reviewed")
        self.assertEqual(fixture["individual_matches"][0]["player2"], "Opponent")
        self.assertEqual(fixture["individual_matches"][0]["status"], "confirmed")

    def test_insufficient_player_data_remains_unresolved(self):
        with patch.object(pm, "get_historical_team_players", return_value={}):
            fixture = pm.reconstruct_fixture(self.update, {}, {}, {})
        match = fixture["individual_matches"][0]
        self.assertIsNone(match["player1"])
        self.assertIsNone(match["player2"])
        self.assertEqual(match["status"], "unresolved")

    def test_reviewed_fixture_is_not_overwritten_by_score_update(self):
        update = {**self.update, "match_id": "old"}
        with (
            patch.object(pm, "load_json", side_effect=[self.matches, {}]),
            patch.object(pm, "save_json"),
            patch.object(pm, "get_players", return_value={}),
            patch.object(pm, "save_roster_snapshot", return_value={}),
            patch.object(pm, "reconstruct_fixture") as reconstruct,
            patch.object(pm.os, "makedirs"),
        ):
            result = pm.process_result_updates([update])
        self.assertEqual(result, {})
        reconstruct.assert_not_called()
        self.assertIs(self.matches["L4"]["old"], self.reviewed)

    def test_audit_repair_recovers_missing_fixture_for_unreviewed_teams(self):
        self.reviewed["team_result"] = "1-0(3-0)"
        self.reviewed["individual_matches"] = [
            {
                "position": 1,
                "score": "3-0",
                "player1": "Reviewed",
                "player1_hks_no": "r",
                "player2": "Unreviewed",
                "player2_hks_no": "u",
                "status": "confirmed",
            }
        ]
        history = {
            "L4": {
                team: {"2026-10-01": {"players": {hks: {"name": team, "order": 1}}}}
                for team, hks in (("Reviewed", "r"), ("Unreviewed", "u"), ("Opponent", "o"))
            }
        }
        old_result = {
            "date": self.reviewed["date"],
            "team1": "Reviewed",
            "team2": "Unreviewed",
            "result": "1-0(3-0)",
        }
        new_result = {key: value for key, value in self.update.items() if key not in ("league", "match_id")}
        mismatches = [
            {
                "league": "L4",
                "team": team,
                "hks_no": hks,
                "name": team,
                "differences": [
                    ("Played", 0, 1),
                    ("Points", 0, points),
                    ("Won", 0, won),
                    ("Lost", 0, lost),
                ],
            }
            for team, hks, points, won, lost in (
                ("Unreviewed", "u", 27, 1, 0),
                ("Opponent", "o", 12, 0, 1),
            )
        ]
        with (
            patch.object(pm, "load_json", side_effect=[self.matches, history]),
            patch.object(pm, "get_players", return_value={}),
            patch.object(pm, "audit_player_statistics", side_effect=[(0, mismatches), (0, [])]),
            patch.object(pm, "save_json") as save,
            patch.object(pm.os, "makedirs"),
            patch.dict(pm.LEAGUES, {"L4": {"positions": 1}}),
        ):
            repairs = pm.repair_unresolved_from_audit(
                ("L4",), apply_changes=True, current_results={"L4": {"old": old_result, "new": new_result}}
            )

        self.assertEqual(len(repairs), 2)
        saved = save.call_args_list[0].args[1]
        self.assertEqual(saved["L4"]["old"]["lineup_review"], [1])
        match = saved["L4"]["new"]["individual_matches"][0]
        self.assertEqual((match["player1_hks_no"], match["player2_hks_no"]), ("u", "o"))
        self.assertEqual(match["status"], "confirmed")

    def test_player_export_includes_updated_roster_history(self):
        roster = {"Team": {"effective_date": "2026-11-01", "players": {"1": {"name": "Player", "order": 2}}}}
        history = {"L4": {"Team": {"2026-11-01": {"players": roster["Team"]["players"]}}}}
        with (
            patch.object(pm, "load_json", return_value={}),
            patch.object(pm, "get_players", return_value=roster),
            patch.object(pm, "save_roster_snapshot", return_value=history) as snapshot,
            patch.object(pm, "save_json") as save,
            patch.object(pm.os, "makedirs"),
        ):
            output = pm.save_players_for_website(("L4",))

        snapshot.assert_called_once_with("L4", roster)
        self.assertEqual(output["roster_history"], history)
        self.assertEqual(save.call_args.args, (pm.WEBSITE_PLAYERS_FILE, output))


if __name__ == "__main__":
    unittest.main()
