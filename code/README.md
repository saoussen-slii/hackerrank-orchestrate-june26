# Claim Verification Pipeline

Modular Python pipeline for multi-modal damage claim review.

## Layout

```text
code/
├── main.py                 # CLI entry point and pipeline orchestration
├── config.py               # Paths, output columns, allowed enums
├── models/types.py         # Shared dataclasses between stages
├── data/loader.py          # CSV loading and lookups
├── images/processor.py     # Image path resolution and metadata
├── vision/analyzer.py      # Vision model integration (stub)
├── decision/engine.py      # Evidence + history decision logic (stub)
└── output/writer.py        # output.csv generation
```

## Run

From the repository root:

```bash
python code/main.py
```

Optional arguments:

```bash
python code/main.py \
  --claims dataset/claims.csv \
  --output output.csv \
  --dataset-dir dataset
```

## Architecture

Each stage depends only on typed models in `models/types.py`:

1. **Data loading** — reads claims, user history, and evidence requirements.
2. **Image processing** — resolves local image paths and basic metadata.
3. **Vision analysis** — inspects images and extracts structured observations.
4. **Decision logic** — combines vision output, evidence rules, and user history.
5. **Output generation** — writes the required `output.csv` schema.

Replace the stubs in `vision/analyzer.py` and `decision/engine.py` with your model and rule logic without changing the orchestrator in `main.py`.

## Environment

Read API keys from environment variables only (for example `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`). Do not commit secrets.

Optional dependency for image dimensions:

```bash
pip install pillow
```

## Tests

Run the end-to-end pipeline test (mocks vision I/O from `dataset/sample_claims.csv`):

```bash
cd code
python -m unittest tests.test_pipeline -v
```
