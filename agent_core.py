"""Agent core: model loop + tool execution. Used by app.py (Streamlit) and later by eval.py."""
import os
import time

import pandas as pd
from google import genai
from google.genai import errors, types

from sandbox import run_code

DEFAULT_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")

RUN_PYTHON = {
    "name": "run_python",
    "description": (
        "Run Python code against the user's dataset. A pandas DataFrame named `df` is already "
        "loaded. Use print() to show results. To make a chart, use matplotlib and save it with "
        "plt.savefig('chart.png'). Returns stdout or the error traceback."
    ),
    "parameters": {
        "type": "object",
        "properties": {"code": {"type": "string", "description": "Python code to execute."}},
        "required": ["code"],
    },
}

SYSTEM_TEMPLATE = (
    "You are a careful data analyst. You can only see the dataset summary below; to learn "
    "anything else, call run_python. Verify numbers with code before answering. If code "
    "errors, fix it and retry. Finish with a short plain-language answer. "
    "Only these libraries are available: pandas, numpy, matplotlib (plus math, statistics, "
    "datetime, re, collections, itertools, json). Do not import anything else. "
    "You cannot read or write files, except saving a chart as 'chart.png'. "
    "Each run_python call is a fresh process: variables from earlier calls do not exist, so "
    "recompute what you need and always start from `df`. "
    "Once a result answers the question, stop and give the final answer; do not polish or redo it. "
    "If the question cannot be answered from the data (for example a column does not exist), "
    "say so clearly instead of guessing.\n\n"
    "DATASET SUMMARY:\n{summary}"
)

_client = None


class QuotaExceeded(Exception):
    """Daily quota is used up for this model."""


class ModelUnavailable(Exception):
    """The model kept failing with temporary server errors."""


def get_client():
    global _client
    if _client is None:
        _client = genai.Client(http_options=types.HttpOptions(timeout=60_000))
    return _client


def summarize(df: pd.DataFrame) -> str:
    """Compact description of the data so the whole file is never sent to the model."""
    return (
        f"Rows: {len(df)}, Columns: {len(df.columns)}\n"
        f"Dtypes:\n{df.dtypes.to_string()}\n\n"
        f"Head:\n{df.head(5).to_string()}\n\n"
        f"Describe:\n{df.describe(include='all').T.head(30).to_string()}"
    )


def call_model(model, contents, config, on_wait=None):
    """Call Gemini. Waits out per-minute limits, retries temporary server errors (500/503/504),
    and raises QuotaExceeded on daily limits."""
    last = "rate"
    for attempt in range(5):
        try:
            return get_client().models.generate_content(model=model, contents=contents, config=config)
        except errors.ClientError as e:
            if e.code == 429:
                if "PerDay" in str(e):
                    raise QuotaExceeded(
                        f"Daily free quota used up for {model}. Pick another model or wait for the reset."
                    ) from e
                last = "rate"
                if on_wait:
                    on_wait("Per-minute rate limit hit, waiting 30s...")
                time.sleep(30)
                continue
            raise
        except errors.ServerError:  # model overloaded or timed out: usually temporary
            last = "server"
            wait = 10 * (attempt + 1)
            if on_wait:
                on_wait(f"Model is busy, retrying in {wait}s...")
            time.sleep(wait)
            continue
    if last == "server":
        raise ModelUnavailable(f"{model} kept returning server errors (overloaded). Try again later or pick another model.")
    raise QuotaExceeded("Still rate-limited after several retries. Wait a minute and try again.")


def _looks_garbled(text, question):
    """Heuristic for corrupted model output (e.g. a few stray non-English characters)."""
    t = (text or "").strip()
    if not t:
        return True
    if sum(c.isascii() for c in question) / max(len(question), 1) < 0.9:
        return False  # non-English question: a non-ASCII answer is expected
    ascii_share = sum(c.isascii() for c in t) / len(t)
    return ascii_share < 0.6 or (len(t) < 6 and not any(c.isdigit() for c in t))


def ask(question, df_summary, csv_path, workdir, model=None, history=None, max_steps=6, on_step=None):
    """Answer one question.

    history: list of {"q": ..., "a": ...} from earlier turns (gives follow-up memory).
    on_step: optional callback(step_dict) so a UI can show progress live.
    Returns {"answer": str, "steps": [{"code","output","ok","chart"}], "model": str}.
    """
    model = model or DEFAULT_MODEL
    system_text = SYSTEM_TEMPLATE.format(summary=df_summary)
    tools = [types.Tool(function_declarations=[RUN_PYTHON])]
    config = types.GenerateContentConfig(
        system_instruction=system_text,
        tools=tools,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )

    contents = []
    for turn in (history or [])[-4:]:  # keep only recent turns to save tokens
        contents.append(types.Content(role="user", parts=[types.Part(text=turn["q"])]))
        contents.append(types.Content(role="model", parts=[types.Part(text=turn["a"])]))
    contents.append(types.Content(role="user", parts=[types.Part(text=question)]))

    steps = []
    retried = False
    for _ in range(max_steps):
        resp = call_model(model, contents, config)
        content = resp.candidates[0].content
        contents.append(content)
        calls = [p.function_call for p in (content.parts or []) if p.function_call]
        if not calls:
            text = resp.text or ""
            if _looks_garbled(text, question) and not retried:
                retried = True
                contents.pop()  # drop the corrupted reply and sample once more
                continue
            return {"answer": text or "(empty response)", "steps": steps, "model": model}

        result_parts = []
        for fc in calls:
            code = (fc.args or {}).get("code", "")
            output, chart, ok = run_code(code, csv_path, workdir)
            step = {"code": code, "output": output, "ok": ok, "chart": chart}
            steps.append(step)
            if on_step:
                on_step(step)
            result_parts.append(
                types.Part.from_function_response(name=fc.name, response={"result": output})
            )
        contents.append(types.Content(role="user", parts=result_parts))

    # Step limit reached without a final answer: ask for a best-effort answer with tools turned off.
    contents[-1].parts.append(types.Part(
        text="You have used all available steps. Using only the results above, give your best final "
             "answer in plain language now. If you could not fully finish, say what you found so far."))
    final_config = types.GenerateContentConfig(
        system_instruction=system_text,
        tools=tools,
        tool_config=types.ToolConfig(
            function_calling_config=types.FunctionCallingConfig(mode=types.FunctionCallingConfigMode.NONE)
        ),
    )
    try:
        text = call_model(model, contents, final_config).text or ""
    except (QuotaExceeded, ModelUnavailable):
        raise
    except Exception:
        text = ""
    return {
        "answer": text or "Stopped: reached the maximum number of steps without a final answer.",
        "steps": steps,
        "model": model,
        "hit_step_limit": True,
    }
