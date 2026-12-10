# 任务四：Pydantic 自动化输入测试

本目录只负责任务四：从任务二、三的分析中选取功能、编写 Hypothesis/pytest 测试并记录结果。没有生成任务五的绘图、HTML 或跨任务总览。

当前加强版包含 **95 个 pytest 项**：39 个 `@given` 属性函数经参数化展开为 67 项、26 项固定/参数化测试、2 项状态机。新增历史回归、35 格交互矩阵、六种人工故障与两个状态机；完整结果见任务四报告。

## 环境与复现

实际验证环境：Windows、CPython **3.11.4**、Pydantic **2.13.4**（pydantic-core **2.46.4**）。Hypothesis、pytest、coverage 及其传递依赖全部固定在根目录 `requirements-task4.txt`，实际安装快照另存于结果目录 `environment.txt`。这是一个版本的黑盒实验，不代表已经覆盖历史所有版本。不要用 MSYS2 的默认 Python 3.14 运行本次固定环境。

在仓库根目录 PowerShell 中运行（已有 `.venv-task4` 时跳过创建、安装两步）：

```powershell
# 本机可用的 CPython；其他电脑替换为自己的 Python 3.11 路径
& 'D:\Users\dengdan\AppData\Local\Programs\Python\Python311\python.exe' -m venv .venv-task4
.\.venv-task4\Scripts\python.exe -m pip install -r requirements-task4.txt

# 正式实验：每个属性最多生成 200 个有效样例，另含显式 @example
.\.venv-task4\Scripts\python.exe -m tests.run_task4

# 加强实验：最多 2000 个有效样例，独立目录保存结果
.\.venv-task4\Scripts\python.exe -m tests.run_task4 --profile stress --output results/task4/stress

# 快速运行或选择一个领域
.\.venv-task4\Scripts\python.exe -m pytest -q
.\.venv-task4\Scripts\python.exe -m pytest -m boundary -v

# 将已知问题作为普通失败呈现，展示 Hypothesis 的反例缩减（预期退出码为 1）
.\.venv-task4\Scripts\python.exe -m pytest tests/test_known_issue.py --runxfail -v

# 单独执行新增领域
.\.venv-task4\Scripts\python.exe -m pytest -m historical -v
.\.venv-task4\Scripts\python.exe -m pytest -m interaction -v
.\.venv-task4\Scripts\python.exe -m pytest -m stateful -v

# 单独重建人工故障实验（健康与等价控制必须通过，故障必须被指定契约检出）
.\.venv-task4\Scripts\python.exe -m tests.run_fault_experiment
```

不需要激活环境或安装 pandas/matplotlib。正式 runner 返回 pytest 的失败退出码；覆盖率生成失败也返回非零。两轮均固定 `derandomize=True`、`database=None`，在相同版本、代码和配置下便于复现。固定版本仍不能保证跨操作系统或跨 Hypothesis 版本产生完全一样的输入。`deadline=None` 用于避免机器快慢造成假失败。

## 选择依据与范围

任务二的 `message_categories.csv`：7601 条提交中标题规则命中 `fix` 的有 912 条（12.0%）。这只是初筛；`change_stats_available=no`，不能声称已经有模块缺陷率或修改规模结论。补充审阅 `data/commit.csv` 的少量标题，选择有明确历史线索的功能；没有读取 diff，也不据标题确认某次修复的完整范围。

任务三：3757 条 Issue，`bug V2` 标签 1953 条；标题词 `json` 241、`validation` 197、`union` 161、`serialization` 102、`nested` 94、`alias` 91。高频词是选题线索，标签可重叠，不能相加当独立缺陷数。具体核对了以下报告正文，定向证据保存在 `historical_evidence.json`。

| 领域 | 历史线索 | 选择理由与界限 |
|---|---|---|
| 基础类型和约束边界 | #6542 Unicode 长度；#6448 嵌套错误格式化；提交 a64b9db（Unicode max_length） | 有独立 `len`、整数取模和类型 oracle，可覆盖接受与拒绝，不把所有异常当缺陷 |
| 判别联合与嵌套模型 | #9498 错误来自无关分支；提交 6f6872e（Fix discriminated union） | 用两个有明确标签的分支，检查选中类型、错误路径和分支隔离；不扩展到递归、泛型和 callable discriminator |
| JSON、别名及序列化往返 | #11802 默认判别字段被排除；#12884 别名与 extra 冲突；提交 555ab01（别名支持） | 对无损配置做往返断言，对有损配置和已有报告做独立核查 |

#9498 的示例把 discriminator 放在列表字段上；本实验把它声明在列表**元素的 Union** 上。该测试是报告启发的正确配置测试，不声称逐字复现原报告。#6448 保留错误类型和内部模型结构，但外层字段名改为 `value`。#6542 保留 `'а' * 25`，并扩展 32/33 个码点边界。#11802 使用等价的车辆模型，核查配置行为。#12884 保留原始最小模型结构和两个冲突键。

