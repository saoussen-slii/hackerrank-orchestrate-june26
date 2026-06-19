# Operational Analysis

This report covers the claim-verification pipeline under `code/`: a modular system with a vision layer (`vision/analyzer.py`), deterministic decision layer (`decision/engine.py`), and CSV I/O. At submission time, the vision layer is a stub; the numbers below assume a production VLM backend using the existing architecture.

## Dataset scale

| Split | Claims | Images |
|---|---:|---:|
| `sample_claims.csv` (development / evaluation) | 20 | 29 |
| `claims.csv` (test / production output) | 44 | 82 |
| **Total** | **64** | **111** |

Average images per claim: ~1.5 (sample), ~1.9 (test).

---

## Strategy comparison

### Strategy A — Per-claim multimodal VLM + rule-based decision engine (chosen)

- **Flow:** One VLM call per claim with all images, conversation, and object type. The model returns structured per-image observations (`detected_part`, `detected_issue`, `risk_flags`, etc.). The decision engine applies evidence requirements, user history, and deterministic rules to produce the final CSV row.
- **Model calls:** 1 per claim (64 total across sample + test).
- **Pros:** Lowest call count; images evaluated together (important for identity mismatch and multi-angle cases); stable output schema; decision logic is testable without re-running the VLM; easy to swap models behind `VisionAnalyzerProtocol`.
- **Cons:** Larger per-call payload; prompt engineering must cover all object types; model must return reliably parseable JSON.

### Strategy B — Per-image VLM calls + separate text LLM synthesis

- **Flow:** One VLM call per image for visual extraction, then a text-only LLM call per claim to merge observations with conversation and history into a final decision.
- **Model calls:** ~1.9 images/claim + 1 synthesis ≈ **3 calls/claim** → ~192 calls across the full dataset.
- **Pros:** Simpler per-call prompts; easier to retry individual bad images; can parallelize image calls aggressively.
- **Cons:** ~3× API cost and rate-limit exposure; harder to detect cross-image inconsistencies (e.g. different vehicles in a multi-photo car claim); synthesis step duplicates logic already implemented in the decision engine.

| Metric | Strategy A (chosen) | Strategy B |
|---|---|---|
| Calls (full dataset) | 64 | ~192 |
| Cross-image reasoning | Native in one call | Requires extra synthesis |
| Decision reproducibility | High (rules layer) | Lower (LLM variance) |
| Unit-testability | Vision mock + rule tests | Harder to isolate |

---

## Chosen strategy justification

**Strategy A** was selected because:

- **Images are the primary source of truth** (per `problem_statement.md`), and many sample cases require comparing multiple images in a single context (blurry + clear pair, close-up + full vehicle view, package exterior + context shot).
- The **decision engine already encodes** evidence sufficiency, claim status, severity, risk flags, and supporting-image selection deterministically. Keeping the VLM focused on visual extraction avoids duplicating these rules in prompt text.
- **Cost and rate limits** scale linearly with claim count, not image count, which matters at ~82 test images.
- The pipeline integration test (`tests/test_pipeline.py`) validates end-to-end behavior by mocking vision I/O, confirming the architecture is sound before VLM integration.

**Planned VLM:** GPT-4o (or equivalent multimodal model) with a structured JSON response schema mapped to `VisionAnalysisResult` / `ImageAnalysis`.

---

## Model calls

| Phase | Claims | VLM calls (Strategy A) |
|---|---:|---:|
| Sample evaluation | 20 | 20 |
| Test output generation | 44 | 44 |
| **Total** | **64** | **64** |

No additional LLM calls are required for the decision layer (pure Python rules).

---

## Token usage (estimates)

Assumptions per claim (avg. 2 images):

- System + instructions: ~600 tokens
- Conversation transcript: ~250 tokens
- Image input (medium detail): ~700 tokens/image × 2 ≈ 1,400 tokens
- **Input total:** ~2,250 tokens/claim
- Structured JSON output: ~350 tokens/claim

