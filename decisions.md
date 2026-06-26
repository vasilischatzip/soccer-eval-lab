# decisions.md

The running log of every non-obvious choice made on this project, with reasoning.

**Why this file exists**
A portfolio reviewer will read this file to judge my thinking as a PM. Every entry should answer four questions:

What was the decision? A clear, one-line choice.
What did I consider? The alternatives I rejected.
Why this one? Reasoning, grounded in the methodology canon (Hamel Husain, Ankur Goyal, Shreya Shankar) where applicable.
What does this enable or foreclose? The honest trade-off.

This file is mine — every entry written in my own voice, not by AI. Though, I used AI to rephrase some of my entries for better English once I am not a native speaker. Every single input is mine and not AI generated.

# Decision log

## 2026-06-26 — Generator model: claude-sonnet-4-6 (forced migration from retired Sonnet 4)

**Context.** The project was originally built to generate with `claude-sonnet-4-20250514` (Claude Sonnet 4). When I ran trace generation, the API returned a 404 — that snapshot has been retired — so changing the model was forced, not optional. (My credits and API key were fine; only the model string was stale.)

**Decision.** Use `claude-sonnet-4-6` (Claude Sonnet 4.6) as the v0 generator, called via the Anthropic API.

**What I considered.**
- A local Llama model. Rejected: I need a stronger model both for the generated traces and, later, for the LLM-as-judge. A local model would also bring hardware and infrastructure friction, and it would cost me the frontier-API signal this portfolio is meant to demonstrate.
- A larger reasoning model (Opus). Rejected on cost and sufficiency: Sonnet 4.6 is more than enough for the tasks here, and Opus is considerably more expensive with no payoff I need at this stage.
- Staying on Sonnet 4. Not possible — it is retired.

**Why this one.** Sonnet 4.6 is sufficiently capable for both generation and judging in this project, and its API cost is low relative to Opus. It also keeps the system on a frontier API, which is part of the point of the portfolio.

**What it enables or forecloses.** Sonnet 4.6 is a stronger model than the Sonnet 4 the project was originally built around, so v0 may fail less often than the playbook anticipated. That directly shapes the error analysis I am about to do — I may see fewer, or different, failure modes — and I will keep it in mind when reading the traces.

## 2026-05-24 — Chunking strategy for the three-source corpus

**Context.** With the corpus scoped to Premier League only (revised 2026-05-23), each match now has material from three source types: StatsBomb event data, Wikipedia match articles, and BBC/Guardian reports. Before building the chunker, four decisions need to be locked: how to shape the StatsBomb layer, whether to re-clean BBC articles, what to do with Wikipedia tables, and what granularity to chunk the clean prose at.

**Decision.** See two sub-decisions below.

**Sub-decision 1 — StatsBomb prose strategy:** one match = several typed chunks.
Rather than flattening each match into a single narrative blob, I'll generate multiple chunks per match, each covering a different aspect — e.g., goals and assists, possession and passing, defensive actions, set pieces. This is more coding upfront, but it gives RAG a better chance of retrieving the right slice of structured data for a specific question. A single mega-summary would force the model to sift through everything every time, and shorter typed chunks align better with how people actually ask questions about matches ("who scored" is a different retrieval need from "how did they press").

**Sub-decision 2 — BBC:** re-clean now. Wikipedia tables: convert to prose.
The BBC articles still have table markup tangled into the body text from the initial scrape. Rather than chunking noisy and waiting for open coding to surface it as a failure mode, I'll rerun the cleaner now to extract just the article body cleanly. Fixing a known data quality issue before chunking is cheaper than diagnosing retrieval failures later and tracing them back to dirty input.
For Wikipedia, the tables (lineups, match details, score boxes) carry useful structured information but don't chunk well as raw table markup. I'll convert them to prose so they sit naturally alongside the rest of the article text and are retrievable in the same way.
Sub-decision 3 — Chunking granularity: paragraph-level.
I'll chunk the clean prose at paragraph boundaries rather than using sliding windows or a hybrid approach. Paragraphs are natural semantic units in match reporting — a paragraph about a first-half goal is already a coherent, self-contained passage. Sliding windows risk splitting a thought across two chunks or merging unrelated passages. Paragraph-level chunking is simpler to implement, easier to debug, and produces chunks whose boundaries a human reader would recognize.