快照中的 `closed/completed` 不等于已确认修复；`not_planned` 也不等于没有价值。只引用采集时状态，不声称是 GitHub 当前状态。没有执行 Issue 正文中的外部代码。

## 用例设计与预期

| 测试文件 | 属性/用例 | 输入策略与判定 |
|---|---|---|
| `test_boundaries.py` | 严格整数恒等、宽松字符串转换、严格类型拒绝 | 64 位有符号整数、十进制字符串、bool/None/有限浮点；检查实际 int 类型、值和 `int_type` |
| 同上 | 区间及倍数约束 | -1200..1200，显式 -1001/-1000/0/1000/1001；用 Python 比较和 `% 5` 独立判定 |
| 同上 | Unicode 长度与异常格式化 | 0..80 Unicode 标量值码点；中文、俄文、emoji、组合字符；`len<=32`；错误必须能转字符串和 JSON |
| 同上 | 有限浮点 | 有限值恒等；NaN、正负无穷明确拒绝为 `finite_number` |
| `test_unions.py` | 分支选择、必填字段、未知/缺失标签、分支约束、extra、列表长度 | car/truck 混合列表 1..8；单点变异得到无效输入；错误路径必须含正确列表下标、标签和字段；仅一个相关分支错误 |
| `test_serialization.py` | JSON 往返、别名/字段名等价、判别标签保留 | JSON 兼容数据；标准库 `json.loads` 对照原始输入，再检查模型值和分支类型 |
| 同上 | 排除默认值、严格日期入口差异、损坏 JSON | 主动区分有损序列化；日期字符串仅 JSON 严格入口接受；损坏文本和错误顶层类型分别判断 |
| `test_known_issue.py` | #12884 已有报告探针 | `{'X': n, 'x': n+1}`，n∈[-1000,1000]；比较验证字段和导出值；`xfail(strict=True, raises=AssertionError)` |
| `test_examples.py` + `cases.json` | 16 条可读、可执行固定用例 | 输入、模型、strict、预期输出/错误码/路径逐条列出，直接参数化运行 |
| `test_historical_regressions.py` | 7 个新增报告的定向回归 | 递归 before 校验器、计算字段别名、Json/计算字段往返、after/严格日期、AliasChoices/AliasPath 构造、严格 Mapping 键约束 |
| `test_interactions.py` | 7 组功能交互、35 个参数格 | strict 优先级18格、extra/别名3格、排除选项8格、校验器入口2格、默认工厂2格、定向别名及 Union 顺序各1格 |
| `test_stateful.py` | 2 个参考状态机、10 种操作 | 赋值、拒绝、集合修改、JSON、复制、重验证，操作后检查参考状态 |
| `test_mutation_contracts.py` | 6 个固定健康契约 | 正式轮测试健康模型，独立子进程实验对每种人工故障执行完全相同的契约 |

`models.py` 固定基础模型；`strategies.py` 构造输入。新增历史与交互测试使用自定义校验器检查 Pydantic 的调度行为，不自行实现类型转换替代核心校验。有效域和无效域直接构造，避免大量 `assume/filter`。Unicode 往返域排除代理码点 `Cs`，因为它们不是有效 UTF-8；组合字符按码点而非视觉字符计长。一般 JSON/Python 入口等价比较只用于 int/str/list/dict 等语义等价数据，日期严格模式单独验证文档规定的入口差异。

## 加强版的四项实验

### 历史回归

`historical_catalog.json` 将 **12 个 Issue** 映射到具体 pytest 节点，记录原报告版本、改写之处和分类。9 项是保留关键结构的回归契约，1 项是正确配置启发测试（#9498），1 项是有损配置行为（#11802），1 项是已有报告探针（#12884）。没有把它们全部称为“原样复现成功”。这轮只在锁定版本运行，没有验证历史版本曾失败或确认上游修复提交。`historical_evidence.json` 保留采集快照正文，`adequacy_results.json` 检查目录中每个案例都实际执行。

### 功能交互

strict 预期按“运行时参数 > 字段配置 > 模型配置”独立计算；排除选项用输入提供字段集合、默认值与实际值独立构造预期字典。校验器检查 before/after/wrap 的调用轨迹，以及字段约束失败时 after/退出阶段不会继续。Union 顺序测试仅针对有明确判别标签的分支，不推断普通 smart Union 同样与顺序无关。

### 状态机

