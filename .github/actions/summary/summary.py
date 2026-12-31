#!/usr/bin/env python3
"""The summary table: one row per repo, for one job with its earlier attempts, or for all jobs of the run."""

import json
import os
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

REPO = os.environ["GITHUB_REPOSITORY"]
RUN_ID = os.environ["GITHUB_RUN_ID"]
ATTEMPT = int(os.environ["GITHUB_RUN_ATTEMPT"])
# Empty means every account of the run in one table.
JOB = os.environ["JOB"]
ACCOUNT_JOB = re.compile(r"(?:^| / )(\S+) \(app \d+\)$")
# An earlier run to merge in: its ID or its link. Usually empty.
PREVIOUS = os.environ.get("PREVIOUS_RUN", "").strip()
# Written by the step before. Missing if the job stopped early.
REPORT = os.path.join(os.environ["RUNNER_TEMP"], "visibility-report.json")

ANSI = re.compile(r"\x1b\[[0-9;]*m")
STAMP = re.compile(r"^\ufeff?\d{4}-\d{2}-\d{2}T\S+Z ")
# Runs from before the VISIBILITY_REPORT line only have these.
ROW = re.compile(r"^([\w.-]+/[\w.-]+): ((?:public|private)\b.*)$")
COLORS = {"public": "2ea44f", "private": "d73a49", "failed": "b60205"}
STATES = ("public", "private")


def gh(*args):
    return subprocess.run(["gh", "api", *args], capture_output=True, text=True, check=True).stdout


def read_log(job_id):
    """A job's log can take a moment to appear after the job ends."""
    path = f"repos/{REPO}/actions/jobs/{job_id}/logs"
    error = ""
    for wait in (2, 4, 8, 0):
        # Newer gh refuses output with colour codes unless told otherwise; older gh doesn't know the flag.
        for flags in (["--allow-escape-sequences"], []):
            try:
                return gh(*flags, path)
            except subprocess.CalledProcessError as err:
                error = err.stderr.strip()
        time.sleep(wait)
    print(f"::error::Could not read the log of job {job_id}: {error}")
    return None


def parse_old(text):
    """'public → private' or 'public fork' as (states, notes)."""
    words = text.replace("→", " ").split()
    states = []
    while words and words[0] in STATES and len(states) < 2:
        states.append(words.pop(0))
    return states, [" ".join(words)] if words else []


def rows_of(report):
    return {r["name"]: (r["states"], r["notes"]) for r in report["lines"]}


def read_report(log):
    """The report a job logged, or None."""
    for raw in log.splitlines():
        line = ANSI.sub("", STAMP.sub("", raw)).strip()
        if line.startswith("VISIBILITY_REPORT {"):
            return json.loads(line.split(" ", 1)[1])
    return None


def read_rows(log):
    """The repos a job showed, as {name: (states, notes)}."""
    report = read_report(log)
    if report:
        return rows_of(report)
    rows = {}
    for raw in log.splitlines():
        line = ANSI.sub("", STAMP.sub("", raw)).strip()
        match = ROW.match(line)
        if match:
            rows[match[1]] = parse_old(match[2])
    return rows


def merge(table, rows):
    """The newest result wins, but a repo that was changed earlier and still has that state keeps its change."""
    for name, (states, notes) in rows.items():
        old = table.get(name)
        if old and len(old[0]) == 2 and len(states) == 1 and old[0][-1] == states[0] and "failed" not in notes:
            continue
        table[name] = (states, notes)


def badge(text):
    label = text.replace("-", "--").replace("_", "__").replace(" ", "_")
    return f"![{text}](https://img.shields.io/badge/{label}-{COLORS.get(text, '6e7781')})"


def previous_run():
    """The ID of the earlier run to merge in, or None."""
    if not PREVIOUS:
        return None
    match = re.fullmatch(r"(\d+)|https://github\.com/[^/]+/[^/]+/actions/runs/(\d+)(?:[/?#].*)?", PREVIOUS)
    if not match:
        raise SystemExit("::error::previous_run must be a run ID or the link of a run in this repo.")
    return match[1] or match[2]


