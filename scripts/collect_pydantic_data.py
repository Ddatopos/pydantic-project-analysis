# -*- coding: utf-8 -*-
"""
任务一：采集 Pydantic 的提交记录和 issue 数据，输出两份 CSV。
commit 走本地 git log，issue 走 GitHub API（默认直连，失败回退代理）。
运行：python scripts/collect_pydantic_data.py
"""

import argparse
import csv
import json
import os
import re
import subprocess
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

OWNER = "pydantic"
REPO = "pydantic"
API_BASE = "https://api.github.com"
PROXY_HOST = os.environ.get("GH_PROXY_HOST", "gh-proxy.com")
SINCE = "2023-01-01"
PAGE_SIZE = 100
CHUNK_DAYS = 120
TIMEOUT = 30

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
REPO_DIR = ROOT / ".pydantic_repo"
COMMIT_CSV = DATA_DIR / "commit.csv"
ISSUE_CSV = DATA_DIR / "issue.csv"

COMMIT_FIELDS = [
    "commit_hash", "commit_message", "author_name", "author_email",
    "committer_name", "committer_email", "committed_date",
    "additions", "deletions", "changed_files", "change_stats_available",
]

ISSUE_FIELDS = [
    "issue_number", "issue_title", "issue_body", "issue_state", "issue_state_reason",
    "user_login", "created_at", "updated_at", "closed_at",
    "comment_count", "milestone", "is_pr", "pr_merged_at", "labels",
]

USE_PROXY = False


def log(msg):
    print(f"[{datetime.now():%H:%M:%S}] {msg}", flush=True)


def ensure_repo():
    if (REPO_DIR / ".git").exists():
        log(f"仓库已存在 {REPO_DIR.name}，跳过 clone")
        return
    log("clone 仓库 ...")
    subprocess.run(
        ["git", "clone", "--filter=blob:none", "--no-checkout",
         f"https://github.com/{OWNER}/{REPO}.git", str(REPO_DIR)],
        check=True, capture_output=True,
    )


def run_git(args):
    return subprocess.run(
        ["git", "-C", str(REPO_DIR)] + args,
        check=True, capture_output=True, text=True,
        encoding="utf-8", errors="replace",
        env={**os.environ, "GIT_PAGER": "cat"},
    ).stdout


def collect_commits():
    log("git log 提取提交 ...")
    fmt = "%H%x1f%an%x1f%ae%x1f%cn%x1f%ce%x1f%cd%x1f%s"
    out = run_git(["log", f"--since={SINCE}", "--date=iso8601", f"--format={fmt}", "--all"])
    commits = []
    for line in out.splitlines():
        p = line.split("\x1f")
        if len(p) < 7:
            continue
        commits.append({
            "commit_hash": p[0], "commit_message": p[6],
            "author_name": p[1], "author_email": p[2],
            "committer_name": p[3], "committer_email": p[4],
            "committed_date": p[5],
            "additions": 0, "deletions": 0, "changed_files": 0,
            "change_stats_available": "no",
        })
    log(f"  {len(commits)} 条")
    return commits


def api_url(path):
    if USE_PROXY:
        return f"https://{PROXY_HOST}/https://api.github.com{path}"
    return API_BASE + path


