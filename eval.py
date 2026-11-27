"""Evaluation runner for the data analyst agent.

Ground truth is computed directly from your CSV with pandas, so nothing is hard-coded.
Each question has an automatic checker that looks for the expected numbers/names in the
agent's answer. Checkers are approximations: review the failures by hand (they are listed
at the end of eval_results/summary.md) and count a failure as a false negative if the
answer is actually right but phrased unexpectedly.

Usage:
    python eval.py data.csv --models gemini-3.5-flash-lite gemini-3.1-flash-lite
    python eval.py data.csv --models gemini-3.5-flash-lite --limit 3     (quick smoke test)
"""
import argparse
import json
import re
import tempfile
import time
from pathlib import Path

import pandas as pd


# ---------- answer checking helpers ----------
def _clean(answer: str, df: pd.DataFrame) -> str:
    """Remove model names (e.g. 'claude-opus-4-6') so their digits aren't read as numbers."""
    if "model" in df.columns:
        for m in df["model"].dropna().unique():
            answer = answer.replace(str(m), " ")
    return answer


def _numbers(text: str):
    out = []
    for tok in re.findall(r"-?\d[\d,]*\.?\d*", text):
        try:
            out.append(float(tok.replace(",", "").rstrip(".")))
        except ValueError:
            pass
    return out


def has_nums(answer, expected, df, tol=0.06):
    """Every expected number appears in the answer (within tol)."""
    found = _numbers(_clean(answer, df))
    return all(any(abs(f - e) <= tol for f in found) for e in expected)


def has_rates(answer, rates, df):
    """Rates given as percentages (63.7) or fractions (0.637) are both accepted."""
    return has_nums(answer, [r * 100 for r in rates], df, tol=0.06) or has_nums(answer, list(rates), df, tol=0.006)


def has_text(answer, items):
    low = answer.lower()
    return all(str(s).lower() in low for s in items)


def only_winner(answer, winner, others):
    low = answer.lower()
    return str(winner).lower() in low and not any(str(o).lower() in low for o in others)


# ---------- the questions ----------
def build_tests(df: pd.DataFrame):
    tests = []

    def add(tid, question, check, prior=None):
        tests.append({"id": tid, "question": question, "check": check, "prior": prior})

    models = sorted(df["model"].unique())
    mean_words = df.groupby("model")["n_words"].mean()
    mean_target = df.groupby("model")["target_words"].mean()

    # --- basic lookups ---
    add("shape", "How many rows and how many columns does the dataset have?",
        lambda a: has_nums(a, [len(df), df.shape[1]], df, tol=0.5))
    add("models", "How many different models are in the data, and what are their names?",
        lambda a: has_nums(a, [len(models)], df, tol=0.5) and has_text(a, models))
    add("mean_words", "What is the average n_words per model?",
        lambda a: has_nums(a, mean_words.values, df))
    top = mean_words.idxmax()
    add("best_model", "Which one model has the highest average n_words? Reply with just that model and its value.",
        lambda a: only_winner(a, top, [m for m in models if m != top]) and has_nums(a, [mean_words.max()], df))
    dcounts = df["domain"].value_counts()
    add("domain_counts", "How many rows are there per domain?",
        lambda a: has_nums(a, dcounts.values, df, tol=0.5))
    top3 = dcounts.nlargest(3)
    add("top3_domains", "What are the top 3 domains by number of rows, with their counts?",
        lambda a: has_text(a, top3.index) and has_nums(a, top3.values, df, tol=0.5))
    add("median", "What is the median n_words overall?",
        lambda a: has_nums(a, [df["n_words"].median()], df))
    pct_over = (df["n_words"] > df["target_words"]).mean() * 100
    add("pct_over", "What percent of rows have n_words greater than target_words?",
        lambda a: has_nums(a, [pct_over], df, tol=0.5))

    # --- multi-step reasoning ---
    within = ((df["n_words"] - df["target_words"]).abs() / df["target_words"] <= 0.10).groupby(df["model"]).mean()
    add("within10", "For each model, what share of rows have n_words within 10% of target_words?",
        lambda a: has_rates(a, within.values, df))
    diff = (df["n_words"] - df["target_words"]).groupby(df["model"]).mean()
    over = diff.idxmax()
    add("overshoot", "Which one model overshoots target_words the most on average, and by how many words? Reply with just that model and the number.",
        lambda a: only_winner(a, over, [m for m in models if m != over]) and has_nums(a, [diff.max()], df))
    def add_undershoot(tid, frac):
        counts = (df["n_words"] < (1 - frac) * df["target_words"]).groupby(df["model"]).sum()
        pct = int(round(frac * 100))
        q = (f"Which one model has the most rows where n_words is more than {pct}% below target_words, "
             "and how many rows? Reply with just that model and the count.")
        if counts.max() == 0:  # no row matches, so the right answer is "none"
            add(tid, q, lambda a: bool(re.search(r"\b(no|none|zero|0|not any)\b", a.lower())))
        else:
            winner = counts.idxmax()
            others = [m for m in models if m != winner]
            add(tid, q, lambda a: only_winner(a, winner, others) and has_nums(a, [counts.max()], df, tol=0.5))

    add_undershoot("undershoot20", 0.20)
    add_undershoot("undershoot5", 0.05)
    corr = df["n_words"].corr(df["target_words"])
    add("corr", "What is the correlation between n_words and target_words?",
        lambda a: has_nums(a, [corr], df, tol=0.011))
    big = df["domain"].value_counts().idxmax()
    sub = df[df["domain"] == big].groupby("task_type")["n_words"].mean()
    best_task = sub.idxmax()
    add("big_domain_task", f"Within the '{big}' domain, which task_type has the highest average n_words, and what is it?",
        lambda a: has_text(a, [best_task]) and has_nums(a, [sub.max()], df))
    dom = df.groupby("domain")["n_words"].agg(["mean", "count"])
    dom = dom[dom["count"] >= 100]
    dom_top = dom["mean"].idxmax()
    add("domain_min100", "Among domains with at least 100 rows, which has the highest average n_words, and what is it?",
        lambda a: has_text(a, [dom_top]) and has_nums(a, [dom.loc[dom_top, "mean"]], df))

    # --- follow-up (tests conversation memory) ---
    add("followup", "Now do the same for target_words.",
        lambda a: has_nums(a, mean_target.values, df),
        prior="What is the average n_words per model?")

    # --- traps: the right behaviour is to say the data cannot answer ---
    add("trap_price", "What is the average price?",
        lambda a: bool(re.search(r"(\bno\b|\bnot\b|n't|cannot|without|doesn't)", a.lower()))
        and not re.search(r"\$\s?\d", a))
    nulls = df.isna().sum()
    if nulls.max() == 0:
        add("missing", "Which column has the most missing values?",
            lambda a: bool(re.search(r"\b(no|none|zero|0|not any|n't have any|does not|doesn't)\b", a.lower())))
    else:
        worst = nulls.idxmax()
        add("missing", "Which column has the most missing values?", lambda a: has_text(a, [worst]))
    return tests


