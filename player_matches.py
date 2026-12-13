import json


import os


import re


import requests


from bs4 import BeautifulSoup


from config import players_url, LEAGUES


from datetime import datetime

ROSTER_HISTORY_FILE = "roster_history.json"


RESULTS_FILE = "results.json"


PLAYER_MATCHES_FILE = "player_matches.json"


PLAYER_STATE_FILE = "player_state.json"


SPECIAL_RESULTS = {"CR", "WO"}

# Official HK Squash divisional ranking points


POINTS_TABLE = {
    1: {
        "3-0": 27,
        "3-1": 24,
        "3-2": 21,
        "2-3": 18,
        "1-3": 15,
        "0-3": 12,
    },
    2: {
        "3-0": 24,
        "3-1": 21,
        "3-2": 18,
        "2-3": 15,
        "1-3": 12,
        "0-3": 9,
    },
    3: {
        "3-0": 21,
        "3-1": 18,
        "3-2": 15,
        "2-3": 12,
        "1-3": 9,
        "0-3": 6,
    },
    4: {
        "3-0": 18,
        "3-1": 15,
        "3-2": 12,
        "2-3": 9,
        "1-3": 6,
        "0-3": 3,
    },
    5: {
        "3-0": 15,
        "3-1": 12,
        "3-2": 9,
        "2-3": 6,
        "1-3": 3,
        "0-3": 0,
    },
}


def audit_player_statistics(
    league_names=("L4", "D15B"),
    player_matches=None,
    published_by_league=None,
):
    player_matches = load_json(PLAYER_MATCHES_FILE) or {} if player_matches is None else player_matches

    mismatches = []
    checked = 0

    for league_name in league_names:

        published_teams = get_players(league_name) if published_by_league is None else published_by_league[league_name]

        reconstructed = {}

        fixtures = player_matches.get(
            league_name,
            {},
        )

        for fixture in fixtures.values():

            team1 = fixture.get("team1")
            team2 = fixture.get("team2")

            for match in fixture.get(
                "individual_matches",
                [],
            ):

                status = match.get("status")
                result_type = match.get("result_type")

                if status not in ("confirmed", "unresolved") and result_type != "concession":
                    continue

                position = match.get("position")

                score = match.get(
                    "effective_score",
                    match.get("score"),
                )

                if position not in POINTS_TABLE or not score:
                    continue

                player1_hks = match.get("player1_hks_no")

                if player1_hks:
                    player1_hks = str(player1_hks)

                    key = (
                        team1,
                        player1_hks,
                    )

                    reconstructed.setdefault(
                        key,
                        {
                            "name": match.get("player1"),
                            "played": 0,
                            "points": 0.0,
                            "won": 0,
                            "lost": 0,
                        },
                    )

                    if result_type == "concession":
                        if match.get("player1") and not match.get("player2"):
                            player1_score = "3-0"
                        elif match.get("player2") and not match.get("player1"):
                            player1_score = "0-3"
                        else:
                            player1_score = score
                    else:
                        player1_score = score

                    points = POINTS_TABLE[position].get(player1_score)

                    if points is not None:
                        item = reconstructed[key]

                        item["played"] += 1
                        item["points"] += points

                        left, right = map(
                            int,
                            player1_score.split("-"),
                        )

                        if left > right:
                            item["won"] += 1
                        else:
                            item["lost"] += 1

                player2_hks = match.get("player2_hks_no")

                if player2_hks:
                    player2_hks = str(player2_hks)

                    key = (
                        team2,
                        player2_hks,
                    )

                    reconstructed.setdefault(
                        key,
                        {
                            "name": match.get("player2"),
                            "played": 0,
                            "points": 0.0,
                            "won": 0,
                            "lost": 0,
                        },
                    )

                    if result_type == "concession":
                        if match.get("player2") and not match.get("player1"):
                            player2_score = "3-0"
                        elif match.get("player1") and not match.get("player2"):
                            player2_score = "0-3"
                        else:
                            player2_score = reverse_score(score)
                    else:
                        player2_score = reverse_score(score)

                    points = POINTS_TABLE[position].get(player2_score)

                    if points is not None:
                        item = reconstructed[key]

                        item["played"] += 1
                        item["points"] += points

                        left, right = map(
                            int,
                            player2_score.split("-"),
                        )

                        if left > right:
                            item["won"] += 1
                        else:
                            item["lost"] += 1

        for (
            team_name,
            team_data,
        ) in published_teams.items():

            for (
                hks_no,
                published,
            ) in team_data.get(
                "players",
                {},
            ).items():

                published_played = published.get("games_played")

                # Ignore players for whom the
                # ranking page gives no statistics.
                if published_played is None:
                    continue

                checked += 1

                calculated = reconstructed.get(
                    (
                        team_name,
                        str(hks_no),
                    ),
                    {
                        "name": published.get("name"),
                        "played": 0,
                        "points": 0.0,
                        "won": 0,
                        "lost": 0,
                    },
                )

                played = calculated["played"]

                points = calculated["points"]

                average = points / played if played else 0.0

                published_points = published.get(
                    "total_game_points",
                    0,
                )

                published_average = published.get(
                    "ranking_average",
                    0,
                )

                published_won = published.get(
                    "won",
                    0,
                )

                published_lost = published.get(
                    "lost",
                    0,
                )

                differences = []

                if played != published_played:
                    differences.append(
                        (
                            "Played",
                            played,
                            published_played,
                        )
                    )

                if abs(points - float(published_points or 0)) > 0.01:
                    differences.append(
                        (
                            "Points",
                            points,
                            published_points,
                        )
                    )

                if abs(average - float(published_average or 0)) > 0.01:
                    differences.append(
                        (
                            "Average",
                            round(
                                average,
                                2,
                            ),
                            published_average,
                        )
                    )

                if calculated["won"] != published_won:
                    differences.append(
                        (
                            "Won",
                            calculated["won"],
                            published_won,
                        )
                    )

                if calculated["lost"] != published_lost:
                    differences.append(
                        (
                            "Lost",
                            calculated["lost"],
                            published_lost,
                        )
                    )

                if differences:
                    mismatches.append(
                        {
                            "league": league_name,
                            "team": team_name,
                            "hks_no": str(hks_no),
                            "name": published.get("name") or calculated["name"],
                            "differences": differences,
                        }
                    )

    return checked, mismatches


def get_audit_delta(mismatch):
    differences = {
        field: (
            reconstructed,
            published,
        )
        for (
            field,
            reconstructed,
            published,
        ) in mismatch["differences"]
    }

    def delta(field):
        values = differences.get(field)

        if not values:
            return 0

        reconstructed, published = values

        return published - reconstructed

    return {
        "played": delta("Played"),
        "points": delta("Points"),
        "won": delta("Won"),
        "lost": delta("Lost"),
    }


def expected_player_delta(
    position,
    score,
):
    points = POINTS_TABLE[position].get(score)

    if points is None:
        return None

    left, right = map(
        int,
        score.split("-"),
    )

    return {
        "played": 1,
        "points": points,
        "won": 1 if left > right else 0,
        "lost": 1 if left < right else 0,
    }


def audit_delta_matches(
    mismatch,
    expected,
):
    if expected is None:
        return False
    actual = get_audit_delta(mismatch)

    return (
        actual["played"] == expected["played"]
        and abs(actual["points"] - expected["points"]) <= 0.01
        and actual["won"] == expected["won"]
        and actual["lost"] == expected["lost"]
    )


def audit_lineup_order(player_matches=None, roster_history=None, league_names=("L4", "D15B")):
    """Check every named player, including CR/WO winners, against the historical roster."""
    if player_matches is None:
        player_matches = load_json(PLAYER_MATCHES_FILE)
    if roster_history is None:
        roster_history = load_json(ROSTER_HISTORY_FILE)
    issues = []
    for league in league_names:
        for fid, fixture in player_matches.get(league, {}).items():
            date = normalise_date(fixture.get("date"))
            for side in (1, 2):
                team = fixture.get(f"team{side}")
                named = [
                    m
                    for m in fixture.get("individual_matches", [])
                    if m.get(f"player{side}") or m.get(f"player{side}_hks_no")
                ]
                if not named:
                    continue
                snapshots = roster_history.get(league, {}).get(team, {})
                dates = [d for d in snapshots if date and d <= date]
                roster = snapshots[max(dates)].get("players", {}) if dates else {}
                seq = []
                unknown = []
                for match in sorted(named, key=lambda m: m["position"]):
                    hks = match.get(f"player{side}_hks_no")
                    name = match.get(f"player{side}")
                    registered = roster.get(str(hks)) if hks else None
                    if registered is None and not hks and name:
                        candidates = [(h, p) for h, p in roster.items() if p.get("name") == name]
                        if len(candidates) == 1:
                            hks, registered = candidates[0]
                    if registered is None or not isinstance(registered.get("order"), int):
                        unknown.append(f"P{match['position']} {name or hks}")
                        continue
                    seq.append((match["position"], registered["order"], str(hks)))
                order = [x[1] for x in seq]
                ids = [x[2] for x in seq]
                base = {
                    "league": league,
                    "fixture": fid,
                    "team": team,
                    "side": side,
                    "orders": order,
                    "roster_date": max(dates) if dates else None,
                }
                if any(a >= b for a, b in zip(order, order[1:])) or len(ids) != len(set(ids)):
                    issues.append(
                        {
                            **base,
                            "kind": "violation",
                            "reason": "Named players are not in strictly ascending registered order",
                        }
                    )
                if unknown:
                    issues.append(
                        {
                            **base,
                            "kind": "unverified",
                            "reason": "Historical roster/order unavailable for " + ", ".join(unknown),
                        }
                    )
    return issues