标准轮每个状态机配置最多40个有效序列、每序列25步；加强轮200序列、50步。`AssignmentMachine` 用普通字典维护参考状态；`NestedLifecycleMachine` 用普通列表维护参考状态。后者有意向集合原地追加非法值，随后明确重验证，验证 `validate_assignment` 不拦截 `list.append` 的边界。非法单字段赋值检查未改变原值，但不声称带 after 校验器的失败赋值必定事务回滚。

`assignment_sequences` / `nested_sequences` 是构造器调用次数，包含框架探索/重试，不能当完成的有效序列数；规则计数也不是唯一状态数。每条规则的触达次数输出到 `adequacy_results.json`，必须全部大于0。两个不变式每步比较模型与独立参考状态。

### 人工故障检出

`fault_lab.py` 在独立模型中注入六类故障：移除上界、码点误作字节数、丢标签、错误分支导出、共享默认列表、关闭赋值校验。每种变体在新子进程中执行同一组六个属性契约，不通过“检测到某个故障名就通过”的方式判定。健康控制和只改变字典插入顺序的等价控制必须全部通过；故障变体必须正常收集6项、无 setup/collection error，并由指定契约产生真实失败。

每轮另执行8个子进程，共48个契约项；它们与正式95项的结果分开。两轮的故障实验都固定 course 输入预算。`fault_results.json` 记录目标检测器和真实失败节点，`fault_experiment/` 保存逐变体日志与JUnit，日志包含缩减反例。故障子进程退出1是检出证据；若健康控制失败、变体存活或发生运行错误，runner 最终返回非零。**这不是对 Pydantic 源码的 mutation testing，6/6只说明六种手工故障被检出。**

## 结果含义

- **passed**：既包含正确接受，也包含正确拒绝。捕获普通 `ValidationError` 后还要检查错误码/路径，不能仅靠“没有崩溃”通过。
- **xfailed**：只用于 #12884 的已知差异，正常结果中明确单列。`strict=True` 使修复后的 XPASS 触发失败，要求维护者复核；不会把它默默算进通过。
- **failed**：不符合测试契约或出现意外错误，需要调查，不能直接宣布新 Bug。
- **documented_difference**：严格日期的 JSON/Python 输入规则差异，属于预期行为。

`observations` 统计完成的检查次数，同一输入可能既接受一次又拒绝两次；不等于唯一输入数，也不能等于测试数量乘 max_examples。小域会提前耗尽，`@example` 额外执行，已知失败会缩减和复跑。Hypothesis 的生成阶段统计保存在 `pytest_output.txt`，其中 invalid 是生成器内部无效尝试，不是 Pydantic 拒绝数。`known_issue_probe` 次数包含失败缩减过程。

结果目录包含：`test_results.json`（环境/逐项状态/检查次数）、`test_cases.csv`、`junit.xml`、`pytest_output.txt`、`coverage.json`、`coverage_output.txt`、`known_issue_probe.json`（缩减反例）、`historical_evidence.json`（来源）、`input_manifest.json`（输入和代码 SHA-256）、`run_metadata.json` 和 `environment.txt`。`stress/` 是加强轮对应结果，字段格式相同，便于任务五同学后续读取。

加强版另有 `adequacy_results.json`（历史映射、35格矩阵和规则触达）、`fault_results.json` 及 `fault_experiment/`。runner 自动重建这些文件，不生成绘图或HTML。重建报告时以新结果更新人工撰写的报告，不能保留旧数字。

覆盖率使用 `coverage --source=pydantic`，只反映已安装 Pydantic 的 **Python 层**，不是本项目测试代码覆盖率，也不是整个库功能完成率。核心校验器在 Rust 扩展 pydantic-core 中，Python coverage 无法测量它；大量验证在 Rust 中执行，因此行覆盖率较低不直接说明输入测试无效。没有设置误导性的覆盖率达标阈值。

## 判定参考

- [Pydantic 严格模式](https://docs.pydantic.dev/latest/concepts/strict_mode/)：尤其 JSON 与 Python 的日期规则。
- [判别联合](https://docs.pydantic.dev/latest/concepts/unions/#discriminated-unions)：标签及列表元素注解。
- [序列化](https://docs.pydantic.dev/latest/concepts/serialization/)：别名、默认值排除和 JSON 输出。
- [Hypothesis API](https://hypothesis.readthedocs.io/en/latest/reference/api.html)：given、example、find 和 settings。
- [Hypothesis 状态机](https://hypothesis.readthedocs.io/en/latest/stateful.html)：rule、invariant 与操作序列生成。
- [Pydantic 模型](https://docs.pydantic.dev/latest/concepts/models/)和[校验器](https://docs.pydantic.dev/latest/concepts/validators/)：构造、复制、重验证与校验器行为。

最终数字和实验结论见 `results/task4/测试报告.md`。没有在远程提交 Issue，也没有自动 commit/push；可由任务四成员核对后用本人 GitHub 账号提交这些文件。
