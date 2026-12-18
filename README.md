# HK Squash Monitor

A lightweight Python automation project that monitors Hong Kong Squash league results, reconstructs individual player matchups, and sends Telegram notifications when match scores are published or changed.

It also provides on-demand Telegram commands for checking scores and viewing the latest league standings.

## Why I built this

Hong Kong Squash publishes league fixtures, team results and player information across several pages. Checking for updates, following a particular team, and identifying individual player results can therefore involve navigating between multiple pages and manually looking up information.

I built the HK Squash Match Tracker to make this easier and more convenient by bringing the information I regularly check into one place.

The project currently:

- Monitors selected Hong Kong Squash Main League divisions for newly published or corrected results
- Reconstructs individual player matchups from official team results and player data
- Provides a shared season filter and filters by division, week and team
- Displays live player ranking information by hovering over or tapping a player's name, without needing to manually search for or copy and paste an HKS player number
- Provides a Players tab for viewing current team rosters, player order, points, games played, wins, losses and divisional ranking data
- Sends Telegram notifications automatically when new league results are published

This is an independent personal project and is not affiliated with the Squash Association of Hong Kong, China.

## Live Match Viewer

Individual player match results can be viewed here:

**https://charmaine-kwok.github.io/hk-squash-monitor/**

The web interface is powered by GitHub Pages and automatically reads the latest reconstructed player matches, schedule and player roster/ranking data.
“Last checked” shows the latest successful results check for all monitored divisions
in Hong Kong time, even when no scores changed. It always refers to the current
monitored season, including when an older season is selected. It does not
indicate a player or ranking data refresh. Its timestamp is stored in
Cloudflare Workers KV, not Git.

The Worker must expose a public `GET /last-checked` endpoint returning the JSON
value of `monitor:last_checked` from the `RANKING_CACHE` KV binding (or
`{"last_checked": null}` when absent), with CORS enabled and
`Cache-Control: no-store`. Add the following inside the Worker's `fetch` handler,
before its existing routes:

```js
if (request.method === "GET" && url.pathname === "/last-checked") {
  try {
    const data = await env.RANKING_CACHE.get("monitor:last_checked", "json");
    return Response.json(data ?? { last_checked: null }, {
      headers: { "Access-Control-Allow-Origin": "*", "Cache-Control": "no-store" },
    });
  } catch (error) {
    console.error("Last checked lookup failed:", error);
    return Response.json({ error: "Unable to load last checked time" }, {
      status: 500,
      headers: { "Access-Control-Allow-Origin": "*", "Cache-Control": "no-store" },
    });
  }
}
```

The GitHub Actions workflow writes this key after a successful check and data
save. Configure the repository secret `CLOUDFLARE_API_TOKEN` with
Workers KV Storage Write permission, and repository variables
`CLOUDFLARE_ACCOUNT_ID` and `CLOUDFLARE_KV_NAMESPACE_ID` for that namespace.
KV changes may take time to appear globally.

## Features

- Monitors multiple HK Squash divisions
- Detects newly published match results
- Detects corrections to existing results
- Ignores BYE fixtures
- Sends Telegram notifications when scores change
- Reconstructs individual player-vs-player matchups
- Uses player ranking points and registered team order to determine lineups
- Handles concession results (`CR`)
- Stores each season's results, reconstructed matches and player state separately under `data/<year>/`
- Publishes individual match results through GitHub Pages
- Publishes league schedules through GitHub Pages
- Publishes current team rosters and player statistics through GitHub Pages
- Provides `/checkscore` for an on-demand score check
- Provides `/standings` for the latest league standings
- Uses a Telegram webhook for immediate command handling
- Uses Cloudflare Workers for the Telegram webhook
- Uses GitHub Actions to run the Python monitoring scripts
- Uses cron-job.org for scheduled checks
- Centralizes league configuration in `config.py`

## Currently Monitored Leagues

- Division D15B
- Division L4

League IDs and the active year are configured in `config.py`. The `season`
field in that file refers to the sport, not the competition year.

Current season:
```text
2026–2027 Main League
```

## Architecture
```text
                         ┌─────────────────────┐
                         │      Telegram       │
                         └──────────┬──────────┘
                                    │
                         /start /help /checkscore
                                /standings
                                    │
                                    ▼
                         ┌─────────────────────┐
                         │ Cloudflare Worker   │
                         │ Telegram Webhook    │
                         └──────────┬──────────┘
                                    │
                          repository_dispatch
                                    │
                                    ▼
                         ┌─────────────────────┐
                         │   GitHub Actions    │
                         └──────────┬──────────┘
                                    │
                  ┌─────────────────┴─────────────────┐
                  │                                   │
                  ▼                                   ▼
             monitor.py                          standings.py
                  │                                   │
                  ▼                                   ▼
       HK Squash results page              HK Squash standings page
                  │
                  ▼
          compare data/<year>/results.json
                  │
          ┌───────┴────────┐
          │                │
       no change        changed
          │                │
        silent             ▼
                    player_matches.py
                           │
                ┌──────────┼──────────┐
                │          │          │
                ▼          ▼          ▼
         player_matches  player_state  docs/seasons/<year>/
               .json          .json      player_matches.json
                │                        │
                │                        ▼
                │                 GitHub Pages UI
                │
                ▼
       Telegram notification
       with individual matches
```