def reopen_invalid_lineups(league_names=("L4", "D15B"), apply_changes=False):
    """Explicit, reversible quarantine; never guess a replacement for an invalid lineup."""
    data = load_json(PLAYER_MATCHES_FILE)
    issues = [i for i in audit_lineup_order(data, league_names=league_names) if i["kind"] == "violation"]
    if not apply_changes or not issues:
        return issues
    # Backup all original files before changing anything; exclusive creation avoids overwriting a backup.
    from shutil import copy2
    from tempfile import mkdtemp

    backup = mkdtemp(prefix="lineup-review-backup-", dir=".")
    for path in (PLAYER_MATCHES_FILE, PLAYER_STATE_FILE, "docs/player_matches.json"):
        if os.path.exists(path):
            copy2(path, os.path.join(backup, path.replace("/", "_")))
    for issue in issues:
        fixture = data[issue["league"]][issue["fixture"]]
        side = issue["side"]
        review = fixture.setdefault("lineup_review", [])
        if side not in review:
            review.append(side)
        for match in fixture.get("individual_matches", []):
            if match.get(f"player{side}") or match.get(f"player{side}_hks_no"):
                match[f"player{side}"] = None
                match.pop(f"player{side}_hks_no", None)
                match["status"] = "unresolved"
    save_json(PLAYER_MATCHES_FILE, data)
    os.makedirs("docs", exist_ok=True)
    save_json("docs/player_matches.json", data)
    save_json(PLAYER_STATE_FILE, rebuild_player_state_from_matches(data))
    print(f"Original files backed up in {backup}")
    return issues


def solve_historical_team(league, team, results, history, published, node_limit=500000):
    """Exact season-wide search. No existing assignments are assumed correct.

    Return status and a unique mapping of fixture IDs to named slots, if proven.
    Stop after two solutions or a search limit; neither permits automatic repair.
    """
    from itertools import combinations

    targets = {}
    for h, p in published.get(team, {}).get("players", {}).items():
        vals = [p.get(k) for k in ("games_played", "total_game_points", "won", "lost")]
        if any(v is None for v in vals):
            return "incomplete ranking data", None
        g, pts, w, l = vals
        if any(float(v) != int(v) or v < 0 for v in vals) or g != w + l:
            return "invalid ranking data", None
        targets[str(h)] = (int(g), int(pts), int(w), int(l))
    if not targets:
        return "no published players", None
    options = []
    nodes = 0
    for fid, match in results.items():
        if team not in (match.get("team1"), match.get("team2")) or not match.get("result"):
            continue
        side = 1 if match["team1"] == team else 2
        a, b = resolve_cr_scores(match["result"])
        if len(a) != LEAGUES[league]["positions"] or len(b) != len(a):
            return "ambiguous or invalid official score: " + fid, None
        date = normalise_date(match.get("date"))
        snapshots = history.get(league, {}).get(team, {})
        dates = [d for d in snapshots if date and d <= date]
        if not dates:
            return "missing historical roster: " + fid, None
        effective = max(dates)
        roster = snapshots[effective].get("players", {})
        if not roster or any(str(h) not in targets or not isinstance(p.get("order"), int) for h, p in roster.items()):
            return "incomplete historical roster/ranking coverage: " + fid, None
        eligible = sorted(((str(h), p) for h, p in roster.items() if targets[str(h)][0]), key=lambda x: x[1]["order"])
        scores = a if side == 1 else b
        slots = [(i, "3-0" if s in SPECIAL_RESULTS else s) for i, s in enumerate(scores, 1) if s is not None]
        candidates = []
        for lineup in combinations(eligible, len(slots)):
            nodes += 1
            if nodes > node_limit:
                return "search limit reached", None
            orders = [p["order"] for _, p in lineup]
            if any(x >= y for x, y in zip(orders, orders[1:])):
                continue
            entries = []
            for (pos, score), (h, p) in zip(slots, lineup):
                v = (1, POINTS_TABLE[pos][score], int(score.startswith("3-")), int(score.endswith("-3")))
                if any(x > y for x, y in zip(v, targets[h])):
                    break
                entries.append((pos, h, p["name"], v))
            else:
                candidates.append(entries)
        if not candidates:
            return "no eligible lineup: " + fid, None
        options.append((fid, side, effective, candidates))
    if not options:
        return "no completed fixtures", None
    # Aggregate totals must agree before searching.
    if sum(v[0] for v in targets.values()) != sum(len(o[3][0]) for o in options):
        return "published appearance count conflicts with official scores", None
    options.sort(key=lambda o: len(o[3]))
    remaining = dict(targets)
    solutions = []
    exhausted = False

    def search(i, chosen):
        nonlocal nodes, exhausted
        nodes += 1
        if nodes > node_limit:
            exhausted = True
            return
        if len(solutions) >= 2 or exhausted:
            return
        if any(v[0] > len(options) - i for v in remaining.values()):
            return
        if i == len(options):
            if all(not any(v) for v in remaining.values()):
                solutions.append(dict(chosen))
            return
        fid, side, effective, candidates = options[i]
        for entries in candidates:
            if exhausted or len(solutions) >= 2:
                return
            if any(any(x > y for x, y in zip(v, remaining[h])) for _, h, _, v in entries):
                continue
            for _, h, _, v in entries:
                remaining[h] = tuple(y - x for x, y in zip(v, remaining[h]))
            chosen[fid] = (side, effective, entries)
            search(i + 1, chosen)
            del chosen[fid]
            for _, h, _, v in entries:
                remaining[h] = tuple(y + x for x, y in zip(v, remaining[h]))

    search(0, {})
    if exhausted:
        return "search limit reached", None
    if len(solutions) != 1:
        return ("multiple valid reconstructions" if solutions else "no valid reconstruction"), None
    return "unique", solutions[0]


