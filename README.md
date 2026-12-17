# Pydantic 项目历史与自动化测试分析

本项目以 Pydantic 开源项目为研究对象，结合 Git 提交历史、公开缺陷报告与 Hypothesis 自动化测试，分析项目的演化特点、用户报告问题的分布，并探索自动生成输入对数据校验边界行为的覆盖情况。

项目重点回答以下问题：

- 在选定的时间或版本范围内，Pydantic 的提交活动和疑似修复提交呈现什么特点？哪些模块较常出现在修复提交中？
- 选取的已关闭缺陷报告主要涉及哪些功能领域和触发条件？报告中是否包含复现示例或关联修复？
- 针对历史报告中选出的场景，Hypothesis 能覆盖哪些边界输入？测试中是否出现需要进一步核查的行为差异？

## 项目任务

1. **采集和预处理数据。** 收集 Pydantic 的提交记录和公开 Issue，整理为两份 CSV。
2. **分析提交历史。** 统计提交趋势、贡献者活动和提交标题分类。
3. **分析 Issue。** 汇总新增与关闭趋势、问题类型、标签和处理耗时。
4. **开展自动化测试。** 根据历史分析选择校验场景，用 Hypothesis 生成输入并用 pytest 运行测试。
5. **汇总和展示结果。** 用 Python 生成图表，并在 HTML 页面中展示任务二至四的分析和测试结果。

## 预期成果

- 提交历史采集、清理、统计和可视化脚本，以及相应数据。
- 缺陷报告样本、分类规则、统计结果和代表性案例。
- Hypothesis/pytest 测试代码、运行说明和结果记录。
- 汇总图表、实验范围与局限说明，以及课程项目报告。

本项目不预设一定能发现新的缺陷。若未发现新问题，仍将完整记录测试范围、运行结果和分析限制；普通的预期 `ValidationError` 不作为缺陷结论。

## 使用工具

- Git（如 `git log`、`git show`）：采集和核对提交历史。
- Python：数据清理、统计和结果汇总。
- GitHub Issues 页面/API或可用导出数据：收集公开缺陷报告。
- Hypothesis、pytest 和 coverage：生成测试输入、运行测试及观察代码覆盖情况。
- Matplotlib 或 Jupyter：展示统计结果。

## 团队分工

项目按五个工作方向协作：提交数据采集与预处理、提交统计与解释、缺陷报告收集与分析、Hypothesis 自动化测试、结果汇总与复现。

## 任务四：自动化输入测试

测试代码、固定用例及复现步骤见 [tests/README.md](tests/README.md)，依赖锁定于 [requirements-task4.txt](requirements-task4.txt)。实验结果和历史案例核查见 [任务四测试报告](results/task4/测试报告.md)。本次测试范围为基础类型/边界约束、判别联合/嵌套模型、JSON/别名/序列化，不包含任务五的绘图与 HTML。

加强版另包含12个历史案例映射、35格功能交互矩阵、2个状态机和6种人工故障检出实验；两轮正式测试均为94项通过、1项已有报告的预期失败。人工故障结果与正式结果分开保存。

## 任务五：结果汇总与可视化

下载或解压完整仓库后，用浏览器打开 [任务五汇总页](scripts/task5_report.html)。汇总页和以下三份报告均可离线浏览。

- [任务二 · 提交统计报告](results/task5/commit_report.html)
- [任务三 · Issue 分析报告](results/task5/issue_report.html)
- [任务四 · 自动化测试报告](results/task5/test_report.html)

更新任务二、三或四的输出后，可在项目根目录重新生成图表、汇总数据和 HTML 报告。

```bash
python -m pip install matplotlib markdown-it-py
python scripts/build_task5.py
```

[生成脚本](scripts/build_task5.py)读取任务二至四的 CSV、JSON 和 Markdown 报告，将五张图表、三份 HTML 报告和汇总数据写入 [results/task5](results/task5)。图表优先使用本机的中文字体，缺少中文字体时使用英文图例与类别名称。
