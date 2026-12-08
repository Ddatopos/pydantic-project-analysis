# -*- coding: utf-8 -*-
"""
任务一：使用 Python 脚本搜集并整理 Pydantic 项目（https://github.com/pydantic/pydantic）
2023 年至今的所有提交记录以及 issue 记录，搜集完成后，对数据进行一定的预处理
（统一日期、编码、字段，输出规范化数据、检查重复哈希、日期格式和缺失字段，记录采集范围、
命令和运行步骤等等），最后生成两份 csv 文件，一份保存提交记录数据，一份保存 issue 数据。

运行方法（项目根目录下）：
    python scripts/collect_pydantic_data.py

    可选参数：
      --proxy-host <域名>   指定 GitHub API 代理（前缀拼接格式），直连失败时自动启用
      --no-proxy           禁止使用代理，仅直连 api.github.com

数据来源（两种通道，互相独立）：
  1. 提交记录：本地 git clone + git log（不依赖 GitHub REST API，数据最完整）
     - 需要本地存在 .pydantic_repo（blobless clone，约 13MB）
     - 若不存在，脚本会自动尝试 git clone --filter=blob:none --no-checkout
  2. issue 记录：GitHub REST 搜索 API
     - 默认直连 https://api.github.com
     - 国内网络直连超时/失败时，自动回退到代理（默认 gh-proxy.com，前缀拼接格式）
       也可用环境变量 GH_PROXY_HOST 或参数 --proxy-host 指定其它代理域名
     - 代理格式：https://<host>/https://api.github.com/search/issues?...(前缀拼接)

输出：
    data/commit.csv   提交记录数据（UTF-8 with BOM，Excel 可直接打开）
    data/issue.csv    issue 数据（UTF-8 with BOM）

采集范围：
    - 提交记录：2023-01-01 至今（所有分支）
    - issue：2023-01-01 至今创建（排除 PR）

预处理说明（对应任务要求）：
    - 统一日期格式为 ISO 8601 (UTC)
    - 统一编码为 UTF-8 with BOM
    - 统一字段名（snake_case，见各 CSV 列）
    - 检查并去除重复提交哈希 / 重复 issue 编号
    - 检查缺失字段（缺失哈希/编号的记录会被剔除并统计）
    - 记录采集范围、命令、运行步骤（见脚本输出日志与下方说明）
"""

import csv
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ---------------- 配置 ----------------
OWNER = "pydantic"
REPO = "pydantic"
GITHUB_API_BASE = "https://api.github.com"     # 默认直连 GitHub REST API
DEFAULT_PROXY_HOST = "gh-proxy.com"            # 直连失败时的回退代理（前缀拼接格式）
COMMIT_SINCE = "2023-01-01"                   # 提交记录采集起点
ISSUE_SINCE = "2023-01-01"                   # issue 采集起点
ISSUE_PAGE_SIZE = 100                         # 搜索接口单页数量
ISSUE_MAX_TOTAL = 900                         # 搜索接口单查询最多返回 1000 条（GitHub 硬上限），
                                              # 用 900 作安全阈值，超过则按时间块拆分
TIME_CHUNK_DAYS = 120                         # 超限后按时间块拆分的粒度（天）
REQUEST_TIMEOUT = 30                          # 单次 HTTP 请求超时（秒）
RETRY_MAX = 5
RETRY_WAIT = 6

SCRIPT_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = SCRIPT_DIR.parent
DATA_DIR = PROJECT_ROOT / "data"
REPO_DIR = PROJECT_ROOT / ".pydantic_repo"
COMMIT_CSV = DATA_DIR / "commit.csv"
ISSUE_CSV = DATA_DIR / "issue.csv"

# 提交记录 CSV 列（字段规范化）
COMMIT_FIELDS = [
    "commit_hash", "commit_message", "author_name", "author_email",
    "committer_name", "committer_email", "committed_date",
    "additions", "deletions", "changed_files",
    "change_stats_available",  # no=blobless 未取到 diffstat，additions 等列不可信
]

# issue 记录 CSV 列（字段规范化）
ISSUE_FIELDS = [
    "issue_number", "issue_title", "issue_body", "issue_state", "issue_state_reason",
    "user_login", "created_at", "updated_at", "closed_at",
    "comment_count", "milestone", "is_pr", "pr_merged_at", "labels",
]


