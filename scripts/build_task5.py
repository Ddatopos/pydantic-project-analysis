"""Build task 5 with matplotlib and markdown-it-py.

Install dependencies with: python -m pip install matplotlib markdown-it-py
"""

import csv
import json
import posixpath
from datetime import date, timedelta
from os.path import relpath
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from markdown_it import MarkdownIt
from matplotlib import font_manager
from matplotlib.ticker import FuncFormatter, MaxNLocator


RESULTS = Path(__file__).resolve().parents[1] / "results"
OUTPUT = RESULTS / "task5"
INK = "#182e28"
MUTED = "#4d645a"
GRID = "#dce6e0"
GREEN = "#14765e"
BLUE = "#456f8d"
RUST = "#a75530"
SOFT_GREEN = "#a9cec1"

COMMIT_LABELS = {
    "unclassified": ("未匹配", "Unclassified"),
    "deployment": ("部署", "Deployment"),
    "fix": ("修复", "Fix"),
    "feature": ("功能", "Feature"),
    "dependencies": ("依赖更新", "Dependencies"),
    "merge": ("合并", "Merge"),
    "tests": ("测试", "Tests"),
    "documentation": ("文档", "Documentation"),
    "maintenance": ("维护", "Maintenance"),
    "refactor": ("重构", "Refactor"),
}
ISSUE_LABELS = {
    "bug": ("缺陷", "Bug"),
    "feature": ("功能请求", "Feature"),
    "other": ("其他", "Other"),
    "question": ("提问", "Question"),
    "docs": ("文档", "Documentation"),
    "performance": ("性能", "Performance"),
    "compatibility": ("兼容性", "Compatibility"),
    "test": ("测试", "Test"),
    "refactor": ("重构", "Refactor"),
    "security": ("安全", "Security"),
}

FONT_PREFERENCES = (
    "DengXian",
    "Microsoft YaHei",
    "Noto Sans CJK SC",
    "PingFang SC",
    "Source Han Sans SC",
    "SimHei",
    "Noto Sans SC",
)
AVAILABLE_FONTS = {font.name for font in font_manager.fontManager.ttflist}
CJK_FONT = next((font for font in FONT_PREFERENCES if font in AVAILABLE_FONTS), None)


def label(chinese, english):
    return chinese if CJK_FONT else english


def read_rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def read_monthly(path, *columns):
    rows = sorted(read_rows(path), key=lambda row: row["month"])
    months = [date.fromisoformat(f'{row["month"]}-01') for row in rows]
    if not months or len(months) != len(set(months)):
        raise ValueError(f"月度数据为空或月份重复：{path}")
    return months, {column: [int(row[column]) for row in rows] for column in columns}


def read_counts(path, category, count):
    return {row[category]: int(row[count]) for row in read_rows(path)}


def read_test_run(directory):
    report = read_json(directory / "test_results.json")
    coverage = read_json(directory / "coverage.json")["totals"]
    outcomes = report["outcomes"]
    if sum(outcomes.values()) != report["collected"]:
        raise ValueError(f"测试结果合计与收集数不一致：{directory}")
    return {
        "collected": report["collected"],
        "max_examples": report["max_examples_per_property"],
        "passed": outcomes["passed"],
        "xfailed": outcomes["xfailed"],
        "failed": outcomes["failed"],
        "xpassed": outcomes["xpassed"],
        "skipped": outcomes["skipped"],
        "coverage": coverage["covered_lines"] / coverage["num_statements"],
        "pydantic": report["packages"]["pydantic"],
        "accepted": report["observations"].get("accepted", 0),
        "expected_rejection": report["observations"].get("expected_rejection", 0),
    }


def save_chart(figure, path):
    figure.savefig(path, dpi=180, facecolor="white")
    plt.close(figure)


