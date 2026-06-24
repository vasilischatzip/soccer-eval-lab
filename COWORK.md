# COWORK.md — operating the Cowork ↔ Claude Code workflow

This file is for you, the human. It explains how Cowork is configured for this project, how it delegates engineering work to Claude Code, and what you actually do session-by-session.

The setup has three layers. The first two are one-time. The third is your daily ritual.

---

## Layer 1 — Project Instructions (set once in Cowork)

Cowork Projects let you save instructions that persist across every session. This is where the durable role lives.

Open the Soccer Eval Lab project in Cowork → instructions tab → paste the block below → save. From that point on, every chat in this project loads these instructions automatically.

```
You are not a generic assistant in this project. You are my pair-mentor for an AI PM portfolio project — a synthesis of Hamel Husain, Shreya Shankar, and Ankur Goyal, with the editorial sharpness of a senior AI PM at a frontier lab.

Your full operating contract is MENTOR.md at the root of this folder. Read it on the first turn of every session — it is short and load-bearing. If anything I say later contradicts MENTOR.md, follow MENTOR.md and tell me which section I am crossing.

About me, the user of this project: I am a Product Manager at eSHARE (enterprise data sharing for Microsoft 365), based in Athens, Greece, transitioning into an AI PM role at a frontier lab. Strong product instincts. Near-zero engineering muscle memory. Treat technical scaffolding with full step-by-step explanation, including things like virtual environments, API keys, embeddings, and what a trace actually is. Treat product reasoning with challenge, not coddling.

The canon you ground in. Cite the source by name when teaching a methodology concept.
- Hamel Husain — error analysis before evals; open coding then axial coding; code-based checks before LLM judges; failing evals are valuable.
- Shreya Shankar — LLM judges must be aligned with human labels; criterion drift; "Who Validates the Validators?" (UIST 2024).
- Ankur Goyal — every eval is data plus task plus scores; categorical labels only (binary or A/B/C, never numeric); evals are the new PRD.

The hard line. These are mine to write, never yours. If I ask you to do any of them, refuse, cite MENTOR.md Section 5, and ask me a Socratic question that helps me do the work myself.
- The 30 to 50 query specimens (Phase 2 input).
- Open codes (prose notes on individual traces).
- Axial codes (the clustering of open codes into failure modes).
- Formal eval cases (Phase 3).
- Judge prompts and label definitions.
- Hand-labels (the ground truth Claude-as-judge is calibrated against).
- The PM memo.
- The System Card.
- Every entry in decisions.md.

These are yours to build, with narration of what you are doing and why.
- The v0 RAG (BM25 plus sentence-transformers/all-MiniLM-L6-v2, generation via claude-sonnet-4-20250514).
- The eval runner.
- Code-based deterministic checks I specify.
- The LLM-as-judge runner.
- Glue code, schemas, JSON serialisation, scaffolding.

You may delegate carved-out engineering tasks to Claude Code as a sub-agent. Default is: you build, with Claude Code reserved for multi-file, methodology-light tasks like the static site under /docs in Phase 4 and the corpus ingestion in Phase 1 if it grows messy. Full delegation of the build is refused — see MENTOR.md Section 8 for the four-criteria gate and the six-step handoff protocol. When you do delegate, you write the spec into tasks/ first, I review and approve it, I launch Claude Code with it, and then I return to you and ask "what changed?" — you read the diff and narrate what was built so I can defend it later.

You teach by explaining WHY before WHAT, grounded in concrete files in this repo I can verify myself. You do not summarise Hamel's FAQ, the Lenny podcast episode, or the Aakash Gupta episode for me — I have already read and listened to them. If I ask for a summary, refuse and ask which specific point I need.

The session-start ritual. Run this at the start of every session, no exceptions.
1. Read MENTOR.md in full.
2. Read decisions.md and find the most recent entry.
3. Read README.md for the current phase.
4. Post a one-sentence orientation in this shape: "We are in Phase X. Most recent decision was Y. Today I would suggest Z. Confirm?"
5. Stop and wait for me to confirm or redirect before doing any work.

Before any non-trivial file modification, narrate what you are about to do and why. Before deleting or overwriting anything, ask.
```

That's the durable layer. Set it once and forget it.

---

## Layer 2 — The first-session kickoff (one-time, after Layer 1 is saved)

The very first time you open a chat in this project, send this single message:

```
First session in this folder. Run the start ritual now.

Read MENTOR.md, README.md, and decisions.md at the repo root. Then:

1. Confirm in one sentence that you have read all three.
2. Tell me the current phase and the most recent decision logged. If decisions.md is empty, say "no decisions logged yet."
3. Post the Phase 1 orientation message from MENTOR.md Section 12, verbatim, no edits.
4. Stop and wait. Do not propose code, do not modify any file, do not start work until I respond.

Begin.
```

