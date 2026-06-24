"""Re-clean BBC report HTML into paragraph-ready prose.

Per decisions.md 2026-05-24, Sub-decision 2: re-clean BBC now rather than chunk
noisy and trace failures back later.
Per Vasilis 2026-05-24: keep transfer roundups, tag with subtype.

Subtype classification:
    - Title contains "N-N" scoreline → match_report
    - Title contains "transfer" → transfer_roundup
    - Otherwise → other
"""
from __future__ import annotations
import json
import re
from collections import Counter
from pathlib import Path
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = ROOT / "data" / "corpus" / "reports" / "bbc"
OUTPUT_DIR = ROOT / "data" / "corpus" / "reports" / "bbc_cleaned"

NAV_CRUFT_EXACT = {
    "Sport Homepage", "Football", "Cricket", "Rugby Union", "Rugby League",
    "Tennis", "Golf", "Motorsport", "Boxing", "Athletics", "Snooker",
    "Racing", "Cycling", "Disability Sport", "Other sport...", "Horse Racing",
    "Disability sport", "Olympics 2012", "Sport Relief",
    "Premier League", "Championship", "League One", "League Two", "Non League",
    "FA Cup", "League Cup", "Scottish Premier", "Scottish League", "Scottish Cups",
    "Welsh", "Irish", "Europe", "African", "Women",
    "Football Focus", "Match of the Day", "Final Score", "World Football",
    "Skills", "Laws & Equipment", "Get Involved", "Your Game",
    "Five Live>>", "Daily E-mail", "Mobiles", "Fun and Games", "Question of Sport",
    "CHOOSE A SPORT", "Select", "RELATED BBC SITES", "NEWS", "WEATHER",
    "E-mail this to a friend", "Printable version", "Back to top",
    "Help", "Low Graphics version", "Change Edition", "MMIX",
    "About the BBC", "News sources", "Privacy & Cookies Policy", "Contact us",
    "E-mail services", "Sport on mobiles/PDAs",
    "BBC Sport Academy >>", "BBC News >>", "BBC Weather >>",
    "Home", "News", "Sport", "Radio", "TV", "Weather", "Languages",
    "Live Scores", "Results", "Fixtures", "Table", "Top Scorers", "Predictor",
    "Gossip", "Live Videprinter", "My Club", "TRANSFERS ARCHIVE",
    "LATEST MOVES", "IN PICTURES", "MONTH-BY-MONTH", "Choose month",
    "WATCH AND LISTEN", "BBC London sport", "Official club website",
    "ARSENAL", "LIVERPOOL", "ALSO IN THIS SECTION",
    "Published", "Share", "close panel", "Share page", "Copy link", "About sharing",
    "Skip to main content", "Access keys help", "A-Z index", "BBC logo",
    "Sport Front Page", "Teams", "Statistics", "Internationals",
    "Champions League", "Uefa Cup", "Eng Prem", "Eng Div 1", "Eng Div 2", "Eng Div 3",
    "Eng Conf", "Scot Prem", "Scottish Cup", "Scot Div 1", "Scot Div 2", "Scot Div 3",
    "AUDIO/VIDEO",
}

NAV_CRUFT_PATTERNS = [
    re.compile(r"^Last Updated: .* GMT .* UK$"),
    re.compile(r"^---+$"),
    re.compile(r"^-{3,}.*-{3,}$"),
    re.compile(r"^N Ireland|Scotland|Wales$"),
    re.compile(r"^\d+ \w+ \d{4}$"),
    re.compile(r"^By\s+[A-Z][a-z]+( [A-Z][a-z]+)+\s*$"),
    re.compile(r"^[A-Z][a-z]+ \d{1,2} \w+, \d{4}, \d{1,2}:\d{2} GMT$"),
]


def classify_subtype(title):
    if re.search(r"\b\d+-\d+\b", title):
        return "match_report"
    if "transfer" in title.lower():
        return "transfer_roundup"
    return "other"


