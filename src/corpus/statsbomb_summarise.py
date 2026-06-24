"""StatsBomb event-data summariser. Deterministic templating, no LLM calls."""
from __future__ import annotations
import json
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class Chunk:
    chunk_id: str
    source_type: str
    source_path: str
    match_id: str
    text: str
    meta: dict = field(default_factory=dict)

    def to_dict(self):
        return {"chunk_id": self.chunk_id, "source_type": self.source_type,
                "source_path": self.source_path, "match_id": self.match_id,
                "text": self.text, "meta": self.meta}


def _ordinal(n):
    if 10 <= n % 100 < 20:
        suffix = "th"
    else:
        suffix = {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _lane(y):
    if y < 26.7: return "right flank"
    if y < 53.3: return "central"
    return "left flank"


def _match_header(m):
    home = m["home_team"]["home_team_name"]; away = m["away_team"]["away_team_name"]
    return f'{home} {m["home_score"]}, {away} {m["away_score"]} ({m["match_date"]}, Premier League 2003-04).'


def _resolve_assist(goal_event, all_events):
    kp = goal_event.get("shot", {}).get("key_pass_id")
    if not kp: return None
    for e in all_events:
        if e["id"] == kp:
            return e.get("player", {}).get("name")
    return None


def build_match_summary(m, events, match_id, events_path):
    home = m["home_team"]["home_team_name"]; away = m["away_team"]["away_team_name"]
    hs, as_ = m["home_score"], m["away_score"]; date = m["match_date"]
    stadium = m.get("stadium", {}).get("name", "an unspecified venue")
    week = m.get("match_week")
    home_mgr = m["home_team"]["managers"][0]["name"] if m["home_team"].get("managers") else "unknown"
    away_mgr = m["away_team"]["managers"][0]["name"] if m["away_team"].get("managers") else "unknown"
    if hs > as_: outcome = f"{home} won {hs}-{as_}."
    elif as_ > hs: outcome = f"{away} won {as_}-{hs}."
    else: outcome = f"The match ended {hs}-{as_}."
    week_phrase = f" (match week {week})" if week else ""
    text = (f"{home} v {away}, Premier League 2003-04, {date}, {stadium}{week_phrase}. "
            f"Final score: {home} {hs}, {away} {as_}. {outcome} "
            f"Managers: {home_mgr} ({home}), {away_mgr} ({away}).")
    return Chunk(f"statsbomb_{match_id}_match_summary", "statsbomb", events_path, match_id, text,
                 {"chunk_type": "match_summary", "date": date, "home_team": home, "away_team": away,
                  "home_score": hs, "away_score": as_})


def build_goals_and_scoring(m, events, match_id, events_path):
    header = _match_header(m)
    home = m["home_team"]["home_team_name"]; away = m["away_team"]["away_team_name"]
    regular = [e for e in events if e.get("type", {}).get("name") == "Shot"
               and e.get("shot", {}).get("outcome", {}).get("name") == "Goal"]
    ogs_against = [e for e in events if e.get("type", {}).get("name") == "Own Goal Against"]
    all_goals = ([{"event": e, "is_own": False} for e in regular]
                 + [{"event": e, "is_own": True} for e in ogs_against])
    all_goals.sort(key=lambda g: g["event"]["index"])

    if not all_goals:
        text = f"Goals — {header} The match finished goalless; no goals were scored by either side."
        return Chunk(f"statsbomb_{match_id}_goals_and_scoring", "statsbomb", events_path, match_id, text,
                     {"chunk_type": "goals_and_scoring", "goal_count": 0, "own_goal_count": 0,
                      "date": m["match_date"]})

    lines = [f"Goals — {header}"]
    for i, g in enumerate(all_goals):
        e = g["event"]; minute = e["minute"]
        if g["is_own"]:
            culprit = e.get("player", {}).get("name", "unknown player")
            culprit_team = e["team"]["name"]
            beneficiary = away if culprit_team == home else home
            pattern = e["play_pattern"]["name"]
            pattern_clean = pattern.removeprefix("From ")
            pattern_phrase = "" if pattern == "Regular Play" else f" (from {pattern_clean.lower()})"
            lines.append(f"{_ordinal(i+1)} goal, {_ordinal(minute)} minute: own goal by "
                         f"{culprit} ({culprit_team}){pattern_phrase}, credited to {beneficiary}.")
        else:
            scorer = e.get("player", {}).get("name", "unknown player")
            team = e["possession_team"]["name"]
            body = e["shot"]["body_part"]["name"]
            technique = e["shot"]["technique"]["name"]
            pattern = e["play_pattern"]["name"]
            xg = e["shot"]["statsbomb_xg"]
            assister = _resolve_assist(e, events)
            if body == "Head":
                shot_phrase = "headed home"
            else:
                tech_phrase = "" if technique == "Normal" else f" {technique.lower()}"
                shot_phrase = f"finished with a {body.lower()}{tech_phrase}"
            assist_phrase = f" Assisted by {assister}." if assister else ""
            pattern_clean = pattern.removeprefix("From ")
            pattern_phrase = "" if pattern == "Regular Play" else f" (from {pattern_clean.lower()})"
            lines.append(f"{_ordinal(i+1)} goal, {_ordinal(minute)} minute: {scorer} ({team}) "
                         f"{shot_phrase}{pattern_phrase}, xG {xg:.2f}.{assist_phrase}")

    text = " ".join(lines)
    return Chunk(f"statsbomb_{match_id}_goals_and_scoring", "statsbomb", events_path, match_id, text,
                 {"chunk_type": "goals_and_scoring", "goal_count": len(all_goals),
                  "own_goal_count": sum(1 for g in all_goals if g["is_own"]),
                  "date": m["match_date"]})


def build_shots_and_chances(m, events, match_id, events_path):
    header = _match_header(m)
    home = m["home_team"]["home_team_name"]; away = m["away_team"]["away_team_name"]
    ON_TARGET = {"Goal", "Saved", "Saved To Post", "Saved to Post"}
    shots = [e for e in events if e.get("type", {}).get("name") == "Shot"]

    def stats(team_name):
        team_shots = [s for s in shots if s["possession_team"]["name"] == team_name]
        on_t = sum(1 for s in team_shots if s["shot"]["outcome"]["name"] in ON_TARGET)
        xg = sum(s["shot"]["statsbomb_xg"] for s in team_shots)
        lanes = {"right flank": [0, 0.0], "central": [0, 0.0], "left flank": [0, 0.0]}
        for s in team_shots:
            loc = s.get("location") or [0, 0]
            ln = _lane(loc[1]); lanes[ln][0] += 1; lanes[ln][1] += s["shot"]["statsbomb_xg"]
        return {"shots": len(team_shots), "on_target": on_t, "xg": xg, "lanes": lanes}

    h = stats(home); a = stats(away)

    def lane_phrase(s, team):
        parts = []
        for ln in ("right flank", "central", "left flank"):
            n, xg = s["lanes"][ln]
            if n > 0: parts.append(f"{n} from the {ln} (xG {xg:.2f})")
        if not parts: return f"{team} took no shots."
        return f"{team}'s shot distribution: " + "; ".join(parts) + "."

    text = (f"Shots and chances — {header} "
            f"{home} took {h['shots']} shots ({h['on_target']} on target, total xG {h['xg']:.2f}). "
            f"{away} took {a['shots']} shots ({a['on_target']} on target, total xG {a['xg']:.2f}). "
            f"{lane_phrase(h, home)} {lane_phrase(a, away)} "
            "Lanes are reported from the shooting team's attacking perspective "
            "(right flank: y 0-27, central: 27-53, left flank: 53-80).")
    return Chunk(f"statsbomb_{match_id}_shots_and_chances", "statsbomb", events_path, match_id, text,
                 {"chunk_type": "shots_and_chances", "date": m["match_date"],
                  "home_shots": h["shots"], "away_shots": a["shots"],
                  "home_xg": round(h["xg"], 3), "away_xg": round(a["xg"], 3)})


def build_disciplinary(m, events, match_id, events_path):
    header = _match_header(m)
    cards = []
    for e in events:
        card = None
        if e.get("type", {}).get("name") == "Foul Committed":
            card = e.get("foul_committed", {}).get("card", {}).get("name")
        elif e.get("type", {}).get("name") == "Bad Behaviour":
            card = e.get("bad_behaviour", {}).get("card", {}).get("name")
        if card:
            cards.append({"minute": e["minute"],
                          "player": e.get("player", {}).get("name", "unknown player"),
                          "team": e["team"]["name"], "card": card})
    cards.sort(key=lambda c: c["minute"])

    if not cards:
        text = f"Disciplinary — {header} No yellow or red cards were issued in this match."
        return Chunk(f"statsbomb_{match_id}_disciplinary", "statsbomb", events_path, match_id, text,
                     {"chunk_type": "disciplinary", "card_count": 0, "date": m["match_date"]})

    by_team = defaultdict(lambda: {"Yellow Card": 0, "Red Card": 0, "Second Yellow": 0})
    for c in cards: by_team[c["team"]][c["card"]] += 1
    agg_phrases = []
    for team, counts in by_team.items():
        bits = []
        if counts["Yellow Card"]: bits.append(f"{counts['Yellow Card']} yellow")
        if counts["Second Yellow"]: bits.append(f"{counts['Second Yellow']} second-yellow")
        if counts["Red Card"]: bits.append(f"{counts['Red Card']} red")
        agg_phrases.append(f"{team}: {', '.join(bits)}")
    detail_lines = [f"{_ordinal(c['minute'])} minute — {c['player']} ({c['team']}), {c['card'].lower()}"
                    for c in cards]
    text = (f"Disciplinary — {header} Card totals: {'; '.join(agg_phrases)}. "
            f"Bookings in chronological order: {'. '.join(detail_lines)}.")
    return Chunk(f"statsbomb_{match_id}_disciplinary", "statsbomb", events_path, match_id, text,
                 {"chunk_type": "disciplinary", "card_count": len(cards), "date": m["match_date"]})


def build_substitutions_and_tactics(m, events, lineups, match_id, events_path):
    header = _match_header(m)
    home = m["home_team"]["home_team_name"]; away = m["away_team"]["away_team_name"]

    def xi(team_name):
        team = next((t for t in lineups if t["team_name"] == team_name), None)
        if not team: return []
        out = []
        for p in team["lineup"]:
            for pos in p.get("positions", []):
                if pos.get("from") == "00:00":
                    out.append(f"{p['player_name']} ({pos['position']})")
                    break
        return out

    home_xi = xi(home); away_xi = xi(away)
    subs = sorted([e for e in events if e.get("type", {}).get("name") == "Substitution"],
                  key=lambda e: (e["minute"], e["second"]))
    sub_lines = []
    for s in subs:
        out_p = s.get("player", {}).get("name", "unknown player")
        in_p = s["substitution"]["replacement"]["name"]
        team = s["team"]["name"]
        sub_lines.append(f"{_ordinal(s['minute'])} minute — {team}: {in_p} replaced {out_p} "
                         f"({s['substitution']['outcome']['name'].lower()} change)")
    sub_phrase = f"Substitutions: {'. '.join(sub_lines)}." if sub_lines else "No substitutions were recorded."
    text = (f"Substitutions and tactics — {header} "
            f"Starting XI for {home}: {'; '.join(home_xi)}. "
            f"Starting XI for {away}: {'; '.join(away_xi)}. {sub_phrase}")
    return Chunk(f"statsbomb_{match_id}_substitutions_and_tactics", "statsbomb", events_path, match_id, text,
                 {"chunk_type": "substitutions_and_tactics", "date": m["match_date"],
                  "substitution_count": len(subs)})


def build_possession_and_pressing(m, events, match_id, events_path):
    header = _match_header(m)
    home = m["home_team"]["home_team_name"]; away = m["away_team"]["away_team_name"]

    def cnt(t, team):
        return sum(1 for e in events if e.get("type", {}).get("name") == t
                   and e.get("team", {}).get("name") == team)

    def pass_stats(team):
        team_passes = [e for e in events if e.get("type", {}).get("name") == "Pass"
                       and e.get("team", {}).get("name") == team]
        total = len(team_passes)
        completed = sum(1 for p in team_passes if not p.get("pass", {}).get("outcome"))
        return total, completed

    h_total, h_comp = pass_stats(home); a_total, a_comp = pass_stats(away)
    tp = h_total + a_total
    h_share = h_total / tp * 100 if tp else 0; a_share = a_total / tp * 100 if tp else 0
    h_acc = h_comp / h_total * 100 if h_total else 0; a_acc = a_comp / a_total * 100 if a_total else 0
    h_pr = cnt("Pressure", home); a_pr = cnt("Pressure", away)
    h_rec = cnt("Ball Recovery", home); a_rec = cnt("Ball Recovery", away)

    text = (f"Possession and pressing — {header} "
            f"{home} attempted {h_total} passes ({h_comp} completed, {h_acc:.0f}% accuracy) "
            f"for {h_share:.0f}% possession share. "
            f"{away} attempted {a_total} passes ({a_comp} completed, {a_acc:.0f}% accuracy) "
            f"for {a_share:.0f}% possession share. "
            f"Pressing intensity: {home} applied pressure on {h_pr} occasions and recovered the ball {h_rec} times; "
            f"{away} applied pressure on {a_pr} occasions and recovered the ball {a_rec} times.")
    return Chunk(f"statsbomb_{match_id}_possession_and_pressing", "statsbomb", events_path, match_id, text,
                 {"chunk_type": "possession_and_pressing", "date": m["match_date"],
                  "home_possession_share": round(h_share, 1),
                  "away_possession_share": round(a_share, 1)})


def summarise_match(match_id, events_path, lineups_path, match_meta):
    events = json.loads(Path(events_path).read_text(encoding="utf-8"))
    lineups = json.loads(Path(lineups_path).read_text(encoding="utf-8"))
    return [
        build_match_summary(match_meta, events, match_id, str(events_path)),
        build_goals_and_scoring(match_meta, events, match_id, str(events_path)),
        build_shots_and_chances(match_meta, events, match_id, str(events_path)),
        build_disciplinary(match_meta, events, match_id, str(events_path)),
        build_substitutions_and_tactics(match_meta, events, lineups, match_id, str(events_path)),
        build_possession_and_pressing(match_meta, events, match_id, str(events_path)),
    ]


def load_matches_index(matches_path):
    data = json.loads(Path(matches_path).read_text(encoding="utf-8"))
    return {str(m["match_id"]): m for m in data}