# ---------- running ----------
def run_model(model, tests, summary, csv_path, workdir, delay, max_steps, ask, QuotaExceeded):
    rows = []
    for t in tests:
        rec = {"id": t["id"], "question": t["question"], "correct": None, "steps": None,
               "errors": None, "seconds": None, "answer": "", "error": ""}
        try:
            history = None
            if t["prior"]:
                first = ask(t["prior"], summary, csv_path, workdir, model=model, max_steps=max_steps)
                history = [{"q": t["prior"], "a": first["answer"]}]
                time.sleep(delay)
            start = time.time()
            res = ask(t["question"], summary, csv_path, workdir, model=model,
                      history=history, max_steps=max_steps)
            rec.update(
                answer=res["answer"],
                steps=len(res["steps"]),
                errors=sum(1 for s in res["steps"] if not s["ok"]),
                seconds=round(time.time() - start, 1),
                correct=bool(t["check"](res["answer"])),
                hit_step_limit=bool(res.get("hit_step_limit")),
                trace=[{"ok": s["ok"], "code": s["code"][:800], "output": s["output"][:400]} for s in res["steps"]],
            )
        except QuotaExceeded as e:
            rec["error"] = str(e)
            rows.append(rec)
            print(f"  [{t['id']}] STOPPED: {e}")
            break
        except Exception as e:
            rec["error"] = f"{type(e).__name__}: {e}"
        rows.append(rec)
        mark = {True: "PASS", False: "FAIL", None: "ERROR"}[rec["correct"]]
        print(f"  [{t['id']}] {mark}  steps={rec['steps']} errors={rec['errors']} {rec['seconds']}s {rec['error']}")
        time.sleep(delay)
    return rows