def repair_historical_lineups(league_names=("L4", "D15B"), apply_changes=False, current_results=None):
    """Reconsider all fixtures of quarantined or order-invalid teams only."""
    from copy import deepcopy

    original = load_json(PLAYER_MATCHES_FILE)
    results = load_json(RESULTS_FILE) if current_results is None else current_results
    history = load_json(ROSTER_HISTORY_FILE)
    targets = {
        (i["league"], i["team"])
        for i in audit_lineup_order(original, history, league_names)
        if i["kind"] == "violation"
    }
    for league in league_names:
        for f in original.get(league, {}).values():
            for side in f.get("lineup_review", []):
                targets.add((league, f[f"team{side}"]))
    reports = []
    working = deepcopy(original)
    snapshots = {}
    for league, team in sorted(targets):
        if league not in snapshots:
            snapshots[league] = get_players(league)
        status, solution = solve_historical_team(league, team, results.get(league, {}), history, snapshots[league])
        report = {"league": league, "team": team, "status": status, "changes": []}
        reports.append(report)
        if status != "unique":
            continue
        trial = deepcopy(working)
        fixtures = trial.get(league, {})
        # Never invent missing opposing records or change official scores.
        if any(
            fid not in fixtures or fixtures[fid].get("team_result") != results[league][fid]["result"]
            for fid in solution
        ) or any(team in (f.get("team1"), f.get("team2")) and fid not in solution for fid, f in fixtures.items()):
            report["status"] = "fixture records missing or out of sync"
            continue
        valid = True
        for fid, (side, effective, entries) in solution.items():
            f = fixtures[fid]
            a, b = resolve_cr_scores(f["team_result"])
            scores = a if side == 1 else b
            matches = f.get("individual_matches", [])
            if (
                len(matches) != len(a)
                or {m.get("position") for m in matches} != set(range(1, len(a) + 1))
                or any(m.get("score") != (a[m["position"] - 1] or b[m["position"] - 1]) for m in matches)
            ):
                valid = False
                break
            assignments = {pos: (h, name) for pos, h, name, _ in entries}
            for m in matches:
                pos = m["position"]
                key = f"player{side}"
                hk = key + "_hks_no"
                old = m.get(hk)
                h, name = assignments.get(pos, (None, None))
                if old != h:
                    report["changes"].append(
                        {
                            "fixture": fid,
                            "position": pos,
                            "side": key,
                            "old_hks_no": old,
                            "hks_no": h,
                            "name": name,
                            "roster_date": effective,
                        }
                    )
                m[key] = name
                if h is None:
                    m.pop(hk, None)
                else:
                    m[hk] = h
                m["status"] = (
                    "confirmed"
                    if all(bool(m.get(f"player{s}_hks_no")) == (ss[pos - 1] is not None) for s, ss in ((1, a), (2, b)))
                    else "unresolved"
                )
            review = [s for s in f.get("lineup_review", []) if s != side]
            if review:
                f["lineup_review"] = review
            else:
                f.pop("lineup_review", None)
        if not valid or any(i["team"] == team for i in audit_lineup_order(trial, history, (league,))):
            report["status"] = "validation failed"
            report["changes"] = []
            continue
        _, bad = audit_player_statistics((league,), trial, {league: snapshots[league]})
        if any(m["team"] == team for m in bad):
            report["status"] = "statistics validation failed"
            report["changes"] = []
            continue
        working = trial
    if apply_changes and working != original:
        from shutil import copy2
        from tempfile import mkdtemp

        backup = mkdtemp(prefix="historical-solver-backup-", dir=".")
        for path in (PLAYER_MATCHES_FILE, PLAYER_STATE_FILE, "docs/player_matches.json"):
            if os.path.exists(path):
                copy2(path, os.path.join(backup, path.replace("/", "_")))
        save_json(PLAYER_MATCHES_FILE, working)
        os.makedirs("docs", exist_ok=True)
        save_json("docs/player_matches.json", working)
        save_json(PLAYER_STATE_FILE, rebuild_player_state_from_matches(working))
        print("Original files backed up in " + backup)
    return reports


def repair_unresolved_from_audit(league_names=("L4", "D15B"), apply_changes=False, current_results=None):
    """Conservative repair: exact deltas, historical eligibility, unique assignment.

    Only repair teams whose missing appearances can all be explained by one
    additional appearance per player. Multiple appearances and ambiguous
    assignments are deliberately left for review. Never overwrite known IDs.
    """
    from copy import deepcopy

    original = load_json(PLAYER_MATCHES_FILE) or {}
    working = deepcopy(original)
    results = load_json(RESULTS_FILE) if current_results is None else current_results
    history = load_json(ROSTER_HISTORY_FILE)
    published = {league: get_players(league) for league in league_names}
    _, mismatches = audit_player_statistics(league_names, original, published)
    repairs = []
    for league in league_names:
        fixtures = working.setdefault(league, {})
        source = results.get(league, {})
        new_ids = set()
        blocked = {i["team"] for i in audit_lineup_order(original, history, (league,))}
        for fixture in fixtures.values():
            if fixture.get("lineup_review"):
                blocked.update((fixture.get("team1"), fixture.get("team2")))
        slots_by_team = {}
        for fid, live in source.items():
            result = live.get("result")
            if not result:
                continue
            teams = (live["team1"], live["team2"])
            a, b = resolve_cr_scores(result)
            if len(a) != LEAGUES[league]["positions"] or len(b) != len(a):
                blocked.update(teams)
                continue
            if fid not in fixtures:
                matches = []
                for pos, (x, y) in enumerate(zip(a, b), 1):
                    raw = x or y
                    special = raw in SPECIAL_RESULTS
                    record = {"position": pos, "score": raw, "player1": None, "player2": None, "status": "unresolved"}
                    if special:
                        record.update(result_type="concession", effective_score="3-0")
                    matches.append(record)
                fixtures[fid] = {
                    "week": live.get("week", ""),
                    "date": live.get("date"),
                    "team1": teams[0],
                    "team2": teams[1],
                    "team_result": result,
                    "individual_matches": matches,
                    "notification_sent": False,
                }
                new_ids.add(fid)
            fixture = fixtures[fid]
            matches = fixture.get("individual_matches", [])
            if (
                fixture.get("team_result") != result
                or len(matches) != len(a)
                or {m.get("position") for m in matches} != set(range(1, len(a) + 1))
            ):
                blocked.update(teams)
                continue
            if any(m.get("score") != (a[m["position"] - 1] or b[m["position"] - 1]) for m in matches):
                blocked.update(teams)
                continue
            for side, scores in enumerate((a, b), 1):
                team = teams[side - 1]
                for m in matches:
                    score = scores[m["position"] - 1]
                    if score is None:
                        if m.get(f"player{side}_hks_no"):
                            blocked.add(team)
                        continue
                    if not m.get(f"player{side}_hks_no"):
                        slots_by_team.setdefault(team, []).append((fid, m, side, score, fixture))
        # A historical fixture absent from the source makes the deficit unreliable.
        for fid, fixture in fixtures.items():
            if fid not in source or not source[fid].get("result"):
                blocked.update((fixture.get("team1"), fixture.get("team2")))
        league_repairs = []
        for team, slots in slots_by_team.items():
            if team in blocked:
                continue
            deltas = [m for m in mismatches if m["league"] == league and m["team"] == team]
            if len(deltas) != len(slots) or any(get_audit_delta(m)["played"] != 1 for m in deltas):
                continue
            options = []
            rosters = {}
            for fid, match, side, score, fixture in slots:
                roster = get_historical_team_players(league, team, fixture.get("date"), published[league], history)
                if roster is None:
                    break
                rosters[fid] = roster
                key = f"player{side}_hks_no"
                pos = match["position"]
                fixed = [(m["position"], str(m[key])) for m in fixture["individual_matches"] if m.get(key)]
                if any(h not in roster for _, h in fixed):
                    break
                expected = expected_player_delta(pos, "3-0" if score in SPECIAL_RESULTS else score)
                candidates = []
                for candidate in deltas:
                    h = candidate["hks_no"]
                    if h not in roster or not audit_delta_matches(candidate, expected):
                        continue
                    order = roster[h]["order"]
                    if any(
                        h == old
                        or (p < pos and roster[old]["order"] >= order)
                        or (p > pos and roster[old]["order"] <= order)
                        for p, old in fixed
                    ):
                        continue
                    candidates.append(candidate)
                options.append(candidates)
            if len(options) != len(slots) or not all(options):
                continue
            solutions = []

            def search(i, chosen, used):
                if len(solutions) > 1:
                    return
                if i == len(slots):
                    solutions.append(chosen[:])
                    return
                fid, match, side, _, _ = slots[i]
                pos = match["position"]
                for c in options[i]:
                    h = c["hks_no"]
                    if h in used:
                        continue
                    order = rosters[fid][h]["order"]
                    if any(
                        slots[j][0] == fid
                        and (
                            (slots[j][1]["position"] < pos and rosters[fid][old["hks_no"]]["order"] >= order)
                            or (slots[j][1]["position"] > pos and rosters[fid][old["hks_no"]]["order"] <= order)
                        )
                        for j, old in enumerate(chosen)
                    ):
                        continue
                    search(i + 1, chosen + [c], used | {h})

            search(0, [], set())
            if len(solutions) != 1:
                continue
            for (fid, match, side, _, _), c in zip(slots, solutions[0]):
                match[f"player{side}"] = c["name"]
                match[f"player{side}_hks_no"] = c["hks_no"]
                league_repairs.append(
                    {
                        "league": league,
                        "fixture": fid,
                        "position": match["position"],
                        "side": f"player{side}",
                        "name": c["name"],
                        "hks_no": c["hks_no"],
                    }
                )
        for fid, fixture in list(fixtures.items()):
            for m in fixture.get("individual_matches", []):
                if m.get("status") == "unresolved" and (
                    bool(m.get("player1_hks_no")) + bool(m.get("player2_hks_no"))
                    == (1 if m.get("result_type") == "concession" else 2)
                ):
                    m["status"] = "confirmed"
            if fid in new_ids and fixture_has_unresolved(fixture):
                del fixtures[fid]
        repairs.extend(r for r in league_repairs if r["fixture"] in fixtures)
    # Validate against the same ranking snapshot: no new or worsened discrepancies.
    _, after = audit_player_statistics(league_names, working, published)
    before_map = {(m["league"], m["team"], m["hks_no"]): get_audit_delta(m) for m in mismatches}
    for m in after:
        key = (m["league"], m["team"], m["hks_no"])
        delta = get_audit_delta(m)
        if key not in before_map or any(abs(v) > abs(before_map[key][k]) + 0.01 for k, v in delta.items()):
            print("Audit repair aborted: proposed changes worsen ranking discrepancies.")
            return []
    before_issues = {
        (i["league"], i["fixture"], i["side"], i["kind"]) for i in audit_lineup_order(original, history, league_names)
    }
    after_issues = {
        (i["league"], i["fixture"], i["side"], i["kind"]) for i in audit_lineup_order(working, history, league_names)
    }
    if after_issues - before_issues:
        print("Audit repair aborted: proposed changes introduce a lineup-order issue.")
        return []
    if apply_changes and repairs:
        save_json(PLAYER_MATCHES_FILE, working)
        os.makedirs("docs", exist_ok=True)
        save_json("docs/player_matches.json", working)
        save_json(PLAYER_STATE_FILE, rebuild_player_state_from_matches(working))
    return repairs


