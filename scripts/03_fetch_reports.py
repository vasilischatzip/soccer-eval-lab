"""
Fetch BBC + Guardian match reports for the Arsenal 2003-04 corpus by
harvesting citation URLs from the Wikipedia articles we already have on disk.

Per decisions.md:
  - 2026-05-22 (Sub-decision 3): Archived reports = BBC + Guardian only.

Per user direction (2026-05-23 session):
  - No manual URL curation.
  - Partial coverage is acceptable; not every PL fixture needs a report.

Approach
--------
Wikipedia's season article cites specific match reports inline as references.
Those URLs are already in the .json dumps we wrote in script 02. We don't
need to crawl indexes, hit a search API, or hand-curate a CSV — we just
follow the citations Wikipedia editors already verified.

Pipeline:
  1. Load the two Wikipedia JSON dumps from data/corpus/wikipedia/.
  2. Parse the rendered HTML (parse.text) with BeautifulSoup.
  3. Collect every external link on BBC or Guardian domains.
  4. Filter to URLs whose path looks like a football article.
  5. Drop URLs that clearly violate the PL-only corpus scope
     (non-PL competition tokens in the slug; Guardian dates outside
     the 2003-08 .. 2004-07 season window). Same logic lives in
     scripts/04_clean_reports.py for the one-time cleanup of files
     already on disk.
  6. Dedupe; classify by hostname into bbc/ or guardian/.
  7. Fetch each URL, save raw HTML + cleaned markdown.

Output:
  - raw HTML  -> data/corpus/reports/{bbc,guardian}/<slug>.html
  - cleaned MD -> data/corpus/reports/{bbc,guardian}/<slug>.md

Known limitations (logged here so a reviewer sees we noticed):
  - BBC has restructured news.bbc.co.uk URLs multiple times since 2003;
    some links will 404 or redirect to a landing page. We log and skip.
  - The chrome-stripping selectors are best-effort for two heterogeneous
    sites' archived markup; we accept some noise in v0 and will revisit
    only if eval surfaces a retrieval failure tied to it (Hamel: don't
    fix what hasn't failed on a real query).
  - Heuristic URL filter (path contains "/football") is permissive on
    purpose. Better to fetch a few transfer-news pieces by mistake than
    to filter out a legitimate match report.

Idempotent. Network: bbc.co.uk, theguardian.com.
"""

from __future__ import annotations

import json
import re
import sys
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from markdownify import markdownify as md

USER_AGENT = "soccer-eval-lab/0.1 (educational portfolio project)"

PROJECT_ROOT = Path(__file__).resolve().parent.parent
WIKI_DIR = PROJECT_ROOT / "data" / "corpus" / "wikipedia"
REPORTS_DIR = PROJECT_ROOT / "data" / "corpus" / "reports"
BBC_DIR = REPORTS_DIR / "bbc"
GUARDIAN_DIR = REPORTS_DIR / "guardian"

# Hostnames we accept. The Guardian moved from guardian.co.uk →
# theguardian.com years ago; old URLs redirect, but we accept either form
# in case Wikipedia still cites the legacy domain. BBC's old sport pages
# live on news.bbc.co.uk; modern ones on www.bbc.co.uk/sport.
BBC_HOSTS = {"news.bbc.co.uk", "www.bbc.co.uk", "bbc.co.uk"}
GUARDIAN_HOSTS = {
    "www.theguardian.com",
    "theguardian.com",
    "www.guardian.co.uk",
    "guardian.co.uk",
    "football.guardian.co.uk",
}


def classify(url: str) -> str | None:
    """Return 'bbc', 'guardian', or None based on hostname."""
    host = urlparse(url).hostname or ""
    host = host.lower()
    if host in BBC_HOSTS:
        return "bbc"
    if host in GUARDIAN_HOSTS:
        return "guardian"
    return None


def looks_like_football_article(url: str) -> bool:
    """
    Permissive filter: keep URLs whose path mentions football, sport, or
    references. We'd rather fetch a transfer-news piece by mistake than
    filter out a real match report because of a quirky URL.
    """
    path = (urlparse(url).path or "").lower()
    return any(token in path for token in ["/football", "/sport", "/match"])