**Trade-offs.**

Typed StatsBomb chunks mean more moving parts in the chunker and more chunks in the index, but retrieval precision should improve because each chunk has a narrower, well-defined scope.
Re-cleaning BBC now adds a preprocessing step before chunking can start, but avoids compounding a known issue into downstream evaluation.
Converting Wikipedia tables to prose risks losing some structural clarity (a lineup reads differently as a sentence than as a table), but keeps the chunking pipeline uniform — everything is prose, everything chunks the same way.
Paragraph-level chunking assumes the source material has reasonably consistent paragraph lengths. If some articles use very short or very long paragraphs, chunk sizes will vary. That's a risk to watch during initial inspection.

**Open questions.**

What's the right set of StatsBomb chunk types? Need to define the categories before writing the generator — too few and chunks are bloated, too many and the index fragments.
After re-cleaning BBC, do I need to spot-check a sample to confirm the table markup is fully stripped, or is one pass enough?
Will paragraph-level chunks from short match reports (e.g., 0-0 draws with minimal coverage) be too small to carry useful context on their own?

## 2026-05-23 — Revision: Champions League dropped from corpus (StatsBomb coverage gap)

**Context.** Sub-decision 1 (2026-05-22) scoped the corpus to Premier League + Champions League on the grounds that both competitions had full three-source coverage. During StatsBomb exploration, I discovered that their free dataset does not include Champions League matches for this team and season. Including Champions League would recreate the exact asymmetry problem I used to reject domestic cups — matches with Wikipedia and reports but no structured event data.

**Decision.** Revise Sub-decision 1: Premier League matches only.

**Reasoning.** The original case for Champions League rested on having reliable coverage across all three source types. That assumption turned out to be wrong for StatsBomb. Keeping Champions League in the corpus would mean some matches have events + encyclopedia + reporting while others only have encyclopedia + reporting. That inconsistency complicates eval design the same way FA Cup inclusion would have — any evaluation case that depends on the structured layer can't be asked about Champions League matches. Better to have a smaller, uniform corpus than a larger, uneven one.

**Trade-offs.** The corpus is now single-competition, which removes the European opposition angle entirely. I lose the ability to ask how the team performed against non-English sides with different tactical approaches.
On the other hand, every match in the corpus now genuinely has full three-source coverage, which simplifies match-level mapping and keeps eval design clean.
Sub-decisions 2 and 3 (Wikipedia scope, report sources) still hold — they just apply to a narrower set of matches now.

**Open questions.**

Does the Premier League alone provide enough match volume and tactical variety for meaningful RAG evaluation, or will the corpus feel thin?

## 2026-05-22 — Corpus acquisition scope

**Context.** Before ingestion runs, four scoping calls need to be locked: which cup competitions to cover, which Wikipedia articles to pull, which newspaper archives to use, and how to handle StatsBomb ingestion. All four interact — choosing a competition that one source doesn't cover creates gaps that ripple into eval design. This entry records the first three; StatsBomb ingestion strategy is still open.

**Options considered.**
- A: Premier League only.
- B: Premier League and Champions League
- C: Everything including FA Cup, League Cup and Charity Shield

**Decision.** See four sub-decisions below.

**Sub-decision 1** — Cup competitions: Premier League + Champions League.
I want to analyze the team's performance against English sides but also against European teams with a different footballing approach (Italian, Ukrainian/Russian, Spanish). Premier League and Champions League are the two competitions with the deepest, most reliable coverage across all three source types (StatsBomb, Wikipedia, match reports), so combining them gives a balanced, multi-source corpus without introducing coverage gaps.
Why not Premier League only: It would work, but I'd lose the chance to investigate how the team performed outside their national league against other nations' clubs.
Why not everything (FA Cup, League Cup, Charity Shield): StatsBomb does not cover English domestic cups, so including them would create an asymmetric corpus — some matches with structured event data plus prose, others with prose only. That asymmetry fragments eval design, because any evaluation case that depends on the structured layer can't be asked about cup-only matches. On top of that, domestic cups feature rotated squads and attract less analytical coverage, which would dilute the corpus without adding proportional insight.