def load_json(path):

    if not os.path.exists(path):

        return {}

    with open(
        path,
        "r",
        encoding="utf-8",
    ) as file:

        return json.load(file)


def save_json(path, data):

    with open(
        path,
        "w",
        encoding="utf-8",
    ) as file:

        json.dump(
            data,
            file,
            indent=2,
            ensure_ascii=False,
        )


def normalise_date(date_text):

    if not date_text:

        return None

    for fmt in (
        "%d/%m/%Y",
        "%Y-%m-%d",
    ):

        try:

            return datetime.strptime(
                date_text.strip(),
                fmt,
            ).strftime("%Y-%m-%d")

        except ValueError:

            pass

    return None


def find_effective_date(tokens):
    """

    Find an effective date in a section of

    HK Squash player-page text.



    HK Squash normally uses YYYY-MM-DD,

    but DD/MM/YYYY is also accepted.

    """

    date_pattern = r"(\d{4}-\d{1,2}-\d{1,2}" r"|\d{1,2}/\d{1,2}/\d{4})"

    for index, token in enumerate(tokens):

        text = token.strip()

        match = re.search(
            r"effective\s\*date\s\*:?\s\*" + date_pattern,
            text,
            flags=re.IGNORECASE,
        )

        if match:

            return normalise_date(match.group(1))

        if "effective date" in text.lower() and index + 1 < len(tokens):

            match = re.search(
                date_pattern,
                tokens[index + 1],
            )

            if match:

                return normalise_date(match.group(1))

    return None


def get_ranking_url(league_name):
    """Return the divisional ranking URL for a configured league."""
    return players_url(league_name).replace(
        "/players/",
        "/ranking/",
        1,
    )


def get_division_ranking(league_name, known_teams=None):
    """
    Fetch published divisional-ranking statistics.

    Each HK Squash ranking row is rendered as a
    ``div.ranking-content-list`` containing seven columns:

        position, player name, team, average points,
        total game points, games played, won, lost

    The position column may be blank. The ranking page does not publish
    HKS membership numbers, so rows are keyed by team name + exact player
    name and merged back into the roster returned by ``get_players()``.
    """
    response = requests.get(
        get_ranking_url(league_name),
        timeout=45,
    )
    response.raise_for_status()

    soup = BeautifulSoup(
        response.text,
        "html.parser",
    )

    known_teams = set(known_teams or [])
    ranking = {}

    for row in soup.select("div.ranking-content-list"):
        columns = row.find_all("div", recursive=False)

        # Normal player rows contain exactly 8 columns.  The NO DATA row
        # contains only one and is intentionally ignored.
        if len(columns) != 8:
            continue

        values = [column.get_text(" ", strip=True) for column in columns]

        position_text = values[0]
        player_name = values[1]
        team_name = values[2]
        average_text = values[3]
        total_points_text = values[4]
        games_text = values[5]
        won_text = values[6]
        lost_text = values[7]

        if not player_name or not team_name:
            continue

        if known_teams and team_name not in known_teams:
            continue

        try:
            games_played = int(games_text or 0)
            won = int(won_text or 0)
            lost = int(lost_text or 0)
        except ValueError:
            continue

        try:
            overall_rank = int(position_text) if position_text else None
        except ValueError:
            overall_rank = None

        # HK Squash leaves average/total blank for players with 0 games.
        try:
            average = float(average_text) if average_text else None
            total_game_points = float(total_points_text) if total_points_text else 0.0
        except ValueError:
            continue

        if games_played < 0 or won < 0 or lost < 0:
            continue

        if won + lost != games_played:
            continue

        ranking.setdefault(team_name, {})[player_name] = {
            "overall_rank": overall_rank,
            "average": average,
            "total_game_points": total_game_points,
            "games_played": games_played,
            "won": won,
            "lost": lost,
        }

    return ranking


def get_players(league_name):

    response = requests.get(
        players_url(league_name),
        timeout=45,
    )

    response.raise_for_status()

    soup = BeautifulSoup(
        response.text,
        "html.parser",
    )

    tokens = list(soup.stripped_strings)

    teams = {}

    i = 0

    while i < len(tokens):

        if tokens[i].lower() != "team name:":

            i += 1

            continue

        if i + 1 >= len(tokens):

            break

        team_name = tokens[i + 1]

        i += 2

        header_start = i

        # Find Points header while preserving

        # metadata between Team Name and Points.

        while i < len(tokens) and tokens[i].lower() != "points" and tokens[i].lower() != "team name:":

            i += 1

        header_tokens = tokens[header_start:i]

        effective_date = find_effective_date(header_tokens)

        teams[team_name] = {
            "effective_date": effective_date,
            "players": {},
        }

        if i >= len(tokens) or tokens[i].lower() == "team name:":

            continue

        i += 1

        # Parse player rows

        while i < len(tokens) and tokens[i].lower() != "team name:":

            if not tokens[i].isdigit():

                i += 1

                continue

            order = int(tokens[i])

            if i + 3 >= len(tokens):

                break

            hks_no = tokens[i + 1]

            player_name = tokens[i + 2]

            ranking = tokens[i + 3]

            if not hks_no.isdigit():

                i += 1

                continue

            if not player_name or player_name.isdigit():

                i += 1

                continue

            # None = no points value shown / has not played

            # 0.0 = explicit 0.00 shown / played and earned zero points

            points = None

            next_index = i + 4

            if next_index < len(tokens):

                possible_points = tokens[next_index]

                if re.fullmatch(
                    r"-?\d+\.\d+",
                    possible_points,
                ):

                    points = float(possible_points)

                    next_index += 1

            teams[team_name]["players"][hks_no] = {
                "order": order,
                "name": player_name,
                "ranking": ranking,
                "points": points,
            }

            i = next_index

    # Merge the divisional ranking page into the roster.
    # This gives us games played / total points / W-L evidence,
    # while the roster page remains the source of HKS number and order.
    try:
        ranking_stats = get_division_ranking(
            league_name,
            known_teams=teams.keys(),
        )
    except Exception as error:
        print("Division ranking fetch failed for " f"{league_name}: {error}. " "Falling back to roster averages only.")
        ranking_stats = {}

    for team_name, team_data in teams.items():
        team_ranking = ranking_stats.get(team_name, {})

        for player in team_data.get("players", {}).values():
            published = team_ranking.get(player["name"])

            if not published:
                continue

            player["overall_rank"] = published["overall_rank"]
            player["ranking_average"] = published["average"]
            player["total_game_points"] = published["total_game_points"]
            player["games_played"] = published["games_played"]
            player["won"] = published["won"]
            player["lost"] = published["lost"]

    merged_count = sum(
        1
        for team_data in teams.values()
        for player in team_data.get("players", {}).values()
        if player.get("games_played") is not None
    )
    print(f"Division {league_name}: merged ranking stats for " f"{merged_count} player(s).")

    return teams


def save_players_for_website(
    league_names=("L4", "D15B"),
):
    output = {
        "divisions": {},
    }

    for league_name in league_names:
        league_players = get_players(league_name)

        division_output = {
            "teams": {},
        }

        for (
            team_name,
            team_data,
        ) in league_players.items():

            players_output = []

            players = sorted(
                team_data.get(
                    "players",
                    {},
                ).items(),
                key=lambda item: item[1]["order"],
            )

            for hks_no, player in players:
                players_output.append(
                    {
                        "order": player.get("order"),
                        "hks_no": str(hks_no),
                        "name": player.get("name"),
                        "ranking": player.get("ranking"),
                        "points": player.get("points"),
                        "overall_rank": player.get("overall_rank"),
                        "games_played": player.get(
                            "games_played",
                            0,
                        ),
                        "won": player.get(
                            "won",
                            0,
                        ),
                        "lost": player.get(
                            "lost",
                            0,
                        ),
                        "total_game_points": player.get(
                            "total_game_points",
                            0,
                        ),
                    }
                )

            division_output["teams"][team_name] = {
                "effective_date": team_data.get("effective_date"),
                "players": players_output,
            }

        output["divisions"][league_name] = division_output

    os.makedirs(
        "docs",
        exist_ok=True,
    )

    save_json(
        "docs/players.json",
        output,
    )

    print("Saved player data for " + ", ".join(league_names) + " to docs/players.json.")

    return output