# --- PL-scope filter -------------------------------------------------------
# Per decisions.md (2026-05-23 Revision), the corpus is Premier League only.
# The Wikipedia citations we harvest in this script cover every competition
# Arsenal played, so we must drop the explicit non-PL ones at fetch time.
#
# The same constants live in scripts/04_clean_reports.py. If you change one,
# change the other — the two scripts must stay in sync.

NON_PL_TOKENS = [
    "champions_league",
    "championsleague",
    "facup",
    "fa_cup",
    "leaguecup",
    "league_cup",
    "worthington",
    "carling",
    "communityshield",
    "community_shield",
    "charityshield",
    "charity_shield",
]

# Guardian URLs encode the publication date: /football/2003/aug/16/...
# BBC URLs are numeric IDs with no date, so this check only fires on
# Guardian hostnames. Out-of-window dates are from the prior or next season.
_GUARDIAN_DATE_RX = re.compile(r"/football/(\d{4})/([a-z]{3})/(\d{1,2})/")
_MONTH_TO_NUM = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
_SEASON_START = (2003, 8)
_SEASON_END = (2004, 7)


def looks_in_pl_scope(url: str, source: str) -> bool:
    """
    Reject URLs that are clearly out of PL-2003-04 scope:
      - non-PL competition tokens in the URL (FA Cup, League Cup, CL, etc.)
      - Guardian dates outside Aug-2003..Jul-2004

    Ambiguous URLs (BBC numeric IDs without a competition token, Guardian
    slugs without a date) pass through — those need a content-level call,
    not a regex one. Script 04 leaves them alone too.
    """
    path = (urlparse(url).path or "").lower()
    if any(tok in path for tok in NON_PL_TOKENS):
        return False
    if source == "guardian":
        m = _GUARDIAN_DATE_RX.search(path)
        if m:
            year = int(m.group(1))
            mon = _MONTH_TO_NUM.get(m.group(2))
            if mon is not None:
                key = (year, mon)
                if key < _SEASON_START or key > _SEASON_END:
                    return False
    return True


def slugify_url(url: str) -> str:
    """
    Filesystem-safe slug derived from the URL path.

    Example:
      news.bbc.co.uk/sport2/hi/football/eng_prem/3119412.stm
        -> sport2_hi_football_eng_prem_3119412
      www.theguardian.com/football/2003/aug/16/match.reports
        -> football_2003_aug_16_match.reports
    """
    parsed = urlparse(url)
    path = parsed.path.strip("/")
    # Drop common extensions; the slug shouldn't pretend to be a real file.
    for ext in (".stm", ".html", ".htm"):
        if path.endswith(ext):
            path = path[: -len(ext)]
    return path.replace("/", "_") or "index"


def harvest_urls_from_wiki(json_path: Path) -> list[str]:
    """Return every external href found in a Wikipedia JSON dump."""
    with json_path.open(encoding="utf-8") as f:
        data = json.load(f)
    html = data.get("parse", {}).get("text", "")
    if not html:
        return []
    soup = BeautifulSoup(html, "html.parser")
    urls: list[str] = []
    # Wikipedia marks every outbound citation link with class="external".
    # That's a more reliable selector than scanning every <a>.
    for a in soup.select("a.external"):
        href = a.get("href", "")
        if href.startswith("http"):
            urls.append(href)
    return urls


def fetch_html(url: str, max_retries: int = 4) -> str:
    """
    GET a URL and return raw HTML text. Retries on transient errors and 5xx
    with exponential backoff (2s, 4s, 8s, 16s). Does not retry on 4xx — a
    404 means the page is gone, not slow.
    """
    headers = {"User-Agent": USER_AGENT}
    last_exc: Exception | None = None
    for attempt in range(max_retries):
        try:
            resp = requests.get(url, headers=headers, timeout=60, allow_redirects=True)
            resp.raise_for_status()
            return resp.text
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
            if status in (429,) or 500 <= status < 600:
                last_exc = e
                wait = 2 ** (attempt + 1)
                print(
                    f"    server/throttle error {status} "
                    f"(attempt {attempt + 1}/{max_retries}), retrying in {wait}s",
                    file=sys.stderr,
                )
                time.sleep(wait)
            else:
                raise
    assert last_exc is not None
    raise last_exc