**Sub-decision 2** — Wikipedia article scope: match articles only.
I'm keeping the pull tight to match-level pages. If I overextend and include player, manager, or club-season pages, I'll ingest career-spanning content that isn't specific to this season. The corpus is built around one year; every page should earn its place by being anchored to a match within that year.

**Sub-decision 3** — Archived reports: BBC + Guardian only.
I'm skipping The Times, Telegraph, and Independent archives because their coverage is patchier — paywalled, missing, or hard to scrape reliably. BBC and Guardian give consistent, freely accessible match reporting across both competitions. Two solid sources beat four uneven ones.

**Sub-decision 4** — StatsBomb ingestion strategy: Summarised to prose at ingestion. I want to keep it simple for now. One retrieval surface, one chunk type. Easier to reason about failures.
I'm skipping "Full event JSON as structured records" because I dont want to test retrieval failures but generation failures. Also, I am skipping Hybrid for now because it adds a lot of complexity at this stage.

**Trade-offs.**

- Limiting to two competitions means a smaller corpus, but every match in it has full three-source coverage (events, encyclopedia, reporting). That uniformity matters more for eval design than raw volume.
- Two report sources instead of five narrows the range of journalistic perspective, but ensures I'm not building on gaps and paywalls.
- Match-only Wikipedia scope sacrifices some biographical and tactical context that lives on player/manager pages, but keeps the corpus temporally focused on the season.

**Open questions.**

Will I be able to map a specific match correctly across three different datasets with different structures and naming conventions?
Will RAG retrieve passages from the right source type based on the prompt — e.g., pulling StatsBomb events for a statistical question and report prose for a narrative one?

## 2026-05-22 — Corpus scope: Arsenal 2003-04

**Context.** I am evaluating a RAG system built on this dataset. The goal is to build a reliable eval pipeline and surface failure modes through structured error analysis.

**Options considered.**
- A: Arsenal 2003–04 with full StatsBomb event data + Wikipedia + archived match reports — richest methodologically because structured event data plus prose surfaces failure modes neither source alone can produce;
- B: A recent PL team with Wikipedia + BBC/Guardian reports only, no StatsBomb — simpler, less ingestion work, but fewer failure-mode dimensions;
- C: A competition StatsBomb covers in depth (Champions League, World Cup, Euros) — same structured-plus-prose richness as A, different competition.

**Decision.** Option A.

**Reasoning.**
Open coding in Phase 2 requires me to recognise when the RAG is wrong. I can only recognise wrongness in a domain I know deeply. My domain knowledge is concentrated on this specific Arsenal squad — I have watched matches, I understand the tactics, I know player roles and weaknesses — which maximises my error-analysis signal in Phase 2.

Why not C: StatsBomb covers Champions League and World Cups equally well, but my recall is a lot weaker there. I'd lose the ability to catch subtle errors, which defeats the point.

Why not B: Dropping StatsBomb removes the structured event layer. Combining structured data with prose is precisely what exposes failure modes that neither source alone surfaces — e.g., a query that requires cross-referencing a match report narrative with underlying pass sequences.

**Trade-offs.**
- Old data: The 2003–04 dataset is two decades old. A reviewer could read this as not representative of how current models handle current information. I'm accepting that risk because the methodological goal — building and validating the eval pipeline — transfers regardless of season.
- Reviewer unfamiliarity: A reviewer who doesn't know this Arsenal squad can't independently verify my error judgments. Mitigation: I'll include a brief context section at the top of the site framing the team, key players, and tactical profile so a non-fan reviewer can follow the analysis.
- Corpus size: ~38 Premier League matches, possibly more if cup competitions are scoped in. Hamel's bar is roughly 100 traces. Whether this corpus supports 30–50 varied queries hitting genuinely different failure modes is an open question I need to stress-test early.

**Open questions.**
- Cup competitions (FA Cup, Champions League): in scope or out?
- Wikipedia article scope: match articles only, or also player pages / manager profile / season summary?
- Archived report sources: BBC + Guardian only, or wider?
- StatsBomb ingestion strategy: full event JSON, or summarised to prose at ingestion time?
---

*The next decision — corpus scope — goes above this one when I write it. Newest entries at the top.*