Scheduled monitoring uses:
```text
cron-job.org
     │
     │ scheduled checks
     ▼
GitHub repository_dispatch
     │
     ▼
GitHub Actions
     │
     ▼
monitor.py
     │
     ├── data/<year>/results.json
     ├── data/<year>/player_matches.json
     ├── data/<year>/player_state.json
     └── docs/seasons/<year>/player_matches.json
```

## Ranking Cache

Live player ranking lookups use two cache layers:

- Browser cache: 5 minutes
- Cloudflare Workers KV: 24 hours

When a ranking is requested, the browser may reuse a recent response for up to 5 minutes. After that, the Cloudflare Worker checks the KV cache. If the player's ranking is still cached, it is returned without requesting HK Squash again.

Only when the 24-hour KV entry expires does the Worker fetch fresh ranking data from HK Squash and store the updated result again.
```text
Browser
  ↓
5-minute browser cache
  ↓
Cloudflare Worker
  ↓
24-hour Workers KV cache
  ↓
HK Squash ranking service
```

This reduces repeated requests to the HK Squash website while keeping ranking information reasonably up to date.

## Telegram Commands

### `/start`

Displays information about the bot and available commands.

### `/help`

Displays the available commands.

### `/checkscore`

Immediately triggers a GitHub Action to check the latest HK Squash results.

Example:
```text
✅ Score check complete
Division D15B: 87 results pending
Division L4: 60 results pending
No new results since the previous check.
```

If a new result is found, the bot sends the team result together with reconstructed individual player matches where available.

Example:
```text
🚨 HK Squash result updated!
Division L4
Squashathon Ladies
vs
Kwai Tsing District Squash Club L4
Result: 2-2(3-0,2-3,3-0,0-3)
Individual matches:
1. Chung Wing Yin vs Chow Hoi Ying — 3-0
2. Yuen Wai Ting vs Yu Wing Tung — 2-3
3. Chak Wai Suen vs Tam Sum Yi — 3-0
4. Tsang Ka Lei Carrie vs Kwok Wai Yin — 0-3
```

### `/standings`

Fetches the latest standings for all configured divisions.

## Scheduled Monitoring

cron-job.org triggers the GitHub workflow using GitHub's `repository_dispatch` API.

The scheduled job:

1. Triggers the GitHub Action.
2. Runs `monitor.py`.
3. Downloads the latest HK Squash results.
4. Compares them against the active season's `data/<year>/results.json`.
5. Detects newly published or corrected scores.
6. Reconstructs individual player matchups.
7. Sends Telegram notifications when results change.
8. Updates `data/<year>/results.json`.
9. Updates `data/<year>/player_matches.json`.
10. Updates `data/<year>/player_state.json`.
11. Updates `docs/seasons/<year>/player_matches.json`.
12. Updates `docs/seasons/<year>/schedule.json`.
13. Updates `docs/seasons/<year>/players.json` and the season list.
14. Commits the latest data back to the repository.
15. GitHub Pages automatically serves the updated match, schedule and player data.

## Result Change Detection

Each fixture is identified using:
```text
date | team1 | team2 | venue | time
```

Including the date prevents return fixtures involving the same teams, venue and time from overwriting earlier fixtures.

The monitor detects:
```text
blank result → published result
```

and:
```text
existing result → corrected result
```

## Individual Player Match Reconstruction

HK Squash publishes team results containing individual game scores, for example:
```text
2-2(3-0,2-3,3-0,0-3)
```

The project combines this with:

- registered team player order
- player ranking points
- previous player averages
- previous number of matches played
- the official divisional ranking points table

to reconstruct which players participated at each position.

If a historical lineup needs review, later fixtures can still be reconstructed
for both teams. An incorrect historical lineup can make the affected team's
player-statistics baseline unreliable, so later inferences should be checked.
Audit repair can recover missing fixture records when their player assignments
can be uniquely verified; it does not guess ambiguous lineups.

Player order is treated as an ascending constraint.

For example, if selected players have registered orders:
```text
1, 3, 5, 7
```

they may play positions:
```text
1 → order 1
2 → order 3
3 → order 5
4 → order 7
```

but the order cannot reverse.

### Player average calculation

For later weeks, the expected new average is calculated using:
```text
(previous average × previous matches played + new match points)
÷
(previous matches played + 1)
```

