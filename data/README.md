# 任务一：Pydantic 数据采集说明

> 本目录存放任务一生成的两份规范化 CSV 数据，以及采集脚本（位于 `scripts/collect_pydantic_data.py`）。

## 采集对象

- 项目：[Pydantic](https://github.com/pydantic/pydantic)（开源 Python 数据校验库）
- 时间范围：**2023-01-01 至今**
- 数据类别：
  - **提交记录**（commits）→ `data/commit.csv`
  - **issue 记录**（排除 PR）→ `data/issue.csv`

## 数据采集方式

采用两种互补通道，绕开国内直连 `api.github.com` 的限流/超时问题：

| 数据类型 | 来源 | 说明 |
|----------|------|------|
| 提交记录 | 本地 `git clone` + `git log --all` | 不依赖 REST API，数据完整；clone 用 `--filter=blob:none` 减小体积 |
| issue 记录 | GitHub REST 搜索 API（默认直连，失败自动回退代理 `gh-proxy.com`） | 代理格式：`https://gh-proxy.com/https://api.github.com/search/issues?...` |

> **分支口径**：提交记录用 `git log --all` 采集，**包含所有分支**（main + release + 临时分支），
> 不是仅默认分支。`--all` 会把所有分支的 commit 都纳入，因此总数（7601）大于只看 main 的数量。
> 任务二做分支演化分析时请注意：本数据**已合并所有分支**，若需区分"主线演化"vs"分支合入"，
> 应另用 `git log main` 或 `--first-parent` 单独统计。
>
> 代理域名可通过环境变量 `GH_PROXY_HOST` 或参数 `--proxy-host` 覆盖；commit 仓库目录默认为 `.pydantic_repo`。

## 运行步骤

```bash
# 1. 首次运行会自动克隆仓库（blobless，约 13MB）
python scripts/collect_pydantic_data.py

# 等价的手动步骤（脚本会自动完成）：
git clone --filter=blob:none --no-checkout https://github.com/pydantic/pydantic.git .pydantic_repo
python scripts/collect_pydantic_data.py
```

## 预处理与规范化

脚本对原始数据做了以下预处理（对应任务要求）：

- **统一日期格式**：全部转换为 ISO 8601 (UTC)，如 `2024-01-01T12:00:00+00:00`
- **统一编码**：UTF-8 with BOM（`.csv` 可用 Excel 直接打开不乱码）
- **统一字段名**：snake_case，列定义见 `scripts/collect_pydantic_data.py` 中的
  `COMMIT_FIELDS` / `ISSUE_FIELDS`
- **去重**：按 `commit_hash` / `issue_number` 去重，重复项剔除并计数
- **缺失检查**：
  - 关键列缺失则剔除记录并统计（commit_hash / issue_number）
  - 可选列仅统计空值数量，不剔除（`closed_at` / `issue_state_reason` / `labels` /
    `issue_body` / `milestone` / `comment_count`），这些空值对应 open 状态 / 无标签 / 无正文等
    正常情况，统计数字见脚本运行日志末尾
- **变更规模可用性标记**：`commit.csv` 的 `change_stats_available` 列恒为 `no`——
  blobless clone 未取到 diffstat，`additions`/`deletions`/`changed_files` 三列默认填 0，
  **不可作为"真实变更行数"使用**。任务二若需精确变更规模：
  1. 用完整 clone（去掉 `--filter=blob:none`）重跑，或
  2. 改用"提交活动趋势、模块分布"等不依赖 diff 行数的维度分析，并**忽略这三列**

## 数据文件列说明

### commit.csv

| 列名 | 含义 |
|------|------|
| commit_hash | 完整 SHA-1 哈希 |
| commit_message | 提交信息首行（subject） |
| author_name / author_email | 作者姓名 / 邮箱 |
| committer_name / committer_email | 提交者姓名 / 邮箱 |
| committed_date | 提交时间（ISO 8601 UTC） |
| additions / deletions / changed_files | 变更行数统计（blobless 下恒 0，**见下**） |
| change_stats_available | 恒 `no`，标记 diffstat 是否真实可用 |

> ⚠️ `additions`/`deletions`/`changed_files` 当前**全部为 0 且不可信**（blobless clone
> 未取 blob）。做变更规模分析时请以 `change_stats_available` 为准，或忽略这三列。

### issue.csv

| 列名 | 含义 |
|------|------|
| issue_number | issue 编号 |
| issue_title | 标题 |
| issue_body | 正文（可能含复现代码、报错信息，Hypothesis 分析的关键字段；无正文时为空） |
| issue_state | 状态（open / closed） |
| issue_state_reason | 关闭原因（completed / not_planned 等；open 状态时为空，正常） |
| user_login | 创建者 login |
| created_at / updated_at / closed_at | 创建/更新/关闭时间（ISO 8601 UTC；open 时 closed_at 为空） |
| comment_count | 评论数 |
| milestone | 里程碑（无则空） |
| is_pr | 是否 PR（本数据源恒为 no，因查询限定 `is:issue`，**勿当分析维度**） |
| pr_merged_at | PR 合并时间（仅 PR 有值，本数据源恒空） |
| labels | 标签（逗号分隔，无标签时为空） |

> 字段变更说明（相对早期版本）：
> - 新增 `issue_body`（正文）、`milestone`（里程碑）、`change_stats_available`（变更规模可用性标记）
> - 删除冗余列 `user`（与 `user_login` 内容相同）
> - `is_pr` 恒为 no，保留仅为兼容，分析时不应作为维度

## 采集统计（实际运行结果）

| 数据 | 条数 | 时间范围 | 预处理 |
|------|------|----------|--------|
| 提交记录 commit.csv | **7601** | 2023-01-01 ~ 2026-12-08 | 去重 0、缺失哈希 0、缺失日期 0 |
| issue issue.csv | **3757** | 2023-01-02 ~ 2026-12-07 | 去重 21（时间块边界重叠）、缺失编号 0 |

> 运行时间：2026-12-08。脚本输出末尾的统计信息为权威来源，可重跑脚本刷新。
