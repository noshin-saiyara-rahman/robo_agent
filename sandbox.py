"""Sandbox for model-written code.

Two layers:
  1. check_code(): static AST check (import allow-list, blocked builtins/attributes).
  2. run_code(): runs the code in a separate isolated Python process with a timeout,
     a clean environment (your API key is NOT passed to it), and a throwaway working dir.

This is a sensible demo-level sandbox, NOT a security boundary. A determined attacker can
still find ways around a blocklist. For real isolation, run run_code() inside a container.
"""
import ast
import os
import subprocess
import sys
import uuid
from pathlib import Path

ALLOWED_IMPORTS = {
    "pandas", "numpy", "matplotlib", "math", "statistics", "datetime",
    "re", "collections", "itertools", "json", "string",
}
BLOCKED_NAMES = {
    "open", "exec", "eval", "compile", "__import__", "input", "breakpoint",
    "globals", "locals", "vars", "getattr", "setattr", "delattr", "exit", "quit",
}
BLOCKED_ATTRS = {
    # file / network / process access via pandas, numpy, os-like APIs
    "read_csv", "read_excel", "read_json", "read_pickle", "read_parquet", "read_sql",
    "read_table", "read_html", "read_clipboard", "read_fwf", "read_feather", "read_hdf",
    "to_csv", "to_excel", "to_json", "to_pickle", "to_parquet", "to_sql", "to_html",
    "to_clipboard", "to_feather", "to_hdf", "to_latex",
    "load", "loadtxt", "genfromtxt", "save", "savez", "savetxt", "fromfile", "tofile",
    "system", "popen", "spawn", "remove", "rmdir", "unlink", "rename",
}

TIMEOUT_SEC = 20
MAX_OUTPUT_CHARS = 4000


def check_code(code: str) -> str | None:
    """Return None if the code looks safe, else a short reason string."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"SyntaxError: {e}"

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                top = alias.name.split(".")[0]
                if top not in ALLOWED_IMPORTS:
                    return f"import of '{alias.name}' is not allowed. Allowed: {sorted(ALLOWED_IMPORTS)}"
        elif isinstance(node, ast.ImportFrom):
            top = (node.module or "").split(".")[0]
            if node.level or top not in ALLOWED_IMPORTS:
                return f"import from '{node.module}' is not allowed. Allowed: {sorted(ALLOWED_IMPORTS)}"
        elif isinstance(node, ast.Name) and node.id in BLOCKED_NAMES:
            return f"use of '{node.id}' is not allowed"
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("__"):
                return f"access to '{node.attr}' is not allowed"
            if node.attr in BLOCKED_ATTRS:
                return f"use of '.{node.attr}' is not allowed (no file, network or process access)"
    return None


def _clean_env(workdir: str) -> dict:
    env = {
        "PATH": os.environ.get("PATH", ""),
        "MPLBACKEND": "Agg",
        "MPLCONFIGDIR": workdir,
        "PYTHONIOENCODING": "utf-8",
    }
    if os.name == "nt":  # Python on Windows needs these to start
        for key in ("SYSTEMROOT", "SYSTEMDRIVE", "TEMP", "TMP"):
            if key in os.environ:
                env[key] = os.environ[key]
    return env


def run_code(code: str, csv_path: str, workdir: str):
    """Run code with `df` preloaded.

    Returns (output_text, chart_path_or_None, ok_bool).
    """
    problem = check_code(code)
    if problem:
        return f"BLOCKED by sandbox: {problem}", None, False

    workdir_path = Path(workdir)
    workdir_path.mkdir(parents=True, exist_ok=True)
    chart_tmp = workdir_path / "chart.png"
    chart_tmp.unlink(missing_ok=True)

    prelude = (
        "import pandas as pd, numpy as np\n"
        "import matplotlib\nmatplotlib.use('Agg')\n"
        "import matplotlib.pyplot as plt\n"
        f"df = pd.read_csv({str(csv_path)!r})\n"
    )
    script = workdir_path / "snippet.py"
    script.write_text(prelude + code, encoding="utf-8")

    try:
        proc = subprocess.run(
            [sys.executable, "-I", str(script)],  # -I: isolated mode (ignores env vars, user site)
            capture_output=True, text=True, timeout=TIMEOUT_SEC,
            cwd=workdir, env=_clean_env(workdir),
        )
        ok = proc.returncode == 0
        out = proc.stdout + ("" if ok else "\nERROR:\n" + proc.stderr)
    except subprocess.TimeoutExpired:
        ok, out = False, f"ERROR: code exceeded the {TIMEOUT_SEC}s time limit."

    chart_path = None
    if chart_tmp.exists():
        chart_path = str(workdir_path / f"chart_{uuid.uuid4().hex[:8]}.png")
        chart_tmp.rename(chart_path)

    out = out.strip() or "(no output - did you forget print()?)"
    return out[:MAX_OUTPUT_CHARS], chart_path, ok
