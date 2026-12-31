#!/usr/bin/env python3
"""On a rerun, put earlier tables above the current summary and link the previous attempt."""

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


def footer(urls):
    if len(urls) == 1:
        return f"Rerun. Previous attempt at: {urls[0]}"
    links = ", ".join(urls)
    return f"Rerun. Previous attempts at: {links}"


def main():
    global REPO, RUN_ID, ATTEMPT, MATCH, SUMMARY
    REPO = os.environ["GITHUB_REPOSITORY"]
    RUN_ID = os.environ["GITHUB_RUN_ID"]
    ATTEMPT = int(os.environ["GITHUB_RUN_ATTEMPT"])
    MATCH = os.environ["JOB_MATCH"]
    SUMMARY = os.environ["GITHUB_STEP_SUMMARY"]
    if ATTEMPT <= 1:
        return
    tables = []
    urls = []
    for n in range(1, ATTEMPT):
        run_url = f"https://github.com/{REPO}/actions/runs/{RUN_ID}/attempts/{n}"
        urls.append(run_url)
        try:
            payload = json.loads(gh("--paginate", f"repos/{REPO}/actions/runs/{RUN_ID}/attempts/{n}/jobs"))
        except subprocess.CalledProcessError as err:
            print(f"::warning::Could not list attempt {n} jobs ({err})")
            continue
        jobs = payload.get("jobs") or []
        job = next((j for j in jobs if MATCH in (j.get("name") or "")), None)
        if not job:
            print(f"::warning::No attempt {n} job matched {MATCH!r}")
            continue
        try:
            log = download_logs(job["id"])
        except Exception as err:
            print(f"::warning::Could not download attempt {n} logs ({err})")
            continue
        rows, extra, title, account = parse_log(log)
        if rows:
            tables.append(render_table(rows))
        elif extra:
            tables.append("\n".join(extra))
    current = ""
    if os.path.exists(SUMMARY):
        with open(SUMMARY, encoding="utf-8") as fh:
            current = fh.read().rstrip()
    parts = []
    if tables:
        parts.append("\n\n".join(tables))
    if current:
        parts.append(current)
    parts.append(footer(urls))
    with open(SUMMARY, "w", encoding="utf-8") as fh:
        fh.write("\n\n".join(parts) + "\n")


if __name__ == "__main__":
    main()
