# CSV Data Analyst Agent

Ask questions about a CSV file in plain language. A Gemini model writes pandas and matplotlib code, the code runs in a restricted subprocess, and the agent reads the result (or the error), fixes its own code when needed, and answers.

**Live demo:** https://agentanalyst-csv.streamlit.app

> The demo uses a shared free-tier API key and a soft limit of 15 questions per session. If the daily quota is used up it shows a warning instead of an answer, and free Streamlit apps can go to sleep when idle (click the wake-up button if you see one).

<!-- Add a short demo GIF here, for example: ![Demo](docs/demo.gif) -->

## What it does

- Upload a CSV (up to 10 MB) and ask questions: lookups, group-bys, percentages, correlations, charts.
- Shows every step the agent took: the code it wrote, the output, and whether the step succeeded (✅) or failed and was corrected (❌).
- Remembers recent questions, so follow-ups like "now do the same for target_words" work.
- Charts are rendered inline.
- Choose between two Gemini Flash-Lite models in the sidebar.

## How it works

```mermaid
flowchart LR
    U["User uploads a CSV and asks a question"] --> UI["Streamlit app (app.py)"]
    UI --> A["Agent loop (agent_core.py): Gemini function calling"]
    A -->|"run_python(code)"| S["Sandbox (sandbox.py): AST check, then isolated subprocess"]
    S -->|"output or traceback"| A
    A -->|"answer, step trace, charts"| UI
```

1. The model never receives the whole file, only a compact summary (shape, dtypes, first rows, `describe()`).
2. It has one tool, `run_python(code)`, with the DataFrame `df` already loaded.
3. The loop runs up to N steps (default 6). Each tool result, including a traceback, goes back to the model, so it can correct itself.
4. If the step limit is reached without an answer, the agent makes one more call with tools disabled and asks for a best-effort answer.
5. If the final answer looks corrupted (mostly non-English characters for an English question), it samples once more.
6. API errors are handled: per-minute rate limits wait and retry, temporary server errors (500/503/504) retry with backoff, and an exhausted daily quota produces a clear message.

## Sandbox

Model-written code is checked, then run in a separate process:

- **Static check (AST):** only `pandas`, `numpy`, `matplotlib` and a few standard modules can be imported. `open`, `eval`, `exec`, `getattr` and similar builtins, dunder attribute access, and file/network-style calls such as `read_csv` and `to_csv` are rejected, and the model is told why so it can rewrite its code.
- **Isolation:** a separate Python process in isolated mode, a 20-second timeout, an output cap, a throwaway working directory, and a clean environment, so the API key is not passed to the code.

This is a demo-level safeguard, not a security boundary. A blocklist can be bypassed by a determined attacker. For real isolation, run the sandbox inside a container. The app asks users not to upload sensitive data.

## Evaluation

`eval.py` asks 18 questions and checks each answer automatically. Ground truth is computed from the CSV with pandas, so nothing is hard-coded. The questions cover simple lookups, multi-step calculations, a follow-up question (conversation memory), and two trap questions where the right behavior is to say the data cannot answer (a nonexistent `price` column, and missing values when there are none). Failures are reviewed by hand, because an automatic checker can mark a correct but unusually phrased answer as wrong.

**Evaluated on** a 4,998-row CSV with 9 columns (`id`, `prompt_id`, `model`, `text`, `n_words`, `target_words`, `domain`, `task_type`, `topic`). The dataset is not included in this repo, and the questions in `eval.py` assume these column names.

| Version | Model | Answered | Correct | Avg steps | Questions with a recovered error |
|---|---|---|---|---|---|
| v1 (`results_before/`) | gemini-3.5-flash-lite | 17 | 15 (88%) | 1.5 | 0 |
| v1 (`results_before/`) | gemini-3.1-flash-lite | 12 of 17 | 12 | 1.0 | 0 |
| v2 (`eval_v2/`) | gemini-3.5-flash-lite | 18 | 18 (100%) | 1.7 | 5 |
| v2 (`eval_v2/`) | gemini-3.1-flash-lite | 18 | 18 (100%) | 1.3 | 1 |

In v1, five questions for 3.1 were not scored because Google's API returned 503/504 server errors. v1 had 17 questions, and v2 added one. Wall-clock time is not reported as a speed comparison, because free-tier rate limits and server retries affect it.

### What the evaluation found

1. **The loop could fail to converge.** On one question the agent used all its steps without writing an answer. Fix: a forced final answer with tools disabled once the step limit is reached.
2. **Corrupted answers.** One response was a few stray non-English characters, and an earlier run had a stray `00` at the start of an answer. Fix: detect obviously garbled output and resample once. This catches extreme cases only, not subtler glitches.
3. **Variables don't persist between steps.** Each code run is a fresh process, and the smaller model sometimes assumed otherwise and hit a `NameError`. A prompt instruction reduced this but did not remove it. The retry loop recovers, which is why the "recovered error" column is non-zero.
4. **One of my own tests was wrong.** A question asked which model had the most rows more than 20% below target, but no row in the data matched. Both models correctly answered "zero", and my checker wrongly expected a model name. I fixed the checker to accept "none" and added a 5% version of the question that has a real answer. Both models pass both versions.

### Caveats

- The 18 questions were written by the author, are mostly straightforward, and both models are near the ceiling. This benchmark cannot show that one model is better than the other, and it says little about harder or messier datasets.
- The v2 results include the corrected test described above.
- Free-tier quotas and model availability change. Check Google AI Studio for current model IDs and limits.

## Run locally

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1          # Windows PowerShell (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
$env:GEMINI_API_KEY="your_key"       # macOS/Linux: export GEMINI_API_KEY=your_key
streamlit run app.py
```

Run the evaluation on your own CSV (it must have the columns listed above, or adapt `build_tests` in `eval.py`):

```bash
python eval.py data.csv --models gemini-3.5-flash-lite gemini-3.1-flash-lite --out eval_v2
```

Useful options: `--limit N` for a quick smoke test, `--rerun-errors` to retry only questions that hit server errors, `--rescore` to re-check saved answers with the current checkers without any API calls.

On Streamlit Community Cloud, set the key as a secret: `GEMINI_API_KEY = "your_key"`.

## Repo layout

| Path | Purpose |
|---|---|
| `app.py` | Streamlit UI |
| `agent_core.py` | Gemini function-calling loop, retries, step-limit and corrupted-answer handling |
| `sandbox.py` | Static code checks and isolated execution |
| `eval.py` | Evaluation runner with pandas-computed ground truth |
| `results_before/`, `eval_v2/` | Saved results and summaries for both evaluation runs |

## Limitations

- One CSV at a time. No joins, databases, or user accounts.
- The model sees a summary of the data, not every row, so questions about the content of individual text cells depend on what the code reveals.
- The sandbox is demo-level (see above).
- Accuracy depends on the model. These are small, free-tier models, and they can still make mistakes or misread a question.

## Built with

Python, Streamlit, pandas, matplotlib, and the Google Gemini API (`google-genai`).
