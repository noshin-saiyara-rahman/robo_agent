import os
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

# On Streamlit Cloud the key lives in st.secrets; locally it comes from the environment.
try:
    if "GEMINI_API_KEY" in st.secrets:
        os.environ["GEMINI_API_KEY"] = st.secrets["GEMINI_API_KEY"]
except Exception:
    pass

from agent_core import ModelUnavailable, QuotaExceeded, ask, summarize  # noqa: E402  (after the key is set)

MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]  # the two models with a large free daily quota
MAX_QUESTIONS = 15   # soft per-session limit so a public demo does not burn the daily quota
MAX_UPLOAD_MB = 10

st.set_page_config(page_title="Data Analyst Agent", page_icon="📊", layout="wide")
st.title("📊 Data Analyst Agent")
st.caption("Upload a CSV and ask questions in plain language. The agent writes and runs pandas code in a sandbox.")

if not os.environ.get("GEMINI_API_KEY"):
    st.error("GEMINI_API_KEY is not set. Set it in your terminal (or in Streamlit secrets) and restart.")
    st.stop()

with st.sidebar:
    st.header("Settings")
    model = st.selectbox("Model", MODELS)
    max_steps = st.slider("Max agent steps", 2, 8, 6)
    uploaded = st.file_uploader("Upload a CSV", type="csv")
    st.caption(
        "Generated code runs in a restricted subprocess. This is a demo-level sandbox, "
        "so please do not upload sensitive data."
    )
    if st.button("Clear chat"):
        st.session_state.messages = []
        st.rerun()

if uploaded is None:
    st.info("Upload a CSV in the sidebar to begin.")
    st.stop()

if uploaded.size > MAX_UPLOAD_MB * 1024 * 1024:
    st.error(f"That file is larger than {MAX_UPLOAD_MB} MB. Please upload a smaller CSV.")
    st.stop()

# Save the upload once per file; reset the chat when a new file arrives.
file_key = f"{uploaded.name}-{uploaded.size}"
if st.session_state.get("file_key") != file_key:
    workdir = tempfile.mkdtemp(prefix="agent_")
    csv_path = str(Path(workdir) / "data.csv")
    Path(csv_path).write_bytes(uploaded.getvalue())
    df = pd.read_csv(csv_path)
    st.session_state.update(
        file_key=file_key, workdir=workdir, csv_path=csv_path,
        summary=summarize(df), messages=[], preview=df.head(10),
        shape=df.shape,
    )

with st.expander(f"Data preview ({st.session_state.shape[0]} rows x {st.session_state.shape[1]} columns)"):
    st.dataframe(st.session_state.preview, width="stretch")


def render_steps(steps):
    if not steps:
        return
    n_err = sum(1 for s in steps if not s["ok"])
    label = f"Show code and results ({len(steps)} step{'s' if len(steps) != 1 else ''}"
    label += f", {n_err} error{'s' if n_err != 1 else ''} recovered)" if n_err else ")"
    with st.expander(label):
        for i, s in enumerate(steps, 1):
            st.markdown(f"**Step {i}** {'✅' if s['ok'] else '❌'}")
            st.code(s["code"], language="python")
            st.code(s["output"], language="text")


for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        for chart in msg.get("charts", []):
            st.image(chart)
        render_steps(msg.get("steps"))

st.session_state.setdefault("asked", 0)
if st.session_state.asked >= MAX_QUESTIONS:
    st.info(f"Demo limit reached ({MAX_QUESTIONS} questions per session). Reload the page to start again.")
    question = None
else:
    question = st.chat_input("Ask a question about your data...")
if question:
    st.session_state.asked += 1
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    # Pair up earlier questions and answers so follow-ups like "now by month" work.
    msgs = st.session_state.messages[:-1]
    history = [
        {"q": msgs[i]["content"], "a": msgs[i + 1]["content"]}
        for i in range(0, len(msgs) - 1, 2)
        if msgs[i]["role"] == "user" and msgs[i + 1]["role"] == "assistant"
    ]

    with st.chat_message("assistant"):
        try:
            with st.spinner("Thinking, writing code, running it..."):
                result = ask(
                    question, st.session_state.summary, st.session_state.csv_path,
                    st.session_state.workdir, model=model, history=history, max_steps=max_steps,
                )
            charts = [s["chart"] for s in result["steps"] if s["chart"]]
            st.markdown(result["answer"])
            for chart in charts:
                st.image(chart)
            render_steps(result["steps"])
            st.session_state.messages.append(
                {"role": "assistant", "content": result["answer"], "charts": charts, "steps": result["steps"]}
            )
        except (QuotaExceeded, ModelUnavailable) as e:
            st.warning(str(e))
            st.session_state.messages.pop()  # drop the unanswered question
            st.session_state.asked -= 1
        except Exception as e:  # keep the UI alive on any other failure
            st.error(f"Something went wrong: {type(e).__name__}: {e}")
            st.session_state.messages.pop()