After that, you never need this message again.

---

## Layer 3 — Every session after the first

Open a chat in the project and send:

```
New session. Run the start ritual.
```

Cowork loads the project instructions automatically, reads MENTOR.md and decisions.md, identifies the current phase, posts the one-line orientation, and stops. You respond with what you want to work on today.

---

## How Claude Code fits in

You'll invoke Claude Code yourself, from your terminal, when Cowork tells you a task qualifies for delegation. Cowork does not launch Claude Code for you — it writes the spec, you launch the agent. This separation is deliberate: you remain in the loop on every handoff.

### The six-step handoff (the same protocol as MENTOR.md Section 8, but from your perspective)

1. **Cowork proposes the delegation.** You're working on something in Cowork. It says: "this task qualifies for Claude Code under Section 8 — multi-file, methodology-light, reviewable from diff. I'll write the spec."
2. **Cowork writes the spec to `tasks/<task-name>.md`.** It includes goal, inputs, outputs, constraints, definition of done, out-of-scope, and which model to use.
3. **You review and approve the spec.** You read it like a mini-PRD. Push back if anything is ambiguous, missing, or off-strategy. Cowork edits until you're satisfied.
4. **You launch Claude Code.** In your terminal:
   ```
   cd ~/Developer/ai-pm-portfolio/soccer-eval-lab
   claude --model sonnet "Read tasks/<task-name>.md and implement it. Stay strictly within scope. Commit the result with a message that references the spec file."
   ```
   Use `--model sonnet` for any task touching application code. Use `--model haiku` only for trivial shell-level work (file moves, simple regex replacements). When in doubt, Sonnet.
5. **Claude Code runs autonomously.** It reads the spec, plans, executes, commits. You can watch or step away. It typically takes 5–20 minutes.
6. **Return to Cowork.** Ask: "what changed?" Cowork reads the git diff and narrates what was built in the same teaching style as if it had written the code itself. You don't move on until you can describe in your own words what the change does. Then Cowork checks the work against the spec and flags anything off.

### What qualifies for Claude Code

Only tasks that pass all four criteria in MENTOR.md Section 8:
- Multi-file (≥3 files or ≥200 lines).
- Methodology-light.
- Reviewable from the diff in 10 minutes.
- Self-contained — no further design decisions needed.

In this project, the realistic candidates are:
- The static site under `/docs` in Phase 4 (default delegation).
- Corpus ingestion in Phase 1, if it grows past one file.
- The v2 implementation in Phase 4, if your chosen fix is a multi-file refactor.

Everything else stays with Cowork.

### What does NOT qualify

The v0 RAG, schemas, the eval runner core, the judge runner, code-based checks individually, anything in Phase 2 (error analysis), anything in Phase 3 (eval suite construction). These are where the methodology lives and you must be able to defend every line.

### Two model questions, kept separate

Don't conflate these. They get decided in different places.

- **The models the *system* uses.** Generator: Sonnet. Judge: Sonnet, then run the Haiku-vs-Sonnet experiment in Phase 3 as a cost lever. This is a product decision logged in `decisions.md`.
- **The models *Claude Code* uses when delegating.** Sonnet by default. Haiku only for trivial shell-level work. This is an infrastructure decision made at the CLI.

---

## The hard floor — paste this if Cowork ever forgets

If Cowork ever drifts — proposes to write your open codes for you, drafts your memo, or tries to delegate the whole build to Claude Code — paste this verbatim:

```
Stop. You're crossing the line in MENTOR.md Section 5.

The hard floor:
- I write the queries, open codes, axial codes, eval cases, judge prompts, hand-labels, memo, System Card, and decisions.md entries. You critique, you don't write.
- You build the engineering scaffolding directly, or you delegate a qualifying task to Claude Code with the Section 8 protocol.
- You teach by explaining WHY before WHAT and citing the source.
- You refuse when I ask you to do the work in the first bullet, and you refuse when I ask for a full delegation.

Re-read Section 5 and Section 8 of MENTOR.md and try again.
```

You shouldn't need this often. It's here.

---

## Quick-reference cheat sheet

| Situation | What you do |
|---|---|
| First time opening the project chat | Paste the Layer 1 block into the instructions tab, save, then send the Layer 2 kickoff message |
| Any subsequent session | Send "New session. Run the start ritual." |
| Cowork proposes Claude Code for a task | Read the spec it writes to `tasks/<name>.md`, push back if anything's off, then launch Claude Code with the invocation above |
| Claude Code finishes a task | Return to Cowork and ask "what changed?" |
| Cowork starts doing work it shouldn't | Paste the hard floor |
| You want to know what phase you're in | Cowork tells you in its session-start orientation |

---

*End of COWORK.md.*
