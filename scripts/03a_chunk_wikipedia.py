"""
03a_chunk_wikipedia.py

Chunks Wikipedia source files into passages for the RAG index.

Three source types, three strategies:

1. Season article (2003-04_Arsenal_F.C._season.md)
   - Scorecard chunks: one per match from the ### Matches section.
     The raw markdown tables are converted to a plain-prose sentence so
     they're retrievable by natural-language queries.
   - Narrative chunks: one per paragraph from the monthly narrative sections
     (August–October, November–December, etc.). These contain the richest
     contextual prose about how each match unfolded.

2. FA Premier League article (2003-04_FA_Premier_League.md)
   - Paragraph-level chunks of the full article. Season-level context useful
     for questions about the table, top scorers, and relegation.

3. Individual match articles (e.g. Battle_of_Old_Trafford_(2003).md)
   - Paragraph-level chunks of the full article. Richer than scorecard or
     narrative for the handful of matches that have dedicated pages.

All chunks share the same schema as chunks_statsbomb.jsonl:
  chunk_id, source_type, source_path, match_id, meta, text

Output: data/corpus/wikipedia/chunks_wikipedia.jsonl
"""

import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
WIKI_DIR = REPO_ROOT / "data" / "corpus" / "wikipedia"
OUT_FILE = REPO_ROOT / "data" / "corpus" / "chunks_wikipedia.jsonl"

# ---------------------------------------------------------------------------
# Match date → StatsBomb match_id mapping
# We derive this from chunks_statsbomb.jsonl so we don't hard-code it.
# ---------------------------------------------------------------------------
def load_match_lookup() -> dict:
    """Return {(home_team_lower, away_team_lower): match_id} from StatsBomb chunks."""
    sb_path = REPO_ROOT / "data" / "corpus" / "chunks_statsbomb.jsonl"
    seen = {}
    with open(sb_path) as f:
        for line in f:
            d = json.loads(line)
            m = d.get("meta", {})
            if "home_team" in m and "away_team" in m:
                key = (m["home_team"].lower(), m["away_team"].lower())
                seen[key] = d["match_id"]
    return seen


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def clean_text(text: str) -> str:
    """Strip markdown image tags, reference links, and excess whitespace."""
    text = re.sub(r'!\[.*?\]\(.*?\)', '', text)         # images
    text = re.sub(r'\[(\d+)\]\(.*?\)', '', text)         # footnote links like [1](url)
    text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text) # hyperlinks → text only
    text = re.sub(r'\[\d+\]', '', text)                  # bare footnote refs [1]
    text = re.sub(r'\|+', ' ', text)                     # stray pipe chars
    text = re.sub(r'[ \t]+', ' ', text)                  # normalise spaces
    text = re.sub(r'\n{3,}', '\n\n', text)               # max two newlines
    return text.strip()


def split_paragraphs(text: str) -> list[str]:
    """Split text into non-empty paragraphs."""
    paras = [p.strip() for p in re.split(r'\n\s*\n', text)]
    return [p for p in paras if len(p) > 40]  # skip stubs


# ---------------------------------------------------------------------------
# Strategy 1: Season article — scorecard chunks
# ---------------------------------------------------------------------------
# Each match block looks like:
#   Arsenal v Everton
#   | 16 August 2003 (2003-08-16) 1 | Arsenal | 2–1 | Everton | Highbury |
#   | 15:00 BST | <events> | Report | <events> | <meta> |
# We extract: date, teams, score, scorers, attendance, referee → prose sentence.

# Regex for the date in ISO format inside parens
DATE_RE = re.compile(r'\((\d{4}-\d{2}-\d{2})\)')
# Scores in the wiki tables are bolded: **2–1** or **0–0**
# Restrict to 1-2 digit numbers only to avoid matching dates
SCORE_RE = re.compile(r'\*\*(\d{1,2})[–\-](\d{1,2})\*\*')
# Attendance
ATT_RE = re.compile(r'Attendance:\s*([\d,]+)')
# Referee
REF_RE = re.compile(r'Referee:\s*([A-Z][^\|]+?)(?:\s*\||\s*$)', re.MULTILINE)


def parse_match_title(title: str) -> tuple[str, str] | None:
    """
    'Arsenal v Everton' → ('Arsenal', 'Everton')
    'Middlesbrough v Arsenal' → ('Middlesbrough', 'Arsenal')
    Returns None if pattern not matched.
    """
    m = re.match(r'^(.+?)\s+v\s+(.+)$', title.strip())
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return None


