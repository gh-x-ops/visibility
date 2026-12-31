#!/usr/bin/env python3
"""One summary table for the whole run: every account, and every attempt merged into one row per repo."""

import json
import os
import re
import subprocess
import time

REPO = os.environ["GITHUB_REPOSITORY"]
RUN_ID = os.environ["GITHUB_RUN_ID"]
ATTEMPT = int(os.environ["GITHUB_RUN_ATTEMPT"])

ANSI = re.compile(r"\x1b\[[0-9;]*m")
STAMP = re.compile(r"^\ufeff?\d{4}-\d{2}-\d{2}T\S+Z ")
# Runs from before the VISIBILITY_REPORT line only have these.
ROW = re.compile(r"^([\w.-]+/[\w.-]+): ((?:public|private)\b.*)$")
JOB = re.compile(r"(?:^| / )(\S+) \(app \d+\)$")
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


def read_report(log):
    """The repos a job showed as {name: (states, notes)}, and its extra lines. None if it never got that far."""
    rows = {}
    for raw in log.splitlines():
        line = ANSI.sub("", STAMP.sub("", raw)).strip()
        if line.startswith("VISIBILITY_REPORT {"):
            report = json.loads(line.split(" ", 1)[1])
            return {r["name"]: (r["states"], r["notes"]) for r in report["lines"]}, report["extra"]
        match = ROW.match(line)
        if match:
            rows[match[1]] = parse_old(match[2])
    return (rows, []) if rows else None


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


def main():
    table, notes = {}, {}
    for attempt in range(1, ATTEMPT + 1):
        jobs = json.loads(gh(f"repos/{REPO}/actions/runs/{RUN_ID}/attempts/{attempt}/jobs?per_page=100"))["jobs"]
        for job in jobs:
            match = JOB.search(job["name"])
            if not match or job["status"] != "completed":
                continue
            account = match[1]
            log = read_log(job["id"])
            report = read_report(log) if log else None
            if report:
                merge(table, report[0])
                notes[account] = report[1]
            elif not log:
                notes[account] = ["The log of this job could not be read, so its repos are missing here."]
            elif job["conclusion"] != "success":
                notes[account] = ["This job stopped before it could report its repos. See its log."]

    lines = ["| Repo | Visibility |", "| --- | --- |"] if table else ["No repos to show."]
    for name, (states, extra) in sorted(table.items(), key=lambda item: item[0].lower()):
        cell = " ".join([" → ".join(map(badge, states)), *map(badge, extra)])
        lines.append(f"| [{name}](https://github.com/{name}) | {cell} |")
    lines.append("")
    for account, extra in sorted(notes.items(), key=lambda item: item[0].lower()):
        for note in extra:
            # Nothing to act on: the repos hidden earlier in this run are already in the table.
            if note.startswith("Can read repo metadata: yes. Can change visibility: yes"):
                continue
            if ATTEMPT > 1 and note.endswith("were already private."):
                continue
            lines.append(f"- {account}: {note}")
    if ATTEMPT > 1:
        url = f"https://github.com/{REPO}/actions/runs/{RUN_ID}/attempts/{ATTEMPT - 1}"
        lines += ["", f"Rerun, includes the [previous run]({url})."]
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"{len(table)} repos in the table")
    print(re.sub(r"!\[([^]]*)\]\([^)]*\)|\[([^]]*)\]\([^)]*\)", lambda m: m[1] or m[2], "\n".join(lines)))


if __name__ == "__main__":
    main()
