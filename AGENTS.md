# Agent workflow: update and run Little Days

Use this runbook when asked to get a fresh clone running or update the app.
An "updated app" means current source code, freshly fetched events for the
requested dates, and honestly dated venue information, not just a regenerated
HTML file. No deployment, account, API key or Python dependency install is needed.

## 1. Get current source

For a fresh clone:

```sh
git clone https://github.com/giulioungaretti/little-days.git
cd little-days
```

For an existing checkout, inspect before updating:

```sh
git status --short
git branch --show-current
git remote -v
```

On a clean `main` tracking the expected repository, run `git pull --ff-only`.
Do not reset, discard user edits, switch branches or overwrite another running
session's work. Resolve a dirty checkout or unexpected branch with the user.

Requirements: Python 3.9+, a current browser, and Node.js 18+ for JavaScript
tests only. Read `README.md` for the product and privacy constraints.

## 2. Refresh data

Choose the requested planning date in `Europe/Copenhagen`; default to today:

```sh
DAY=$(TZ=Europe/Copenhagen date +%F)
python3 server.py --build --date "$DAY"
```

For another date, set `DAY=YYYY-MM-DD` explicitly. Repeat for each requested day.
This fetches both calendars, updates local `snapshot.json` on source success,
and generates `planner.html`. **Exit code zero does not prove a complete refresh:**
inspect the printed `sources` entries for `ok`, errors and warnings. Partial
pagination or missing occurrences must be reported, not called "no events".
On source failure, an older snapshot may remain in the generated HTML.

Live sources:

- Kultur & Fritid N: https://kulturogfritidn.kk.dk/det-sker?group%5B0%5D=204&free=all&title=For%20b%C3%B8rn
- Børn i byen: https://bornibyen.dk/koebenhavn/events

Venue hours are **not scraped automatically**. For a full data update, read each
place's `url` / `infoUrl` in `places.json`, verify official hours, age limits,
prices, facilities and closures, then update only confirmed facts and their
`checked` dates. Leave unverifiable facts explicitly unknown and retain their
old verification dates. Keep `hours`, `hoursLabel`, exceptions and any matching
`hoursRule` logic in `planner.template.html` consistent. Weekday keys use
Sunday=0 through Saturday=6. Update dated statements in `README.md` and
`START-HERE.txt` only to reflect what was actually checked.

After changing venue data, rebuild for the selected date: an existing snapshot
can otherwise still contain the old places. If refresh fails, disclose that
the retained snapshot is stale; do not delete the last good cache to hide it.

## 3. Validate and launch

```sh
python3 -m unittest -q test_planner.py
node --test test_time.mjs
```

Check whether `http://127.0.0.1:8768/health` already responds with
`{"ok":true,"app":"little-days"}`. Reuse an up-to-date Little Days instance;
do not kill an unknown process or assume another service is this app.
Otherwise start the app in a persistent terminal:

```sh
python3 server.py --open
```

Keep that terminal running. Verify `/health` and open
http://127.0.0.1:8768/. If this checkout's backend changed, restart only the known
Little Days process you own so it loads the new Python code. If the port belongs
to another process, use `--port 8769 --open` and adjust verification URLs; tell
the user that browser plans are separate at a different address.

In the app, select the date and press **Refresh events** to bypass the
30-minute source cache. Inspect source warnings. Check age/date filters, a venue
opening window, adding a stop, a 24-hour time edit such as `1330` -> `13:30`,
and persistence after reload. Never change a real user's saved profile or plans
for testing; use a separate browser profile for test data.

## 4. Save and hand off

Edit `planner.template.html`, not generated `planner.html`. Keep date-specific
occurrences exact; never expand a date span into invented daily events.
Preserve specific age restrictions, unknown values, source-failure warnings,
the existing Absalon-inspired theme, and locale-independent 24-hour inputs.
Add focused regression tests when changing behaviour.

For source or documentation changes, inspect `git diff` and `git status`, stage
only intended files, commit and push to the correct remote branch, then verify
the remote commit matches local HEAD. Do not force-push or publish unrelated
work. If push is blocked, report the blocker instead of claiming publication.

Do not commit `snapshot.json`, generated `planner.html`, calendar exports,
browser profiles, personal plans, secrets or local tool state. Data refreshes
alone normally produce no tracked changes. The public source must not contain
a particular child's age or personal reference date.

Hand off the running local URL, refreshed dates, any stale/unverified sources
or venue hours, and the pushed revision if files changed. GitHub hosts the
source, not a deployed app. An offline HTML copy cannot fetch future events.