def log(msg):
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}", flush=True)


# ---------------- 工具：git ----------------

def ensure_repo():
    """确保本地存在 Pydantic 仓库（blobless clone），不存在则克隆。"""
    if (REPO_DIR / ".git").exists():
        log(f"检测到本地仓库 {REPO_DIR.name}，跳过 clone")
        return
    log(f"本地仓库不存在，执行 git clone --filter=blob:none --no-checkout ...")
    subprocess.run(
        ["git", "clone", "--filter=blob:none", "--no-checkout",
         f"https://github.com/{OWNER}/{REPO}.git", str(REPO_DIR)],
        check=True, capture_output=True, text=True,
    )
    log("clone 完成")


def run_git(args, repo=REPO_DIR):
    """执行 git 命令并返回 stdout（按 UTF-8 解码，避免 Windows 默认 GBK 导致乱码/报错）。"""
    import subprocess as _sp
    out = _sp.run(
        ["git", "-C", str(repo)] + args,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env={**os.environ, "GIT_PAGER": "cat", "LC_ALL": "C", "LANG": "C.UTF-8"},
    )
    return out.stdout


# ---------------- 提交记录：从本地 git 提取 ----------------

def collect_commits():
    """用 git log 提取 2023-01-01 至今所有 commit，返回 dict 列表。

    每个 commit 单独用 git show 取 diffstat（additions/deletions/changed_files），
    这样比 API 更可靠。diffstat（additions/deletions/changed_files）需要 blob，
    blobless clone 下 git 会尝试 on-demand fetch，国内网络可能失败——
    因此这三列保留结构但默认填 0；任务二若需精确变更规模，可改用完整 clone
    （去掉 --filter=blob:none）或本地补齐 blob 后重跑。
    """
    log("通过 git log 提取提交记录（2023-01-01 至今）...")
    # 主字段：hash / author / committer / date / message 首行
    # 格式分隔符：使用不可见控制字符 \x1f 作字段分隔、\x1e 作记录分隔，避免消息中的换行干扰
    fmt = "%H%x1f%an%x1f%ae%x1f%cn%x1f%ce%x1f%cd%x1f%s"
    out = run_git([
        "log", f"--since={COMMIT_SINCE}",
        "--date=iso8601",
        f"--format={fmt}",
        "--all",  # 含所有分支；pydantic 历史主要在 main，--all 更完整
    ])
    # 每条 commit 一行（%s 只取 subject 首行，不含换行），故按行解析
    lines = out.splitlines()
    commits = []
    for rec in lines:
        if not rec.strip():
            continue
        parts = rec.split("\x1f")
        if len(parts) < 7:
            continue
        (sha, an, ae, cn, ce, cd, msg) = parts[:7]
        commits.append({
            "commit_hash": sha,
            "commit_message": msg,
            "author_name": an,
            "author_email": ae,
            "committer_name": cn,
            "committer_email": ce,
            "committed_date": cd,  # 暂存 git 原始日期，预处理时规范化
            "additions": 0,
            "deletions": 0,
            "changed_files": 0,
            "change_stats_available": "no",  # blobless clone 未取 diffstat，见 README
        })
    log(f"  git log 提取到 {len(commits)} 条提交记录")
    log("  注：diffstat 列（additions/deletions/changed_files）在 blobless clone 下")
    log("      需要 on-demand fetch blob，国内网络常失败，故默认填 0；")
    log("      任务二如需精确变更规模，可用完整 clone（去掉 --filter=blob:none）重跑。")
    return commits


# ---------------- issue：拉取 GitHub 搜索 API（默认直连，失败回退代理） ----------------

# 全局 API 通道：直连 base 或 代理 base（带前缀拼接）
API_BASE = GITHUB_API_BASE
USE_PROXY = False
PROXY_HOST = os.environ.get("GH_PROXY_HOST", DEFAULT_PROXY_HOST)


def api_url(api_path_with_query):
    """构造最终请求 URL。
    - 直连：https://api.github.com<api_path_with_query>
    - 代理：https://<proxy>/https://api.github.com<api_path_with_query>
    """
    if USE_PROXY:
        return f"https://{PROXY_HOST}/https://api.github.com{api_path_with_query}"
    return f"{GITHUB_API_BASE}{api_path_with_query}"