def html_to_markdown(html: str) -> str:
    """
    Strip common news-site chrome and convert to markdown.

    The selectors below are best-effort for archived BBC and Guardian
    layouts. Anything tagged as nav, footer, aside, script, or style is
    safe to drop; the rest gets handed to markdownify. We deliberately do
    NOT try to identify "just the article body" because old BBC pages
    don't have a single reliable container — we'd silently drop content.
    """
    soup = BeautifulSoup(html, "html.parser")
    for sel in [
        "nav",
        "footer",
        "aside",
        "script",
        "style",
        "noscript",
        ".nav",
        ".footer",
        ".header",
        ".related",
        ".share",
        ".advert",
        ".ad",
    ]:
        for tag in soup.select(sel):
            tag.decompose()
    return md(str(soup), heading_style="ATX", strip=["a"])


def save_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as f:
        f.write(text)


def process_url(url: str, source: str) -> bool:
    """
    Fetch one report URL, save raw HTML + cleaned MD. Returns True if work
    was done (or already on disk), False on failure.
    """
    out_dir = BBC_DIR if source == "bbc" else GUARDIAN_DIR
    slug = slugify_url(url)
    html_path = out_dir / f"{slug}.html"
    md_path = out_dir / f"{slug}.md"

    if html_path.exists() and md_path.exists():
        print(f"  [{source}] {slug}: already on disk, skipping.")
        return True

    print(f"  [{source}] {slug}: fetching...")
    try:
        html = fetch_html(url)
    except requests.exceptions.RequestException as e:
        print(
            f"    ! failed: {type(e).__name__}: {e}",
            file=sys.stderr,
        )
        return False

    if not html_path.exists():
        save_text(html_path, html)

    if not md_path.exists():
        markdown = html_to_markdown(html)
        save_text(md_path, markdown)
        print(f"    saved html + md ({len(markdown):,} chars)")

    return True


def main() -> int:
    print(f"Reports fetch -> {REPORTS_DIR.relative_to(PROJECT_ROOT)}")
    print(f"Source: harvesting citations from {WIKI_DIR.relative_to(PROJECT_ROOT)}/")

    wiki_jsons = sorted(WIKI_DIR.glob("*.json"))
    if not wiki_jsons:
        print(
            f"  ! No Wikipedia JSON dumps found in {WIKI_DIR}. "
            "Run scripts/02_fetch_wikipedia.py first.",
            file=sys.stderr,
        )
        return 1

    # Step 1+2: harvest every external link from every wiki dump.
    all_urls: list[str] = []
    for jp in wiki_jsons:
        urls = harvest_urls_from_wiki(jp)
        print(f"  {jp.name}: {len(urls)} external links")
        all_urls.extend(urls)

    # Step 3+4: filter to BBC/Guardian football-shaped URLs that are also
    # in PL-2003-04 scope, then dedupe.
    candidates: dict[str, str] = {}  # url -> source
    rejected_out_of_scope = 0
    for url in all_urls:
        src = classify(url)
        if src is None:
            continue
        if not looks_like_football_article(url):
            continue
        if not looks_in_pl_scope(url, src):
            rejected_out_of_scope += 1
            continue
        candidates[url] = src

    bbc_count = sum(1 for s in candidates.values() if s == "bbc")
    guardian_count = sum(1 for s in candidates.values() if s == "guardian")
    print(
        f"\nAfter filter+dedupe: {len(candidates)} unique URLs "
        f"({bbc_count} BBC, {guardian_count} Guardian); "
        f"{rejected_out_of_scope} dropped by PL-scope filter"
    )

    # Step 5: fetch each.
    ok = 0
    failed = 0
    for url, source in candidates.items():
        if process_url(url, source):
            ok += 1
        else:
            failed += 1
        # Polite pause between hits to two production news sites.
        time.sleep(2)

    print(
        f"\nDone. {ok} succeeded, {failed} failed "
        f"(failures = dead URLs / unreachable; partial coverage is expected)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
