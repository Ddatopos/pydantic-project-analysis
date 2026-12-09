#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
任务三：基于任务一的 issue 记录 CSV 文件，对 Pydantic 项目的 issue 进行统计分析。

分析维度：
    1. 总体概览（总数、状态分布、关闭率）
    2. 时间趋势（按月统计创建数 / 关闭数）
    3. 功能领域（基于 labels 的分布）
    4. 触发条件 / 类型（基于 labels 与 title 关键词分类）
    5. issue 质量（评论数分布、描述长度、无正文比例）
    6. 处理结果（关闭时长分布、未关闭存活时长）
    7. 活跃作者 Top N
    8. 处理结果原因（state_reason 分布：completed / not_planned / duplicate / reopened）
    9. 里程碑（milestone）分布，反映 issue 在各版本的分布
    10. 年度趋势与关闭率演化
    11. bug V1 vs bug V2 对比，反映版本演进中的缺陷分布变化
    12. 标题高频词 Top 30，刻画用户报告问题的主题分布

输入：
    data/issue.csv
输出：
    results/task3/*.csv
    results/task3/task3_summary.md

用法：
    python scripts/analyze_issue.py
"""

import os
import sys
import re
import csv
import math
import json
from collections import Counter, defaultdict
from datetime import datetime

try:
    import pandas as pd
except ImportError:
    print("缺少 pandas，正在尝试安装...")
    os.system(f"{sys.executable} -m pip install pandas -q")
    import pandas as pd

# ---------------------------------------------------------------------------
# 路径配置
# ---------------------------------------------------------------------------
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_PATH = os.path.join(BASE_DIR, "data", "issue.csv")
OUT_DIR = os.path.join(BASE_DIR, "results", "task3")
os.makedirs(OUT_DIR, exist_ok=True)


# ---------------------------------------------------------------------------
# 字段自适应识别
# ---------------------------------------------------------------------------
def find_field(columns, candidates):
    """在列名中按候选关键词模糊匹配第一个命中的字段。"""
    lower = {c.lower(): c for c in columns}
    for cand in candidates:
        for lc, c in lower.items():
            if cand in lc:
                return c
    return None


def detect_fields(columns):
    """自动识别 issue 表中的关键字段。"""
    return {
        "number": find_field(columns, ["number", "id", "no", "编号"]),
        "title": find_field(columns, ["title", "标题", "subject"]),
        "state": find_field(columns, ["state", "status", "状态"]),
        "created": find_field(columns, ["created", "open_at", "opened", "创建", "提交"]),
        "closed": find_field(columns, ["closed", "close_at", "关闭"]),
        "labels": find_field(columns, ["label", "tag", "标签"]),
        "body": find_field(columns, ["body", "description", "content", "正文", "描述", "detail"]),
        "comments": find_field(columns, ["comment", "评论"]),
        "author": find_field(columns, ["author", "user", "creator", "创建者", "提交者", "login"]),
    }


# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------
def parse_time(value):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    if isinstance(value, datetime):
        # pandas.Timestamp -> 纯 python datetime，避免 Series 被推断为 datetime64 后 None 变 NaT
        try:
            return value.to_pydatetime() if hasattr(value, "to_pydatetime") else value
        except Exception:
            return None
    s = str(value).strip()
    if not s or s.lower() in ("nan", "none", "null", "nat"):
        return None
    for fmt in (
        "%Y-%m-%dT%H:%M:%SZ",
        "%Y-%m-%dT%H:%M:%S%z",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M:%S%z",
        "%Y-%m-%d",
        "%Y/%m/%d",
        "%Y-%m-%dT%H:%M:%S.%fZ",
        "%Y-%m-%dT%H:%M:%S.%f%z",
    ):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    try:
        ts = pd.to_datetime(s)
        if pd.isna(ts):
            return None
        return ts.to_pydatetime()
    except Exception:
        return None


def split_labels(value):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return []
    s = str(value).strip()
    if not s or s.lower() in ("nan", "none", "null", "[]"):
        return []
    # 去除方括号
    s = s.strip("[]").strip()
    # 按分号、逗号、管道符分割
    parts = re.split(r"[;|,]", s)
    return [p.strip().strip("'\"") for p in parts if p.strip()]


def safe_int(value, default=0):
    try:
        if value is None or (isinstance(value, float) and math.isnan(value)):
            return default
        return int(float(str(value).strip()))
    except Exception:
        return default


def text_len(value):
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return 0
    s = str(value).strip()
    if s.lower() in ("nan", "none", "null"):
        return 0
    return len(s)


# ---------------------------------------------------------------------------
# 类型关键词分类（触发条件 / 功能领域）
# ---------------------------------------------------------------------------
TYPE_KEYWORDS = {
    "bug": ["bug", "错误", "异常", "崩溃", "crash", "fail", "broken", "报错"],
    "feature": ["feature", "request", "新功能", "需求", "enhancement", "support", "add"],
    "question": ["question", "help", "how", "提问", "咨询", "usage", "usage"],
    "docs": ["doc", "文档", "readme", "example", "示例", "tutorial"],
    "performance": ["performance", "slow", "性能", "优化", "speed", "memory", "leak"],
    "security": ["security", "安全", "vulner", "cve", "injection"],
    "compatibility": ["compat", "兼容", "version", "upgrade", "deprecat", "migration"],
    "test": ["test", "测试", "pytest", "coverage"],
    "refactor": ["refactor", "重构", "clean", "cleanup"],
}


def classify_type(title, labels):
    text = (str(title or "") + " " + " ".join(labels)).lower()
    for typ, kws in TYPE_KEYWORDS.items():
        if any(kw in text for kw in kws):
            return typ
    return "other"


# ---------------------------------------------------------------------------
# 主分析流程
# ---------------------------------------------------------------------------
def main():
    if not os.path.exists(DATA_PATH):
        print(f"[错误] 找不到数据文件: {DATA_PATH}")
        print("请将任务一的 issue.csv 放到 data/ 目录下后重试。")
        sys.exit(1)

    # 读取 CSV
    df = pd.read_csv(DATA_PATH, encoding="utf-8-sig", low_memory=False)
    print(f"[信息] 原始记录 {len(df)} 条，字段: {list(df.columns)}")

    # 过滤掉 PR（任务一要求 issue 排除 PR）
    pr_col = find_field(df.columns, ["is_pr", "pr"])
    if pr_col:
        before = len(df)
        df = df[~df[pr_col].astype(str).str.strip().str.lower().isin(["true", "1", "yes", "y"])]
        print(f"[信息] 过滤 PR 后剩余 {len(df)} 条 issue（剔除 {before - len(df)} 条 PR）")

    fields = detect_fields(df.columns)
    print(f"[信息] 识别字段映射: {fields}")

    # ---- 1. 总体概览 + 状态分布 ----
    state_col = fields["state"]
    if state_col:
        states = df[state_col].astype(str).str.lower().str.strip()
    else:
        states = pd.Series(["unknown"] * len(df))

    state_counter = Counter(states)
    total = len(df)
    open_n = state_counter.get("open", 0)
    closed_n = state_counter.get("closed", 0)
    close_rate = closed_n / total if total else 0

    state_dist = pd.DataFrame(
        [{"state": k, "count": v, "ratio": round(v / total, 4)} for k, v in state_counter.most_common()]
    )
    state_dist.to_csv(os.path.join(OUT_DIR, "issue_state_distribution.csv"), index=False, encoding="utf-8-sig")

    # ---- 2. 时间趋势（按月） ----
    created_col = fields["created"]
    closed_col = fields["closed"]

    created_times = df[created_col].map(parse_time) if created_col else pd.Series([None] * total)
    closed_times = df[closed_col].map(parse_time) if closed_col else pd.Series([None] * total)

    # 统一去掉时区，避免 tz-aware 与 tz-naive 混用报错
    def _naive(t):
        if t is not None and not pd.isna(t) and getattr(t, "tzinfo", None) is not None:
            return t.replace(tzinfo=None)
        return t

    created_times = created_times.map(_naive)
    closed_times = closed_times.map(_naive)

    trend = defaultdict(lambda: {"created": 0, "closed": 0})
    for t in created_times:
        if t is not None and not pd.isna(t):
            trend[t.strftime("%Y-%m")]["created"] += 1
    for t in closed_times:
        if t is not None and not pd.isna(t):
            trend[t.strftime("%Y-%m")]["closed"] += 1
    trend_rows = [
        {"month": m, "created": v["created"], "closed": v["closed"], "net_open": v["created"] - v["closed"]}
        for m, v in sorted(trend.items())
    ]
    pd.DataFrame(trend_rows).to_csv(
        os.path.join(OUT_DIR, "issue_trend_monthly.csv"), index=False, encoding="utf-8-sig"
    )

    # ---- 3. 功能领域（labels 分布） ----
    labels_col = fields["labels"]
    label_counter = Counter()
    if labels_col:
        for v in df[labels_col]:
            for lab in split_labels(v):
                if lab:
                    label_counter[lab] += 1
    label_rows = [
        {"label": k, "count": v, "ratio": round(v / total, 4)}
        for k, v in label_counter.most_common()
    ]
    pd.DataFrame(label_rows).to_csv(
        os.path.join(OUT_DIR, "issue_labels_distribution.csv"), index=False, encoding="utf-8-sig"
    )

    # ---- 4. 触发条件 / 类型分布 ----
    title_col = fields["title"]
    type_counter = Counter()
    for i in range(total):
        title = df[title_col].iloc[i] if title_col else ""
        labels = split_labels(df[labels_col].iloc[i]) if labels_col else []
        type_counter[classify_type(title, labels)] += 1
    type_rows = [
        {"type": k, "count": v, "ratio": round(v / total, 4)}
        for k, v in type_counter.most_common()
    ]
    pd.DataFrame(type_rows).to_csv(
        os.path.join(OUT_DIR, "issue_type_distribution.csv"), index=False, encoding="utf-8-sig"
    )

    # ---- 5. issue 质量 ----
    comments_col = fields["comments"]
    body_col = fields["body"]

    comment_vals = [safe_int(df[comments_col].iloc[i]) for i in range(total)] if comments_col else [0] * total
    body_lens = [text_len(df[body_col].iloc[i]) for i in range(total)] if body_col else [0] * total
    no_body_count = sum(1 for L in body_lens if L == 0)

    def quantile(data, q):
        if not data:
            return 0
        s = sorted(data)
        idx = int(q * (len(s) - 1))
        return s[idx]

    quality_rows = [
        {"metric": "总 issue 数", "value": total},
        {"metric": "有正文 issue 数", "value": total - no_body_count},
        {"metric": "无正文 issue 数", "value": no_body_count},
        {"metric": "无正文比例", "value": round(no_body_count / total, 4) if total else 0},
        {"metric": "评论数-均值", "value": round(sum(comment_vals) / total, 2) if total else 0},
        {"metric": "评论数-中位数", "value": quantile(comment_vals, 0.5)},
        {"metric": "评论数-P90", "value": quantile(comment_vals, 0.9)},
        {"metric": "评论数-最大值", "value": max(comment_vals) if comment_vals else 0},
        {"metric": "描述长度-均值", "value": round(sum(body_lens) / total, 2) if total else 0},
        {"metric": "描述长度-中位数", "value": quantile(body_lens, 0.5)},
        {"metric": "描述长度-P90", "value": quantile(body_lens, 0.9)},
        {"metric": "描述长度-最大值", "value": max(body_lens) if body_lens else 0},
    ]
    pd.DataFrame(quality_rows).to_csv(
        os.path.join(OUT_DIR, "issue_quality_stats.csv"), index=False, encoding="utf-8-sig"
    )

    # ---- 6. 处理结果：关闭时长分布 ----
    close_durations = []  # 天
    open_ages = []
    now = datetime.now()
    for i in range(total):
        ct = created_times.iloc[i]
        cl = closed_times.iloc[i]
        st = states.iloc[i]
        if ct is not None and not pd.isna(ct) and cl is not None and not pd.isna(cl) and str(st) == "closed":
            delta = (cl - ct).total_seconds() / 86400.0
            if delta >= 0:
                close_durations.append(delta)
        if ct is not None and not pd.isna(ct) and str(st) == "open":
            age = (now - ct).total_seconds() / 86400.0
            if age >= 0:
                open_ages.append(age)

    def stats_of(data):
        if not data:
            return {"count": 0, "mean": 0, "median": 0, "p90": 0, "min": 0, "max": 0}
        return {
            "count": len(data),
            "mean": round(sum(data) / len(data), 2),
            "median": round(quantile(data, 0.5), 2),
            "p90": round(quantile(data, 0.9), 2),
            "min": round(min(data), 2),
            "max": round(max(data), 2),
        }

    duration_rows = [
        {"category": "已关闭 issue 关闭时长(天)", **stats_of(close_durations)},
        {"category": "未关闭 issue 存活时长(天)", **stats_of(open_ages)},
    ]
    pd.DataFrame(duration_rows).to_csv(
        os.path.join(OUT_DIR, "issue_close_duration.csv"), index=False, encoding="utf-8-sig"
    )

    # ---- 7. 活跃作者 Top N ----
    author_col = fields["author"]
    author_counter = Counter()
    if author_col:
        for v in df[author_col]:
            if v is None or (isinstance(v, float) and math.isnan(v)):
                continue
            name = str(v).strip()
            if name and name.lower() not in ("nan", "none", "null"):
                author_counter[name] += 1
    author_rows = [
        {"author": k, "count": v, "ratio": round(v / total, 4)}
        for k, v in author_counter.most_common(20)
    ]
    pd.DataFrame(author_rows).to_csv(
        os.path.join(OUT_DIR, "issue_author_top.csv"), index=False, encoding="utf-8-sig"
    )

    # ---- 8. 处理结果原因（state_reason）分布 ----
    reason_col = find_field(df.columns, ["state_reason", "reason"])
    reason_counter = Counter()
    if reason_col:
        for v in df[reason_col]:
            if v is None or (isinstance(v, float) and math.isnan(v)):
                reason_counter["(空)"] += 1
            else:
                s = str(v).strip()
                reason_counter[s if s else "(空)"] += 1
    else:
        reason_counter["(无字段)"] = total
    reason_rows = [
        {"reason": k, "count": v, "ratio": round(v / total, 4)}
        for k, v in reason_counter.most_common()
    ]
    pd.DataFrame(reason_rows).to_csv(
        os.path.join(OUT_DIR, "issue_state_reason_distribution.csv"), index=False, encoding="utf-8-sig"
    )

    # ---- 9. 里程碑（milestone）分布 ----
    milestone_col = find_field(df.columns, ["milestone"])
    milestone_counter = Counter()
    if milestone_col:
        for v in df[milestone_col]:
            if v is None or (isinstance(v, float) and math.isnan(v)):
                milestone_counter["(无里程碑)"] += 1
            else:
                s = str(v).strip()
                milestone_counter[s if s else "(无里程碑)"] += 1
    else:
        milestone_counter["(无字段)"] = total
    milestone_rows = [
        {"milestone": k, "count": v, "ratio": round(v / total, 4)}
        for k, v in milestone_counter.most_common()
    ]
    pd.DataFrame(milestone_rows).to_csv(
        os.path.join(OUT_DIR, "issue_milestone_distribution.csv"), index=False, encoding="utf-8-sig"
    )

    # ---- 10. 年度趋势 + 关闭率演化 ----
    yearly = defaultdict(lambda: {"created": 0, "closed": 0})
    for t in created_times:
        if t is not None and not pd.isna(t):
            yearly[t.strftime("%Y")]["created"] += 1
    for t in closed_times:
        if t is not None and not pd.isna(t):
            yearly[t.strftime("%Y")]["closed"] += 1
    yearly_rows = []
    for y in sorted(yearly):
        c = yearly[y]["created"]
        cl = yearly[y]["closed"]
        yearly_rows.append(
            {"year": y, "created": c, "closed": cl, "close_rate": round(cl / c, 4) if c else 0}
        )
    pd.DataFrame(yearly_rows).to_csv(
        os.path.join(OUT_DIR, "issue_trend_yearly.csv"), index=False, encoding="utf-8-sig"
    )

    # ---- 11. bug V1 vs V2 对比（基于 labels） ----
    v1_count = v2_count = 0
    if labels_col:
        for v in df[labels_col]:
            labs = [x.lower() for x in split_labels(v)]
            if "bug v1" in labs:
                v1_count += 1
            if "bug v2" in labs:
                v2_count += 1
    version_rows = [
        {"version": "bug V1", "count": v1_count, "ratio": round(v1_count / total, 4)},
        {"version": "bug V2", "count": v2_count, "ratio": round(v2_count / total, 4)},
    ]
    pd.DataFrame(version_rows).to_csv(
        os.path.join(OUT_DIR, "issue_version_bug_compare.csv"), index=False, encoding="utf-8-sig"
    )

    # ---- 12. 标题高频词 Top 30（用户报告问题主题分布） ----
    STOP = set(
        "the a an of for to in on is and with that this it from by as be or are not if you your we can i "
        "issue pydantic model field type data when using use how does dont don't im i'm my me our us was were "
        "would could should will has have had do does did".split()
    )
    word_counter = Counter()
    if title_col:
        for v in df[title_col]:
            if v is None or (isinstance(v, float) and math.isnan(v)):
                continue
            for w in re.findall(r"[a-z][a-z0-9_-]{2,}", str(v).lower()):
                if w in STOP:
                    continue
                word_counter[w] += 1
    word_rows = [{"word": k, "count": v} for k, v in word_counter.most_common(30)]
    pd.DataFrame(word_rows).to_csv(
        os.path.join(OUT_DIR, "issue_title_top_words.csv"), index=False, encoding="utf-8-sig"
    )

    # ---- 13. 汇总 Markdown ----
    summary = []
    summary.append("# 任务三：Pydantic Issue 统计分析结果\n")
    summary.append(f"- 数据来源：`data/issue.csv`")
    summary.append(f"- 分析时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    summary.append(f"- Issue 总数：**{total}**\n")

    summary.append("## 1. 状态分布\n")
    summary.append("| 状态 | 数量 | 占比 |")
    summary.append("|------|------|------|")
    for r in state_dist.itertuples():
        summary.append(f"| {r.state} | {r.count} | {r.ratio} |")
    summary.append(f"\n- 关闭率：**{round(close_rate, 4)}**\n")

    summary.append("## 2. 时间趋势（按月）\n")
    summary.append("| 月份 | 新增 | 关闭 | 净增未关闭 |")
    summary.append("|------|------|------|-----------|")
    for r in trend_rows:
        summary.append(f"| {r['month']} | {r['created']} | {r['closed']} | {r['net_open']} |")
    summary.append("")

    summary.append("## 3. 功能领域（Labels 分布 Top 20）\n")
    summary.append("| Label | 数量 | 占比 |")
    summary.append("|-------|------|------|")
    for r in label_rows[:20]:
        summary.append(f"| {r['label']} | {r['count']} | {r['ratio']} |")
    summary.append("")

    summary.append("## 4. 触发条件 / 类型分布\n")
    summary.append("| 类型 | 数量 | 占比 |")
    summary.append("|------|------|------|")
    for r in type_rows:
        summary.append(f"| {r['type']} | {r['count']} | {r['ratio']} |")
    summary.append("")

    summary.append("## 5. Issue 质量\n")
    summary.append("| 指标 | 值 |")
    summary.append("|------|------|")
    for r in quality_rows:
        summary.append(f"| {r['metric']} | {r['value']} |")
    summary.append("")

    summary.append("## 6. 处理结果（关闭 / 存活时长，单位：天）\n")
    summary.append("| 类别 | 数量 | 均值 | 中位数 | P90 | 最小 | 最大 |")
    summary.append("|------|------|------|--------|-----|------|------|")
    for r in duration_rows:
        summary.append(
            f"| {r['category']} | {r['count']} | {r['mean']} | {r['median']} | {r['p90']} | {r['min']} | {r['max']} |"
        )
    summary.append("")

    summary.append("## 7. 活跃作者 Top 20\n")
    summary.append("| 作者 | 提交 issue 数 | 占比 |")
    summary.append("|------|-------------|------|")
    for r in author_rows:
        summary.append(f"| {r['author']} | {r['count']} | {r['ratio']} |")
    summary.append("")

    summary.append("## 8. 处理结果原因（state_reason）分布\n")
    summary.append("| 原因 | 数量 | 占比 |")
    summary.append("|------|------|------|")
    for r in reason_rows:
        summary.append(f"| {r['reason']} | {r['count']} | {r['ratio']} |")
    summary.append("")

    summary.append("## 9. 里程碑（Milestone）分布\n")
    summary.append("| Milestone | 数量 | 占比 |")
    summary.append("|-----------|------|------|")
    for r in milestone_rows[:20]:
        summary.append(f"| {r['milestone']} | {r['count']} | {r['ratio']} |")
    summary.append("")

    summary.append("## 10. 年度趋势与关闭率演化\n")
    summary.append("| 年份 | 新增 | 关闭 | 当年关闭率 |")
    summary.append("|------|------|------|-----------|")
    for r in yearly_rows:
        summary.append(f"| {r['year']} | {r['created']} | {r['closed']} | {r['close_rate']} |")
    summary.append("")

    summary.append("## 11. bug V1 vs bug V2 对比\n")
    summary.append("| 版本 | bug 数量 | 占比 |")
    summary.append("|------|---------|------|")
    for r in version_rows:
        summary.append(f"| {r['version']} | {r['count']} | {r['ratio']} |")
    summary.append("")

    summary.append("## 12. 标题高频词 Top 30（用户报告问题主题）\n")
    summary.append("| 关键词 | 出现次数 |")
    summary.append("|--------|---------|")
    for r in word_rows:
        summary.append(f"| {r['word']} | {r['count']} |")
    summary.append("")

    summary_path = os.path.join(OUT_DIR, "task3_summary.md")
    with open(summary_path, "w", encoding="utf-8") as fp:
        fp.write("\n".join(summary))

    # 追加输出文件清单（此时 summary.md 自身已存在，可一并列出）
    with open(summary_path, "a", encoding="utf-8") as fp:
        fp.write("\n## 输出文件清单\n")
        for f in sorted(os.listdir(OUT_DIR)):
            fp.write(f"- `results/task3/{f}`\n")

    print(f"[完成] 分析结果已输出到: {OUT_DIR}")
    for f in sorted(os.listdir(OUT_DIR)):
        print(f"  - {f}")


if __name__ == "__main__":
    main()