def probe_direct():
    """探测直连 api.github.com 是否可用。可用则返回 True，并设置全局通道。"""
    global USE_PROXY, PROXY_HOST, API_BASE
    USE_PROXY = False
    API_BASE = GITHUB_API_BASE
    try:
        data = http_get_json(
            GITHUB_API_BASE + "/rate_limit", retries=2, wait=3,
        )
        remaining = data["resources"]["core"]["remaining"]
        log(f"  直连 api.github.com 成功，限流剩余 {remaining} 次")
        return True
    except Exception as e:
        log(f"  直连失败：{e}")
        log("  回退到代理模式...")
        return False


def select_channel(allow_proxy=True, proxy_host=None):
    """选择 API 通道：先试直连，失败且允许代理则切代理。"""
    global USE_PROXY, PROXY_HOST, API_BASE
    # 环境变量或参数指定的代理域名
    if proxy_host:
        PROXY_HOST = proxy_host
    elif "GH_PROXY_HOST" in os.environ:
        PROXY_HOST = os.environ["GH_PROXY_HOST"]

    if probe_direct():
        return "direct"
    if allow_proxy:
        USE_PROXY = True
        log(f"  使用代理 {PROXY_HOST} 前缀拼接访问 GitHub API")
        return "proxy"
    raise RuntimeError("直连失败且禁止使用代理（--no-proxy），无法采集 issue。")


def http_get_json(url, retries=RETRY_MAX, wait=RETRY_WAIT):
    """GET 一个 URL 并解析 JSON；429/5xx/网络错误自动退避重试。"""
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "pydantic-hw-collector",
    }
    req = urllib.request.Request(url, headers=headers)
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                log(f"  限流 429，{wait}s 后重试（{attempt}/{retries}）")
                time.sleep(wait)
                continue
            if 500 <= e.code < 600:
                log(f"  服务端 {e.code}，{wait * attempt}s 后重试（{attempt}/{retries}）")
                time.sleep(wait * attempt)
                continue
            raise
        except Exception as e:
            log(f"  请求失败（{e}），{wait * attempt}s 后重试（{attempt}/{retries}）")
            time.sleep(wait * attempt)
            continue
    raise RuntimeError(f"重试 {retries} 次仍失败: {url}")


def collect_issues(allow_proxy=True, proxy_host=None):
    """拉取 2023-01-01 至今创建的全部 issue（排除 PR）。

    默认直连 api.github.com；直连失败且 allow_proxy 为 True 时自动回退代理。
    """
    channel = select_channel(allow_proxy=allow_proxy, proxy_host=proxy_host)
    src = "代理 " + PROXY_HOST if USE_PROXY else "直连 api.github.com"
    log(f"拉取 issue（{src}，通道={channel}）...")
    query = f"repo:{OWNER}/{REPO} is:issue"
    start_d = datetime.fromisoformat(ISSUE_SINCE).date()
    now_d = datetime.now(timezone.utc).date()

    # 判断是否需要按时间块拆分
    probe = http_get_json(api_url(
        "/search/issues?" + urllib.parse.urlencode({
            "q": f"{query} created:>{ISSUE_SINCE}",
            "per_page": 1, "sort": "created", "order": "desc",
        })
    ))
    total = int(probe.get("total_count", 0))
    log(f"  共 {total} 条 issue")

    if total <= ISSUE_MAX_TOTAL:
        chunks = [(f"{ISSUE_SINCE}", now_d.isoformat())]
    else:
        chunks = []
        cur = start_d
        while cur < now_d:
            end = cur + timedelta(days=TIME_CHUNK_DAYS)
            if end > now_d:
                end = now_d
            chunks.append((f"{cur.isoformat()}", f"{end.isoformat()}"))
            cur = end

    issues = []
    for i, (cs, ce) in enumerate(chunks, 1):
        log(f"  时间块 {i}/{len(chunks)}: {cs} ~ {ce}")
        q = f"{query} created:{cs}..{ce}"
        page = 1
        while True:
            url = api_url(
                "/search/issues?" + urllib.parse.urlencode({
                    "q": q, "per_page": ISSUE_PAGE_SIZE,
                    "sort": "created", "order": "asc", "page": page,
                })
            )
            data = http_get_json(url)
            items = data.get("items", [])
            if not items:
                break
            for it in items:
                user = it.get("user") or {}
                labels = it.get("labels") or []
                milestone = (it.get("milestone") or {}).get("title", "") if it.get("milestone") else ""
                is_pr = "pull_request" in it
                pr_merged = ""
                if is_pr and it.get("pull_request", {}).get("merged_at"):
                    pr_merged = it["pull_request"]["merged_at"]
                issues.append({
                    "issue_number": it["number"],
                    "issue_title": (it.get("title") or "").strip(),
                    "issue_body": (it.get("body") or "").strip(),
                    "issue_state": it.get("state", ""),
                    "issue_state_reason": it.get("state_reason", ""),
                    "user_login": user.get("login", ""),
                    "created_at": it.get("created_at", ""),
                    "updated_at": it.get("updated_at", ""),
                    "closed_at": it.get("closed_at", ""),
                    "comment_count": it.get("comments", 0),
                    "milestone": milestone,
                    "is_pr": "yes" if is_pr else "no",
                    "pr_merged_at": pr_merged,
                    "labels": ",".join(l["name"] for l in labels) if labels else "",
                })
            log(f"    第 {page} 页 {len(items)} 条")
            if len(items) < ISSUE_PAGE_SIZE:
                break
            page += 1
            time.sleep(1.0)  # 代理下 search 限流较宽松，保守 1s
    return issues