def verify_table():
    """All accounts of the run in one table, from the logs of their jobs."""
    jobs = {}
    for attempt in range(1, ATTEMPT + 1):
        for page in range(1, 4):  # A run has at most 256 jobs per matrix.
            found = json.loads(gh(f"repos/{REPO}/actions/runs/{RUN_ID}/attempts/{attempt}/jobs?per_page=100&page={page}"))["jobs"]
            # Each account's newest result counts.
            jobs.update({m[1]: job for job in found if (m := ACCOUNT_JOB.search(job["name"]))})
            if len(found) < 100:
                break
    table, notes = {}, []
    with ThreadPoolExecutor(8) as pool:
        logs = pool.map(lambda job: read_log(job["id"]), jobs.values())
    for account, log in zip(jobs, logs):
        report = read_report(log or "")
        if not report:
            notes.append(f"**{account}** could not be checked. See its job's log.")
            continue
        table.update(rows_of(report))
        notes += [f"**{account}**: {note}" for note in report["extra"]]
    count = lambda test: sum(map(test, table.values()))
    private = count(lambda row: row[0][-1:] == ["private"])
    forks = count(lambda row: row[0][-1:] == ["public"] and "fork" in row[1])
    public = count(lambda row: row[0][-1:] == ["public"]) - forks
    return table, [f"{private} private, {public} public, {forks} public forks (GitHub doesn't allow hiding those).", *notes]


def write(table, notes):
    lines = ["| Repo | Visibility |", "| --- | --- |"] if table else ["No repos to show."]
    for name, (states, extra) in sorted(table.items(), key=lambda item: item[0].lower()):
        cell = " ".join([" → ".join(map(badge, states)), *map(badge, extra)])
        lines.append(f"| [{name}](https://github.com/{name}) | {cell} |")
    for note in notes:
        lines += ["", note]
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"{len(table)} repos in the table")
    print(re.sub(r"!\[([^]]*)\]\([^)]*\)|\[([^]]*)\]\([^)]*\)", lambda m: m[1] or m[2], "\n".join(lines)))


def main():
    if not JOB:
        return write(*verify_table())
    table, notes, link = {}, [], None
    earlier = [(RUN_ID, n) for n in range(1, ATTEMPT)]
    previous = previous_run()
    if previous:
        last = json.loads(gh(f"repos/{REPO}/actions/runs/{previous}"))["run_attempt"]
        earlier = [(previous, n) for n in range(1, last + 1)] + earlier
    for run, attempt in earlier:
        jobs = json.loads(gh(f"repos/{REPO}/actions/runs/{run}/attempts/{attempt}/jobs?per_page=100"))["jobs"]
        if jobs:  # An attempt that GitHub refused to start has none.
            link = f"https://github.com/{REPO}/actions/runs/{run}/attempts/{attempt}"
        job = next((j for j in jobs if j["name"] == JOB or j["name"].endswith(f" / {JOB}")), None)
        log = read_log(job["id"]) if job else None
        if log:
            merge(table, read_rows(log))
        elif job:
            notes.append("An earlier attempt's log could not be read, so its repos may be missing here.")
    if os.path.exists(REPORT):
        with open(REPORT, encoding="utf-8") as fh:
            report = json.load(fh)
        merge(table, rows_of(report))
        # The repos hidden earlier are already in the table.
        notes += [n for n in report["extra"] if not earlier or not n.endswith("were already private.")]
    else:
        notes.append("This job stopped before it could report its repos. See its log.")

    if not table and not notes:
        return print("No repos to show, so no summary")
    if link:
        notes.append(f"Includes the [previous run]({link}).")
    write(table, notes)


if __name__ == "__main__":
    main()
