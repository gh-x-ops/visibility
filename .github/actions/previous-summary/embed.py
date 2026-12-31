#!/usr/bin/env python3
"""Embed earlier attempt results in the job summary and link to their logs."""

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


def render(n, job, rows, extra, title, account):
    run_url = f"https://github.com/{REPO}/actions/runs/{RUN_ID}/attempts/{n}"
    job_url = job.get("html_url") or run_url
    heading = f"## Attempt {n}"
    if title and account:
        heading += f": {title}: {account}"
    lines = [
        heading,
        "",
        f"[Attempt {n} run]({run_url}) · [Attempt {n} job logs]({job_url})",
        "",
    ]
    if rows:
        lines += ["| Repo | Visibility |", "| --- | --- |"]
        for name, cell in rows:
            lines.append(f"| [{name}](https://github.com/{name}) | {render_cell(cell)} |")
    elif extra:
        lines.append("No repos to show.")
    else:
        lines.append("No report lines were found in the earlier logs.")
    lines.append("")
    for item in extra:
        lines += [item, ""]
    return "\n".join(lines)


def main():
    global REPO, RUN_ID, ATTEMPT, MATCH, SUMMARY
    REPO = os.environ["GITHUB_REPOSITORY"]
    RUN_ID = os.environ["GITHUB_RUN_ID"]
    ATTEMPT = int(os.environ["GITHUB_RUN_ATTEMPT"])
    MATCH = os.environ["JOB_MATCH"]
    SUMMARY = os.environ["GITHUB_STEP_SUMMARY"]
    if ATTEMPT <= 1:
        return
    blocks = []
    for n in range(1, ATTEMPT):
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
        run_url = f"https://github.com/{REPO}/actions/runs/{RUN_ID}/attempts/{n}"
        try:
            log = download_logs(job["id"])
        except Exception as err:
            print(f"::warning::Could not download attempt {n} logs ({err})")
            blocks.append(
                f"## Attempt {n}\n\n[Attempt {n} run]({run_url}) · [Attempt {n} job logs]({job.get('html_url')})\n"
            )
            continue
        rows, extra, title, account = parse_log(log)
        blocks.append(render(n, job, rows, extra, title, account))
    if not blocks:
        return
    with open(SUMMARY, "a", encoding="utf-8") as fh:
        fh.write("# Previous attempts\n\n")
        fh.write("\n".join(blocks))
        if not blocks[-1].endswith("\n"):
            fh.write("\n")


if __name__ == "__main__":
    main()
