# HackerRank Orchestrate

Starter repository for the **HackerRank Orchestrate** 24-hour hackathon.

Build a system that verifies visual evidence for damage claims across three object types: **cars**, **laptops**, and **packages**.

Your system will receive claim conversations, one or more submitted images, user claim history, and minimum evidence requirements. It must decide whether the submitted images support the claim, contradict it, or do not provide enough information.

Read [`problem_statement.md`](./problem_statement.md) for the full task spec, input/output schema, and allowed values.

---

## Contents

1. [Repository layout](#repository-layout)
2. [What you need to build](#what-you-need-to-build)
3. [Solution overview](#solution-overview)
4. [Quickstart](#quickstart)
5. [Evaluation](#evaluation)
6. [Chat transcript logging](#chat-transcript-logging)
7. [Submission](#submission)
8. [Judge interview](#judge-interview)

---

## Repository layout

```text
.
├── AGENTS.md                         # Rules for AI coding tools + transcript logging
├── problem_statement.md              # Full task description and I/O schema
├── README.md                         # You are here
├── output.csv                        # Predictions for dataset/claims.csv
├── code/                             # Runnable solution
│   ├── main.py                       # CLI entry point and pipeline orchestration
│   ├── config.py                     # Paths, output columns, allowed enums
│   ├── models/types.py               # Shared dataclasses between stages
│   ├── data/loader.py                # CSV loading and lookups
│   ├── images/processor.py           # Image path resolution and metadata
│   ├── vision/analyzer.py            # Vision model integration (stub)
│   ├── decision/engine.py            # Deterministic decision logic
│   ├── decision/claim_parser.py      # Conversation claim extraction
│   ├── output/writer.py              # output.csv generation
│   ├── tests/test_pipeline.py        # End-to-end integration test
│   └── evaluation/
│       ├── main.py                   # Evaluation entry point (stub)
│       └── evaluation_report.md      # Strategy comparison + operational analysis
└── dataset/
    ├── sample_claims.csv             # Inputs + expected outputs for development
    ├── claims.csv                    # Inputs only; run your system on these rows
    ├── user_history.csv              # Historical claim counts and risk context
    ├── evidence_requirements.csv     # Minimum image evidence requirements
    └── images/
        ├── sample/                   # Images referenced by sample_claims.csv
        └── test/                     # Images referenced by claims.csv
```

See [`code/README.md`](./code/README.md) for module-level documentation.

---

## What you need to build

A system that, for each row in `dataset/claims.csv`, produces one row in `output.csv`.

Input fields:

| Column | Meaning |
|---|---|
| `user_id` | User submitting the claim; use this to look up `dataset/user_history.csv` |
| `image_paths` | One or more submitted image paths, separated by semicolons |
| `user_claim` | Chat transcript describing the issue |
| `claim_object` | `car`, `laptop`, or `package` |

Required output fields:

| Column | Meaning |
|---|---|
| `evidence_standard_met` | Whether the image set is sufficient to evaluate the claim |
| `evidence_standard_met_reason` | Short reason for the evidence decision |
| `risk_flags` | Semicolon-separated risk flags, or `none` |
| `issue_type` | Visible issue type |
| `object_part` | Relevant object part |
| `claim_status` | `supported`, `contradicted`, or `not_enough_information` |
| `claim_status_justification` | Concise explanation grounded in the image evidence |
| `supporting_image_ids` | Image IDs supporting the decision, or `none` |
| `valid_image` | Whether the image set is usable for automated review |
| `severity` | `none`, `low`, `medium`, `high`, or `unknown` |

Hard requirements:

- Must read the provided CSV files and local images.
- Must produce `output.csv` with the exact schema in `problem_statement.md`.
- Must include an evaluation workflow.
- Must avoid hardcoded test labels or file-specific answers.

---

## Solution overview

This submission implements a **modular Python pipeline** with decoupled stages:

1. **Data loading** — claims, user history, evidence requirements
2. **Image processing** — path resolution and metadata
3. **Vision analysis** — per-image visual observations (VLM stub; ready for GPT-4o / Claude integration)
4. **Decision logic** — deterministic rules for evidence sufficiency, claim status, severity, risk flags, and supporting images
5. **Output generation** — writes `output.csv`

**Chosen strategy:** one multimodal VLM call per claim (all images + conversation bundled), followed by a rule-based decision engine. This was preferred over per-image VLM calls plus a separate synthesis LLM because it reduces API cost (~64 vs ~192 calls), supports cross-image reasoning (identity mismatch, blurry + clear pairs), and keeps decisions reproducible and unit-testable.

**Current status:** the decision engine and pipeline are fully implemented and tested against `sample_claims.csv` via a CSV vision mock. The live VLM integration in `vision/analyzer.py` is still a stub, so production `output.csv` rows currently default to `not_enough_information` until a model is wired in.

---

## Quickstart

Clone and run from the repository root:

```bash
git clone git@github.com:interviewstreet/hackerrank-orchestrate-june26.git
cd hackerrank-orchestrate-june26
```

Generate predictions for the test set:

```bash
python code/main.py --claims dataset/claims.csv --output output.csv --dataset-dir dataset
```

Run the integration test (mocks vision I/O from labeled sample data):

```bash
cd code
python -m unittest tests.test_pipeline -v
```

Set API keys via environment variables when connecting a live VLM (`OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, etc.). Do not commit secrets.

Optional dependency for image dimensions:

```bash
pip install pillow
```

---

## Evaluation

Full details are in [`code/evaluation/evaluation_report.md`](./code/evaluation/evaluation_report.md). Summary:

### Strategy comparison

| | Strategy A (chosen) | Strategy B |
|---|---|---|
| **Approach** | 1 VLM call/claim + rule-based decision engine | Per-image VLM + text LLM synthesis |
| **Calls (full dataset)** | 64 | ~192 |
| **Cross-image reasoning** | Native in one call | Requires extra synthesis step |
| **Reproducibility** | High (deterministic rules) | Lower (LLM variance) |

Strategy A was chosen because images are the primary source of truth, many cases require multi-image context, and the decision engine already encodes evidence rules without duplicating them in prompts.

### Operational analysis

| Metric | Sample (20 claims) | Test (44 claims) | Total |
|---|---:|---:|---:|
| VLM calls | 20 | 44 | 64 |
| Images processed | 29 | 82 | 111 |
| Est. input tokens | ~45,000 | ~99,000 | ~144,000 |
| Est. output tokens | ~7,000 | ~15,400 | ~22,400 |
| Est. cost (GPT-4o pricing) | — | ~$0.40 | ~$0.60 |

**Runtime:**

- Stub pipeline (no VLM): ~0.05 s for 44 claims
- With VLM (sequential): ~3–6 min for test set
- With VLM (5-way concurrency): ~1–2 min for test set

**Rate limits and resilience:**

- Configurable concurrency cap (3–5 parallel claims) with backoff on HTTP 429
- Exponential retry (3 attempts) on transient API errors
- Image-hash caching to avoid repeat VLM calls during development
- Images bundled per claim; token budgeting via resize/compression

### Limitations

- Vision layer not yet connected to a live VLM
- Conversation parsing is keyword-based; mixed-language or unusual phrasing may be misread
- Decision rules are hand-authored from sample patterns
- No confidence scores for borderline manual-review routing

### Future improvements

- Wire `VisionAnalyzer` to GPT-4o / Claude 3.5 Sonnet with structured JSON output
- Response caching keyed by `(image_hash, model, prompt_version)`
- LLM-assisted claim extraction when keyword parsing fails
- Per-field accuracy metrics and claim-status F1 in `evaluation/main.py`
- Async processing and optional verifier pass for high-risk users

---

## Chat transcript logging

This repo ships with an `AGENTS.md` that modern AI coding tools may read. It instructs the tool to append conversation turns to a shared log file:

| Platform | Path |
|---|---|
| macOS / Linux | `$HOME/hackerrank_orchestrate/log.txt` |
| Windows | `%USERPROFILE%\hackerrank_orchestrate\log.txt` |

You will upload this log as your chat transcript at submission time. The chat transcript means your conversation with the AI coding tool you used to build the system. It is not the runtime logs, reasoning trace, or conversation history produced by the claim-verification agent you are building.

If you use multiple AI tools, include the relevant conversation logs from all of them in the same transcript file. Separate each tool's section with a clear divider and label it with the tool name.

Never paste secrets into the chat. If secrets are needed, use environment variables.

---

## Submission

Submit the following files as instructed by HackerRank:

1. **Code zip**: zip your runnable solution, README, prompts/configs, and evaluation folder. Exclude virtualenvs, `node_modules`, build artifacts, and unnecessary generated files.
2. **Predictions CSV**: your final `output.csv` for all rows in `dataset/claims.csv`.
3. **Chat transcript**: the `log.txt` from the path in [Chat transcript logging](#chat-transcript-logging).

Before submitting, confirm:

- `output.csv` has one row per row in `dataset/claims.csv`.
- `output.csv` has the exact required columns in the exact required order.
- Your evaluation files are included in `code.zip`.

---

## Judge interview

After submission, the AI Judge may ask about your approach, implementation decisions, model usage, evaluation strategy, and how you used AI while building the solution.

Be prepared to explain your solution in detail.
