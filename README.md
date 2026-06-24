# Soccer Eval Lab

A retrieval-augmented Q&A system over one Premier League team's last ~20 matches — built as the vehicle for the actual deliverable: a rigorous offline evaluation harness following the error-analysis-first methodology of Hamel Husain, Shreya Shankar, and Ankur Goyal.

> **Status:** In progress. Phase 1 of 4. Methodology and scaffolding are stable; eval artifacts and the v1 → v2 result will land in Phases 2–4. This README is updated as work proceeds.

---

## What this is

Project 1 of a 6-project portfolio I'm building to move from B2B SaaS Product Manager (at eSHARE, enterprise data sharing for Microsoft 365) into an AI Product Manager role at a frontier lab.

The product itself is small and intentionally so. The actual deliverable is the *methodology* applied end-to-end: deriving failure modes from real traces, encoding them as eval cases, calibrating an LLM judge against human labels, and shipping an improvement measured against a versioned eval suite — not against vibes.

The soccer corpus is a vehicle. The discipline is the asset. The same playbook transfers to legal contracts, customer support, healthcare summarisation, or anything else.

---

## Methodology

This project follows three primary sources, applied literally rather than loosely.

- **Hamel Husain** — error analysis precedes evals. Generate real traces, review by hand, write open-coded prose notes, cluster into axial codes (failure modes), *then* write evals anchored to observed failures. ([Field Guide to Rapidly Improving AI Products](https://hamel.dev/blog/posts/field-guide/))
- **Ankur Goyal** — every eval is *data + task + scores*. Scores are categorical (binary or A/B/C), never numeric. Evals are the new PRD. ([Eval-from-scratch on the Aakash Gupta podcast](https://www.news.aakashg.com/p/anker-goyal))
- **Shreya Shankar et al.** — LLM judges are not trustworthy on their own. They must be aligned with human labels and re-validated when criteria drift. ([*Who Validates the Validators?* UIST 2024](https://people.eecs.berkeley.edu/~bjoern/papers/shankar-validators-uist2024.pdf))

The full methodology is documented in [`MENTOR.md`](./MENTOR.md), which is also the operating contract for the AI mentor (Cowork) collaborating on this build.

---

## The system being evaluated

A deliberately rough v0 RAG, chosen so it fails in interesting and studyable ways.

- **Corpus.** Match reports, Wikipedia summaries, and StatsBomb open data for one Premier League team's last ~20 matches.
- **Retrieval.** Hybrid — BM25 (lexical) + `sentence-transformers/all-MiniLM-L6-v2` (semantic) — combined via reciprocal rank fusion.
- **Generation.** `claude-sonnet-4-20250514` with a minimal prompt; verbose enough to surface failure modes, not so engineered that it hides them.
- **Output.** Free-text answer plus citations to retrieved passages.

The point of v0 is not quality. It's to produce a trace set that contains real failure modes for error analysis to surface.

---

## Repository structure

```
soccer-eval-lab/
├── src/
│   ├── rag/                    # v0 RAG: indexing, retrieval, generation
│   ├── runner.py               # End-to-end query → trace pipeline
│   └── schemas.py              # Query and RAGResponse contracts
├── data/
│   ├── corpus/                 # Raw + chunked match reports, Wikipedia, StatsBomb
│   ├── traces/                 # One JSON per query × system version
│   ├── queries.jsonl           # 30–50 query specimens (Phase 2 input)
│   ├── open_codes.md           # Prose notes on individual traces (Phase 2)
│   ├── axial_codes.md          # Clustered failure modes (Phase 2)
│   ├── eval_cases.jsonl        # Formal eval cases (Phase 3)
│   └── labels.jsonl            # Human ground-truth labels (Phase 3)
├── evals/
│   ├── checks/                 # Code-based deterministic checks
│   ├── judges/                 # LLM-as-judge prompts + runner
│   └── results/                # Per-version run results, TPR/TNR metrics
├── scripts/
│   ├── 01_build_index.py
│   ├── 02_generate_traces.py
│   ├── 03_run_evals.py
│   └── 04_export_site_data.py
├── docs/                       # GitHub Pages root (static trace viewer)
├── MENTOR.md                   # Operating contract for the AI mentor
├── decisions.md                # Transparent record of every non-obvious choice
├── memo.md                     # PM memo (Phase 4)
└── SYSTEM_CARD.md              # Intended use, known failure modes, residual risks (Phase 4)
```

The directory order encodes the methodology: queries → traces → open codes → axial codes → eval cases → labels → judges → results. A reviewer should be able to walk the folders left-to-right and see Hamel's process in action.

---

## Phases

| Phase | Days  | Output                                                            | Status        |
|-------|-------|-------------------------------------------------------------------|---------------|
| 1     | 1–3   | Repo scaffold, v0 RAG, input/output schemas, smoke test           | In progress   |
| 2     | 4–6   | 30–50 traces, open codes, axial codes (failure mode taxonomy)     | Not started   |
| 3     | 7–10  | 50–100 eval cases, code-based checks, calibrated LLM judge        | Not started   |
| 4     | 11–14 | GitHub Pages site, PM memo, System Card, v1 → v2 fix and re-eval  | Not started   |

---

## Key results

*Phases 2–4 will populate this section. Until then, claims here would not be earned.*

- Failure mode taxonomy (axial codes): TBD — Phase 2.
- Judge calibration (TPR / TNR vs human labels): TBD — Phase 3. Target ≥ 0.85 on both.
- Haiku-vs-Sonnet judge cost lever: TBD — Phase 3.
- Top failure mode and v2 fix decision: TBD — Phase 4.
- v1 → v2 measured delta: TBD — Phase 4.

---

## How to reproduce

```bash
# Clone
git clone https://github.com/<username>/soccer-eval-lab.git
cd soccer-eval-lab

# Environment
python3.11 -m venv .venv
source .venv/bin/activate
pip install -e .

# API key
cp .env.example .env
# Add your ANTHROPIC_API_KEY to .env

# Build the index
python scripts/01_build_index.py

# Generate traces from queries.jsonl
python scripts/02_generate_traces.py

# Run the eval suite (Phase 3+)
python scripts/03_run_evals.py

# Export results to /docs for GitHub Pages
python scripts/04_export_site_data.py
```

Every trace, every eval case, every label, and every result is in the repo. Nothing is hidden behind a service the reviewer can't run themselves.

---

## How I'm working

I'm doing this with an AI mentor — Cowork in the IDE, occasionally Claude Code for heavier multi-file work — operating from the contract in [`MENTOR.md`](./MENTOR.md). The hard rule: the mentor builds the engineering scaffolding; I write every artifact that signals product judgment — open codes, axial codes, eval cases, judge prompts, hand-labels, the memo, the System Card, and every entry in `decisions.md`. If the mentor wrote those for me, the project would be worthless as a portfolio piece.

See `decisions.md` for the transparent record of every non-obvious choice and its reasoning.

---

## Acknowledgements

This project is methodologically downstream of work by Hamel Husain, Shreya Shankar (and the EvalGen team at UC Berkeley), and Ankur Goyal. Any sharpness in the approach is theirs; any clumsiness is mine.

---

## License

MIT. Take it, adapt it to your domain, replace the soccer corpus with whatever you actually care about, and run the methodology end-to-end. That's the point.
