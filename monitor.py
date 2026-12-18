import json
import os
from datetime import datetime, timezone

import requests
from bs4 import BeautifulSoup
from dotenv import load_dotenv

from config import (
    ACTIVE_YEAR,
    LEAGUES,
    PLAYER_MATCHES_FILE,
    RESULTS_FILE,
    WEBSITE_MATCHES_FILE,
    WEBSITE_SCHEDULE_FILE,
    results_url,
)
from player_matches import (
    audit_and_reopen_corrections,
    audit_player_statistics,
    audit_lineup_order,
    repair_historical_lineups,
    fixture_has_unresolved,
    load_json,
    mark_fixture_notified,
    process_result_updates,
    repair_unresolved_from_audit,
    retry_unresolved_fixtures,
    save_players_for_website,
    save_json,
)

VALID_SCORES = {"3-0", "3-1", "3-2", "2-3", "1-3", "0-3", "CR", "WO"}

load_dotenv()

BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
BOT_COMMAND = os.getenv("BOT_COMMAND", "")


def run_audit_fix():
    # Verify the live result snapshot before making any historical repairs.
    stored = load_previous_results()
    live = {league: get_matches(results_url(league)) for league in LEAGUES}
    for league, fixtures in live.items():
        if not fixtures:
            message = f"⚠️ Audit repair aborted: no live fixtures for {league}."
            print(message)
            send_telegram_message(message)
            return
        live_completed = {fid: m["result"] for fid, m in fixtures.items() if m.get("result")}
        stored_completed = {fid: m["result"] for fid, m in stored.get(league, {}).items() if m.get("result")}
        if live_completed != stored_completed or any(
            not validate_team_result(league, result)[0] for result in live_completed.values()
        ):
            message = f"⚠️ Audit repair aborted: {league} results are invalid or out of sync. Run /audit and /checkscore first."
            print(message)
            send_telegram_message(message)
            return

    historical = repair_historical_lineups(tuple(LEAGUES), apply_changes=True, current_results=live)
    historical_lines = [
        f"{r['league']} | {r['team']}: {r['status']} ({len(r['changes'])} proposed changes)" for r in historical
    ]
    repairs = repair_unresolved_from_audit(
        tuple(LEAGUES),
        apply_changes=True,
        current_results=live,
    )

    if not repairs:
        message = "Audit repair complete\n\nNo uniquely repairable matches found."
        from player_matches import load_json

        if audit_lineup_order() or any(
            f.get("lineup_review") for fixtures in load_json(PLAYER_MATCHES_FILE).values() for f in fixtures.values()
        ):
            message += "\n⚠️ Historical lineup issues remain. Run /audit for details."

        if historical_lines:
            message += "\n\nHistorical solver:\n" + "\n".join(historical_lines)
        print(message)
        send_telegram_message(message)
        return

    lines = [
        "🔧 HK Squash audit repair",
        "",
        (f"Repairs made: " f"{len(repairs)}"),
    ]

    for repair in repairs:
        lines.extend(
            [
                "",
                (f"{repair['league']} " f"Position " f"{repair['position']}"),
                (f"{repair['side']}: " f"{repair['name']} " f"({repair['hks_no']})"),
            ]
        )

    if historical_lines:
        lines.extend(["", "Historical solver:", *historical_lines])
    message = "\n".join(lines)

    print(message)

    send_telegram_message(message)


def validate_team_result(
    league_name,
    team_result,
):
    expected = LEAGUES[league_name]["positions"]

    if not team_result:
        return False, "Missing result"

    start = team_result.find("(")
    end = team_result.rfind(")")

    if start == -1 or end == -1 or end <= start:
        return (
            False,
            "Invalid result format",
        )

    scores = [score.strip() for score in team_result[start + 1 : end].split(",")]

    if len(scores) != expected:
        return (
            False,
            f"Expected {expected} " f"rubbers but received " f"{len(scores)}",
        )

    if any(score not in VALID_SCORES for score in scores):
        return False, "Unknown or empty individual score"

    try:
        left, right = map(int, team_result[:start].strip().split("-"))
    except ValueError:
        return False, "Invalid team score"

    wins1 = sum(score.startswith("3-") for score in scores)
    wins2 = sum(score.endswith("-3") for score in scores)
    special = sum(score in {"CR", "WO"} for score in scores)
    if left < wins1 or right < wins2 or left + right != expected or left - wins1 + right - wins2 != special:
        return False, "Team score does not match individual scores"

    return True, None


