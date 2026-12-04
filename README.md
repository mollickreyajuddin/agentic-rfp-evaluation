# Agentic RFP Evaluation and Supplier Ranking

A Streamlit procurement application that extracts proposal text, asks a configurable JSON-capable LLM to score each active criterion, validates its output, and applies peer benchmarks and ranking rules in Python. Final arithmetic and rank order are deterministic once validated scorecards are fixed.

## Included

- `app.py` - Streamlit UI, orchestration, PDF extraction, LLM call, validation, scoring, ranking, persistence, and JSON download.
- `seed_db.py` and `data/rfp_evaluation.db` - SQLite schema and the five sample active criteria (weights total 100%).
- `proposals/` - four fictional supplier proposal PDFs. Names and bid content are artificial.
- `sample_run.json` - illustrative completed run with scored criteria and peer metrics.
- `requirements.txt` - application dependencies.

## Run locally

1. Install Python 3.10 or newer.
2. Create and activate a virtual environment, then install dependencies:
   ```bash
   python -m venv .venv
   # Windows: .venv\Scripts\activate
   # macOS/Linux: source .venv/bin/activate
   pip install -r requirements.txt
   ```
3. Configure an OpenAI-compatible chat completions endpoint. For OpenAI, set:
   ```bash
   # PowerShell
   $env:OPENAI_API_KEY="your-key"
   $env:OPENAI_MODEL="gpt-4o-mini"
   # Optional: $env:OPENAI_BASE_URL="https://api.openai.com/v1"
   ```
   `OPENAI_BASE_URL` and `OPENAI_MODEL` support compatible providers. Store secrets with the hosting platform's secret manager; never commit keys.
4. Start the app from this folder:
   ```bash
   streamlit run app.py
   ```
5. Upload the four PDFs from `proposals/`, enter each supplier's metadata, then choose **Evaluate batch**. Download the resulting JSON from the leaderboard.

The LLM evaluates only proposal text and active criteria. A missing or invalid criterion result is normalized with a warning and score 0 where necessary. If the provider call or PDF extraction fails for one proposal, other successful proposals can still be scored; the UI reports the failure.

## Database and criteria

The app creates/uses `data/rfp_evaluation.db`. `evaluation_criteria` stores `criterion_id`, `name`, `description`, `weight`, `max_score`, and `is_active`. Change rows in SQLite to adjust criteria; active weights must total exactly 100%. `rfp_runs` stores the run identifier, timestamp, and status. `supplier_results` stores supplier metadata, scores, rank, and complete result JSON. Back up this database to preserve history. Run `python seed_db.py` to initialize the schema and insert any missing default criteria.

## Scoring and ranking

- Absolute weighted score = sum((criterion score / maximum score) x weight).
- Criterion benchmark = highest score for that criterion among evaluated suppliers.
- Gap = supplier score - benchmark.
- Relative performance = score / benchmark x 100. When the benchmark is zero, relative performance is defined as 100% for the tied all-zero criterion.
- PPI = weighted average of criterion relative-performance percentages.
- Deterministic sort: PPI descending, submission date ascending, experience rating descending, supplier name ascending. Sequential ranks are assigned after sorting.

## Architecture

Streamlit orchestrates the run. `pypdf` extracts text. The LLM receives the current active criteria and returns structured JSON with scores, justifications, and evidence. The validation function fills missing items, clips out-of-range numbers, and records warnings. Python computes all business formulas, benchmarks, PPI, tie-breaks, and ranks. SQLite stores complete supplier results under one run ID.

## Streamlit Community Cloud deployment

Push this folder to a GitHub repository, create a Streamlit Community Cloud app with `app.py` as the entry point, and add `OPENAI_API_KEY` (plus optional `OPENAI_MODEL` and `OPENAI_BASE_URL`) in the app's Secrets settings. For example: `OPENAI_API_KEY = "your-key"`. The app reads these values from Streamlit secrets or environment variables. Commit `requirements.txt`, `app.py`, `seed_db.py`, and `proposals/`. SQLite on hosted ephemeral storage is suitable for a classroom demo but may reset on rebuild/restart; use persistent external storage for production history. The public URL requires the owner's Streamlit account and deployment action, so it is not embedded in this package.

## Demo and validation case

Use the four supplied proposals for a successful run. To demonstrate normalization, alter an LLM response in `normalize`'s input during a local walkthrough (for example, omit one criterion or return a score above the maximum); the app fills/clips the value and displays a warning. The final score and stable sort remain Python-controlled.


## Project structure

```text
agentic_rfp_evaluation/
  app.py
  seed_db.py
  requirements.txt
  sample_run.json
  data/rfp_evaluation.db
  proposals/
    apex_systems_proposal.pdf
    brightpath_tech_proposal.pdf
    nexaworks_proposal.pdf
    orbit_digital_proposal.pdf
```