| Phase | Input tokens | Output tokens |
|---|---:|---:|
| Sample (20 claims) | ~45,000 | ~7,000 |
| Test (44 claims) | ~99,000 | ~15,400 |
| **Total** | **~144,000** | **~22,400** |

---

## Images processed

| Phase | Images |
|---|---:|
| Sample evaluation | 29 |
| Test output | 82 |
| **Total** | **111** |

Each image is sent once (no re-processing) unless a retry is triggered on API failure.

---

## Cost estimate (full test set)

**Pricing assumptions (GPT-4o, illustrative):**

- Input: $2.50 / 1M tokens
- Output: $10.00 / 1M tokens

| Item | Calculation | Cost |
|---|---|---:|
| Test input (44 claims) | 99,000 × $2.50/1M | ~$0.25 |
| Test output | 15,400 × $10.00/1M | ~$0.15 |
| **Test set total** | | **~$0.40** |
| Full dataset (sample + test) | 144k in + 22.4k out | **~$0.60** |

Actual cost varies by model, image resolution, and prompt length. Caching identical images across users would reduce repeat spend in production.

---

## Latency and runtime

| Mode | Observed / estimated |
|---|---|
| Current stub pipeline (44 claims, no VLM) | ~0.05 s |
| Strategy A, sequential VLM calls | ~4–8 s/call → **~3–6 min** for test set |
| Strategy A, 5-way async concurrency | **~1–2 min** for test set |

Bottleneck is VLM API latency, not CSV I/O or the decision engine.

---

## TPM / RPM, batching, and resilience

| Concern | Approach |
|---|---|
| **Rate limits** | Sequential processing with configurable concurrency cap (e.g. 3–5 parallel claims); backoff on HTTP 429 |
| **Retries** | Exponential backoff (3 attempts) on transient API errors; fail claim to safe `not_enough_information` after exhaustion |
| **Caching** | Hash image file contents + model name → cache `VisionAnalysisResult` to avoid repeat calls during development and re-runs |
| **Batching** | Claims are independent; no cross-claim batch API needed. Images within a claim are bundled into one multimodal request |
| **Token budgeting** | Resize/compress images before upload; cap conversation length in prompt; use `detail: low` for context shots when a close-up exists |

Typical developer-tier limits (e.g. 500–10,000 RPM depending on tier) are sufficient for 44 claims at low concurrency.

---

## Limitations

- **Vision layer is not yet connected to a live VLM.** Current `output.csv` reflects stub vision output (mostly `not_enough_information`) rather than model-inferred observations.
- **Conversation parsing is keyword-based** (`decision/claim_parser.py`). Unusual phrasing, mixed languages, or multi-part claims may be misread without LLM-based intent extraction.
- **Decision rules are hand-authored** from sample patterns. Edge cases outside the 20 labeled examples may not generalize.
- **No confidence scores** are emitted; borderline cases cannot be routed to manual review by score threshold alone.
- **Single-model dependency** — no ensemble or verifier model for high-risk claims.

---

## Future improvements

- **Wire `VisionAnalyzer` to GPT-4o / Claude 3.5 Sonnet** with a strict JSON schema and few-shot examples from `sample_claims.csv`.
- **Add response caching** keyed by `(image_hash, model, prompt_version)` to cut development cost and speed re-evaluation.
- **LLM-assisted claim extraction** for `claimed_part` / `claimed_issue` when keyword parsing returns `None`.
- **Confidence-aware routing:** flag `manual_review_required` when VLM self-reported certainty is low, even if rules would otherwise support the claim.
- **Evaluation metrics in `evaluation/main.py`:** per-field accuracy, claim-status F1, and confusion matrix on sample labels.
- **Async claim processing** with a semaphore for production throughput within rate limits.
- **Second-pass verifier** for high-risk users (`user_history_risk`) — optional small VLM call focused on authenticity / manipulation checks.