def send_telegram_message(message):
    if not BOT_TOKEN or not CHAT_ID:
        print("Telegram credentials missing.")
        return False

    url = f"https://api.telegram.org/" f"bot{BOT_TOKEN}/sendMessage"

    response = requests.post(
        url,
        data={
            "chat_id": CHAT_ID,
            "text": message,
        },
        timeout=20,
    )

    response.raise_for_status()
    return True


def get_matches(url):
    response = requests.get(
        url,
        timeout=45,
    )
    response.raise_for_status()

    soup = BeautifulSoup(
        response.text,
        "html.parser",
    )

    matches = {}

    current_week = ""
    current_date = ""

    elements = soup.find_all(
        [
            "div",
            "h1",
            "h2",
            "h3",
            "h4",
            "h5",
        ]
    )

    for element in elements:
        text = element.get_text(
            " ",
            strip=True,
        )

        if text.lower().startswith("week ") and " - " in text:
            parts = text.split(
                " - ",
                1,
            )

            current_week = parts[0].strip()
            current_date = parts[1].strip()

            continue

        classes = element.get(
            "class",
            [],
        )

        if "results-schedules-list" not in classes:
            continue

        columns = element.find_all(
            "div",
            recursive=False,
        )

        if len(columns) != 6:
            continue

        team1 = columns[0].get_text(
            " ",
            strip=True,
        )

        team2 = columns[2].get_text(
            " ",
            strip=True,
        )

        venue = columns[3].get_text(
            " ",
            strip=True,
        )

        match_time = columns[4].get_text(
            " ",
            strip=True,
        )

        result = columns[5].get_text(
            " ",
            strip=True,
        )

        if team1.lower() == "team":
            continue

        if "[BYE]" in team1 or "[BYE]" in team2:
            continue

        match_id = f"{current_date}|" f"{team1}|" f"{team2}|" f"{venue}|" f"{match_time}"

        matches[match_id] = {
            "week": current_week,
            "date": current_date,
            "team1": team1,
            "team2": team2,
            "venue": venue,
            "time": match_time,
            "result": result,
        }

    return matches


def load_previous_results():
    if not os.path.exists(RESULTS_FILE):
        return {}

    with open(
        RESULTS_FILE,
        "r",
        encoding="utf-8",
    ) as file:
        return json.load(file)


