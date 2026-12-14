# Little Days

A small Copenhagen outing planner for families with babies and young children.
Find events and places, filter by age and date, and build a day with room for
feeds, naps and breaks.

## Run locally

Requires Python 3.9 or later and a current browser. There are no Python packages,
API keys or accounts to configure.

```sh
git clone https://github.com/giulioungaretti/little-days.git
cd little-days
python3 server.py --open
```

Open <http://127.0.0.1:8768/> if the browser does not open automatically.
Keep the terminal running while using live event lookups.
On macOS, you can also double-click `Open planner.command`.

Set the child's age in months before planning. "Grow with the date" adjusts the
age approximately as you browse future dates. Existing saved age settings and
plans are preserved when reopening the same browser and address.

## Features

- Events from [Kultur & Fritid N](https://kulturogfritidn.kk.dk/det-sker?group%5B0%5D=204&free=all&title=For%20b%C3%B8rn)
  and [Børn i byen](https://bornibyen.dk/koebenhavn/events), using published occurrences.
- Five source-linked places with regular hours and explicitly marked unknowns.
- Age, neighbourhood, price, setting and time filters.
- Saved plans for multiple days, editable stops and nap/feed breaks.
- Explicit 24-hour time fields, overlap warnings and `.ics` calendar export.
- An Absalon-inspired visual theme, responsive layout and light/dark modes.

## Offline copy

```sh
python3 server.py --build
```

This fetches today's events and creates `planner.html`. Alternatively, use
"Keep a copy" in the planner to download the loaded event snapshots.
An offline copy can filter its included data and create plans, but it cannot
fetch new event listings. Use the local server for live lookups.

Generated HTML, event snapshots, exported calendars and local tool state are
excluded from this repository.

## Data and privacy

Age settings, notes and itineraries stay in browser local storage. No birth date
is required. Clearing browser data removes saved plans; export each day for a
calendar backup. A downloaded HTML copy does not include saved itineraries.

The local server requests public calendar pages for the selected date and
caches them for 30 minutes. "Refresh events" bypasses the cache. It binds only to
`127.0.0.1`; this repository is source code, not a hosted web application.

## Limitations

The curated venue information was checked on **18 November 2026** and does not
refresh automatically. Future dates, holidays and older hours may need
reconfirmation. The event adapters depend on the source websites' markup, so
changes there can make results incomplete or unavailable.

Unknown ages, prices, end times and facilities are labelled rather than assumed.
No tickets are booked, and travel times are not calculated. Always check the
linked organiser for current hours, cancellations, availability and access
requirements before leaving. This is not an exhaustive city calendar.

The interface uses installed fonts with fallbacks; no Absalon photographs,
logo or proprietary font files are included.

## Development

Agents: follow [AGENTS.md](AGENTS.md) to update a clone, refresh event data,
recheck venue hours, validate and launch the app.

```sh
python3 -m unittest -q test_planner.py
node --test test_time.mjs
```

Node.js 18 or later is needed only for the JavaScript tests.

| File | Purpose |
| --- | --- |
| `server.py` | Local server, public-source adapters and offline rendering |
| `planner.template.html` | Self-contained interface, styles and browser logic |
| `places.json` | Curated venue facts and source links |
| `test_planner.py` | Source-parser regression tests |
| `test_time.mjs` | 24-hour input regression tests |
| `START-HERE.txt` | Plain-text usage notes |
