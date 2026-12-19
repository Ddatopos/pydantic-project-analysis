# Pydantic 提交历史、Issue 与自动化测试分析

本项目分析 [Pydantic](https://github.com/pydantic/pydantic) 的提交活动和公开 Issue，从历史记录中选取校验边界、判别联合与嵌套模型、JSON 与别名序列化三个方向，用 Hypothesis 生成输入并通过 pytest 验证。

**查看结果**　下载或解压完整仓库后，用浏览器打开 [汇总首页](scripts/task5_report.html)。保留 `scripts/` 和 `results/` 的相对位置即可离线浏览，无需安装 Python。

| 任务 | 代码与说明 | 结果 |
| --- | --- | --- |
| 一 · 数据采集与预处理 | [采集脚本](scripts/collect_pydantic_data.py) · [字段说明](data/README.md) | [提交记录](data/commit.csv) · [Issue 记录](data/issue.csv) |
| 二 · 提交统计 | [分析脚本](scripts/analyze_commits.py) | [统计表](results/task2/) · [提交报告](results/task5/commit_report.html) |
| 三 · Issue 分析 | [分析脚本](scripts/analyze_issue.py) | [统计表](results/task3/) · [Issue 报告](results/task5/issue_report.html) |
| 四 · 自动化输入测试 | [测试代码](tests/) · [复现说明](tests/README.md) | [实验记录](results/task4/) · [测试报告](results/task5/test_report.html) |
| 五 · 汇总与可视化 | [绘图和报告脚本](scripts/build_task5.py) | [汇总首页](scripts/task5_report.html) · [图表与页面数据](results/task5/) |

## 数据范围与主要结果

仓库中的数据采集于 **2026 年 12 月 8 日**，起始日期为 2023 年 1 月 1 日。日期按 UTC 统计，2026 年 12 月只覆盖月初。

| 数据 | 当前快照 | 统计口径 |
| --- | --- | --- |
| 提交 | 7,601 条，最新一条为 2026-12-08 | 通过 `git log --all` 汇总本地仓库各引用可达的提交，按哈希去重 |
| Issue | 3,757 条，最新创建于 2026-12-07 | 按创建时间筛选公开 Issue，排除 PR，按编号去重 |
| 自动化测试 | 标准轮和加强轮各 95 项，均为 94 项通过、1 项预期失败 | 使用 CPython 3.11.4 和 Pydantic 2.13.4，预期失败对应已有报告 [#12884](https://github.com/pydantic/pydantic/issues/12884) |

- **提交分析**按时间、作者和标题分类。912 条标题命中 `fix` 规则，约占 12.0%。当前数据的 `change_stats_available=no`，增删行数和变更文件数均为占位值，无法据此判断变更规模或模块缺陷率。
- **Issue 分析**覆盖状态、标签、类型、报告质量和关闭耗时。采集时已关闭 3,212 条，仍开放 545 条。年度表中的 `close_rate` 用当年关闭数除以当年新增数，分子可能包含往年创建的 Issue。
- **自动化测试**包含 12 个历史案例映射、35 个功能交互组合和 2 个状态机。另有 6 种人工故障用于验证测试能否检出错误，结果与正式测试分开记录。符合预期的 `ValidationError` 不计为缺陷。

## 使用仓库中的数据复现

以下命令均在仓库根目录运行。建议使用 Python 3.11 虚拟环境。仓库已包含两份 CSV 和测试结果，可以直接运行统计或绘图脚本，无需重新采集。

### 任务二、三 · 生成统计结果

```bash
python -m pip install pandas matplotlib
python scripts/analyze_commits.py
python scripts/analyze_issue.py
```

- 提交脚本读取 `data/commit.csv`，将 9 份 CSV、`summary.json` 和 5 张 PNG 写入 `results/task2/`。仓库已保存统计表和[汇总报告](results/task2/汇总报告.md)，JSON 和图片可通过上面的命令生成。
- Issue 脚本读取 `data/issue.csv`，将 12 份 CSV 和 [Markdown 报告](results/task3/task3_summary.md) 写入 `results/task3/`。

### 任务四 · 运行测试

建议在独立的 Python 3.11 环境中安装[固定版本依赖](requirements-task4.txt)。只想检查测试是否通过时，运行以下两条命令即可。

```bash
python -m pip install -r requirements-task4.txt
python -m pytest -q
```

要更新汇总页使用的实验记录，分别运行标准轮和加强轮。

```bash
python -m tests.run_task4
python -m tests.run_task4 --profile stress --output results/task4/stress
```

标准轮和加强轮每个属性分别最多生成 200 和 2,000 个有效样例。详细配置、单独运行某个测试领域的方法及已知问题复现步骤见 [测试说明](tests/README.md)。

### 任务五 · 刷新图表和离线报告

```bash
python -m pip install matplotlib markdown-it-py
python scripts/build_task5.py
```

脚本读取任务二至四的统计表、实验记录和 Markdown 报告，在 `results/task5/` 生成 5 张图表、3 份 HTML 报告和 `report_data.js`，同时将根目录的 `README.md` 渲染为 `project_guide.html`。更新 README 后重新运行脚本，即可从[汇总首页](scripts/task5_report.html)底部的“项目与复现说明”查看新版内容。若本机缺少中文字体，图表使用英文图例与类别名称。

更新数据或实验后，请先核对[提交汇总报告](results/task2/汇总报告.md)和[测试报告](results/task4/测试报告.md)中的数字与结论。这两份 Markdown 文档需要手动维护，生成 HTML 时会沿用其内容。

## 任务一 · 重新采集数据（可选）

重新采集需要 Git 和网络连接。首次运行会克隆 Pydantic 到 `.pydantic_repo/`。如果该目录已有仓库，采集脚本会跳过克隆且不会自动拉取更新，需先执行 `git -C .pydantic_repo fetch origin`。

**运行前请备份 `data/commit.csv` 和 `data/issue.csv`。** 脚本会覆盖两份文件，Issue 请求失败时也会写出仅含表头的 CSV。

```bash
python scripts/collect_pydantic_data.py
```

默认优先直连 GitHub API，直连探测失败时会尝试第三方代理 `gh-proxy.com`。如需仅直连，请加 `--no-proxy`。采集后先核对记录数、日期范围与必填字段，再重新运行统计、测试和绘图步骤。更多细节见[采集说明](data/README.md)。