def goalscorer_list(cell: str) -> str:
    """
    Extract goalscorer names from a scorecard cell, stripping emoji/symbols.
    e.g. "Henry  35' (pen.) Pires  58'" → "Henry 35' (pen.), Pires 58'"
    """
    # Remove card symbols and yellow/red card annotations
    cell = re.sub(r'Yellow card|Red card|Yellow-red card|football with red X', '', cell)
    # Extract name + minute patterns
    events = re.findall(r'([A-Z][a-záéíóúñàèìòùäöüß\s]+?)\s+(\d+[\'\+\d]*(?:\s*\(pen\.\))?)', cell)
    parts = []
    for name, minute in events:
        name = name.strip()
        if len(name) > 1 and not name.lower().startswith('stadium') and not name.lower().startswith('attendance'):
            parts.append(f"{name} {minute.strip()}")
    return ', '.join(parts) if parts else ''


def scorecard_to_prose(title: str, table_text: str, match_lookup: dict) -> dict | None:
    """Convert a raw scorecard block to a prose chunk dict."""
    teams = parse_match_title(title)
    if not teams:
        return None
    home, away = teams

    date_m = DATE_RE.search(table_text)
    date = date_m.group(1) if date_m else ''

    score_m = SCORE_RE.search(table_text)
    score = f"{score_m.group(1)}–{score_m.group(2)}" if score_m else '?–?'

    att_m = ATT_RE.search(table_text)
    attendance = att_m.group(1) if att_m else ''

    ref_m = REF_RE.search(table_text)
    referee = ref_m.group(1).strip() if ref_m else ''

    # Determine match_id from lookup
    key = (home.lower(), away.lower())
    match_id = match_lookup.get(key, '')

    # Build prose
    prose = f"{home} {score} {away}"
    if date:
        prose += f", {date}"
    if attendance:
        prose += f". Attendance: {attendance}"
    if referee:
        prose += f". Referee: {referee}."

    chunk_id = f"wikipedia_scorecard_{date}_{home.replace(' ','_')}_v_{away.replace(' ','_')}"

    return {
        "chunk_id": chunk_id,
        "source_type": "wikipedia",
        "source_path": str(WIKI_DIR / "2003–04_Arsenal_F.C._season.md"),
        "match_id": match_id,
        "meta": {
            "chunk_type": "scorecard",
            "date": date,
            "home_team": home,
            "away_team": away,
            "score": score,
            "section": "Matches",
        },
        "text": prose,
    }


def extract_scorecard_chunks(content: str, match_lookup: dict) -> list[dict]:
    """Extract all match scorecard chunks from the season article."""
    # Isolate the ### Matches section
    matches_m = re.search(r'### Matches\n(.*?)(?=\n## |\n### (?!Matches)|\Z)', content, re.DOTALL)
    if not matches_m:
        print("WARNING: Could not find ### Matches section", file=sys.stderr)
        return []

    section = matches_m.group(1)
    chunks = []

    # Split into individual match blocks by "Team v Team" header lines
    # A match block starts with a line like "Arsenal v Everton" (no leading #)
    # followed by table rows.
    blocks = re.split(r'\n(?=[A-Z][^\n#|]+v [A-Z][^\n#|]+\n)', section)

    for block in blocks:
        lines = block.strip().splitlines()
        if not lines:
            continue
        title = lines[0].strip()
        if ' v ' not in title:
            continue
        table_text = '\n'.join(lines[1:])
        chunk = scorecard_to_prose(title, table_text, match_lookup)
        if chunk:
            chunks.append(chunk)

    return chunks


# ---------------------------------------------------------------------------
# Strategy 2: Season article — narrative paragraph chunks
# ---------------------------------------------------------------------------
NARRATIVE_SECTIONS = [
    "August–October",
    "November–December",
    "January–February",
    "March–May",
]


