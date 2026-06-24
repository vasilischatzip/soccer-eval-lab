"""
Clean the reports corpus down to the PL-only scope.

Background
----------
Script 03 harvested citations faithfully from the two Wikipedia season
articles. But the Wikipedia article about Arsenal's 2003-04 season cites
across every competition Arsenal played that year — Premier League,
Champions League, FA Cup, League Cup, Community Shield — plus some
references that fall outside the season window. The harvest is broader
than the corpus scope.

Per decisions.md:
  - 2026-05-23 (Revision: Champions League dropped): corpus is PL only.
    The asymmetric-coverage argument applies to the report layer just as
    much as it does to the structured layer.

This script identifies the unambiguously out-of-scope files and removes
them in pairs (each .md has a sibling .html). It does NOT touch ambiguous
slugs (BBC sport2 article IDs with no competition token, Guardian slugs
with non-specific suffixes like 'match.arsenal'). Those need eyes on
content, not a regex.

Safety
------
Dry-run by default: prints what it would delete and exits. Re-run with
--confirm to actually unlink files.

Removal rules
-------------
1. Slug contains an explicit non-PL competition token:
     champions_league, championsleague, facup, fa_cup,
     leaguecup, league_cup, worthington, carling,
     communityshield, community_shield, charityshield, charity_shield
2. Guardian slug is dated outside the 2003-04 PL season window
   (before Aug 2003, or Aug 2004 onward).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPORTS_DIR = PROJECT_ROOT / "data" / "corpus" / "reports"

# Substrings that unambiguously indicate a non-PL competition. Lowercased
# comparison; covers underscored and concatenated variants seen in BBC
# and Guardian slugs respectively.
NON_PL_TOKENS = [
    "champions_league",
    "championsleague",
    "facup",
    "fa_cup",
    "leaguecup",
    "league_cup",
    "worthington",   # sponsor name for League Cup in 2002-03
    "carling",       # sponsor name for League Cup from 2003-04
    "communityshield",
    "community_shield",
    "charityshield",
    "charity_shield",
]

# Guardian slugs look like football_2003_aug_16_<suffix>. BBC slugs are
# numeric and carry no date, so this filter is Guardian-only.
GUARDIAN_DATE_RX = re.compile(r"^football_(\d{4})_([a-z]{3})_(\d{1,2})_")
MONTH_TO_NUM = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
SEASON_START = (2003, 8)   # August 2003 — first PL match
SEASON_END = (2004, 7)     # July 2004 — last possible in-window date


def is_non_pl_token(stem: str) -> bool:
    s = stem.lower()
    return any(tok in s for tok in NON_PL_TOKENS)


def guardian_out_of_window(stem: str) -> bool:
    m = GUARDIAN_DATE_RX.match(stem)
    if not m:
        return False
    year = int(m.group(1))
    mon = MONTH_TO_NUM.get(m.group(2).lower())
    if mon is None:
        return False
    key = (year, mon)
    return key < SEASON_START or key > SEASON_END


def reason_to_drop(path: Path) -> str | None:
    stem = path.stem
    if is_non_pl_token(stem):
        return "non-PL competition token in slug"
    if path.parent.name == "guardian" and guardian_out_of_window(stem):
        return "Guardian date outside 2003-08 .. 2004-07"
    return None


def main() -> int:
    confirm = "--confirm" in sys.argv

    if not REPORTS_DIR.exists():
        print(f"  ! {REPORTS_DIR} does not exist. Run script 03 first.", file=sys.stderr)
        return 1

    print(f"Reports cleanup -> {REPORTS_DIR.relative_to(PROJECT_ROOT)}")
    print(f"Mode: {'DELETE' if confirm else 'DRY RUN (pass --confirm to delete)'}")
    print()

    candidates: list[tuple[Path, Path, str]] = []
    for md_path in sorted(REPORTS_DIR.rglob("*.md")):
        reason = reason_to_drop(md_path)
        if reason:
            html_path = md_path.with_suffix(".html")
            candidates.append((md_path, html_path, reason))

    if not candidates:
        print("Nothing to remove. Corpus already aligned with PL-only scope.")
        return 0

    print(f"{len(candidates)} pair(s) flagged (each = .md + .html):")
    for md_path, _, reason in candidates:
        rel = md_path.relative_to(PROJECT_ROOT)
        print(f"  {rel}  [{reason}]")

    if not confirm:
        print()
        print(f"DRY RUN: {len(candidates) * 2} files would be deleted.")
        print("Re-run with --confirm to actually delete.")
        return 0

    deleted = 0
    for md_path, html_path, _ in candidates:
        for p in (md_path, html_path):
            if p.exists():
                p.unlink()
                deleted += 1
    print()
    print(f"Deleted {deleted} files.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
