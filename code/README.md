# Claim Verification Pipeline — Solution Documentation

This folder contains the full runnable solution for the **HackerRank Orchestrate June 2026** multi-modal evidence review challenge. The system reads damage claims (conversation + images + user history), inspects visual evidence, and writes structured predictions to `output.csv`.

For the hackathon task spec and I/O schema, see [`../problem_statement.md`](../problem_statement.md).

---

## Contents

1. [Solution overview](#solution-overview)
2. [Architecture](#architecture)
3. [Project layout](#project-layout)
4. [Data flow](#data-flow)
5. [Module reference](#module-reference)
6. [Decision logic](#decision-logic)
7. [Evidence requirements and user history](#evidence-requirements-and-user-history)
8. [Vision layer and VLM stub](#vision-layer-and-vlm-stub)
9. [Extending with a real VLM](#extending-with-a-real-vlm)
10. [Logging](#logging)
11. [Quickstart](#quickstart)
12. [Testing and quality](#testing-and-quality)
13. [Evaluation and operational analysis](#evaluation-and-operational-analysis)
14. [Current limitations and next steps](#current-limitations-and-next-steps)

---

## Solution overview

This submission implements a **modular Python pipeline** with five decoupled stages. Each stage communicates through typed dataclasses in `models/types.py`, so the vision backend or decision rules can be swapped without rewriting the orchestrator.

| Stage | Responsibility |
|---|---|
| **Data loading** | Read claims, user history, and evidence requirements from CSV |
| **Image processing** | Resolve image paths under `dataset/images/` and collect metadata |
| **Vision analysis** | Extract per-image visual observations (object, part, issue, risk flags) |
| **Decision logic** | Apply evidence rules, user history, and conversation intent to produce final fields |
| **Output generation** | Write `output.csv` with the exact required column order |

### Chosen strategy

**Strategy A — one multimodal VLM call per claim + deterministic decision engine**

- Bundle all images, the conversation transcript, and `claim_object` into a single VLM request.
- The model returns structured per-image observations mapped to `ImageAnalysis` / `VisionAnalysisResult`.
- A pure-Python `DecisionEngine` produces `claim_status`, `risk_flags`, `severity`, and supporting image IDs.

This was preferred over **Strategy B** (per-image VLM + separate text LLM synthesis) because it:

- Reduces API calls (~64 vs ~192 across the full dataset)
- Supports cross-image reasoning (identity mismatch, blurry + clear pairs, context + close-up)
- Keeps decisions reproducible and unit-testable without re-running the VLM
- Avoids duplicating evidence rules in LLM prompts

See [`evaluation/evaluation_report.md`](evaluation/evaluation_report.md) for the full strategy comparison and cost estimates.

### Current status

| Component | Status |
|---|---|
| Pipeline orchestration (`main.py`) | Complete |
| Data loading, image processing, output writing | Complete |
| Decision engine + claim parser | Complete, tested against all 20 sample rows |
| Vision analyzer (`vision/analyzer.py`) | **Stub** — ready for GPT-4o / Claude integration |
| `output.csv` for test set | Generated with stub vision (mostly `not_enough_information`) |

---

## Architecture

```text
┌─────────────┐    ┌──────────────────┐    ┌─────────────────┐
│  DataLoader │───▶│  ImageProcessor  │───▶│ VisionAnalyzer  │
│  (CSV I/O)  │    │  (path/metadata) │    │ (VLM / stub)    │
└─────────────┘    └──────────────────┘    └────────┬────────┘
       │                                              │
       │         ┌────────────────────────────────────┘
       │         ▼
       │    ┌─────────────────┐    ┌──────────────┐
       └───▶│ DecisionEngine  │───▶│ OutputWriter │
            │ (rules + history)│    │ (output.csv) │
            └─────────────────┘    └──────────────┘
```

`ClaimPipeline` in `main.py` wires the stages. Vision backends implement `VisionAnalyzerProtocol` so production VLMs and test mocks are interchangeable.

---

## Project layout

```text
code/
├── main.py                    # CLI entry point and ClaimPipeline orchestrator
├── config.py                  # Paths, OUTPUT_COLUMNS, allowed enums
├── logging_config.py          # Shared stderr + file logging setup
├── models/
│   └── types.py               # ClaimInput, ImageAnalysis, VisionAnalysisResult, ClaimDecision, …
├── data/
│   └── loader.py              # CSV loading and user/requirement lookups
├── images/
│   └── processor.py           # Image path resolution and optional Pillow dimensions
├── vision/
│   ├── analyzer.py            # VisionAnalyzer + VisionAnalyzerProtocol (VLM stub)
│   └── csv_mock.py            # CsvMockVisionAnalyzer for integration tests
├── decision/
│   ├── engine.py              # Deterministic evidence and claim-status rules
│   └── claim_parser.py        # Keyword extraction of claimed part/issue from conversation
├── output/
│   └── writer.py              # output.csv serialization
├── tests/
│   └── test_pipeline.py       # End-to-end test with CSV-mocked vision I/O
└── evaluation/
    ├── main.py                # Evaluation entry point (stub)
    └── evaluation_report.md   # Strategy comparison + operational analysis
```

---

## Data flow

For each row in the input claims CSV:

1. **Load** `ClaimInput` (user_id, image_paths, user_claim, claim_object).
2. **Look up** `UserHistory` and applicable `EvidenceRequirement` rows.
3. **Prepare** each image as a `PreparedImage` (absolute path, mime type, optional dimensions).
4. **Analyze** via `VisionAnalyzer.analyze_claim()` → `VisionAnalysisResult` with per-image `ImageAnalysis` rows.
5. **Decide** via `DecisionEngine.decide()` → `ClaimDecision` with all 9 output fields.
6. **Write** one row to `output.csv` preserving input columns plus decision fields.

Image IDs are filename stems (e.g. `img_1` from `img_1.jpg`). Multi-image paths use `;` as the separator.

---

## Module reference

### `main.py`

- Defines `ClaimPipeline` and `build_pipeline()`.
- CLI flags: `--claims`, `--output`, `--dataset-dir`, `--user-history`, `--evidence-requirements`, `--log-level`.
- Configures logging via `configure_logging()` before processing.

### `data/loader.py`

- `load_claims()` — input-only CSV rows → `ClaimInput`
- `load_user_history()` — cached lookup by `user_id`
- `load_evidence_requirements()` — rules filtered by `claim_object` or `all`

### `images/processor.py`

- Resolves paths relative to `dataset/images/`.
- Warns when an image file is missing.
- Optionally reads width/height when Pillow is installed.

### `vision/analyzer.py`

- `VisionAnalyzerProtocol` — contract for any vision backend.
- `VisionAnalyzer` — stub returning placeholder `ImageAnalysis` rows (see [Vision layer and VLM stub](#vision-layer-and-vlm-stub)).
- Logs placeholder analysis at `DEBUG`; log raw VLM responses at `INFO` when a real model is integrated.

### `decision/claim_parser.py`

- Extracts `claimed_part` and `claimed_issue` from customer lines in the conversation.
- Handles English and Hinglish keywords (e.g. seal, bumper, windshield).
- Provides `issues_compatible()` for minor issue-type mismatches (scratch vs dent).

### `decision/engine.py`

- Maps vision observations + history into the required output schema.
- Key decisions: evidence sufficiency, `supported` / `contradicted` / `not_enough_information`, risk flag collection, severity, supporting image IDs.

### `output/writer.py`

- Writes `output.csv` with `OUTPUT_COLUMNS` from `config.py` (quoted CSV, exact column order).

### `vision/csv_mock.py`

- `CsvMockVisionAnalyzer` simulates VLM output from labeled `sample_claims.csv` rows.
- Used by `tests/test_pipeline.py` to validate the decision layer without a live model.

---

## Decision logic

The decision engine evaluates each claim deterministically:

| Output field | How it is determined |
|---|---|
| `evidence_standard_met` | Whether usable images show enough to support or contradict the claim |
| `evidence_standard_met_reason` | Template grounded in why images are or are not sufficient |
| `claim_status` | `supported` if visuals align with claimed part + issue; `contradicted` on mismatch, wrong object, or no visible damage; `not_enough_information` when evidence is insufficient |
| `issue_type` / `object_part` | From supporting images when visible; falls back to conversation claims |
| `supporting_image_ids` | Images that ground the decision (`grounds_decision` or align/contradict) |
| `severity` | Highest severity among supporting images; `none` when issue is `none` |
| `risk_flags` | Merged per-image flags + derived flags (`claim_mismatch`, `wrong_angle`, …) + user history; `manual_review_required` when triggered |
| `valid_image` | `false` for `non_original_image` or fully unusable / cropped+obstructed sets |

User history adds `user_history_risk` and can trigger `manual_review_required` but does not override clear visual evidence alone.

---

## Evidence requirements and user history

These two datasets provide **context and minimum evidence rules**. They do not replace visual inspection — the decision engine uses them alongside VLM output from `vision/analyzer.py`.

### Evidence requirements (`dataset/evidence_requirements.csv`)

Loaded by `DataLoader.load_evidence_requirements()` and filtered per claim via `get_applicable_requirements(claim_object)` to rows where `claim_object` matches the claim or is `all`.

Each row defines:

| Field | Purpose |
|---|---|
| `requirement_id` | Stable rule identifier (e.g. `REQ_CAR_BODY_PANEL`) |
| `claim_object` | `car`, `laptop`, `package`, or `all` |
| `applies_to` | Issue family (e.g. `dent or scratch`, `contents or inner item`) |
| `minimum_image_evidence` | Human-readable minimum visual standard |

**How the decision engine uses them:**

1. **`evidence_standard_met_reason`** — when images are usable but the VLM has not yet aligned or contradicted the claim, the engine selects the best-matching requirement (by claimed issue family, falling back to `REQ_GENERAL_OBJECT_PART`) and uses its `minimum_image_evidence` text as the reason. This is why stub runs often show `evidence_standard_met=true` with a requirement sentence even though no real visual analysis occurred.

2. **Evidence sufficiency gates** — requirements inform whether the image set is treated as evaluable when combined with per-image risk flags (wrong angle, cropped, identity mismatch, etc.). The engine checks usable images and vision flags before accepting or rejecting evidence.

Requirements describe *what should be visible*; the VLM must confirm *what is actually visible*.

### User history (`dataset/user_history.csv`)

Loaded once and cached; looked up per claim by `user_id` via `get_user_history()`.

Each row provides:

| Field | Purpose |
|---|---|
| `past_claim_count`, `accept_claim`, `rejected_claim`, … | Volume and outcome history |
| `history_flags` | Pre-computed risk flags (e.g. `user_history_risk`, `manual_review_required`) |
| `history_summary` | Short narrative for debugging / prompts |

**How the decision engine uses history:**

| Effect | Behavior |
|---|---|
| **Risk flags** | `history_flags` are merged into output `risk_flags` (e.g. `user_history_risk`) |
| **Manual review** | `manual_review_required` is added when history is risky or when integrity/quality flags are present |
| **Justifications** | Contradicted or borderline supported claims may mention prior claim patterns in the justification text |
| **No override** | History does **not** flip `supported` ↔ `contradicted` on its own when images clearly support or contradict the claim |

Example: a user with `user_history_risk` may still get `claim_status=supported` if the VLM reports aligned damage, but `risk_flags` will include `user_history_risk;manual_review_required`.

If no history row exists for a `user_id`, the pipeline logs a warning and proceeds with `user_history=None`.

---

## Vision layer and VLM stub

### What the stub does

`VisionAnalyzer` in `vision/analyzer.py` is the default production backend. It does **not** call an external API. For each claim it:

1. Marks every image as `is_usable=True`
2. Leaves `detected_object`, `detected_part`, and `detected_issue` unset (they default to `unknown` in the decision engine)
3. Sets `claimed_part=None` and `claimed_issue=None` on the `VisionAnalysisResult` (conversation parsing in `decision/claim_parser.py` may still infer intent from text)
4. Sets `raw_model_response=None`
5. Logs a `DEBUG` message that placeholder analysis is being returned

The stub exists so the full pipeline — loading, image resolution, decision rules, CSV output — can run and be tested without API keys or model cost.

### Why outputs default to `unknown` and `not_enough_information`

The decision engine needs **structured visual observations** to reach `supported` or `contradicted`. With the stub, that chain breaks as follows:

```text
Stub ImageAnalysis
  detected_part  = unknown
  detected_issue = unknown
        │
        ▼
_evaluate_image()
  shows_claimed_part  = False   (nothing detected in images)
  shows_claimed_issue = False
  aligns_with_claim   = False
  contradicts_claim   = False
        │
        ▼
_determine_claim_status()
  no aligned or contradicting verdicts
  → claim_status = not_enough_information
  → supporting_image_ids = none
        │
        ▼
_resolve_issue_and_part() / _resolve_severity()
  → issue_type = unknown
  → severity   = unknown
  (object_part may still come from conversation keywords, e.g. door, windshield)
```

**Typical stub output pattern** (see `output.csv`):

| Field | Stub value | Why |
|---|---|---|
| `evidence_standard_met` | `true` | Images exist and are marked usable; a matching evidence-requirement sentence is attached |
| `evidence_standard_met_reason` | Requirement text from CSV | Selected by issue family, not by actual image content |
| `claim_status` | `not_enough_information` | No visual alignment or contradiction possible without detections |
| `issue_type` | `unknown` | No detected issue from images |
| `object_part` | Often from conversation parser | `claim_parser.py` extracts keywords like `door`, `windshield` from chat |
| `severity` | `unknown` | No severity signal from images |
| `supporting_image_ids` | `none` | No image grounds a decision |
| `valid_image` | `true` | Stub marks all images usable |
| `risk_flags` | `none` or history flags | Per-image risk flags only appear when the VLM reports them |

This is **expected behavior** until a real VLM populates `ImageAnalysis` with detected parts, issues, severity, and risk flags. The integration test (`tests/test_pipeline.py`) uses `CsvMockVisionAnalyzer` instead, which simulates full VLM output from labeled sample data so the decision engine can be validated independently.

### `VisionAnalyzerProtocol`

Any backend (OpenAI, Anthropic, local model, CSV mock) implements:

```python
def analyze_claim(
    self,
    claim: ClaimInput,
    images: tuple[PreparedImage, ...],
) -> VisionAnalysisResult: ...
```

`ClaimPipeline` accepts `VisionAnalyzerProtocol`, so swapping backends does not require changes to `main.py` beyond `build_pipeline()`.

---

## Extending with a real VLM

### Step 1 — Implement vision extraction

Replace the body of `VisionAnalyzer.analyze_claim()` (or add a subclass) to:

1. Build a multimodal prompt with `claim_object`, `user_claim`, and all `PreparedImage.absolute_path` files
2. Request **structured JSON** matching `ImageAnalysis` fields per image
3. Parse the response into `VisionAnalysisResult`
4. Log each raw API response:

```python
logger.info("Raw model response for image_id=%s: %s", image.image_id, raw_model_response)
```

### Step 2 — Populate required fields

At minimum, set these per image so the decision engine can reason:

| Field | Description |
|---|---|
| `detected_object` | `car`, `laptop`, `package`, or `unknown` |
| `detected_part` | e.g. `rear_bumper`, `screen`, `seal` |
| `detected_issue` | e.g. `dent`, `crack`, `none`, `unknown` |
| `severity` | `none`, `low`, `medium`, `high`, or `unknown` |
| `is_usable` | Whether the image is fit for automated review |
| `risk_flags` | Tuple of per-image flags (`blurry_image`, `wrong_angle`, …) |
| `grounds_decision` | `True` if this image supports the final narrative |

Optionally set on `VisionAnalysisResult`:

- `claimed_part` / `claimed_issue` — if the model extracts intent from conversation (otherwise `claim_parser.py` fills gaps)
- `raw_model_response` — full API text for debugging (also logged at `INFO`)

### Step 3 — Configure secrets and wire the pipeline

```bash
export OPENAI_API_KEY=sk-...
# or
export ANTHROPIC_API_KEY=sk-ant-...
```

In `build_pipeline()` in `main.py`, return your implementation:

```python
def build_pipeline(dataset_dir: Path) -> ClaimPipeline:
    return ClaimPipeline(
        data_loader=DataLoader(dataset_dir),
        image_processor=ImageProcessor(dataset_dir),
        vision_analyzer=OpenAIVisionAnalyzer(),  # your class
        decision_engine=DecisionEngine(),
        output_writer=OutputWriter(),
    )
```

### Step 4 — Validate before running on the test set

```bash
cd code
python -m unittest tests.test_pipeline -v   # decision layer (CSV mock)
python code/main.py --claims dataset/sample_claims.csv --output /tmp/sample_out.csv --log-level DEBUG
```

Compare sample output to labels, then run on `dataset/claims.csv`.

### Recommended prompt shape

Ask the model to return JSON like:

```json
{
  "claimed_part": "rear_bumper",
  "claimed_issue": "dent",
  "image_analyses": [
    {
      "image_id": "img_1",
      "detected_object": "car",
      "detected_part": "rear_bumper",
      "detected_issue": "dent",
      "severity": "medium",
      "is_usable": true,
      "risk_flags": [],
      "grounds_decision": true
    }
  ]
}
```

Map this directly to `VisionAnalysisResult` and `ImageAnalysis` dataclasses in `models/types.py`. Do **not** put final `claim_status` in the VLM output unless you intentionally bypass the decision engine — the rules layer applies evidence requirements and user history consistently.

### Optional enhancements

- **Caching** — hash image bytes + model name; skip repeat API calls during development
- **Retries** — exponential backoff on 429/5xx; fall back to `not_enough_information` after exhaustion
- **Concurrency** — process multiple claims in parallel with a semaphore respecting rate limits
- **Subclass** — keep `VisionAnalyzer` as stub; add `OpenAIVisionAnalyzer(VisionAnalyzer)` in `vision/openai_analyzer.py`

---

## Logging

Logging is centralized in `logging_config.py` and initialized once at CLI startup via `configure_logging()` in `main.py`. All modules use the standard library pattern:

```python
import logging
logger = logging.getLogger(__name__)
```

### Where logs are written

| Destination | Path / stream | Purpose |
|---|---|---|
| **Console** | `stderr` | Live progress when running `python code/main.py` |
| **File** | `<repo_root>/logs/pipeline.log` | Persistent audit trail across runs |

The `logs/` directory is created automatically on first run (`LOG_DIR.mkdir(parents=True, exist_ok=True)`). The log file path is defined in `logging_config.py` as `REPO_ROOT / "logs" / "pipeline.log"`.

Both handlers share the same format:

```text
YYYY-MM-DD HH:MM:SS | LEVEL    | module.name | message
```

Example:

```text
2026-06-19 11:11:37 | INFO     | __main__ | Starting claim verification pipeline
2026-06-19 11:11:37 | WARNING  | __main__ | Using stub VisionAnalyzer; connect a live VLM...
2026-06-19 11:11:37 | INFO     | data.loader | Loaded 44 claims from dataset/claims.csv
2026-06-19 11:11:37 | DEBUG    | __main__ | Processing claim for user_id=user_002 object=car images=3
```

### Log levels by module

| Module | Typical levels | What is logged |
|---|---|---|
| `main` | INFO, WARNING, DEBUG | Pipeline start/end, stub warning, per-claim progress, missing history |
| `data.loader` | INFO | Row counts when loading claims, history, requirements |
| `output.writer` | DEBUG | CSV write confirmation |
| `images.processor` | WARNING, DEBUG | Missing image files; Pillow unavailable (once) |
| `vision.analyzer` | DEBUG | Placeholder analysis per claim; **INFO** for raw VLM response when integrated |
| `vision.csv_mock` | DEBUG, ERROR | Mock analysis; missing label rows |

### Controlling verbosity

```bash
# Default — pipeline progress and load summaries
python code/main.py

# Per-claim decision detail, CSV writes, vision debug
python code/main.py --log-level DEBUG

# Errors only
python code/main.py --log-level ERROR
```

`--log-level` accepts `DEBUG`, `INFO`, `WARNING`, `ERROR`, or `CRITICAL`.

### Notes

- Logging is configured only when running via `main.py`. Unit tests (`python -m unittest`) do not call `configure_logging()` unless you add it in test setup, so test output stays quiet by default.
- `configure_logging()` is idempotent: if handlers already exist, only the root level is updated.
- Runtime logs in `logs/pipeline.log` are **not** the HackerRank chat transcript — that is the separate `log.txt` described in the root [`README.md`](../README.md).

Never log API keys, tokens, or other secrets.

---

## Quickstart

From the repository root:

```bash
# Generate predictions for the test set
python code/main.py \
  --claims dataset/claims.csv \
  --output output.csv \
  --dataset-dir dataset

# Run on labeled sample data
python code/main.py \
  --claims dataset/sample_claims.csv \
  --output sample_output.csv
```

Optional dependency for image dimensions:

```bash
pip install pillow
```

---

## Testing and quality

### Integration test

Mocks vision I/O from `sample_claims.csv` and validates decision columns for all 20 labeled rows:

```bash
cd code
python -m unittest tests.test_pipeline -v
```

### Static analysis (from repo root)

Pre-commit hooks run on every commit (Black, Ruff, mypy):

```bash
pip install pre-commit
pre-commit install
pre-commit run --all-files
```

Manual checks:

```bash
mypy code
```

Tool configuration lives in [`../pyproject.toml`](../pyproject.toml) and [`.pre-commit-config.yaml`](../.pre-commit-config.yaml).

---

## Evaluation and operational analysis

Full report: [`evaluation/evaluation_report.md`](evaluation/evaluation_report.md)

### Strategy comparison

| | Strategy A (chosen) | Strategy B |
|---|---|---|
| **Approach** | 1 VLM call/claim + rule-based decision engine | Per-image VLM + text LLM synthesis |
| **Calls (full dataset)** | 64 | ~192 |
| **Cross-image reasoning** | Native in one call | Requires extra synthesis step |
| **Reproducibility** | High (deterministic rules) | Lower (LLM variance) |

### Operational estimates (GPT-4o pricing assumptions)

| Metric | Sample (20 claims) | Test (44 claims) | Total |
|---|---:|---:|---:|
| VLM calls | 20 | 44 | 64 |
| Images processed | 29 | 82 | 111 |
| Est. input tokens | ~45,000 | ~99,000 | ~144,000 |
| Est. output tokens | ~7,000 | ~15,400 | ~22,400 |
| Est. cost | — | ~$0.40 | ~$0.60 |

**Runtime:**

- Stub pipeline (no VLM): ~0.05 s for 44 claims
- With VLM (sequential): ~3–6 min for test set
- With VLM (5-way concurrency): ~1–2 min for test set

**Rate limits and resilience:**

- Configurable concurrency cap (3–5 parallel claims) with backoff on HTTP 429
- Exponential retry (3 attempts) on transient API errors
- Image-hash caching to avoid repeat VLM calls during development
- Images bundled per claim; token budgeting via resize/compression

---

## Current limitations and next steps

### Limitations

- Vision layer not yet connected to a live VLM; test `output.csv` reflects stub behavior
- Conversation parsing is keyword-based; unusual phrasing or multi-part claims may be misread
- Decision rules are hand-authored from sample patterns
- No confidence scores for borderline manual-review routing

### Planned improvements

- Wire `VisionAnalyzer` to GPT-4o / Claude 3.5 Sonnet with structured JSON output
- Response caching keyed by `(image_hash, model, prompt_version)`
- LLM-assisted claim extraction when keyword parsing returns `None`
- Per-field accuracy metrics and claim-status F1 in `evaluation/main.py`
- Async claim processing and optional verifier pass for high-risk users