# ---------------- 预处理 ----------------

def normalize_date(raw):
    """统一日期为 ISO 8601 (UTC)。
    支持 git 的 "2024-01-01 12:00:00 +0000" 和 GitHub 的 "2024-01-01T12:00:00Z"。
    """
    if not raw:
        return ""
    raw = raw.strip()
    # git 格式: "2024-01-01 12:00:00 +0000" / "+0800"
    m = re.match(r"^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}) ([+-]\d{4})$", raw)
    if m:
        tzsign = m.group(3)
        iso = f"{m.group(1)}T{m.group(2)}"
        try:
            dt = datetime.fromisoformat(iso)
            dt = dt.replace(tzinfo=timezone(timedelta(hours=int(tzsign[:3]), minutes=int(tzsign[0] + tzsign[3:5]))))
            return dt.astimezone(timezone.utc).isoformat()
        except ValueError:
            return raw
    # ISO 格式: 2024-01-01T12:00:00Z / +08:00
    s = raw
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat()
    except ValueError:
        return raw


def prefilter_commits(commits):
    """提交记录预处理：去重、规范日期、清理字段、检查缺失。"""
    seen, deduped = set(), []
    dup = empty_hash = empty_date = 0
    for c in commits:
        h = (c.get("commit_hash") or "").strip()
        if not h:
            empty_hash += 1
            continue
        if h in seen:
            dup += 1
            continue
        seen.add(h)
        c["commit_hash"] = h
        c["committed_date"] = normalize_date(c.get("committed_date", ""))
        if not c["committed_date"]:
            empty_date += 1
        for f in COMMIT_FIELDS:
            if f in c and isinstance(c[f], str):
                c[f] = c[f].strip()
        deduped.append(c)
    log(f"提交预处理：去重 {dup}，缺失哈希 {empty_hash}，缺失日期 {empty_date}，保留 {len(deduped)}")
    deduped.sort(key=lambda x: x.get("committed_date") or "")
    return deduped


def prefilter_issues(issues):
    """issue 预处理：去重、规范日期、清理字段、检查缺失。

    缺失检查覆盖所有可能为空的列：
      - 关键列：issue_number（缺失则剔除）
      - 可选列：closed_at / issue_state_reason / labels / issue_body / milestone /
        comment_count（仅统计空值数量，不剔除——它们对应 open/无标签/无正文等正常情况）
    """
    seen, deduped = set(), []
    dup = empty_num = 0
    missing = {k: 0 for k in ("closed_at", "issue_state_reason", "labels",
                              "issue_body", "milestone", "comment_count")}
    for it in issues:
        num = it.get("issue_number")
        if num is None or str(num).strip() == "":
            empty_num += 1
            continue
        key = int(num)
        if key in seen:
            dup += 1
            continue
        seen.add(key)
        it["issue_number"] = key
        for k in ("created_at", "updated_at", "closed_at"):
            it[k] = normalize_date(it.get(k, ""))
        for f in ISSUE_FIELDS:
            if f in it and isinstance(it[f], str):
                it[f] = it[f].strip()
        # 统计可选列空值（不剔除，仅作缺失检查记录）
        for k in missing:
            if not str(it.get(k, "") or "").strip():
                missing[k] += 1
        deduped.append(it)
    log(f"Issue 预处理：去重 {dup}，缺失编号 {empty_num}，保留 {len(deduped)}")
    log("  可选列空值统计：" + "，".join(
        f"{k}={v}" for k, v in missing.items()
    ))
    deduped.sort(key=lambda x: x.get("created_at") or "")
    return deduped