def save_results(results):
    os.makedirs(os.path.dirname(RESULTS_FILE), exist_ok=True)
    with open(
        RESULTS_FILE,
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(
            results,
            file,
            indent=2,
            ensure_ascii=False,
        )


def save_website_schedule(results, checked_at):
    os.makedirs(os.path.dirname(WEBSITE_SCHEDULE_FILE), exist_ok=True)

    with open(WEBSITE_SCHEDULE_FILE, "w", encoding="utf-8") as file:
        json.dump(results, file, indent=2, ensure_ascii=False)

    if checked_at is not None and os.getenv("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as file:
            file.write(f"last_checked={checked_at.isoformat()}\n")


def publish_seasons():
    seasons_dir = os.path.join("docs", "seasons")
    required = ("player_matches.json", "schedule.json", "players.json")
    seasons = sorted(
        (
            name for name in os.listdir(seasons_dir)
            if os.path.isdir(os.path.join(seasons_dir, name))
            and all(os.path.isfile(os.path.join(seasons_dir, name, filename)) for filename in required)
        ),
        reverse=True,
    )
    if ACTIVE_YEAR not in seasons:
        print(f"Season {ACTIVE_YEAR} is not yet available on the website: published data is incomplete.")
    save_json(os.path.join("docs", "seasons.json"), {"current": ACTIVE_YEAR, "seasons": seasons})


def publish_player_data():
    if not os.path.exists(WEBSITE_MATCHES_FILE):
        save_json(WEBSITE_MATCHES_FILE, load_json(PLAYER_MATCHES_FILE))
    try:
        save_players_for_website(tuple(LEAGUES))
    except Exception as error:
        print("Player page update failed: " f"{error}")


def check_for_updates(
    old_results,
    new_results,
):
    updates = []

    for (
        league_name,
        matches,
    ) in new_results.items():

        old_league = old_results.get(
            league_name,
            {},
        )

        for (
            match_id,
            match,
        ) in matches.items():

            new_result = match["result"]

            old_match = old_league.get(match_id)

            if old_match is None:
                continue

            old_result = old_match.get(
                "result",
                "",
            )

            if new_result and new_result != old_result:
                valid, reason = validate_team_result(
                    league_name,
                    new_result,
                )

                if not valid:
                    print(
                        "⚠️ Invalid result ignored: "
                        f"{league_name} | "
                        f"{match['team1']} vs "
                        f"{match['team2']} | "
                        f"{reason}"
                    )

                    # Keep the previous
                    # known-good result.
                    match["result"] = old_result

                    continue

            if old_result == "" and new_result != "":
                updates.append(
                    {
                        "league": league_name,
                        "match_id": match_id,
                        **match,
                    }
                )

            elif old_result != "" and new_result != old_result:
                updates.append(
                    {
                        "league": league_name,
                        "match_id": match_id,
                        **match,
                        "old_result": old_result,
                    }
                )

    return updates


def build_check_summary(
    pending_counts,
    update_count=None,
):
    lines = [
        "✅ Score check complete",
        "",
    ]

    if update_count is not None:
        lines.extend(
            [
                ("New results found: " f"{update_count}"),
                "",
            ]
        )

    for (
        league_name,
        pending,
    ) in pending_counts.items():
        lines.append(f"Division " f"{league_name}: " f"{pending} " f"results pending")

    return lines


def add_individual_matches_to_message(
    message,
    fixture,
):
    if not fixture:
        return message

    individual_matches = fixture.get(
        "individual_matches",
        [],
    )

    if not individual_matches:
        return message

    message += "\n\nIndividual matches:"

    for match in individual_matches:
        position = match.get(
            "position",
            "?",
        )

        score = match.get(
            "score",
            "",
        )

        player1 = match.get("player1")

        player2 = match.get("player2")

        result_type = match.get("result_type")

        if result_type == "concession" or score in {"CR", "WO"}:

            if player1 and not player2:
                message += f"\n{position}. " f"{player1} vs " f"No opponent — " f"{score} (3-0)"

            elif player2 and not player1:
                message += f"\n{position}. " f"No opponent vs " f"{player2} — " f"{score} (0-3)"

            else:
                message += f"\n{position}. " f"Players unresolved — {score}"

            continue

        if player1 and player2:
            message += f"\n{position}. " f"{player1} vs " f"{player2} — " f"{score}"

        elif player1:
            message += f"\n{position}. " f"{player1} vs " f"Unresolved — " f"{score}"

        elif player2:
            message += f"\n{position}. " f"Unresolved vs " f"{player2} — " f"{score}"

        else:
            message += f"\n{position}. " f"Players unresolved — " f"{score}"

    return message


def run_audit():
    print("Fetching latest HK Squash " "results...")

    live_results = {}

    for league_name in (
        "L4",
        "D15B",
    ):
        url = results_url(league_name)

        matches = get_matches(url)

        live_results[league_name] = matches

        print(f"Division {league_name}: " f"{len(matches)} fixture(s)")

    stored_results = load_previous_results()
    if os.path.exists(PLAYER_MATCHES_FILE):
        with open(PLAYER_MATCHES_FILE, encoding="utf-8") as file:
            stored_player_matches = json.load(file)
    else:
        stored_player_matches = {}

    missing_fixtures = []
    stale_fixtures = []
    result_mismatches = []
    invalid_results = []

    for (
        league_name,
        live_matches,
    ) in live_results.items():

        stored_league = stored_results.get(
            league_name,
            {},
        )

        for (
            match_id,
            live_match,
        ) in live_matches.items():

            live_result = live_match.get("result", "")

            if not live_result:
                continue

            valid, reason = validate_team_result(
                league_name,
                live_result,
            )

            if not valid:
                invalid_results.append(
                    {
                        "league": league_name,
                        "match_id": match_id,
                        "team1": live_match["team1"],
                        "team2": live_match["team2"],
                        "result": live_result,
                        "reason": reason,
                    }
                )

                continue

            player_fixture = stored_player_matches.get(league_name, {}).get(match_id)
            if player_fixture is None:
                missing_fixtures.append((league_name, match_id, live_result))
            elif player_fixture.get("team_result") != live_result:
                stale_fixtures.append((league_name, match_id, live_result))

            stored_match = stored_league.get(match_id)

            if not stored_match:
                result_mismatches.append(
                    {
                        "league": league_name,
                        "team1": live_match["team1"],
                        "team2": live_match["team2"],
                        "live": live_result,
                        "stored": None,
                    }
                )

                continue

            stored_result = stored_match.get("result", "")

            if stored_result != live_result:
                result_mismatches.append(
                    {
                        "league": league_name,
                        "team1": live_match["team1"],
                        "team2": live_match["team2"],
                        "live": live_result,
                        "stored": stored_result,
                    }
                )

    checked, player_mismatches = audit_player_statistics(("L4", "D15B"))

    lines = [
        "🔎 HK Squash audit",
        "",
        "RESULT SYNC",
    ]

    if not invalid_results:
        lines.append("✅ No invalid results")
    else:
        lines.append(f"❌ {len(invalid_results)} " "invalid result(s)")

        for item in invalid_results:
            lines.extend(
                [
                    "",
                    (f"{item['league']} | " f"{item['team1']} vs " f"{item['team2']}"),
                    (f"Result: " f"{item['result']}"),
                    (f"Reason: " f"{item['reason']}"),
                ]
            )

    if not result_mismatches:
        lines.append("✅ Stored results match " "HK Squash")

    else:
        lines.append(f"⚠️ " f"{len(result_mismatches)} " "result mismatch(es)")

        for item in result_mismatches:
            lines.extend(
                [
                    "",
                    (f"{item['league']} | " f"{item['team1']} vs " f"{item['team2']}"),
                    ("HK Squash: " f"{item['live']}"),
                    ("Stored: " f"{item['stored']}"),
                ]
            )

    lines.extend(["", "PLAYER FIXTURE SYNC"])
    if not missing_fixtures and not stale_fixtures:
        lines.append("✅ Completed fixtures have matching player records")
    else:
        for label, fixtures in (("Missing", missing_fixtures), ("Outdated", stale_fixtures)):
            if fixtures:
                lines.append(f"⚠️ {label} player fixtures: {len(fixtures)}")
                for league, match_id, result in fixtures:
                    lines.append(f"{league} | {match_id} | {result}")

    lines.extend(["", "HISTORICAL LINEUP VALIDATION"])
    issues = audit_lineup_order(stored_player_matches)
    review = [
        (league, fid)
        for league, fixtures in stored_player_matches.items()
        for fid, fixture in fixtures.items()
        if fixture.get("lineup_review")
    ]
    unresolved = [
        (league, fid)
        for league, fixtures in stored_player_matches.items()
        for fid, fixture in fixtures.items()
        if fixture_has_unresolved(fixture)
    ]
    if not issues and not review and not unresolved:
        lines.append("✅ All stored lineups pass historical order checks")
    for issue in issues:
        order = ", ".join(map(str, issue["orders"]))
        lines.append(
            f"⚠️ {issue['kind']}: {issue['league']} | {issue['fixture']} | {issue['team']} | roster {issue.get('roster_date')} | order [{order}] | {issue['reason']}"
        )
    for league, fid in review:
        lines.append(f"⚠️ Manual lineup review required: {league} | {fid}")
    if unresolved:
        lines.append(f"⚠️ Fixtures with unresolved players: {len(unresolved)}")

    lines.extend(
        [
            "",
            "PLAYER STATISTICS",
            (f"Players checked: " f"{checked}"),
        ]
    )

    if not player_mismatches:
        lines.append("✅ No player " "statistic mismatches")

    else:
        lines.append(f"⚠️ " f"{len(player_mismatches)} " "player mismatch(es)")

        for item in player_mismatches:
            lines.extend(
                [
                    "",
                    (f"{item['league']} | " f"{item['team']}"),
                    (f"{item['name']} " f"({item['hks_no']})"),
                ]
            )

            for (
                field,
                reconstructed,
                published,
            ) in item["differences"]:
                lines.append(f"❌ {field}: " f"{reconstructed} / " f"{published}")

    message = "\n".join(lines)

    print(message)

    send_telegram_message(message)


def main():

    if BOT_COMMAND == "audit":
        print("Auditing HK Squash " "player statistics...\n")

        run_audit()
        return

    if BOT_COMMAND == "auditfix":
        print("Repairing uniquely " "identifiable matches...\n")

        run_audit_fix()
        return

    print("Checking HK Squash " "results...\n")

    previous_results = load_previous_results()

    current_results = {}
    pending_counts = {}
    valid_check = True

    for league_name in LEAGUES:
        url = results_url(league_name)

        print(f"Fetching Division " f"{league_name}...")

        matches = get_matches(url)
        if not matches:
            print(f"⚠️ No fixtures returned for {league_name}; last checked time will not be updated.")
            valid_check = False

        for match_id, match in matches.items():
            if not match.get("result"):
                continue
            valid, reason = validate_team_result(league_name, match["result"])
            if not valid:
                valid_check = False
                print(f"⚠️ Invalid result ignored: {league_name} | {match_id} | {reason}")
                old_result = previous_results.get(league_name, {}).get(match_id, {}).get("result", "")
                match["result"] = old_result if old_result and validate_team_result(league_name, old_result)[0] else ""

        current_results[league_name] = matches

        not_updated = sum(1 for match in matches.values() if match["result"] == "")

        pending_counts[league_name] = not_updated

        print(f"Division " f"{league_name}: " f"{len(matches)} matches, " f"{not_updated} results " f"not updated")

    checked_at = datetime.now(timezone.utc) if valid_check else None

    if not previous_results:
        print("\nNo previous " "results found.")

        print("Saving current results " "as baseline.")

        save_results(current_results)
        save_website_schedule(current_results, checked_at)
        if valid_check:
            publish_player_data()
            publish_seasons()

        if BOT_COMMAND == "checkscore":
            lines = build_check_summary(pending_counts)

            lines.extend(
                [
                    "",
                    ("Baseline created. " "No previous " "results to compare."),
                ]
            )

            send_telegram_message("\n".join(lines))

        return

    updates = check_for_updates(
        previous_results,
        current_results,
    )

    individual_results = {}

    if updates:
        try:
            individual_results = process_result_updates(updates)

        except Exception as error:
            print("Player match " "reconstruction failed: " f"{error}")

            individual_results = {}

    if updates:
        print("\n🚨 NEW RESULT " "UPDATES!\n")

        for update in updates:
            print(f"Division " f'{update["league"]}: ' f'{update["team1"]} vs ' f'{update["team2"]}')

            if "old_result" in update:
                print(f"Old: " f'{update["old_result"]}')

            print(f"New: " f'{update["result"]}')

            print()

            message = (
                "🚨 HK Squash result "
                "updated!\n\n"
                f"Division "
                f'{update["league"]}'
                "\n\n"
                f'{update["team1"]}'
                "\n"
                "vs\n"
                f'{update["team2"]}'
                "\n\n"
                f"Result: "
                f'{update["result"]}'
            )

            if "old_result" in update:
                message += "\nPrevious: " f'{update["old_result"]}'

            fixture = individual_results.get(
                (
                    update["league"],
                    update["match_id"],
                )
            )

            if fixture and not fixture_has_unresolved(fixture):
                message = add_individual_matches_to_message(
                    message,
                    fixture,
                )

                if send_telegram_message(message):
                    mark_fixture_notified(
                        update["league"],
                        update["match_id"],
                    )

                    print("Telegram " "notification sent: " f'{update["team1"]}' " vs " f'{update["team2"]}')

            else:
                print(
                    "Telegram notification "
                    "deferred: "
                    f'{update["team1"]}'
                    " vs "
                    f'{update["team2"]} '
                    "still has unresolved "
                    "players."
                )

        if BOT_COMMAND == "checkscore":
            lines = build_check_summary(
                pending_counts,
                update_count=len(updates),
            )

            send_telegram_message("\n".join(lines))

    else:
        print("\nNo new score updates.")

        if BOT_COMMAND == "checkscore":
            lines = build_check_summary(pending_counts)

            lines.extend(
                [
                    "",
                    ("No new results " "since the previous " "check."),
                ]
            )

            send_telegram_message("\n".join(lines))

    # Check whether previously confirmed player assignments
    # now disagree with the latest divisional ranking.
    try:
        correction_found = audit_and_reopen_corrections(current_results)

        if correction_found:
            print("\nHistorical player correction " "detected and reopened.")

    except Exception as error:
        print("Historical correction audit failed: " f"{error}")

    try:
        (
            retry_count,
            resolved_notifications,
        ) = retry_unresolved_fixtures(current_results)

    except Exception as error:
        print("Unresolved match retry " "failed: " f"{error}")

    publish_player_data()

    save_results(current_results)

    save_website_schedule(current_results, checked_at)
    if valid_check:
        publish_seasons()


if __name__ == "__main__":
    main()
