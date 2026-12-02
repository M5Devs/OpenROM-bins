#!/usr/bin/env python3
"""Compare manifest versions with upstream GitHub releases.

A tool is reported only when its upstream release parses as PEP 440 and is
strictly newer than the manifest version. Drafts are ignored; prereleases are
used only when no stable release exists (for alpha-only projects).

Tools that cannot be compared are listed separately: ``version_alias_of``
entries, tools with ``version_check: "skip"``, non-PEP-440 versions, and
upstreams without parseable releases.
"""
import argparse
import json
import os
import subprocess
import sys
import urllib.request

from packaging.version import InvalidVersion, Version

GITHUB_API = "https://api.github.com"
ISSUE_TITLE = "🔔 Upstream Binary Updates Available"
ISSUE_SEARCH = "Upstream Binary Updates Available"


def parse_version(value):
    if value is None:
        return None
    text = str(value).strip()
    if text[:1] in ("v", "V"):
        text = text[1:]
    try:
        return Version(text)
    except InvalidVersion:
        return None


def fetch_releases(repo, timeout=20):
    url = f"{GITHUB_API}/repos/{repo}/releases?per_page=100"
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "OpenROM-bins-version-check",
    })
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.load(resp)


def pick_latest(releases):
    """Return (Version, display_tag) for the newest usable release."""
    stable = []
    prerelease = []
    for release in releases:
        if release.get("draft"):
            continue
        tag = str(release.get("tag_name") or "")
        version = parse_version(tag)
        if version is None:
            continue
        item = (version, tag.lstrip("vV"))
        if release.get("prerelease") or version.is_prerelease:
            prerelease.append(item)
        else:
            stable.append(item)
    pool = stable or prerelease
    return max(pool, key=lambda item: item[0]) if pool else (None, None)


def _result(name, status, data, latest=None, reason=None, repo=None):
    return {
        "tool": name,
        "status": status,
        "current": data.get("version"),
        "latest": latest,
        "repo": repo or data.get("upstream_repo"),
        "reason": reason,
    }


def check_tool(name, data, releases_for):
    """Return a result dict; status is 'update', 'ok', or 'skip'."""
    alias = data.get("version_alias_of")
    if alias:
        return _result(name, "skip", data, reason=f"version alias of {alias}")

    if data.get("version_check") == "skip":
        return _result(name, "skip", data, reason=data.get("note") or "version check disabled")

    repo_url = str(data.get("upstream_repo", ""))
    if "github.com/" not in repo_url:
        return _result(name, "skip", data, reason="no GitHub upstream")

    current = parse_version(data.get("version"))
    if current is None:
        return _result(name, "skip", data, reason="current version is not PEP 440")

    repo = repo_url.split("github.com/", 1)[1].strip("/")
    try:
        latest, latest_tag = pick_latest(releases_for(repo))
    except Exception as exc:  # a failed lookup should not abort the whole run
        return _result(name, "skip", data, reason=f"upstream lookup failed: {exc}")

    if latest is None:
        return _result(name, "skip", data, reason="no PEP 440 releases upstream")

    status = "update" if latest > current else "ok"
    return _result(name, status, data, latest=latest_tag, repo=repo_url)


def _cell(value):
    return str(value).replace("|", "\\|")


def render_body(updates, skipped):
    lines = [
        "### 🔔 Upstream Binary Updates Available",
        "",
        "| Tool | Current | Upstream | Repo |",
        "|---|---|---|---|",
    ]
    for row in updates:
        lines.append(
            f"| `{row['tool']}` | `{row['current']}` | `{row['latest']}` "
            f"| [{row['repo']}]({row['repo']}) |"
        )
    if skipped:
        lines += [
            "",
            "<details><summary>Not compared</summary>",
            "",
            "| Tool | Reason |",
            "|---|---|",
        ]
        for row in skipped:
            lines.append(f"| `{row['tool']}` | {_cell(row['reason'])} |")
        lines += ["", "</details>"]
    return "\n".join(lines) + "\n"


def _update_issue(body):
    raw = subprocess.check_output([
        "gh", "issue", "list",
        "--state", "open",
        "--search", ISSUE_SEARCH,
        "--json", "number,title",
        "--limit", "10",
    ], text=True)
    issues = json.loads(raw)
    if issues:
        number = str(issues[0]["number"])
        print(f"Updating issue #{number}...")
        subprocess.check_call(["gh", "issue", "edit", number, "--body", body])
    else:
        print("Creating new issue...")
        subprocess.check_call([
            "gh", "issue", "create", "--title", ISSUE_TITLE, "--body", body,
        ])


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest",
        default=os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "manifest.json"),
        help="path to manifest.json (defaults to the repo root)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print the report and issue body without calling gh",
    )
    args = parser.parse_args(argv)

    with open(args.manifest, "r", encoding="utf-8") as f:
        manifest = json.load(f)

    cache = {}

    def releases_for(repo):
        if repo not in cache:
            cache[repo] = fetch_releases(repo)
        return cache[repo]

    results = [
        check_tool(name, data, releases_for)
        for name, data in manifest.get("tools", {}).items()
    ]
    updates = [row for row in results if row["status"] == "update"]
    skipped = [row for row in results if row["status"] == "skip"]

    for row in results:
        detail = row["reason"] or (
            f"upstream {row['latest']}" if row["status"] == "update" else "up to date"
        )
        print(f"{row['tool']:20} {str(row['current'] or '-'):24} {detail}")

    if not updates:
        print("All tools up to date!")
        return 0

    body = render_body(updates, skipped)
    if args.dry_run:
        print()
        print(body)
        return 0

    _update_issue(body)
    return 0


if __name__ == "__main__":
    sys.exit(main())