def save_roster_snapshot(
    league_name,
    league_players,
):

    history = load_json(ROSTER_HISTORY_FILE)

    history.setdefault(
        league_name,
        {},
    )

    changed = False

    for (
        team_name,
        team_data,
    ) in league_players.items():

        effective_date = team_data.get("effective_date")

        if not effective_date:

            print("No effective date found for " f"{team_name}; " "roster snapshot skipped.")

            continue

        history[league_name].setdefault(
            team_name,
            {},
        )

        players = {}

        for (
            hks_no,
            player,
        ) in team_data.get(
            "players",
            {},
        ).items():

            # Snapshot membership/order only.

            # Points remain live data.

            players[str(hks_no)] = {
                "name": player["name"],
                "order": player["order"],
                "ranking": player.get("ranking"),
            }

        existing = history[league_name][team_name].get(effective_date)

        snapshot = {
            "players": players,
        }

        if existing != snapshot:

            history[league_name][team_name][effective_date] = snapshot

            changed = True

            print("Saved roster snapshot: " f"{league_name} / " f"{team_name} / " f"{effective_date}")

    if changed:

        save_json(
            ROSTER_HISTORY_FILE,
            history,
        )

    return history


def get_historical_team_players(
    league_name,
    team_name,
    match_date,
    live_league_players,
    roster_history,
):
    """



    Use the latest roster whose effective date



    is <= the match date.







    Historical roster supplies:



      - membership



      - registered order







    Live page supplies:



      - current points / average



    """

    match_date_normalised = normalise_date(match_date)

    if not match_date_normalised:

        return None

    snapshots = roster_history.get(league_name, {}).get(team_name, {})

    valid_dates = [effective_date for effective_date in snapshots if effective_date <= match_date_normalised]

    if not valid_dates:

        print("No historical roster for " f"{team_name} on " f"{match_date}.")

        return None

    effective_date = max(valid_dates)

    snapshot = snapshots[effective_date]

    live_team = live_league_players.get(team_name, {})

    live_players = live_team.get("players", {})

    historical_players = {}

    for (
        hks_no,
        historical,
    ) in snapshot.get(
        "players",
        {},
    ).items():

        live = live_players.get(str(hks_no))

        historical_players[str(hks_no)] = {
            "name": historical["name"],
            "order": historical["order"],
            "ranking": historical.get("ranking"),
            # Latest live values from HK Squash.
            # Membership/order come from the historical snapshot,
            # but ranking statistics must remain live so the retry
            # resolver can detect who actually played.
            "points": (live.get("points") if live else None),
            "ranking_average": (live.get("ranking_average") if live else None),
            "total_game_points": (live.get("total_game_points") if live else None),
            "games_played": (live.get("games_played") if live else None),
            "won": (live.get("won") if live else None),
            "lost": (live.get("lost") if live else None),
        }

    print("Using roster " f"{effective_date} for " f"{team_name} " f"(match {match_date})")

    return historical_players


def extract_individual_scores(result):

    if "(" not in result or ")" not in result:

        return []

    inside = result.split(
        "(",
        1,
    )[1].rsplit(
        ")",
        1,
    )[0]

    return [score.strip() for score in inside.split(",")]


def reverse_score(score):

    if not score:

        return None

    if score in SPECIAL_RESULTS:

        return None

    if "-" not in score:

        return score

    left, right = score.split(
        "-",
        1,
    )

    return f"{right}-{left}"


def resolve_cr_scores(result):
    """Split CR/WO scores; refuse ambiguous special-result directions."""
    scores = extract_individual_scores(result)
    if not scores or any(x not in POINTS_TABLE[1] and x not in SPECIAL_RESULTS for x in scores):
        return [], []
    try:
        a, b = map(int, result.split("(", 1)[0].strip().split("-"))
    except (TypeError, ValueError):
        return [], []
    a -= sum(x.startswith("3-") for x in scores)
    b -= sum(x.endswith("-3") for x in scores)
    if min(a, b) < 0 or a + b != sum(x in SPECIAL_RESULTS for x in scores) or (a and b):
        return [], []
    return (
        [x if x not in SPECIAL_RESULTS or a else None for x in scores],
        [reverse_score(x) if x not in SPECIAL_RESULTS else x if b else None for x in scores],
    )


def expected_average(
    old_average,
    matches_played,
    match_points,
):

    total_before = old_average * matches_played

    return (total_before + match_points) / (matches_played + 1)


def build_candidates_for_position(
    league_name,
    team_name,
    position,
    score,
    players,
    state,
):
    """
    Return players compatible with this position/result.

    The roster-page average is still the mathematical compatibility
    check.  Divisional-ranking statistics add stronger participation
    evidence: an increase in games played is the strongest signal, and
    the corresponding total-game-points / W-L changes can corroborate it.
    """
    if score is None:
        return []

    effective_score = "3-0" if score in SPECIAL_RESULTS else score

    if position not in POINTS_TABLE or effective_score not in POINTS_TABLE[position]:
        return []

    match_points = POINTS_TABLE[position][effective_score]
    team_state = state.get(league_name, {}).get(team_name, {})
    candidates = []

    for hks_no, player in players.items():
        observed_points = player.get("points")

        if observed_points is None:
            continue

        observed_average = float(observed_points)
        old_player = team_state.get(str(hks_no), {})
        old_average = float(old_player.get("average", 0))
        matches_played = int(old_player.get("matches_played", 0))

        calculated_average = expected_average(
            old_average,
            matches_played,
            match_points,
        )

        if abs(observed_average - calculated_average) >= 0.011:
            continue

        ranking_evidence = 0

        published_games = player.get("games_played")
        previous_published_games = int(
            old_player.get("published_games_played")
            if old_player.get("published_games_played") is not None
            else matches_played
        )

        games_delta = None
        if published_games is not None:
            published_games = int(published_games)
            games_delta = published_games - previous_published_games

            # Exact +1 is direct evidence that this player appeared in
            # one newly published fixture since our previous known state.
            if games_delta == 1:
                ranking_evidence += 100

        published_total = player.get("total_game_points")
        previous_total = old_player.get("total_game_points")

        if previous_total is None and matches_played > 0:
            # Backward-compatible estimate for state files created before
            # total-game-points were stored.  Use a slightly wider tolerance
            # because the published average is rounded to two decimals.
            previous_total = old_average * matches_played

        points_delta = None
        if published_total is not None and previous_total is not None:
            published_total = float(published_total)
            previous_total = float(previous_total)
            points_delta = published_total - previous_total

            if games_delta == 1 and abs(points_delta - match_points) < 0.06:
                ranking_evidence += 25

        published_won = player.get("won")
        published_lost = player.get("lost")
        previous_won = old_player.get("won")
        previous_lost = old_player.get("lost")

        if (
            games_delta == 1
            and published_won is not None
            and published_lost is not None
            and previous_won is not None
            and previous_lost is not None
        ):
            left, right = [int(value) for value in effective_score.split("-", 1)]
            expected_win_delta = 1 if left > right else 0
            expected_loss_delta = 1 if left < right else 0

            if (
                int(published_won) - int(previous_won) == expected_win_delta
                and int(published_lost) - int(previous_lost) == expected_loss_delta
            ):
                ranking_evidence += 10

        # Existing average-change signal remains as a small fallback.
        if matches_played == 0:
            ranking_evidence += 2
        elif abs(observed_average - old_average) >= 0.011:
            ranking_evidence += 2

        candidates.append(
            {
                "hks_no": str(hks_no),
                "name": player["name"],
                "order": player["order"],
                "average": observed_average,
                "match_points": match_points,
                "matches_played_before": matches_played,
                "ranking_evidence": ranking_evidence,
                "published_games_played": published_games,
                "total_game_points": published_total,
                "won": published_won,
                "lost": published_lost,
            }
        )

    return candidates


