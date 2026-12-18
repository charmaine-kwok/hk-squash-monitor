import os


ACTIVE_YEAR = "2026-2027"
DATA_DIR = os.path.join("data", ACTIVE_YEAR)
WEBSITE_DIR = os.path.join("docs", "seasons", ACTIVE_YEAR)
RESULTS_FILE = os.path.join(DATA_DIR, "results.json")
PLAYER_MATCHES_FILE = os.path.join(DATA_DIR, "player_matches.json")
PLAYER_STATE_FILE = os.path.join(DATA_DIR, "player_state.json")
ROSTER_HISTORY_FILE = os.path.join(DATA_DIR, "roster_history.json")
WEBSITE_MATCHES_FILE = os.path.join(WEBSITE_DIR, "player_matches.json")
WEBSITE_SCHEDULE_FILE = os.path.join(WEBSITE_DIR, "schedule.json")
WEBSITE_PLAYERS_FILE = os.path.join(WEBSITE_DIR, "players.json")

LEAGUES = {
    "D15B": {
        "id": "D00549",
        "year": ACTIVE_YEAR,
        "season": "Squash",
        "pages_id": 25,
        "positions": 5,
    },
    "L4": {
        "id": "D00542",
        "year": ACTIVE_YEAR,
        "season": "Squash",
        "pages_id": 25,
        "positions": 4,
    },
}

BASE_URL = "https://www.hksquash.org.hk/public/leagues"


def results_url(league_name):
    config = LEAGUES[league_name]

    return (
        f"{BASE_URL}/results_schedules/"
        f"id/{config['id']}/"
        f"league/{config['season']}/"
        f"year/{config['year']}/"
        f"pages_id/{config['pages_id']}.html"
    )


def standings_url(league_name):
    config = LEAGUES[league_name]

    return (
        f"{BASE_URL}/team_summery/"
        f"id/{config['id']}/"
        f"league/{config['season']}/"
        f"year/{config['year']}/"
        f"pages_id/{config['pages_id']}.html"
    )


def players_url(league_name):
    config = LEAGUES[league_name]

    return (
        f"{BASE_URL}/players/"
        f"id/{config['id']}/"
        f"league/{config['season']}/"
        f"year/{config['year']}/"
        f"pages_id/{config['pages_id']}.html"
    )