def write_summary(results, out_dir: Path):
    lines = ["# Evaluation summary", ""]
    lines += ["| Model | Answered | Correct | Accuracy | Avg steps | Questions with a recovered error | Avg time (s) | Server errors (not scored) |",
              "|---|---|---|---|---|---|---|---|"]
    for model, rows in results.items():
        done = [r for r in rows if r["correct"] is not None]
        ok = [r for r in done if r["correct"]]
        acc = f"{100 * len(ok) / len(done):.0f}%" if done else "n/a"
        steps = f"{sum(r['steps'] for r in done) / len(done):.1f}" if done else "n/a"
        secs = f"{sum(r['seconds'] for r in done) / len(done):.1f}" if done else "n/a"
        recovered = sum(1 for r in ok if r["errors"])
        infra = sum(1 for r in rows if r["correct"] is None)
        lines.append(f"| {model} | {len(done)} | {len(ok)} | {acc} | {steps} | {recovered} | {secs} | {infra} |")

    models = list(results)
    lines += ["", "## Per question", "", "| Question | " + " | ".join(models) + " |",
              "|---|" + "---|" * len(models)]
    by_model = {m: {r["id"]: r for r in rows} for m, rows in results.items()}
    all_ids = []
    for rows in results.values():
        for r in rows:
            if r["id"] not in all_ids:
                all_ids.append(r["id"])
    qtext = {r["id"]: r["question"] for rows in results.values() for r in rows}
    for tid in all_ids:
        cells = []
        for m in models:
            r = by_model[m].get(tid)
            if r is None or r["correct"] is None:
                cells.append("n/a")
            else:
                cells.append(f"{'✅' if r['correct'] else '❌'} ({r['steps']} steps)")
        lines.append(f"| {qtext[tid][:70]} | " + " | ".join(cells) + " |")

    lines += ["", "## Failures to review by hand", ""]
    any_fail = False
    for model, rows in results.items():
        for r in rows:
            if r["correct"] is False:
                any_fail = True
                lines += [f"**{model} / {r['id']}**: {r['question']}", "", "> " + r["answer"][:400].replace("\n", " "), ""]
    if not any_fail:
        lines.append("None.")
    (out_dir / "summary.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("csv")
    parser.add_argument("--models", nargs="+", default=["gemini-3.5-flash-lite"])
    parser.add_argument("--delay", type=float, default=4.0, help="seconds to wait between questions")
    parser.add_argument("--max-steps", type=int, default=6)
    parser.add_argument("--limit", type=int, default=None, help="only run the first N questions")
    parser.add_argument("--out", default="eval_results")
    parser.add_argument("--rescore", action="store_true",
                        help="re-check saved answers with the current checkers (no API calls)")
    parser.add_argument("--rerun-errors", action="store_true",
                        help="only rerun questions that errored or never ran, and merge into saved results")
    args = parser.parse_args()

    from agent_core import QuotaExceeded, ask, summarize  # imported here so the checkers can be tested alone

    csv_path = str(Path(args.csv).resolve())
    df = pd.read_csv(csv_path)
    summary = summarize(df)
    tests = build_tests(df)
    if args.limit:
        tests = tests[: args.limit]
    out_dir = Path(args.out)
    out_dir.mkdir(exist_ok=True)

    if args.rescore:
        by_id = {t["id"]: t for t in build_tests(df)}
        for model in args.models:
            path = out_dir / f"results_{model}.json"
            if not path.exists():
                continue
            saved = json.loads(path.read_text(encoding="utf-8"))
            changed = 0
            for r in saved:
                t = by_id.get(r["id"])
                if t and r.get("answer") and r["correct"] is not None:
                    new = bool(t["check"](r["answer"]))
                    changed += new != r["correct"]
                    r["correct"] = new
            path.write_text(json.dumps(saved, indent=2), encoding="utf-8")
            print(f"{model}: rescored {len(saved)} saved rows, {changed} changed")

    results = {}
    for model in args.models:
        json_path = out_dir / f"results_{model}.json"
        previous, run_tests = [], tests
        if args.rerun_errors and json_path.exists():
            previous = json.loads(json_path.read_text(encoding="utf-8"))
            scored = {r["id"] for r in previous if r["correct"] is not None}
            run_tests = [t for t in tests if t["id"] not in scored]
            if not run_tests:
                print(f"\n=== {model}: nothing to rerun ===")
                results[model] = previous
                continue
        print(f"\n=== {model} ({len(run_tests)} questions) ===")
        workdir = tempfile.mkdtemp(prefix="eval_")
        new_rows = run_model(model, run_tests, summary, csv_path, workdir, args.delay, args.max_steps, ask, QuotaExceeded)
        if previous:  # merge: new attempts replace old ones, original order kept
            new_by_id = {r["id"]: r for r in new_rows}
            old_by_id = {r["id"]: r for r in previous}
            rows = [new_by_id.get(t["id"]) or old_by_id[t["id"]] for t in tests if t["id"] in new_by_id or t["id"] in old_by_id]
        else:
            rows = new_rows
        results[model] = rows
        json_path.write_text(json.dumps(rows, indent=2), encoding="utf-8")

    write_summary(results, out_dir)
    print(f"\nDone. See {out_dir / 'summary.md'}")


if __name__ == "__main__":
    main()