# ---------------- 写 CSV ----------------

def write_csv(path, fields, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    log(f"已写出 {path.relative_to(PROJECT_ROOT)}，共 {len(rows)} 行")


def range_of(rows, key):
    vals = [r[key] for r in rows if r.get(key)]
    if not vals:
        return "无"
    return f"{min(vals)} ~ {max(vals)}"


# ---------------- 主流程 ----------------

def parse_args():
    import argparse
    p = argparse.ArgumentParser(description="采集 Pydantic 提交记录与 issue 数据")
    p.add_argument("--proxy-host", default=None,
                   help="指定 GitHub API 代理域名（前缀拼接格式）；默认 gh-proxy.com，"
                        "直连失败时自动启用")
    p.add_argument("--no-proxy", action="store_true",
                   help="禁止使用代理，仅直连 api.github.com（国内网络下可能失败）")
    return p.parse_args()


def main():
    args = parse_args()
    allow_proxy = not args.no_proxy

    log("=" * 60)
    log("Pydantic 数据采集开始")
    log("=" * 60)

    log("---- 1. 准备本地 git 仓库（commit 数据源）----")
    ensure_repo()

    log("---- 2. 提取提交记录 ----")
    raw_commits = collect_commits()
    commits = prefilter_commits(raw_commits)
    write_csv(COMMIT_CSV, COMMIT_FIELDS, commits)

    log("---- 3. 拉取 issue（默认直连，失败回退代理）----")
    try:
        raw_issues = collect_issues(allow_proxy=allow_proxy, proxy_host=args.proxy_host)
    except Exception as e:
        log(f"  !! issue 采集失败：{e}")
        if allow_proxy:
            log("  提示：可设置环境变量 GH_PROXY_HOST 或 --proxy-host 指向其它代理，")
            log("        或在能直连 GitHub API 的环境重跑本脚本。")
        else:
            log("  提示：当前禁止代理（--no-proxy）。若国内网络下直连失败，")
            log("        去掉 --no-proxy 或设置 GH_PROXY_HOST 以启用代理回退。")
        raw_issues = []
    issues = prefilter_issues(raw_issues)
    write_csv(ISSUE_CSV, ISSUE_FIELDS, issues)

    log("=" * 60)
    log("采集完成，统计信息：")
    log(f"  提交记录：{len(commits)} 条，时间范围 {range_of(commits, 'committed_date')}")
    log(f"  Issue   ：{len(issues)} 条，时间范围 {range_of(issues, 'created_at')}")
    log(f"  提交 CSV：{COMMIT_CSV.relative_to(PROJECT_ROOT)}")
    log(f"  Issue CSV：{ISSUE_CSV.relative_to(PROJECT_ROOT)}")
    if USE_PROXY:
        log(f"  issue 通道：代理 {PROXY_HOST}")
    else:
        log("  issue 通道：直连 api.github.com")
    log("=" * 60)
    log("运行步骤记录（供报告引用）：")
    log(f"  1. git clone --filter=blob:none --no-checkout https://github.com/{OWNER}/{REPO}.git .pydantic_repo")
    log(f"  2. python scripts/collect_pydantic_data.py"
        + (f" --proxy-host {args.proxy_host}" if args.proxy_host else "")
        + (" --no-proxy" if args.no_proxy else ""))
    log(f"  3. issue 数据源：{'直连 ' + GITHUB_API_BASE if not USE_PROXY else '代理 https://' + PROXY_HOST}")


if __name__ == "__main__":
    main()