def extract_narrative_chunks(content: str, match_lookup: dict) -> list[dict]:
    """Extract paragraph-level narrative chunks from monthly sections."""
    chunks = []

    for section_name in NARRATIVE_SECTIONS:
        # Find the section content (up to next ### or ## heading)
        pattern = rf'### {re.escape(section_name)}\n(.*?)(?=\n## |\n### |\Z)'
        m = re.search(pattern, content, re.DOTALL)
        if not m:
            continue

        section_text = m.group(1)
        # Strip image lines
        section_text = re.sub(r'!\[.*?\]\(.*?\)', '', section_text)
        section_text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', section_text)

        paras = split_paragraphs(section_text)
        for i, para in enumerate(paras):
            para_clean = clean_text(para)
            if len(para_clean) < 60:
                continue

            chunk_id = f"wikipedia_narrative_{section_name.replace('–','-')}_{i:02d}"

            chunks.append({
                "chunk_id": chunk_id,
                "source_type": "wikipedia",
                "source_path": str(WIKI_DIR / "2003–04_Arsenal_F.C._season.md"),
                "match_id": None,
                "meta": {
                    "chunk_type": "narrative",
                    "section": section_name,
                    "paragraph_index": i,
                },
                "text": para_clean,
            })

    return chunks


# ---------------------------------------------------------------------------
# Strategy 3: Generic paragraph chunker (FA PL article + individual matches)
# ---------------------------------------------------------------------------
def chunk_generic_article(path: Path, source_label: str, match_id: str | None = None) -> list[dict]:
    """Chunk any .md file at paragraph level, skipping tables and stub paras."""
    content = path.read_text(encoding="utf-8")

    # Remove markdown table rows entirely — they're noisy in prose retrieval
    content = re.sub(r'^\|.*\|.*$', '', content, flags=re.MULTILINE)
    content = re.sub(r'^\s*[-|]+\s*$', '', content, flags=re.MULTILINE)

    # Strip headings markers but keep their text as context
    content = re.sub(r'^#{1,4}\s+', '', content, flags=re.MULTILINE)

    content = clean_text(content)
    paras = split_paragraphs(content)

    chunks = []
    for i, para in enumerate(paras):
        if len(para) < 60:
            continue
        chunk_id = f"wikipedia_{source_label}_{i:03d}"
        chunks.append({
            "chunk_id": chunk_id,
            "source_type": "wikipedia",
            "source_path": str(path),
            "match_id": match_id,
            "meta": {
                "chunk_type": "article_paragraph",
                "source_label": source_label,
                "paragraph_index": i,
            },
            "text": para,
        })
    return chunks


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    match_lookup = load_match_lookup()
    print(f"Loaded {len(match_lookup)} match IDs from StatsBomb chunks")

    all_chunks: list[dict] = []

    # --- Season article ---
    season_path = WIKI_DIR / "2003–04_Arsenal_F.C._season.md"
    if season_path.exists():
        content = season_path.read_text(encoding="utf-8")

        scorecards = extract_scorecard_chunks(content, match_lookup)
        print(f"Season article → {len(scorecards)} scorecard chunks")
        all_chunks.extend(scorecards)

        narratives = extract_narrative_chunks(content, match_lookup)
        print(f"Season article → {len(narratives)} narrative chunks")
        all_chunks.extend(narratives)
    else:
        print(f"WARNING: {season_path} not found", file=sys.stderr)

    # --- FA Premier League article ---
    pl_path = WIKI_DIR / "2003–04_FA_Premier_League.md"
    if pl_path.exists():
        pl_chunks = chunk_generic_article(pl_path, "fa_premier_league", match_id=None)
        print(f"FA PL article → {len(pl_chunks)} paragraph chunks")
        all_chunks.extend(pl_chunks)
    else:
        print(f"WARNING: {pl_path} not found", file=sys.stderr)

    # --- Individual match articles ---
    # Any .md file that isn't one of the season/league articles
    known = {season_path.name, pl_path.name}
    individual_matches = {
        "Battle_of_Old_Trafford_(2003).md": "3749087",  # Man Utd match_id (update if needed)
    }

    for fname, match_id_hint in individual_matches.items():
        fpath = WIKI_DIR / fname
        if fpath.exists():
            # Try to resolve match_id from lookup first; hint as fallback
            label = fname.replace(".md", "").replace("(", "").replace(")", "").replace(" ", "_")
            ind_chunks = chunk_generic_article(fpath, label, match_id=match_id_hint)
            print(f"{fname} → {len(ind_chunks)} paragraph chunks")
            all_chunks.extend(ind_chunks)
        else:
            print(f"WARNING: {fpath} not found", file=sys.stderr)

    # --- Write output ---
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        for chunk in all_chunks:
            f.write(json.dumps(chunk, ensure_ascii=False) + "\n")


    print(f"\nTotal Wikipedia chunks: {len(all_chunks)}")
    print(f"Output: {OUT_FILE}")


if __name__ == "__main__":
    main()
