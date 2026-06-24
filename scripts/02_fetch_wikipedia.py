"""
Fetch Wikipedia articles for the Arsenal 2003-04 corpus into
data/corpus/wikipedia/.

Per decisions.md (2026-05-22 — Sub-decision 2): Wikipedia scope is match-level
content only. In practice, individual Premier League match articles don't exist
for this season, so the realistic anchors are two season-level articles that
between them cover every PL fixture Arsenal played:
  - "2003–04 Arsenal F.C. season"  — squad, results table, season narrative
  - "2003–04 FA Premier League"    — league context, final table, fixtures

Source: MediaWiki API at https://en.wikipedia.org/w/api.php (parse action,
formatversion=2). For each page we save two files:
  - raw API JSON     -> data/corpus/wikipedia/<slug>.json   (reproducibility)
  - cleaned markdown -> data/corpus/wikipedia/<slug>.md     (feeds the chunker)

Idempotent: re-running skips files already on disk.
Network dependency: en.wikipedia.org.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from typing import Any

import requests
from bs4 import BeautifulSoup
from markdownify import markdownify as md

WIKI_API = "https://en.wikipedia.org/w/api.php"

# Wikipedia titles use an en-dash (–, U+2013) between years, not an ASCII
# hyphen (-). Passing the wrong character returns "missing". The `redirects`
# param below catches the common variants, but it's still cheaper to be
# correct in the source of truth.
TARGET_PAGES = [
    "2003–04 Arsenal F.C. season",
    "2003–04 FA Premier League",
]

# MediaWiki asks every script to identify itself with a descriptive
# User-Agent. See https://meta.wikimedia.org/wiki/User-Agent_policy.
# Generic project identifier; no PII.
USER_AGENT = "soccer-eval-lab/0.1 (educational portfolio project)"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CORPUS_DIR = PROJECT_ROOT / "data" / "corpus" / "wikipedia"


def slugify(title: str) -> str:
    """Filesystem-safe slug for a Wikipedia title."""
    return title.replace(" ", "_")


def fetch_page(title: str, max_retries: int = 4) -> dict:
    """
    Call the MediaWiki parse action and return the full JSON response.

    Retries on transient network errors (timeouts, connection drops, 5xx)
    with exponential backoff: 2s, 4s, 8s, 16s. Does NOT retry on 4xx.
    Raises RuntimeError if the API itself returns an error payload (e.g.
    "missingtitle" — page doesn't exist).
    """
    params = {
        "action": "parse",
        "page": title,
        "prop": "text|wikitext|displaytitle|sections",
        "format": "json",
        "redirects": 1,        # follow redirects (handles title variants)
        "formatversion": 2,    # v2 puts the HTML at parse.text as a string
    }
    headers = {"User-Agent": USER_AGENT}

    last_exc: Exception | None = None
    for attempt in range(max_retries):
        try:
            resp = requests.get(WIKI_API, params=params, headers=headers, timeout=60)
            resp.raise_for_status()
            data = resp.json()
            if "error" in data:
                # API-level error (e.g. missing page). Don't retry — the
                # response is structurally correct, the page just isn't there.
                err = data["error"]
                raise RuntimeError(
                    f"MediaWiki error for '{title}': "
                    f"{err.get('code')} — {err.get('info')}"
                )
            return data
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


def html_to_markdown(html: str) -> str:
    """
    Strip Wikipedia chrome and convert the remaining HTML to markdown.

    What we strip and why:
      - .mw-editsection  : the [edit] buttons next to every heading
      - .reference       : [1] [2] [3] inline citation superscripts
      - .navbox          : bottom-of-page navigation blocks (unrelated topics)
      - .vertical-navbox : sidebar versions of the same
      - .metadata        : maintenance banners ("This article needs...")
      - .mw-empty-elt    : empty placeholder elements
      - script/style     : never useful in a text corpus

    We keep tables, lists, and infoboxes (squad lists, results tables, and the
    season infobox carry real signal for this corpus).

    markdownify options:
      - heading_style="ATX"  : "# Heading" instead of underline style; chunker
                               can split on these reliably.
      - strip=["a"]          : drop link wrappers but keep their text. We don't
                               need URLs in a vector index; we just need the
                               text "Arsenal" rather than "[Arsenal](/wiki/Arsenal)".
    """
    soup = BeautifulSoup(html, "html.parser")

    chrome_selectors = [
        ".mw-editsection",
        ".reference",
        ".navbox",
        ".vertical-navbox",
        ".metadata",
        ".mw-empty-elt",
        "style",
        "script",
    ]
    for sel in chrome_selectors:
        for tag in soup.select(sel):
            tag.decompose()

    return md(str(soup), heading_style="ATX", strip=["a"])


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def save_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        f.write(text)


def process_page(title: str) -> None:
    slug = slugify(title)
    json_path = CORPUS_DIR / f"{slug}.json"
    md_path = CORPUS_DIR / f"{slug}.md"

    if json_path.exists() and md_path.exists():
        print(f"  '{title}': already on disk, skipping.")
        return

    print(f"  '{title}': fetching from MediaWiki...")
    data = fetch_page(title)

    if not json_path.exists():
        save_json(json_path, data)
        print(f"    raw JSON -> {json_path.relative_to(PROJECT_ROOT)}")

    if not md_path.exists():
        html = data.get("parse", {}).get("text", "")
        if not html:
            raise RuntimeError(f"No rendered HTML in API response for '{title}'")
        markdown = html_to_markdown(html)
        save_text(md_path, markdown)
        print(
            f"    markdown -> {md_path.relative_to(PROJECT_ROOT)} "
            f"({len(markdown):,} chars)"
        )


def main() -> int:
    print(f"Wikipedia fetch -> {CORPUS_DIR.relative_to(PROJECT_ROOT)}")
    print(f"Pages: {len(TARGET_PAGES)}")

    for title in TARGET_PAGES:
        try:
            process_page(title)
            # Polite pause between API calls — MediaWiki has no hard rate
            # limit for parse on this volume, but a small sleep is good manners.
            time.sleep(1)
        except requests.exceptions.RequestException as e:
            print(
                f"  ! Failed '{title}' after retries: {type(e).__name__}: {e}",
                file=sys.stderr,
            )
            continue
        except RuntimeError as e:
            print(f"  ! {e}", file=sys.stderr)
            continue

    print("\nDone.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