def extract_article_body(soup, article_title):
    article = soup.find("article")
    if article:
        return article.get_text(separator="\n", strip=True)

    candidates = []
    for t in soup.find_all("table"):
        txt = t.get_text(separator=" ", strip=True)
        idx = txt.find(article_title)
        if idx >= 0:
            candidates.append((idx, len(txt), t))
    if not candidates:
        return None
    near_top = [c for c in candidates if c[0] < 50]
    if near_top:
        near_top.sort(key=lambda x: (x[0], -x[1]))
        return near_top[0][2].get_text(separator="\n", strip=True)
    # Fallback: smallest table containing the title (innermost wrapper = article body).
    candidates.sort(key=lambda x: (x[1], x[0]))
    return candidates[0][2].get_text(separator="\n", strip=True)


def clean_lines(raw):
    out = []
    for line in raw.split("\n"):
        line = line.strip()
        if not line:
            continue
        if line in NAV_CRUFT_EXACT:
            continue
        if any(p.match(line) for p in NAV_CRUFT_PATTERNS):
            continue
        if len(line) < 15 and not re.search(r"\d", line):
            continue
        if line.lower() in ("more arsenal reaction", "more liverpool reaction",
                            "highbury photos", "more reaction"):
            continue
        out.append(line)
    return out


def process_one(html_path):
    soup = BeautifulSoup(html_path.read_text(encoding="utf-8", errors="ignore"), "html.parser")
    title_tag = soup.find("title")
    if not title_tag:
        return None
    title_text = title_tag.get_text(strip=True)
    parts = [p.strip() for p in title_text.split("|") if p.strip()]
    article_title = parts[-1] if parts else title_text
    article_title = re.sub(r"\s*-\s*BBC Sport\s*$", "", article_title, flags=re.IGNORECASE)

    raw = extract_article_body(soup, article_title)
    if not raw:
        return None
    lines = clean_lines(raw)
    if len(lines) < 2:
        return None

    subtype = classify_subtype(article_title)
    cleaned_text = "\n\n".join(lines)
    return {
        "basename": html_path.stem,
        "title": article_title,
        "subtype": subtype,
        "source_html": str(html_path.relative_to(ROOT)),
        "cleaned_text": cleaned_text,
        "line_count": len(lines),
        "char_count": len(cleaned_text),
    }


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    html_files = sorted(INPUT_DIR.glob("*.html"))
    print(f"Found {len(html_files)} BBC HTML files in {INPUT_DIR.relative_to(ROOT)}")

    subtype_counts = Counter()
    line_counts = []
    failures = []

    for html_path in html_files:
        result = process_one(html_path)
        if result is None:
            failures.append((html_path.name, "no article body extracted"))
            continue
        text_path = OUTPUT_DIR / f"{result['basename']}.txt"
        meta_path = OUTPUT_DIR / f"{result['basename']}.meta.json"
        text_path.write_text(result["cleaned_text"], encoding="utf-8")
        meta_path.write_text(json.dumps({
            "basename": result["basename"],
            "title": result["title"],
            "subtype": result["subtype"],
            "source_html": result["source_html"],
            "line_count": result["line_count"],
            "char_count": result["char_count"],
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        subtype_counts[result["subtype"]] += 1
        line_counts.append(result["line_count"])

    print(f"\nWrote {sum(subtype_counts.values())} cleaned BBC articles to {OUTPUT_DIR.relative_to(ROOT)}/")
    print("\nSubtype counts:")
    for st, n in sorted(subtype_counts.items()):
        print(f"  {n:>3}  {st}")

    if line_counts:
        line_counts.sort()
        print(f"\nPer-article line counts:")
        print(f"  min     {line_counts[0]}")
        print(f"  median  {line_counts[len(line_counts) // 2]}")
        print(f"  max     {line_counts[-1]}")
        print(f"  mean    {sum(line_counts) / len(line_counts):.0f}")

    if failures:
        print(f"\nFailures ({len(failures)}):")
        for name, reason in failures:
            print(f"  {name}: {reason}")
    else:
        print("\nAll articles processed without error.")


if __name__ == "__main__":
    main()
