"""
03b_chunk_reports.py

Chunks BBC and Guardian report files into passages for the RAG index.

Two sources, two strategies for match_id resolution:

BBC (data/corpus/reports/bbc_cleaned/*.txt)
  Each file has a companion .meta.json with title and subtype.
  - subtype == 'match_report': title encodes the scoreline ("Arsenal 4-2 Liverpool").
    Parse teams from title → look up match_id in StatsBomb data.
  - subtype == 'other' | 'transfer_roundup': useful context; match_id left null.
  Chunking: paragraph-level, skipping timeline event lines (e.g. "13 mins: ...").

Guardian (data/corpus/reports/guardian/*.md)
  Filename encodes date and article type: football_YYYY_mmm_DD_<type>.<section>.md
  - type == 'match': date → look up match_id in StatsBomb by match date.
  - type == 'newsstory' | 'comment': context; match_id left null.
  Chunking: paragraph-level after stripping navigation boilerplate.

Output: data/corpus/chunks_reports.jsonl  (same schema as chunks_statsbomb/wikipedia)
"""

import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent
BBC_DIR  = REPO_ROOT / "data" / "corpus" / "reports" / "bbc_cleaned"
GUAR_DIR = REPO_ROOT / "data" / "corpus" / "reports" / "guardian"
OUT_FILE = REPO_ROOT / "data" / "corpus" / "chunks_reports.jsonl"

MONTH_MAP = {
    "jan": "01", "feb": "02", "mar": "03", "apr": "04",
    "may": "05", "jun": "06", "jul": "07", "aug": "08",
    "sep": "09", "oct": "10", "nov": "11", "dec": "12",
}

# ---------------------------------------------------------------------------
# Match lookups
# ---------------------------------------------------------------------------

def load_match_lookup() -> tuple[dict, dict]:
    """
    Returns two lookups built from chunks_statsbomb.jsonl:
      by_teams: {(home_lower, away_lower): match_id}
      by_date:  {date_str: match_id}   (date_str = "YYYY-MM-DD")
    """
    sb_path = REPO_ROOT / "data" / "corpus" / "chunks_statsbomb.jsonl"
    by_teams: dict = {}
    by_date:  dict = {}
    with open(sb_path) as f:
        for line in f:
            d = json.loads(line)
            m = d.get("meta", {})
            if "home_team" in m and "away_team" in m:
                key = (m["home_team"].lower(), m["away_team"].lower())
                by_teams[key] = d["match_id"]
            if "date" in m:
                by_date[m["date"]] = d["match_id"]
    return by_teams, by_date


# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def clean_text(text: str) -> str:
    text = re.sub(r'\[([^\]]+)\]\([^)]+\)', r'\1', text)  # links → text
    text = re.sub(r'\[\d+\]', '', text)                    # footnote refs
    text = re.sub(r'!\[.*?\]\(.*?\)', '', text)            # images
    text = re.sub(r'\*\*([^*]+)\*\*', r'\1', text)        # bold
    text = re.sub(r'__([^_]+)__', r'\1', text)            # bold alt
    text = re.sub(r'[ \t]+', ' ', text)                   # collapse spaces
    text = re.sub(r'\n{3,}', '\n\n', text)                # max 2 newlines
    return text.strip()


def split_paragraphs(text: str) -> list[str]:
    paras = [p.strip() for p in re.split(r'\n\s*\n', text)]
    return [p for p in paras if len(p) > 50]


def is_boilerplate(para: str) -> bool:
    """Filter navigation/footer noise common in scraped HTML→MD."""
    signals = [
        "skip to main content", "skip to navigation",
        "print subscriptions", "search jobs", "sign in",
        "this article is more than", "have your say",
        "photos from the match", "606 pages",
        "topics", "reuse this content",
    ]
    low = para.lower()
    return any(s in low for s in signals) or len(para) < 40


def is_timeline_line(line: str) -> bool:
    """BBC match reports include structured timeline lines like '13 mins: Giggs...'
    These are too short to be useful chunks on their own; skip them."""
    return bool(re.match(r'^\d+\s*mins?:', line.strip(), re.IGNORECASE))


# ---------------------------------------------------------------------------
# BBC chunker
# ---------------------------------------------------------------------------

SCORE_TITLE_RE = re.compile(
    r'^(.+?)\s+(\d+)[-–](\d+)\s+(.+)$'
)

def teams_from_bbc_title(title: str) -> tuple[str, str] | None:
    """
    'Arsenal 4-2 Liverpool' → ('Arsenal', 'Liverpool')
    'Portsmouth 1-1 Arsenal' → ('Portsmouth', 'Arsenal')
    """
    m = SCORE_TITLE_RE.match(title.strip())
    if m:
        return m.group(1).strip(), m.group(4).strip()
    return None