This allows the monitor to identify which player participated even after multiple league matches.

### Blank points vs 0.00

The tracker distinguishes between:
```text
blank points
```

and:
```text
0.00 points
```

A blank value means no ranking score is recorded, while an explicit `0.00` can represent a player who participated and earned zero ranking points.

This distinction is important for identifying players at lower playing positions.

### Concessions

`CR` is treated as a concession resulting in an effective 3–0 win.

Example:
```text
4. Kwok Wai Yin — CR (3-0)
```

The original `CR` result is preserved in the stored data.

## GitHub Pages Web Interface

The web interface is published through GitHub Pages:

**https://charmaine-kwok.github.io/hk-squash-monitor/**

The interface supports:

- Player Matches tab with division, week and team filters
- one season selector shared by all tabs; changing it resets the other filters
- each player's registered team order on the match date, when historical roster data is available
- Schedule tab with division, week and team filters
- Players tab with division and team filters
- individual player-vs-player results
- concession results
- unresolved or partially reconstructed matches
- current team rosters
- player order, HKS number and points
- games played, wins and losses
- divisional ranking information
- live player ranking details by hovering over or tapping a player's name

The page reads:

```text
docs/seasons.json
docs/seasons/<year>/player_matches.json
docs/seasons/<year>/schedule.json
docs/seasons/<year>/players.json
```

These files are automatically generated or refreshed by the monitoring workflow.
Older seasons are snapshots: the monitor only updates the configured active
season. Ranking popups still show live ranking data, including for archived
seasons. A newly configured season appears in the selector when its schedule,
player matches and player data are available.

## League Configuration

League information is stored in `config.py`.

Example:
```python
ACTIVE_YEAR = "2026-2027"
LEAGUES = {
    "D15B": {
        "id": "D00549",
        "year": ACTIVE_YEAR,
        "season": "Squash",
        "pages_id": 25,
    },
    "L4": {
        "id": "D00542",
        "year": ACTIVE_YEAR,
        "season": "Squash",
        "pages_id": 25,
    },
}
```

The application automatically generates the results, standings and player URLs from this configuration.

To monitor another league, add another entry to `LEAGUES`.

To start a new season, update `ACTIVE_YEAR` and the division IDs, page IDs and
positions to match the new season. Keep every monitored division's `year` set
to `ACTIVE_YEAR`. The monitor starts a separate baseline and player state for
that year; existing season folders must remain in the repository to keep their
history visible. It monitors only the active year. Check that the first
published player and fixture data are correct after switching.

## Project Structure
```text
hk-squash-monitor/
├── .github/
│   └── workflows/
│       └── monitor.yml
├── docs/
│   ├── index.html
│   ├── seasons.json
│   └── seasons/<year>/
│       ├── player_matches.json
│       ├── schedule.json
│       └── players.json
├── data/<year>/
│   ├── results.json
│   ├── player_matches.json
│   ├── player_state.json
│   └── roster_history.json
├── config.py
├── monitor.py
├── player_matches.py
├── standings.py
├── requirements.txt
├── .gitignore
└── README.md
```

## Technologies

- Python
- Requests
- Beautiful Soup
- Telegram Bot API
- Cloudflare Workers
- GitHub Actions
- GitHub REST API
- GitHub Pages
- cron-job.org

## Local Setup

Install dependencies:
```bash
python -m pip install -r requirements.txt
```

Create a local `.env` file:
```env
TELEGRAM_BOT_TOKEN=your_bot_token
TELEGRAM_CHAT_ID=your_chat_id
```

The `.env` file must not be committed to GitHub.

Run a score check locally:
```bash
python monitor.py
```

Run a standings check locally:
```bash
python standings.py
```

Reconstruct existing completed player matches:
```bash
python player_matches.py
```

Test the web interface locally:
```bash
python -m http.server 8000
```

Then open:
```text
http://localhost:8000/docs/
```

## GitHub Secrets

The GitHub Actions workflow uses:
```text
TELEGRAM_BOT_TOKEN
TELEGRAM_CHAT_ID
```

The Telegram webhook is hosted separately in Cloudflare Workers.

## Cloudflare Worker

The Cloudflare Worker receives Telegram webhook updates and handles lightweight commands.

Commands such as `/checkscore` and `/standings` trigger GitHub Actions through GitHub's `repository_dispatch` API.

Sensitive values such as the Telegram bot token and GitHub token are stored as Cloudflare Worker secrets rather than in the source code.

## Security

- Telegram bot tokens are stored in environment variables or GitHub Secrets.
- GitHub API tokens are stored as Cloudflare Worker secrets.
- `.env` is excluded from version control.
- No credentials are committed to the repository.

## Disclaimer

This is a personal automation project and is not affiliated with the Squash Association of Hong Kong, China.

Match and player information is derived from publicly available HK Squash league data.