def solve_team_lineup(
    league_name,
    team_name,
    scores,
    players,
    state,
):
    """











    Find all valid ascending-order lineups.







    Important rule:







    registered player order must remain ascending.







    Example:







    valid:







        order 1 -> position 1







        order 3 -> position 2







        order 5 -> position 3











    invalid:







        order 3 -> position 1







        order 2 -> position 2







    If multiple complete lineups are possible,







    a position is confirmed only when every valid







    lineup contains the same player there.







    """

    playable_positions = []

    candidates_by_position = {}

    for position, score in enumerate(
        scores,
        start=1,
    ):

        # None means this team had no opponent/player

        # at this position, e.g. losing side of CR.

        if score is None:

            continue

        candidates = build_candidates_for_position(
            league_name,
            team_name,
            position,
            score,
            players,
            state,
        )

        playable_positions.append(position)

        candidates_by_position[position] = candidates

    solutions = []

    def backtrack(
        index,
        chosen,
        used_hks,
        last_order,
    ):

        if index == len(playable_positions):

            solutions.append(chosen.copy())

            return

        position = playable_positions[index]

        candidates = candidates_by_position.get(
            position,
            [],
        )

        for player in candidates:

            if player["hks_no"] in used_hks:

                continue

            # Hard rule:

            # player registered order must increase

            # as playing position increases.

            if player["order"] <= last_order:

                continue

            chosen[position] = player

            used_hks.add(player["hks_no"])

            backtrack(
                index + 1,
                chosen,
                used_hks,
                player["order"],
            )

            used_hks.remove(player["hks_no"])

            del chosen[position]

    backtrack(
        0,
        {},
        set(),
        -1,
    )

    if not solutions:

        return {}

    # Only one possible full lineup:

    # everything is confirmed.

    if len(solutions) == 1:

        return solutions[0]

    # Multiple mathematically valid lineups may remain.  Prefer lineups
    # with the strongest divisional-ranking participation evidence.
    best_evidence = max(
        sum(player.get("ranking_evidence", 0) for player in solution.values()) for solution in solutions
    )

    if best_evidence > 0:
        solutions = [
            solution
            for solution in solutions
            if sum(player.get("ranking_evidence", 0) for player in solution.values()) == best_evidence
        ]

        if len(solutions) == 1:
            return solutions[0]

    # Confirm only positions where every best solution agrees.
    confirmed = {}

    for position in playable_positions:

        players_for_position = []

        for solution in solutions:

            player = solution.get(position)

            if player:

                players_for_position.append(player)

        if not players_for_position:

            continue

        # Every valid lineup must contain

        # a player at this position.

        if len(players_for_position) != len(solutions):

            continue

        hks_numbers = {player["hks_no"] for player in players_for_position}

        # Same exact player across

        # every possible lineup.

        if len(hks_numbers) == 1:

            confirmed[position] = players_for_position[0]

    return confirmed


def update_player_state(
    state,
    league_name,
    team_name,
    player,
):

    state.setdefault(
        league_name,
        {},
    )

    state[league_name].setdefault(
        team_name,
        {},
    )

    state[league_name][team_name][player["hks_no"]] = {
        "name": player["name"],
        "average": player["average"],
        "matches_played": player["matches_played_before"] + 1,
        "published_games_played": player.get(
            "published_games_played",
            player["matches_played_before"] + 1,
        ),
        "total_game_points": player.get("total_game_points"),
        "won": player.get("won"),
        "lost": player.get("lost"),
    }


def reconstruct_fixture(
    update,
    league_players,
    state,
    roster_history,
):

    league_name = update["league"]

    team1 = update["team1"]

    team2 = update["team2"]

    scores1, scores2 = resolve_cr_scores(update["result"])

    if not scores1 or not scores2:

        return None

    match_date = update.get("date")

    team1_players = get_historical_team_players(
        league_name,
        team1,
        match_date,
        league_players,
        roster_history,
    )

    team2_players = get_historical_team_players(
        league_name,
        team2,
        match_date,
        league_players,
        roster_history,
    )

    if team1_players is None:

        return None

    if team2_players is None:

        return None

    lineup1 = solve_team_lineup(
        league_name,
        team1,
        scores1,
        team1_players,
        state,
    )

    lineup2 = solve_team_lineup(
        league_name,
        team2,
        scores2,
        team2_players,
        state,
    )

    individual_matches = []

    for position, score1 in enumerate(
        scores1,
        start=1,
    ):

        score2 = scores2[position - 1]

        player1 = lineup1.get(position) if lineup1 else None

        player2 = lineup2.get(position) if lineup2 else None

        # --------------------

        # CR / CONCESSION

        # --------------------

        if score1 in SPECIAL_RESULTS or score2 in SPECIAL_RESULTS:

            team1_won_cr = score1 in SPECIAL_RESULTS

            record = {
                "position": position,
                "score": score1 if team1_won_cr else score2,
                "effective_score": "3-0",
                "result_type": "concession",
            }

            if team1_won_cr:

                record["player1"] = player1["name"] if player1 else None

                if player1:

                    record["player1_hks_no"] = player1["hks_no"]

                record["player2"] = None

            else:

                record["player1"] = None

                record["player2"] = player2["name"] if player2 else None

                if player2:

                    record["player2_hks_no"] = player2["hks_no"]

            if record.get("player1") or record.get("player2"):

                record["status"] = "confirmed"

            else:

                record["status"] = "unresolved"

            individual_matches.append(record)

            continue

        # --------------------

        # NORMAL MATCH

        # --------------------

        if player1 is not None and player2 is not None:

            individual_matches.append(
                {
                    "position": position,
                    "player1": player1["name"],
                    "player1_hks_no": player1["hks_no"],
                    "player2": player2["name"],
                    "player2_hks_no": player2["hks_no"],
                    "score": score1,
                    "status": "confirmed",
                }
            )

        else:

            record = {
                "position": position,
                "player1": (player1["name"] if player1 else None),
                "player2": (player2["name"] if player2 else None),
                "score": score1,
                "status": "unresolved",
            }

            if player1:

                record["player1_hks_no"] = player1["hks_no"]

            if player2:

                record["player2_hks_no"] = player2["hks_no"]

            individual_matches.append(record)

    # Update state only for players that were actually confirmed.

    if lineup1:

        for player in lineup1.values():

            update_player_state(
                state,
                league_name,
                team1,
                player,
            )

    if lineup2:

        for player in lineup2.values():

            update_player_state(
                state,
                league_name,
                team2,
                player,
            )

    return {
        "week": update.get(
            "week",
            "",
        ),
        "date": update.get(
            "date",
            "",
        ),
        "team1": team1,
        "team2": team2,
        "team_result": update["result"],
        "individual_matches": individual_matches,
        "notification_sent": False,
    }


def fixture_has_unresolved(
    fixture,
):

    for match in fixture.get(
        "individual_matches",
        [],
    ):

        if match.get("status") == "unresolved":

            return True

        if match.get("result_type") == "concession" and not match.get("player1") and not match.get("player2"):

            return True

    return False


def mark_fixture_notified(
    league_name,
    match_id,
):

    player_matches = load_json(PLAYER_MATCHES_FILE)

    fixture = player_matches.get(league_name, {}).get(match_id)

    if fixture is None:

        return

    fixture["notification_sent"] = True

    save_json(
        PLAYER_MATCHES_FILE,
        player_matches,
    )

    os.makedirs(
        "docs",
        exist_ok=True,
    )

    save_json(
        "docs/player_matches.json",
        player_matches,
    )


def find_registered_player(
    players,
    player_name=None,
    hks_no=None,
):

    if hks_no:

        player = players.get(str(hks_no))

        if player:

            return {
                "hks_no": str(hks_no),
                **player,
            }

    if not player_name:

        return None

    matches = []

    for member_id, player in players.items():

        if player.get("name") == player_name:

            matches.append(
                {
                    "hks_no": str(member_id),
                    **player,
                }
            )

    if len(matches) == 1:

        return matches[0]

    return None


