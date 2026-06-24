"""
Fetch StatsBomb open-data for Arsenal's 2003-04 Premier League matches into
data/corpus/statsbomb/.

Per decisions.md:
  - 2026-05-22 (Corpus acquisition scope): cup competitions originally in scope
    were PL + CL (no FA Cup / League Cup / Charity Shield).
  - 2026-05-23 (Revision: Champions League dropped): StatsBomb open data does
    not cover Arsenal's 2003-04 CL matches. Keeping CL in scope here would
    create a 2-byte empty matches file and recreate the asymmetric-coverage
    problem the original decision was meant to avoid. PL only.
  - 2026-05-22 (Sub-decision 4): StatsBomb ingestion strategy = keep raw event
    JSON on disk; prose summarisation is a separate downstream step (script 02),
    not done here.

This script is idempotent: re-running skips files already on disk.
Network dependency: raw.githubusercontent.com.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import requests

STATSBOMB_RAW = "https://raw.githubusercontent.com/statsbomb/open-data/master/data"

TARGET_SEASONS = [
    {"competition_id": 2, "season_id": 44, "label": "Premier League 2003-04"},
]

TARGET_TEAM = "Arsenal"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CORPUS_DIR = PROJECT_ROOT / "data" / "corpus" / "statsbomb"
MATCHES_DIR = CORPUS_DIR / "matches"
EVENTS_DIR = CORPUS_DIR / "events"
LINEUPS_DIR = CORPUS_DIR / "lineups"


def fetch_json(url: str, max_retries: int = 4) -> Any:
    """
    GET a URL and parse JSON.

    Retries on transient errors (timeouts, connection drops, 5xx) with
    exponential backoff: 2s, 4s, 8s, 16s. Does NOT retry on 4xx.
    """
    last_exc: Exception | None = None
    for attempt in range(max_retries):
        try:
            resp = requests.get(url, timeout=60)
            resp.raise_for_status()
            return resp.json()
        except (requests.Timeout, requests.ConnectionError) as e:
            last_exc = e
            wait = 2 ** (attempt + 1)
            print(
                f"    transient network error (attempt {attempt + 1}/{max_retries}), "
                f"retrying in {wait}s: {type(e).__name__}",
                file=sys.stderr,
            )
            time.sleep(wait)
        except requests.HTTPError as e:
            status = e.response.status_code if e.response is not None else 0
            if 500 <= status < 600:
                last_exc = e
                wait = 2 ** (attempt + 1)
                print(
                    f"    server error {status} (attempt {attempt + 1}/{max_retries}), "
                    f"retrying in {wait}s",
                    file=sys.stderr,
                )
                time.sleep(wait)
            else:
                raise
    assert last_exc is not None
    raise last_exc


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def match_involves_team(match: dict, team_name: str) -> bool:
    home = match.get("home_team", {}).get("home_team_name", "")
    away = match.get("away_team", {}).get("away_team_name", "")
    return team_name in (home, away)


def fetch_season(competition_id: int, season_id: int, label: str) -> list[dict]:
    matches_url = f"{STATSBOMB_RAW}/matches/{competition_id}/{season_id}.json"
    print(f"\n[{label}] fetching matches list...")
    all_matches = fetch_json(matches_url)

    arsenal_matches = [m for m in all_matches if match_involves_team(m, TARGET_TEAM)]
    print(f"  {len(all_matches)} total, {len(arsenal_matches)} involve {TARGET_TEAM}.")

    out_path = MATCHES_DIR / f"{competition_id}_{season_id}.json"
    save_json(out_path, arsenal_matches)
    print(f"  saved -> {out_path.relative_to(PROJECT_ROOT)}")

    return arsenal_matches


def fetch_match_detail(match: dict) -> None:
    match_id = match["match_id"]
    events_path = EVENTS_DIR / f"{match_id}.json"
    lineups_path = LINEUPS_DIR / f"{match_id}.json"

    if events_path.exists() and lineups_path.exists():
        print(f"  match {match_id}: already on disk, skipping.")
        return

    home = match["home_team"]["home_team_name"]
    away = match["away_team"]["away_team_name"]
    date = match.get("match_date", "?")
    print(f"  match {match_id}: {date} -- {home} vs {away}")

    if not events_path.exists():
        events = fetch_json(f"{STATSBOMB_RAW}/events/{match_id}.json")
        save_json(events_path, events)
        print(f"    events -> {len(events)} records")

    if not lineups_path.exists():
        lineups = fetch_json(f"{STATSBOMB_RAW}/lineups/{match_id}.json")
        save_json(lineups_path, lineups)
        print(f"    lineups saved")


def main() -> int:
    print(f"StatsBomb fetch -> {CORPUS_DIR.relative_to(PROJECT_ROOT)}")
    print(f"Target team: {TARGET_TEAM}")

    total_arsenal_matches = 0
    for season in TARGET_SEASONS:
        try:
            arsenal_matches = fetch_season(**season)
        except requests.exceptions.RequestException as e:
            print(
                f"  ! Failed to fetch season list for {season['label']}: "
                f"{type(e).__name__}: {e}",
                file=sys.stderr,
            )
            continue

        for match in arsenal_matches:
            try:
                fetch_match_detail(match)
            except requests.exceptions.RequestException as e:
                print(
                    f"  ! Failed match {match['match_id']} after retries: "
                    f"{type(e).__name__}: {e}",
                    file=sys.stderr,
                )
                continue

        total_arsenal_matches += len(arsenal_matches)

    print(
        f"\nDone. {total_arsenal_matches} Arsenal matches processed "
        f"across {len(TARGET_SEASONS)} seasons."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
