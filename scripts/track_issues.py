#!/usr/bin/env python3
"""
LessMSI Automated Issue Tracker.

Reads open issues from upstream (activescott/lessmsi) and this fork (testednation/lessmsiextended),
cross-references them against docs/issues-status.json, and generates ISSUES.md.
This script is read-only toward GitHub: it never creates, comments on, or edits issues.
"""

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATUS_FILE = ROOT / "docs" / "issues-status.json"
REPORT_FILE = ROOT / "ISSUES.md"


def gh_api_get(endpoint: str, token: str | None) -> list | dict:
    """Fetch paginated GitHub REST API JSON using urllib (or gh CLI fallback)."""
    if not token:
        # Try gh CLI if available locally
        try:
            res = subprocess.run(
                ["gh", "api", "--paginate", endpoint],
                capture_output=True, text=True, check=True
            )
            return json.loads(res.stdout)
        except Exception:
            pass

    results = []
    page = 1
    while True:
        sep = "&" if "?" in endpoint else "?"
        url = f"https://api.github.com/{endpoint.lstrip('/')}{sep}per_page=100&page={page}"
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "lessmsi-issue-tracker/3.0.0",
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 410:  # Issues disabled
                return []
            raise
        if isinstance(data, list):
            if not data:
                break
            results.extend(data)
            if len(data) < 100:
                break
            page += 1
        else:
            return data
    return results


TIMESTAMP_RE = re.compile(r"^> Last updated: .*$", re.MULTILINE)

STATUS_LABELS = {
    "monitored": "Monitored",
    "not_applicable": "Not applicable",
    "upstream_meta": "Upstream meta",
}


def cell(text: str) -> str:
    return " ".join(text.split()).replace("|", "\\|")