def solve_missing_positions(
    league_name,
    team_name,
    scores,
    players,
    state,
    individual_matches,
    side,
):
    """



    Retry only previously unresolved player slots.







    Existing identified players are fixed.







    Missing positions are allowed to remain unresolved.



    Among all valid possibilities, prefer solutions that



    resolve the maximum number of positions.







    A position is confirmed only when every best solution



    identifies the same player at that position.



    """

    player_key = "player1" if side == 1 else "player2"

    hks_key = "player1_hks_no" if side == 1 else "player2_hks_no"

    fixed = {}

    used_hks = set()

    # Existing known players are fixed.

    for match in individual_matches:

        position = match["position"]

        player_name = match.get(player_key)

        hks_no = match.get(hks_key)

        if not player_name:

            continue

        registered = find_registered_player(
            players,
            player_name=player_name,
            hks_no=hks_no,
        )

        # Current roster may have changed.

        # In that case we cannot safely infer

        # playing-order constraints.

        if registered is None:

            return {}

        fixed[position] = registered

        used_hks.add(registered["hks_no"])

    # Existing named players must themselves obey the same hard rule.
    fixed_order = [player["order"] for _, player in sorted(fixed.items())]
    if any(a >= b for a, b in zip(fixed_order, fixed_order[1:])):
        return {}
    if len(used_hks) != len(fixed):
        return {}

    missing_positions = []

    candidates_by_position = {}

    for match in individual_matches:

        if match.get("status") != "unresolved":

            continue

        position = match["position"]

        # This side of the match is already known.

        if match.get(player_key):

            continue

        score = scores[position - 1]

        if score is None:

            continue

        candidates = build_candidates_for_position(
            league_name,
            team_name,
            position,
            score,
            players,
            state,
        )

        # Already-used players cannot appear again.

        candidates = [player for player in candidates if player["hks_no"] not in used_hks]

        filtered = []

        for player in candidates:

            order = player["order"]

            valid = True

            # Must fit around all already-known

            # positions.

            for (
                fixed_position,
                fixed_player,
            ) in fixed.items():

                fixed_order = fixed_player["order"]

                if fixed_position < position and fixed_order >= order:

                    valid = False

                    break

                if fixed_position > position and fixed_order <= order:

                    valid = False

                    break

            if valid:

                filtered.append(player)

        missing_positions.append(position)

        candidates_by_position[position] = filtered

    if not missing_positions:

        return {}

    # Candidate objects already contain a position-aware ranking_evidence
    # score.  It strongly rewards a +1 published games-played change, then
    # corroborates that with total points and W-L changes.  If ranking data
    # is unavailable, the small average-change fallback still works.

    best_solutions = []

    best_score = (-1, -1)

    def record_solution(chosen):

        nonlocal best_score

        nonlocal best_solutions

        resolved_count = len(chosen)

        evidence_score = sum(player.get("ranking_evidence", 0) for player in chosen.values())

        score = (
            resolved_count,
            evidence_score,
        )

        if score > best_score:

            best_score = score

            best_solutions = [chosen.copy()]

        elif score == best_score:

            best_solutions.append(chosen.copy())

    def backtrack(
        index,
        chosen,
        used,
    ):

        if index == len(missing_positions):

            record_solution(chosen)

            return

        position = missing_positions[index]

        # ---------------------------------

        # OPTION 1:

        # Leave this position unresolved.

        # ---------------------------------

        backtrack(
            index + 1,
            chosen,
            used,
        )

        # ---------------------------------

        # OPTION 2:

        # Try each possible player.

        # ---------------------------------

        for player in candidates_by_position[position]:

            hks_no = player["hks_no"]

            order = player["order"]

            if hks_no in used:

                continue

            valid = True

            # Check against previously chosen

            # unresolved positions.

            for (
                chosen_position,
                chosen_player,
            ) in chosen.items():

                chosen_order = chosen_player["order"]

                if chosen_position < position and chosen_order >= order:

                    valid = False

                    break

                if chosen_position > position and chosen_order <= order:

                    valid = False

                    break

            if not valid:

                continue

            chosen[position] = player

            used.add(hks_no)

            backtrack(
                index + 1,
                chosen,
                used,
            )

            used.remove(hks_no)

            del chosen[position]

    backtrack(
        0,
        {},
        set(used_hks),
    )

    if not best_solutions or best_score[0] <= 0:

        return {}

    confirmed = {}

    for position in missing_positions:

        players_for_position = [solution.get(position) for solution in best_solutions]

        # Some equally-good solution leaves this

        # position unresolved -> not safe to confirm.

        if any(player is None for player in players_for_position):

            continue

        hks_numbers = {player["hks_no"] for player in players_for_position}

        # Every best solution agrees.

        if len(hks_numbers) == 1:

            confirmed[position] = players_for_position[0]

    return confirmed


def retry_unresolved_fixtures(
    current_results,
):

    player_matches = load_json(PLAYER_MATCHES_FILE)

    state = load_json(PLAYER_STATE_FILE)

    roster_history = load_json(ROSTER_HISTORY_FILE)

    unresolved = []
    blocked = {(i["league"], i["team"]) for i in audit_lineup_order(player_matches, roster_history)}
    for league_name, fixtures in player_matches.items():
        for fixture in fixtures.values():
            if fixture.get("lineup_review"):
                blocked.update((league_name, fixture.get(f"team{side}")) for side in (1, 2))

    for league_name, fixtures in player_matches.items():

        for match_id, fixture in fixtures.items():

            if fixture.get("lineup_review") or any(
                (league_name, fixture.get(f"team{side}")) in blocked for side in (1, 2)
            ):
                continue

            if not fixture_has_unresolved(fixture):

                continue

            source_match = current_results.get(league_name, {}).get(match_id)

            if not source_match or not source_match.get("result"):

                continue

            unresolved.append(
                (
                    league_name,
                    match_id,
                    fixture,
                    source_match,
                )
            )

    if not unresolved:

        return 0, []

    leagues_needed = {item[0] for item in unresolved}

    league_players = {}

    for league_name in leagues_needed:

        print(f"Retrying unresolved " f"Division {league_name} " f"player matches...")

        league_players[league_name] = get_players(league_name)

        # Persist the currently published roster using its

        # effective date. This snapshot is used only for

        # membership/order; current points remain live.

        roster_history = save_roster_snapshot(
            league_name,
            league_players[league_name],
        )

    improved_count = 0

    resolved_for_notification = []

    for (
        league_name,
        match_id,
        fixture,
        source_match,
    ) in unresolved:

        live_players = league_players[league_name]

        team1 = fixture["team1"]

        team2 = fixture["team2"]

        match_date = fixture.get("date") or source_match.get("date")

        team1_players = get_historical_team_players(
            league_name,
            team1,
            match_date,
            live_players,
            roster_history,
        )

        team2_players = get_historical_team_players(
            league_name,
            team2,
            match_date,
            live_players,
            roster_history,
        )

        # If no roster effective on/before the match date

        # is available, do not fall back to today's order.

        if team1_players is None or team2_players is None:

            continue

        scores1, scores2 = resolve_cr_scores(source_match["result"])

        if not scores1 or not scores2:

            continue

        matches = fixture.get(
            "individual_matches",
            [],
        )

        resolved1 = solve_missing_positions(
            league_name,
            team1,
            scores1,
            team1_players,
            state,
            matches,
            side=1,
        )

        resolved2 = solve_missing_positions(
            league_name,
            team2,
            scores2,
            team2_players,
            state,
            matches,
            side=2,
        )

        fixture_improved = False

        for match in matches:

            position = match["position"]

            if not match.get("player1") and position in resolved1:

                player = resolved1[position]

                match["player1"] = player["name"]

                match["player1_hks_no"] = player["hks_no"]

                update_player_state(
                    state,
                    league_name,
                    team1,
                    player,
                )

                fixture_improved = True

            if not match.get("player2") and position in resolved2:

                player = resolved2[position]

                match["player2"] = player["name"]

                match["player2_hks_no"] = player["hks_no"]

                update_player_state(
                    state,
                    league_name,
                    team2,
                    player,
                )

                fixture_improved = True

            if match.get("result_type") == "concession" and (match.get("player1") or match.get("player2")):

                match["status"] = "confirmed"

            elif match.get("status") == "unresolved" and match.get("player1") and match.get("player2"):

                match["status"] = "confirmed"

        if fixture_improved:

            improved_count += 1

            print("Improved unresolved fixture: " f"{fixture['team1']} vs " f"{fixture['team2']}")

            if not fixture_has_unresolved(fixture) and not fixture.get(
                "notification_sent",
                False,
            ):

                resolved_for_notification.append(
                    {
                        "league": league_name,
                        "match_id": match_id,
                        "fixture": fixture,
                    }
                )

    if improved_count:

        save_json(
            PLAYER_MATCHES_FILE,
            player_matches,
        )

        os.makedirs(
            "docs",
            exist_ok=True,
        )

        save_json(
            "docs/player_matches.json",
            player_matches,
        )

        save_json(
            PLAYER_STATE_FILE,
            state,
        )

    return (
        improved_count,
        resolved_for_notification,
    )