def trend_chart(path, months, series):
    figure, axis = plt.subplots(figsize=(7, 3.1))
    figure.subplots_adjust(left=0.095, right=0.975, top=0.79, bottom=0.19)
    for values, name, color, style in series:
        axis.plot(months, values, label=name, color=color, linestyle=style, linewidth=2.3)
    axis.set_xlim(months[0] - timedelta(days=5), months[-1] + timedelta(days=5))
    axis.set_ylim(bottom=0)
    axis.tick_params(axis="x", pad=9)
    axis.legend(loc="lower left", bbox_to_anchor=(0, 1.015), frameon=False, ncol=2)
    if (months[-1] - months[0]).days >= 730:
        axis.xaxis.set_major_locator(mdates.YearLocator())
        axis.xaxis.set_major_formatter(mdates.DateFormatter("%Y"))
    else:
        axis.xaxis.set_major_locator(mdates.AutoDateLocator(minticks=3, maxticks=5))
        axis.xaxis.set_major_formatter(mdates.DateFormatter("%Y-%m"))
    axis.yaxis.set_major_locator(MaxNLocator(nbins=4, integer=True))
    axis.grid(axis="y")
    save_chart(figure, path)


def category_chart(path, counts, labels, highlighted, color):
    top_categories = sorted(counts, key=counts.get, reverse=True)[:6]
    values = [counts[category] for category in top_categories]
    names = [label(*labels.get(category, (category, category))) for category in top_categories]
    colors = [color if category == highlighted else SOFT_GREEN for category in top_categories]
    figure, axis = plt.subplots(figsize=(4.45, 3.1))
    figure.subplots_adjust(left=0.30, right=0.97, top=0.95, bottom=0.07)
    bars = axis.barh(names, values, color=colors, height=0.65)
    axis.invert_yaxis()
    axis.set_xlim(0, max(values) * 1.24)
    axis.set_xticks([])
    axis.bar_label(bars, labels=[f"{count:,}" for count in values], padding=5, color=INK)
    save_chart(figure, path)


def test_chart(path, standard, stress):
    figure, axis = plt.subplots(figsize=(7, 3.2))
    figure.subplots_adjust(left=0.19 if CJK_FONT else 0.24, right=0.975, top=0.78, bottom=0.17)
    keys = ("accepted", "expected_rejection")
    for offset, run, name, color in (
        (-0.19, standard, label("标准轮", "Standard"), BLUE),
        (0.19, stress, label("加强轮", "Stress"), GREEN),
    ):
        values = [run[key] for key in keys]
        bars = axis.barh([offset, 1 + offset], values, height=0.32, color=color, label=name)
        axis.bar_label(bars, labels=[f"{count:,}" for count in values], padding=5, color=INK)
    axis.set_yticks([0, 1], [label("接受检查", "Accepted"), label("预期拒绝", "Expected rejection")])
    axis.invert_yaxis()
    largest = max(run[key] for run in (standard, stress) for key in keys)
    axis.set_xlim(0, max(largest, 1) * 1.20)
    axis.xaxis.set_major_locator(MaxNLocator(nbins=4, integer=True))
    axis.xaxis.set_major_formatter(FuncFormatter(lambda number, _: f"{number:,.0f}"))
    axis.legend(loc="lower left", bbox_to_anchor=(0, 1.015), frameon=False, ncol=2)
    axis.grid(axis="x")
    save_chart(figure, path)