def chunk_bbc_file(txt_path: Path, meta: dict,
                   by_teams: dict) -> list[dict]:
    content = txt_path.read_text(encoding="utf-8", errors="replace")

    # Strip timeline lines before paragraph splitting
    lines = [l for l in content.splitlines() if not is_timeline_line(l)]
    content = "\n".join(lines)
    content = clean_text(content)

    # Infer match_id for match reports
    match_id = None
    if meta.get("subtype") == "match_report":
        teams = teams_from_bbc_title(meta.get("title", ""))
        if teams:
            key = (teams[0].lower(), teams[1].lower())
            match_id = by_teams.get(key)
            if not match_id:
                # Try reversed (title sometimes lists away team first)
                key_r = (teams[1].lower(), teams[0].lower())
                match_id = by_teams.get(key_r)

    basename = txt_path.stem
    chunks = []
    for i, para in enumerate(split_paragraphs(content)):
        if is_boilerplate(para):
            continue
        chunk_id = f"bbc_{basename}_{i:03d}"
        chunks.append({
            "chunk_id": chunk_id,
            "source_type": "bbc_report",
            "source_path": str(txt_path),
            "match_id": match_id,
            "meta": {
                "chunk_type": "report_paragraph",
                "subtype": meta.get("subtype", "other"),
                "title": meta.get("title", ""),
                "paragraph_index": i,
            },
            "text": para,
        })
    return chunks


def process_bbc(by_teams: dict) -> list[dict]:
    all_chunks = []
    txt_files = sorted(BBC_DIR.glob("*.txt"))
    for txt_path in txt_files:
        meta_path = txt_path.with_suffix(".meta.json")
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else {}
        chunks = chunk_bbc_file(txt_path, meta, by_teams)
        all_chunks.extend(chunks)
    print(f"BBC → {len(txt_files)} files → {len(all_chunks)} chunks")
    return all_chunks


# ---------------------------------------------------------------------------
# Guardian chunker
# ---------------------------------------------------------------------------

# Filename pattern: football_YYYY_mmm_DD_<type>.<section>.md
GUAR_FNAME_RE = re.compile(
    r'football_(\d{4})_([a-z]{3})_(\d{2})_([a-z]+)\.'
)

def parse_guardian_filename(fname: str) -> tuple[str | None, str | None]:
    """
    Returns (date_str, article_type) or (None, None).
    date_str: 'YYYY-MM-DD'
    article_type: 'match' | 'newsstory' | 'comment' | ...
    """
    m = GUAR_FNAME_RE.match(fname)
    if not m:
        return None, None
    year, mon_abbr, day, atype = m.groups()
    month = MONTH_MAP.get(mon_abbr.lower())
    if not month:
        return None, None
    return f"{year}-{month}-{day}", atype


def strip_guardian_boilerplate(content: str) -> str:
    """Remove everything before the first real heading or paragraph."""
    # Guardian MD files start with nav/metadata; the article begins at # heading
    # or after the byline block.  Find the first # heading.
    heading_m = re.search(r'^# .+', content, re.MULTILINE)
    if heading_m:
        content = content[heading_m.start():]
    # Remove the heading itself (we keep the text, not the # marker)
    content = re.sub(r'^# .+\n', '', content, count=1)
    return content


def chunk_guardian_file(md_path: Path, by_date: dict) -> list[dict]:
    fname = md_path.name
    date_str, atype = parse_guardian_filename(fname)

    content = md_path.read_text(encoding="utf-8", errors="replace")
    content = strip_guardian_boilerplate(content)
    content = clean_text(content)

    # Infer match_id for match articles
    match_id = None
    if atype == "match" and date_str:
        match_id = by_date.get(date_str)
        # Guardian reports publish one day after the match; also try previous day
        if not match_id and date_str:
            from datetime import date, timedelta
            d = date.fromisoformat(date_str)
            prev = (d - timedelta(days=1)).isoformat()
            match_id = by_date.get(prev)

    basename = md_path.stem.replace(".", "_")
    chunks = []
    for i, para in enumerate(split_paragraphs(content)):
        if is_boilerplate(para):
            continue
        chunk_id = f"guardian_{basename}_{i:03d}"
        chunks.append({
            "chunk_id": chunk_id,
            "source_type": "guardian_report",
            "source_path": str(md_path),
            "match_id": match_id,
            "meta": {
                "chunk_type": "report_paragraph",
                "article_type": atype or "unknown",
                "date": date_str,
                "paragraph_index": i,
            },
            "text": para,
        })
    return chunks


def process_guardian(by_date: dict) -> list[dict]:
    all_chunks = []
    md_files = sorted(GUAR_DIR.glob("*.md"))
    for md_path in md_files:
        chunks = chunk_guardian_file(md_path, by_date)
        all_chunks.extend(chunks)
    print(f"Guardian → {len(md_files)} files → {len(all_chunks)} chunks")
    return all_chunks


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    by_teams, by_date = load_match_lookup()
    print(f"Loaded {len(by_teams)} team-pair lookups, {len(by_date)} date lookups")

    all_chunks: list[dict] = []
    all_chunks.extend(process_bbc(by_teams))
    all_chunks.extend(process_guardian(by_date))

    # Report match_id coverage
    with_id = sum(1 for c in all_chunks if c["match_id"])
    print(f"\nChunks with match_id: {with_id}/{len(all_chunks)}")

    with open(OUT_FILE, "w", encoding="utf-8") as f:
        for chunk in all_chunks:
            f.write(json.dumps(chunk, ensure_ascii=False) + "\n")

    print(f"Output: {OUT_FILE}")


if __name__ == "__main__":
    main()