def write_report_if_changed(path: Path, content: str) -> bool:
    """Write the dashboard unless only the timestamp line differs."""
    if path.exists():
        old = path.read_text(encoding="utf-8")
        if TIMESTAMP_RE.sub("", old, count=1) == TIMESTAMP_RE.sub("", content, count=1):
            return False
    path.write_text(content, encoding="utf-8")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description="Track upstream and fork issues for LessMSI.")
    parser.add_argument("--sync-fork-issues", action="store_true",
                        help="Ignored. Automatic creation of fork tracking issues is disabled.")
    parser.add_argument("--max-create", type=int, default=10,
                        help="Ignored. Kept for compatibility.")
    args = parser.parse_args()

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    manifest = json.loads(STATUS_FILE.read_text(encoding="utf-8"))
    upstream_repo = manifest["upstream_repo"]
    # In GitHub Actions, follow the repository actually running the workflow.
    fork_repo = os.environ.get("GITHUB_REPOSITORY") or manifest["fork_repo"]
    tracked = manifest["tracked_issues"]

    print(f"Fetching open issues from upstream {upstream_repo}...")
    raw_up = gh_api_get(f"repos/{upstream_repo}/issues?state=open", token)
    upstream_issues = [i for i in raw_up if "pull_request" not in i]

    print(f"Fetching open issues from fork {fork_repo}...")
    try:
        raw_fork = gh_api_get(f"repos/{fork_repo}/issues?state=open", token)
        fork_issues = [i for i in raw_fork if "pull_request" not in i]
    except Exception as e:
        # Keep the previous dashboard rather than committing a misleading empty list.
        print(f"Error: could not read fork issues ({e}); dashboard left unchanged.", file=sys.stderr)
        return 1

    fixed_list = []
    monitored_list = []
    untracked_list = []

    for issue in sorted(upstream_issues, key=lambda x: x["number"], reverse=True):
        num_str = str(issue["number"])
        entry = tracked.get(num_str)
        if entry:
            st = entry.get("status", "monitored")
            if st in ("fixed", "superseded"):
                fixed_list.append((issue, entry))
            else:
                monitored_list.append((issue, entry))
        else:
            untracked_list.append(issue)

    # Automatic issue creation is disabled because copied upstream text re-notified @mentioned users.
    # The flag is still accepted so the existing workflow keeps updating the dashboard.
    if args.sync_fork_issues:
        print("Automatic fork issue creation is disabled; updating the dashboard only.")

    now_utc = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    lines = [
        f"# LessMSI {manifest['current_version']} — Issue Tracking Dashboard",
        "",
        f"> Auto-generated by [`scripts/track_issues.py`](scripts/track_issues.py) and `.github/workflows/issue-tracker.yml`.",
        f"> Last updated: **{now_utc}**",
        "",
        "## Summary",
        "",
        f"| Metric | Count |",
        f"| --- | ---: |",
        f"| Upstream (`{upstream_repo}`) open issues | **{len(upstream_issues)}** |",
        f"| Fixed / superseded in LessMSI {manifest['current_version']} (Native C/C++) | **{len(fixed_list)}** |",
        f"| Monitored / not applicable / upstream meta | **{len(monitored_list)}** |",
        f"| Untracked / open backlog | **{len(untracked_list)}** |",
        f"| Fork (`{fork_repo}`) open issues | **{len(fork_issues)}** |",
        "",
        f"## Fixed in LessMSI {manifest['current_version']} (Native C/C++ Rewrite)",
        "",
        "| Upstream Issue | Title | Resolution |",
        "| --- | --- | --- |",
    ]
    for issue, entry in fixed_list:
        num = issue["number"]
        title = issue["title"].replace("|", "\\|")
        res = entry.get("resolution", "").replace("|", "\\|")
        if entry.get("version") == "unreleased":
            res = "_(Unreleased)_ " + res
        lines.append(f"| [#{num}]({issue['html_url']}) | {title} | {res} |")

    lines += [
        "",
        "## Monitored / Not Applicable",
        "",
    ]
    if monitored_list:
        lines += [
            "| Upstream Issue | Title | Status | Notes |",
            "| --- | --- | --- | --- |",
        ]
        for issue, entry in monitored_list:
            st = entry.get("status", "monitored")
            label = cell(STATUS_LABELS.get(st, st))
            lines.append(f"| [#{issue['number']}]({issue['html_url']}) | {cell(issue['title'])} | "
                         f"{label} | {cell(entry.get('resolution', ''))} |")
    else:
        lines.append("_No monitored or not-applicable issues._")

    lines += [
        "",
        "## Open Backlog / Untracked Upstream Issues",
        "",
    ]
    if untracked_list:
        lines += [
            "| Upstream Issue | Title | Labels | Updated |",
            "| --- | --- | --- | --- |",
        ]
        for issue in untracked_list:
            num = issue["number"]
            title = issue["title"].replace("|", "\\|")
            lbs = ", ".join(lb["name"] for lb in issue.get("labels", [])) or "—"
            upd = issue.get("updated_at", "")[:10]
            lines.append(f"| [#{num}]({issue['html_url']}) | {title} | {lbs} | {upd} |")
    else:
        lines.append("_All upstream open issues are classified in `docs/issues-status.json`._")

    lines += [
        "",
        f"## Fork Open Issues (`{fork_repo}`)",
        "",
    ]
    if fork_issues:
        lines += [
            "| Issue | Title | Labels | Updated |",
            "| --- | --- | --- | --- |",
        ]
        for issue in fork_issues:
            num = issue["number"]
            title = issue["title"].replace("|", "\\|")
            lbs = ", ".join(lb["name"] for lb in issue.get("labels", [])) or "—"
            upd = issue.get("updated_at", "")[:10]
            lines.append(f"| [#{num}]({issue['html_url']}) | {title} | {lbs} | {upd} |")
    else:
        lines.append("_No open issues on fork._")

    lines.append("")
    summary = (f"{len(fixed_list)} fixed, {len(monitored_list)} monitored/not applicable, "
               f"{len(untracked_list)} backlog, {len(fork_issues)} fork open")
    if write_report_if_changed(REPORT_FILE, "\n".join(lines)):
        print(f"Wrote {REPORT_FILE} ({summary}).")
    else:
        print(f"No changes to {REPORT_FILE} ({summary}).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