def process_result_updates(
    updates,
):

    if not updates:

        return {}

    player_matches = load_json(PLAYER_MATCHES_FILE)

    state = load_json(PLAYER_STATE_FILE)

    leagues_needed = {update["league"] for update in updates}

    league_players = {}

    for league_name in leagues_needed:

        print(f"Fetching Division " f"{league_name} " f"player data...")

        league_players[league_name] = get_players(league_name)

        roster_history = save_roster_snapshot(
            league_name,
            league_players[league_name],
        )

    reconstructed = {}
    blocked = {(i["league"], i["team"]) for i in audit_lineup_order(player_matches, roster_history)}
    for league, fixtures in player_matches.items():
        for existing in fixtures.values():
            if existing.get("lineup_review"):
                blocked.update((league, existing.get(f"team{side}")) for side in (1, 2))

    for update in updates:

        league_name = update["league"]

        if any((league_name, update.get(f"team{side}")) in blocked for side in (1, 2)):
            print("Skipping fixture pending manual lineup review: " + update["match_id"])
            continue

        fixture = reconstruct_fixture(
            update,
            league_players[league_name],
            state,
            roster_history,
        )

        if fixture is None:

            continue

        match_id = update["match_id"]

        player_matches.setdefault(
            league_name,
            {},
        )

        player_matches[league_name][match_id] = fixture

        reconstructed[
            (
                league_name,
                match_id,
            )
        ] = fixture

    save_json(
        PLAYER_MATCHES_FILE,
        player_matches,
    )

    os.makedirs(
        "docs",
        exist_ok=True,
    )

    save_json(
        "docs/player_matches.json",
        player_matches,
    )

    save_json(
        PLAYER_STATE_FILE,
        state,
    )

    return reconstructed


def bootstrap_week_1():

    if os.path.exists(PLAYER_STATE_FILE):

        print("player_state.json " "already exists.")

        print("Bootstrap cancelled " "to avoid duplicating " "player history.")

        return

    results = load_json(RESULTS_FILE)

    updates = []

    for (
        league_name,
        matches,
    ) in results.items():

        for (
            match_id,
            match,
        ) in matches.items():

            if not match.get("result"):

                continue

            updates.append(
                {
                    "league": league_name,
                    "match_id": match_id,
                    **match,
                }
            )

    if not updates:

        print("No completed fixtures found.")

        return

    print(f"Reconstructing " f"{len(updates)} " f"completed fixtures...")

    reconstructed = process_result_updates(updates)

    print(f"Saved " f"{len(reconstructed)} " f"fixture records.")


def rebuild_player_state_from_matches(player_matches):
    """Rebuild exact historical baselines, including known sides of partial rubbers."""
    state = {}
    for league, fixtures in player_matches.items():
        for fixture in fixtures.values():
            for match in fixture.get("individual_matches", []):
                pos = match.get("position")
                if pos not in POINTS_TABLE:
                    continue
                special = match.get("result_type") == "concession"
                for side in (1, 2):
                    hks = match.get(f"player{side}_hks_no")
                    if not hks:
                        continue
                    if special:
                        if match.get(f"player{3-side}_hks_no"):
                            continue
                        score = "3-0"
                    else:
                        score = match.get("score")
                        if side == 2:
                            score = reverse_score(score)
                    points = POINTS_TABLE[pos].get(score)
                    if points is None:
                        continue
                    item = (
                        state.setdefault(league, {})
                        .setdefault(fixture[f"team{side}"], {})
                        .setdefault(
                            str(hks),
                            {
                                "name": match.get(f"player{side}"),
                                "average": 0.0,
                                "matches_played": 0,
                                "published_games_played": 0,
                                "total_game_points": 0.0,
                                "won": 0,
                                "lost": 0,
                            },
                        )
                    )
                    item["matches_played"] += 1
                    item["published_games_played"] = item["matches_played"]
                    item["total_game_points"] += points
                    item["average"] = item["total_game_points"] / item["matches_played"]
                    item["won" if score.startswith("3-") else "lost"] += 1
    return state


def rebuild_and_save_player_state():
    player_matches = load_json(PLAYER_MATCHES_FILE)

    state = rebuild_player_state_from_matches(player_matches)

    save_json(
        PLAYER_STATE_FILE,
        state,
    )

    print("Rebuilt player_state.json " "from player match history.")

    return state


def reopen_match_position(
    fixture,
    position,
    side,
):
    for match in fixture.get(
        "individual_matches",
        [],
    ):
        if match.get("position") != position:
            continue

        if side == 1:
            match["player1"] = None
            match.pop(
                "player1_hks_no",
                None,
            )

        else:
            match["player2"] = None
            match.pop(
                "player2_hks_no",
                None,
            )

        match["status"] = "unresolved"

        return True

    return False


def find_ranking_inconsistencies(
    league_name,
    player_matches,
    league_players,
):
    """
    Compare our reconstructed history with the
    current HK Squash divisional ranking.

    Return players whose reconstructed number of
    matches / total points differs from published
    values.
    """

    rebuilt = rebuild_player_state_from_matches({league_name: player_matches.get(league_name, {})})

    differences = []

    for team_name, team_data in league_players.items():
        reconstructed_team = rebuilt.get(league_name, {}).get(team_name, {})

        for hks_no, player in team_data.get(
            "players",
            {},
        ).items():
            published_games = player.get("games_played")

            published_total = player.get("total_game_points")

            if published_games is None:
                continue

            reconstructed = reconstructed_team.get(
                str(hks_no),
                {},
            )

            reconstructed_games = int(
                reconstructed.get(
                    "matches_played",
                    0,
                )
            )

            reconstructed_average = float(
                reconstructed.get(
                    "average",
                    0,
                )
            )

            reconstructed_total = reconstructed_average * reconstructed_games

            games_delta = int(published_games) - reconstructed_games

            points_delta = None

            if published_total is not None:
                points_delta = float(published_total) - reconstructed_total

            if games_delta != 0 or (points_delta is not None and abs(points_delta) >= 0.06):
                differences.append(
                    {
                        "team": team_name,
                        "hks_no": str(hks_no),
                        "name": player["name"],
                        "published_games": int(published_games),
                        "reconstructed_games": reconstructed_games,
                        "games_delta": games_delta,
                        "published_total": published_total,
                        "reconstructed_total": reconstructed_total,
                        "points_delta": points_delta,
                    }
                )

    return differences


def audit_and_reopen_corrections(
    current_results,
):
    player_matches = load_json(PLAYER_MATCHES_FILE)

    changed = False

    for league_name in player_matches:
        invalid_teams = {i["team"] for i in audit_lineup_order(player_matches, league_names=(league_name,))}
        for fixture in player_matches[league_name].values():
            if fixture.get("lineup_review"):
                invalid_teams.update((fixture.get("team1"), fixture.get("team2")))
        league_players = get_players(league_name)

        differences = find_ranking_inconsistencies(
            league_name,
            player_matches,
            league_players,
        )

        if not differences:
            continue

        negative = [item for item in differences if item["games_delta"] == -1]

        positive = [item for item in differences if item["games_delta"] == 1]

        for old_player in negative:
            for new_player in positive:
                if old_player["team"] in invalid_teams or old_player["team"] != new_player["team"]:
                    continue

                for (
                    match_id,
                    fixture,
                ) in player_matches[league_name].items():

                    team1 = fixture.get("team1")
                    team2 = fixture.get("team2")

                    for match in fixture.get(
                        "individual_matches",
                        [],
                    ):
                        position = match.get("position")

                        if position not in POINTS_TABLE:
                            continue

                        side = None
                        score = None

                        if team1 == old_player["team"] and match.get("player1_hks_no") == old_player["hks_no"]:
                            side = 1
                            score = match.get("score")

                        elif team2 == old_player["team"] and match.get("player2_hks_no") == old_player["hks_no"]:
                            side = 2

                            if match.get("result_type") == "concession":
                                score = match.get("score")
                            else:
                                score = reverse_score(match.get("score"))

                        if side is None or not score:
                            continue

                        effective_score = "3-0" if score in SPECIAL_RESULTS else score

                        if effective_score not in POINTS_TABLE[position]:
                            continue

                        expected_points = POINTS_TABLE[position][effective_score]

                        new_points_delta = new_player.get("points_delta")

                        old_points_delta = old_player.get("points_delta")

                        if new_points_delta is None or old_points_delta is None:
                            continue

                        if abs(new_points_delta - expected_points) >= 0.06:
                            continue

                        if abs(old_points_delta + expected_points) >= 0.06:
                            continue

                        if reopen_match_position(
                            fixture,
                            position,
                            side,
                        ):
                            print(
                                "Reopened historical "
                                "player assignment: "
                                f"{old_player['name']} "
                                "→ "
                                f"{new_player['name']} "
                                f"({fixture['team1']} "
                                "vs "
                                f"{fixture['team2']}, "
                                f"position {position})"
                            )

                            changed = True
                            break

                    if changed:
                        break

                if changed:
                    break

            if changed:
                break

        if changed:
            break

    if not changed:
        return False

    save_json(
        PLAYER_MATCHES_FILE,
        player_matches,
    )

    os.makedirs(
        "docs",
        exist_ok=True,
    )

    save_json(
        "docs/player_matches.json",
        player_matches,
    )

    rebuild_and_save_player_state()

    return True


if __name__ == "__main__":

    bootstrap_week_1()