def http_get(url, retries=3, wait=5):
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "pydantic-collector",
    })
    for i in range(1, retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return json.loads(r.read())
        except Exception as e:
            if i < retries:
                time.sleep(wait)
            else:
                raise
    raise RuntimeError(f"失败: {url}")


def probe_direct():
    global USE_PROXY
    USE_PROXY = False
    try:
        http_get(API_BASE + "/rate_limit", retries=2, wait=3)
        log("  直连 OK")
        return True
    except Exception as e:
        log(f"  直连失败: {e}")
        return False


def collect_issues(allow_proxy=True, proxy_host=None):
    global USE_PROXY, PROXY_HOST
    if proxy_host:
        PROXY_HOST = proxy_host

    log("拉取 issue ...")
    if probe_direct():
        pass  # 直连成功，USE_PROXY 保持 False
    elif allow_proxy:
        USE_PROXY = True
        log(f"  直连失败，走代理 {PROXY_HOST}")
    else:
        raise RuntimeError("直连失败且禁用了代理")

    q0 = f"repo:{OWNER}/{REPO} is:issue created:>{SINCE}"
    total = int(http_get(api_url("/search/issues?" + urllib.parse.urlencode(
        {"q": q0, "per_page": 1, "sort": "created", "order": "desc"}))).get("total_count", 0))
    log(f"  共 {total} 条")

    now = datetime.now(timezone.utc).date()
    start = datetime.fromisoformat(SINCE).date()
    if total <= 900:
        chunks = [(SINCE, now.isoformat())]
    else:
        chunks = []
        c = start
        while c < now:
            e = min(c + timedelta(days=CHUNK_DAYS), now)
            chunks.append((c.isoformat(), e.isoformat()))
            c = e

    issues = []
    for i, (cs, ce) in enumerate(chunks, 1):
        log(f"  块 {i}/{len(chunks)}: {cs}~{ce}")
        q = f"repo:{OWNER}/{REPO} is:issue created:{cs}..{ce}"
        page = 1
        while True:
            data = http_get(api_url("/search/issues?" + urllib.parse.urlencode({
                "q": q, "per_page": PAGE_SIZE, "sort": "created", "order": "asc", "page": page,
            })))
            items = data.get("items", [])
            if not items:
                break
            for it in items:
                labels = it.get("labels") or []
                mile = it.get("milestone") or {}
                issues.append({
                    "issue_number": it["number"],
                    "issue_title": (it.get("title") or "").strip(),
                    "issue_body": (it.get("body") or "").strip(),
                    "issue_state": it.get("state", ""),
                    "issue_state_reason": it.get("state_reason", ""),
                    "user_login": (it.get("user") or {}).get("login", ""),
                    "created_at": it.get("created_at", ""),
                    "updated_at": it.get("updated_at", ""),
                    "closed_at": it.get("closed_at", ""),
                    "comment_count": it.get("comments", 0),
                    "milestone": mile.get("title", "") if mile else "",
                    "is_pr": "yes" if "pull_request" in it else "no",
                    "pr_merged_at": (it.get("pull_request") or {}).get("merged_at", ""),
                    "labels": ",".join(l["name"] for l in labels),
                })
            log(f"    页 {page} {len(items)} 条")
            if len(items) < PAGE_SIZE:
                break
            page += 1
            time.sleep(1)
    return issues


def fix_date(raw):
    if not raw:
        return ""
    raw = raw.strip()
    m = re.match(r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}) ([+-])(\d{2})(\d{2})$", raw)
    if m:
        sign = 1 if m.group(3) == "+" else -1
        tz = timezone(sign * timedelta(hours=int(m.group(4)), minutes=int(m.group(5))))
        dt = datetime.fromisoformat(f"{m.group(1)}T{m.group(2)}").replace(tzinfo=tz)
        return dt.astimezone(timezone.utc).isoformat()
    s = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except ValueError:
        return raw


def clean_commits(commits):
    seen, out = set(), []
    for c in commits:
        h = c.get("commit_hash", "").strip()
        if not h or h in seen:
            continue
        seen.add(h)
        c["committed_date"] = fix_date(c.get("committed_date", ""))
        for f in COMMIT_FIELDS:
            c[f] = c[f].strip() if isinstance(c.get(f), str) else c.get(f, 0)
        out.append(c)
    out.sort(key=lambda x: x.get("committed_date") or "")
    log(f"commit 去重后 {len(out)} 条")
    return out


def clean_issues(issues):
    seen, out = set(), []
    for it in issues:
        n = it.get("issue_number")
        if n is None or n in seen:
            continue
        seen.add(n)
        it["issue_number"] = int(n)
        for k in ("created_at", "updated_at", "closed_at"):
            it[k] = fix_date(it.get(k, ""))
        for f in ISSUE_FIELDS:
            if isinstance(it.get(f), str):
                it[f] = it[f].strip()
        out.append(it)
    out.sort(key=lambda x: x.get("created_at") or "")
    miss = {k: sum(1 for x in out if not str(x.get(k, "")).strip())
            for k in ("closed_at", "issue_state_reason", "labels", "issue_body",
                      "milestone", "comment_count")}
    log(f"issue 去重后 {len(out)} 条，空值: " + ", ".join(f"{k}={v}" for k, v in miss.items()))
    return out


def write_csv(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    log(f"写出 {path.name} {len(rows)} 行")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--proxy-host", default=None)
    p.add_argument("--no-proxy", action="store_true")
    args = p.parse_args()

    log("=== Pydantic 数据采集 ===")

    ensure_repo()
    commits = clean_commits(collect_commits())
    write_csv(COMMIT_CSV, COMMIT_FIELDS, commits)

    try:
        issues = clean_issues(collect_issues(allow_proxy=not args.no_proxy, proxy_host=args.proxy_host))
    except Exception as e:
        log(f"issue 采集失败: {e}")
        issues = []
    write_csv(ISSUE_CSV, ISSUE_FIELDS, issues)

    log(f"commit {len(commits)} 条, issue {len(issues)} 条")
    if commits:
        log(f"commit 时间 {commits[0]['committed_date']} ~ {commits[-1]['committed_date']}")
    if issues:
        log(f"issue 时间 {issues[0]['created_at']} ~ {issues[-1]['created_at']}")
    log("完成")


if __name__ == "__main__":
    main()