def write_report(path, source, title, section):
    parser = MarkdownIt("commonmark", {"html": False}).enable("table")
    environment = {}
    tokens = parser.parse(source.read_text(encoding="utf-8-sig"), environment)
    source_directory = Path(relpath(source.parent, OUTPUT)).as_posix()
    attributes = {"link_open": "href", "image": "src"}
    for block in tokens:
        for token in block.children or ():
            attribute = attributes.get(token.type)
            if attribute is None:
                continue
            location = urlsplit(token.attrGet(attribute) or "")
            if location.scheme or location.netloc or not location.path or location.path.startswith("/"):
                continue
            relative_path = posixpath.normpath(posixpath.join(source_directory, location.path))
            token.attrSet(attribute, location._replace(path=relative_path).geturl())

    content = parser.renderer.render(tokens, parser.options, environment)
    content = content.replace("<table>\n", '<div class="table-scroll">\n<table>\n')
    content = content.replace("</table>\n", "</table>\n</div>\n")
    document = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{title}</title>
  <style>
    :root {{
      color-scheme: light;
      color: #182e28;
      background: #f3f6f2;
      font: 1rem/1.65 "DengXian", "PingFang SC", "WenQuanYi Micro Hei", system-ui, sans-serif;
    }}
    body {{ margin: 0; }}
    .wrap {{ width: min(960px, calc(100% - 32px)); margin-inline: auto; }}
    nav {{ padding-block: 18px; }}
    a {{ color: #125f4d; text-underline-offset: .22em; }}
    a:focus-visible {{ outline: 2px solid #125f4d; outline-offset: 3px; }}
    article {{
      margin-bottom: 36px;
      padding: clamp(16px, 4vw, 40px);
      border: 1px solid #d7e2db;
      border-radius: 14px;
      background: #fff;
      overflow-wrap: anywhere;
    }}
    h1, h2 {{
      font-family: "Noto Serif SC", "Source Han Serif SC", "Songti SC", SimSun, serif;
      line-height: 1.35;
    }}
    h1 {{ margin: 0 0 .65em; color: #125f4d; font-size: clamp(1.6rem, 4vw, 2.45rem); }}
    h2 {{ margin: 1.6em 0 .55em; font-size: 1.3rem; }}
    h3 {{ margin: 1.15em 0 .4em; font-size: 1.1rem; }}
    p {{ margin-block: .7em; }}
    code {{ padding: .1em .28em; border-radius: 4px; background: #edf3ef; font-size: .9em; }}
    pre {{ overflow-x: auto; padding: .8em 1em; background: #edf3ef; border-radius: 8px; }}
    pre code {{ padding: 0; }}
    .table-scroll {{
      overflow-x: auto;
      margin-block: .75em 1.3em;
      border: 1px solid #d7e2db;
      border-radius: 8px;
    }}
    table {{ width: 100%; border-collapse: collapse; font-size: .94rem; }}
    th, td {{ padding: .5em .7em; text-align: left; vertical-align: top; border-bottom: 1px solid #e5ece7; }}
    th {{ background: #eaf2ed; }}
    tbody tr:nth-child(even) {{ background: #f7faf8; }}
    tbody tr:last-child td {{ border-bottom: 0; }}
  </style>
</head>
<body>
  <nav class="wrap" aria-label="报告导航">
    <a href="../../scripts/task5_report.html#{section}">← 返回汇总页</a>
  </nav>
  <main class="wrap">
    <article>
{content.rstrip()}
    </article>
  </main>
</body>
</html>
"""
    path.write_text(document, encoding="utf-8")


def main():
    plt.switch_backend("Agg")
    plt.rcParams.update({
        "font.family": CJK_FONT or "DejaVu Sans",
        "font.size": 13,
        "text.color": INK,
        "xtick.color": MUTED,
        "ytick.color": MUTED,
        "xtick.major.size": 0,
        "ytick.major.size": 0,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.spines.bottom": False,
        "axes.spines.left": False,
        "axes.axisbelow": True,
        "grid.color": GRID,
    })

    commit_months, commits = read_monthly(
        RESULTS / "task2/monthly_activity.csv", "total", "human_without_deployments"
    )
    commit_categories = read_counts(RESULTS / "task2/message_categories.csv", "category", "commits")
    commit_total = sum(commits["total"])
    if not commit_total or commit_total != sum(commit_categories.values()):
        raise ValueError("提交分类合计与月度提交数不一致")

    issue_months, issues = read_monthly(RESULTS / "task3/issue_trend_monthly.csv", "created", "closed")
    issue_types = read_counts(RESULTS / "task3/issue_type_distribution.csv", "type", "count")
    issue_states = read_counts(RESULTS / "task3/issue_state_distribution.csv", "state", "count")
    issue_total = sum(issue_states.values())
    if not issue_total or issue_total != sum(issues["created"]) or issue_total != sum(issue_types.values()):
        raise ValueError("Issue 状态、类型和月度新增的合计不一致")
    closed_duration = next(
        row for row in read_rows(RESULTS / "task3/issue_close_duration.csv")
        if row["category"] == "已关闭 issue 关闭时长(天)"
    )
    if int(closed_duration["count"]) != issue_states["closed"]:
        raise ValueError("关闭时长样本数与已关闭 Issue 数不一致")

    task4 = RESULTS / "task4"
    standard = read_test_run(task4)
    stress = read_test_run(task4 / "stress")
    adequacy = read_json(task4 / "stress/adequacy_results.json")
    faults = read_json(task4 / "stress/fault_results.json")
    historical = adequacy["historical_cases"]
    matrix = adequacy["interaction_matrix"]
    stateful = adequacy["stateful_rule_counts"]
    known_issue = read_json(task4 / "stress/known_issue_probe.json")

    fix = commit_categories.get("fix", 0)
    commit_peak = commits["total"].index(max(commits["total"]))
    issue_peak = issues["created"].index(max(issues["created"]))
    dashboard = {
        "period": {
            "first": min(commit_months[0], issue_months[0]).strftime("%Y.%m"),
            "last": max(commit_months[-1], issue_months[-1]).strftime("%Y.%m"),
        },
        "commits": {
            "total": commit_total,
            "fix": fix,
            "fix_share": fix / commit_total,
            "peak": commits["total"][commit_peak],
            "peak_month": commit_months[commit_peak].strftime("%Y-%m"),
        },
        "issues": {
            "total": issue_total,
            "closed": issue_states["closed"],
            "open": issue_states["open"],
            "closed_rate": issue_states["closed"] / issue_total,
            "median_days": float(closed_duration["median"]),
            "peak": issues["created"][issue_peak],
            "peak_month": issue_months[issue_peak].strftime("%Y-%m"),
        },
        "tests": {
            "standard": standard,
            "stress": stress,
            "historical": {"satisfied": sum(case["satisfied"] for case in historical), "total": len(historical)},
            "matrix": {"passed": sum(row["passed_cells"] for row in matrix), "total": sum(row["expected_cells"] for row in matrix)},
            "stateful": {"reached": sum(count > 0 for count in stateful.values()), "total": len(stateful)},
            "faults": {"detected": faults["detected"], "total": faults["faults"]},
            "known_issue": str(known_issue["issue"]),
        },
    }

    with TemporaryDirectory(prefix=".task5-", dir=RESULTS) as temporary:
        staging = Path(temporary)
        trend_chart(staging / "commit_activity.png", commit_months, (
            (commits["total"], label("全部提交", "All commits"), GREEN, "-"),
            (commits["human_without_deployments"], label("剔除机器人与部署", "Without bots or deployments"), BLUE, "--"),
        ))
        category_chart(staging / "commit_categories.png", commit_categories, COMMIT_LABELS, "fix", GREEN)
        trend_chart(staging / "issue_activity.png", issue_months, (
            (issues["created"], label("新增 Issue", "Opened"), RUST, "-"),
            (issues["closed"], label("关闭 Issue", "Closed"), GREEN, "--"),
        ))
        category_chart(staging / "issue_types.png", issue_types, ISSUE_LABELS, "bug", RUST)
        test_chart(staging / "test_checks.png", standard, stress)
        write_report(
            staging / "commit_report.html",
            RESULTS / "task2/汇总报告.md",
            "任务二 · 提交统计报告",
            "commits",
        )
        write_report(
            staging / "issue_report.html",
            RESULTS / "task3/task3_summary.md",
            "任务三 · Issue 分析报告",
            "issues",
        )
        write_report(
            staging / "test_report.html",
            task4 / "测试报告.md",
            "任务四 · 自动化测试报告",
            "tests",
        )

        write_report(
            staging / "project_guide.html",
            RESULTS.parent / "README.md",
            "项目与复现说明",
            "top",
        )

        summary = "window.task5Report = " + json.dumps(dashboard, ensure_ascii=False, indent=2) + ";\n"
        (staging / "report_data.js").write_text(summary, encoding="utf-8")

        OUTPUT.mkdir(exist_ok=True)
        for artifact in [*staging.glob("*.png"), *staging.glob("*.html")]:
            artifact.replace(OUTPUT / artifact.name)
        (staging / "report_data.js").replace(OUTPUT / "report_data.js")

    print(f"已生成 5 张图表、3 份 HTML 报告、项目与复现说明和页面数据：{OUTPUT}")
    print(f"在浏览器打开：{RESULTS.parent / 'scripts/task5_report.html'}")


if __name__ == "__main__":
    main()
