#!/usr/bin/env python3
"""On a rerun, put the previous table above the current summary and link the previous attempt."""

import json
import os
import re
import subprocess

REPO = os.environ.get("GITHUB_REPOSITORY", "")
RUN_ID = os.environ.get("GITHUB_RUN_ID", "")
ATTEMPT = int(os.environ.get("GITHUB_RUN_ATTEMPT", "1"))
MATCH = os.environ.get("JOB_MATCH", "")
SUMMARY = os.environ.get("GITHUB_STEP_SUMMARY", "")

ANSI = re.compile(r"\x1b\[[0-9;]*m")
STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T[^ ]+Z ")
ROW = re.compile(r"^([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+): (.+)$")
COLORS = {
    "public": "2ea44f",
    "private": "d73a49",
    "failed": "b60205",
    "fork": "9a6700",
    "archived": "9a6700",
}


def gh(*args):
    return subprocess.check_output(["gh", "api", *args], text=True)


def badge(text):
    color = COLORS.get(text, "6e7781")
    return f"![{text}](https://img.shields.io/badge/{text.replace(' ', '_')}-{color})"


def render_cell(cell):
    parts = []
    for token in cell.split():
        parts.append(token if token == "→" else badge(token))
    return " ".join(parts)


def parse_log(text):
    report = None
    rows, extra = [], []
    for raw in text.splitlines():
        line = STAMP.sub("", ANSI.sub("", raw)).strip()
        if line.startswith("VISIBILITY_REPORT "):
            try:
                report = json.loads(line[len("VISIBILITY_REPORT ") :])
            except json.JSONDecodeError:
                pass
            continue
        matched = ROW.match(line)
        if matched and "core." not in line and "const " not in line:
            rows.append((matched.group(1), matched.group(2)))
            continue
        if "extra.push" in line or "${" in line or line.startswith("if ") or line.startswith("core."):
            continue
        if (
            line.endswith("listed repos were already private.")
            or line.endswith("listed repos can't be reached by the token.")
            or line.startswith("Skipped:")
            or line.endswith("hidden repos could not be made public.")
            or line.startswith("Accounts:")
            or line.startswith("Can read repo metadata:")
            or line.endswith("indexed repos are private.")
            or line.endswith("indexed repos are forks.")
            or line.endswith("indexed repos are still public.")
        ):
            extra.append(line)
    if report:
        parsed = []
        for item in report.get("lines") or []:
            states = " → ".join(item.get("states") or [])
            notes = " ".join(item.get("notes") or [])
            parsed.append((item.get("name"), f"{states} {notes}".strip()))
        return parsed, report.get("extra") or extra, report.get("title"), report.get("account")
    return rows, extra, None, None


def download_logs(job_id):
    for args in (
        ["--allow-escape-sequences", f"repos/{REPO}/actions/jobs/{job_id}/logs"],
        [f"repos/{REPO}/actions/jobs/{job_id}/logs"],
    ):
        try:
            return subprocess.check_output(["gh", "api", *args], text=True, stderr=subprocess.STDOUT)
        except subprocess.CalledProcessError:
            continue
    raise RuntimeError(f"Could not download logs for job {job_id}")


def render_table(rows):
    lines = ["| Repo | Visibility |", "| --- | --- |"]
    for name, cell in rows:
        lines.append(f"| [{name}](https://github.com/{name}) | {render_cell(cell)} |")
    return "\n".join(lines)


def attempt_table(n):
    """The repo table this job wrote in attempt n, or None if it has none."""
    try:
        jobs = json.loads(gh(f"repos/{REPO}/actions/runs/{RUN_ID}/attempts/{n}/jobs?per_page=100")).get("jobs") or []
        job = next((j for j in jobs if j["name"] == MATCH or j["name"].endswith(f" / {MATCH}")), None)
        rows = parse_log(download_logs(job["id"]))[0] if job else None
    except Exception as err:
        print(f"::warning::Could not read attempt {n} ({err})")
        return None
    return render_table(rows) if rows else None


def main():
    if ATTEMPT <= 1:
        return
    # Only the latest earlier attempt that has a table, however many reruns there were.
    shown, table = ATTEMPT - 1, None
    for n in range(ATTEMPT - 1, 0, -1):
        table = attempt_table(n)
        if table:
            shown = n
            break
    with open(SUMMARY, encoding="utf-8") as fh:
        current = fh.read().strip()
    url = f"https://github.com/{REPO}/actions/runs/{RUN_ID}/attempts/{shown}"
    footer = f"Rerun. Previous attempt at: [attempt {shown}]({url})"
    with open(SUMMARY, "w", encoding="utf-8") as fh:
        fh.write("\n\n".join(part for part in (table, current, footer) if part) + "\n")


if __name__ == "__main__":
    main()
