"""Read-only Streamlit browser for saved runs. No inference or re-evaluation."""

import json
import os
from pathlib import Path

import streamlit as st

st.set_page_config(page_title="Sigma evaluations", page_icon=":material/rule:", layout="wide")


def read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("missing file")
    return path.read_text(encoding="utf-8")


def show_results(folder, report):
    st.caption(
        f"{report['started'][:19].replace('T', ' ')} UTC   ·   {report['mode']}   ·   "
        f"Selected attempt {report['selected_attempt']} of {len(report['attempts'])}"
    )
    st.subheader("Held-out results")
    counts = report["held_out"]
    positives = counts["detected"] + counts["missed"]
    negatives = counts["flagged"] + counts["benign_clear"]
    for col, label, value, total in zip(
        st.columns(3),
        ["Attacks detected", "Attacks missed", "Benign events flagged"],
        [counts["detected"], counts["missed"], counts["flagged"]],
        [positives, positives, negatives],
        strict=True,
    ):
        col.metric(label, f"{value} / {total}", border=True)
    with st.expander("Held-out event IDs"):
        details = json.loads(read(folder / "held-out.json"))
        for col, key, label in zip(
            st.columns(3),
            ["detected", "missed", "flagged"],
            ["Detected", "Missed", "Flagged"],
            strict=True,
        ):
            col.caption(label)
            col.code("\n".join(details[key]) or "None", language=None, height=160)
    st.divider()
    rule_col, history_col = st.columns([1, 1.2], gap="large")
    with rule_col:
        st.subheader("Selected Sigma rule")
        rule = read(folder / "rule.yml")
        st.code(rule, language="yaml", wrap_lines=True)
        st.download_button(
            "Download rule",
            rule,
            file_name="rule.yml",
            mime="text/yaml",
            icon=":material/download:",
        )
        if (folder / "advisory.json").exists():
            with st.expander("Extracted advisory"):
                st.code(read(folder / "advisory.json"), language="json", wrap_lines=True)
    with history_col:
        st.subheader("Training history")
        rows = []
        for a in report["attempts"]:
            training = a.get("training", {})
            rows.append(
                {
                    "Attempt": a["attempt"],
                    "Detected": training.get("detected"),
                    "Missed": training.get("missed"),
                    "Flagged": training.get("flagged"),
                    "Result": "Selected"
                    if a["attempt"] == report["selected_attempt"]
                    else ("Rejected" if "error" in a else "Scored"),
                }
            )
        st.dataframe(rows, hide_index=True, width="stretch")
        st.caption(
            "Selection minimizes training errors. Ties favor fewer missed attacks, then the earlier attempt."
        )
        for a in report["attempts"]:
            with st.expander(f"Attempt {a['attempt']}"):
                if "error" in a:
                    st.text(a["error"])
                else:
                    sub = folder / f"attempt-{a['attempt']:02}"
                    if sub.is_symlink():
                        raise ValueError("invalid directory")
                    st.code(read(sub / "rule.yml"), language="yaml", wrap_lines=True)
                    st.code(read(sub / "training.json"), language="json", height=180)


def main():
    st.title("Sigma evaluations")
    root = Path(os.environ.get("ADV_RUNS", "runs"))
    folders = sorted(
        (p for p in root.glob("*") if not p.is_symlink() and (p / "report.json").is_file()),
        reverse=True,
    )
    st.sidebar.header("Saved runs")
    if not folders:
        st.info("No saved runs yet. Run the evaluator, then refresh this page.")
        return
    folder = st.sidebar.selectbox("Run folder", folders, format_func=lambda p: p.name)
    st.sidebar.button("Refresh", icon=":material/refresh:")
    st.sidebar.caption(
        "Each labelled event counts once. Held-out results are calculated after rule selection."
    )
    report = json.loads(read(folder / "report.json"))
    if report["status"] == "complete":
        show_results(folder, report)
    elif report["status"] == "running":
        st.info("Run in progress. Refresh to check for results.")
    else:
        st.error("Run failed")
        st.text(report.get("failed_stage", "Unknown stage"))
        for attempt in report["attempts"]:
            if "error" in attempt:
                st.text(attempt["error"])


try:
    main()
except (KeyError, TypeError, ValueError, OSError, IndexError):
    st.error("This run is incomplete or unreadable.")
