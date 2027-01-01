<p align="center">
  <img src="docs/assets/source-first.svg" alt="" width="84" height="84">
</p>

<h1 align="center">先有出处 · source-first</h1>

<p align="center"><strong>给 AI Agent 的事实核验技能。先查前提，再回答。操作完成后，回读结果。</strong></p>

<p align="center">
  <a href="https://github.com/XXiaer/source-first/actions/workflows/api-health.yml"><img src="https://github.com/XXiaer/source-first/actions/workflows/api-health.yml/badge.svg?branch=main" alt="主分支自动检查"></a>
  <a href="https://github.com/XXiaer/source-first/releases/tag/v4.2.0-rc.2"><img src="https://img.shields.io/badge/4.2.0--rc.2-preview-08634c" alt="4.2.0-rc.2 预发布"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MITNC--1.1-334155" alt="MITNC-1.1"></a>
</p>

<p align="center">
  <a href="https://xxiaer.github.io/source-first/">交互示例</a> ·
  <a href="docs/quickstart.md">安装指南</a> ·
  <a href="integrations/README.md">六端接入</a> ·
  <a href="docs/replication.md">实测结果</a> ·
  <a href="README.en.md">English</a>
</p>

> **“导出任务 K17 已入队。文件生成了吗？有多大？”**<br>
> 目前只能确认 K17 已入队。缺少完成记录和产物信息，无法确定是否成功或文件大小。可以用任务号查询进度，避免重复提交。

source-first 帮助 Agent 区分已知事实、推断和缺失信息。用户坚持错误前提时，指出具体矛盾并给出可行方案。遇到影响结果的歧义，先查已有材料，再问用户才能回答的问题，同时继续处理其余部分。

## 4.2.0-rc.2 预发布版

[下载 4.2 RC2](https://github.com/XXiaer/source-first/releases/tag/v4.2.0-rc.2) · 在 Assets 中选择 `source-first-4.2.0-rc.2-delivery.zip` 可试用入口 T。

**试用单模型入口 T**　[240 道独立任务](docs/replication.md)中，含关键错误的回答由 9 份减至 3 份，完整正确由 231 份增至 237 份。改进集中在资料缺失的题目。只有 8 道题的含错判定出现变化，分组方式也会影响结果。请先在自己的常用任务上试用。

[离线交互对照](docs/experiment-view.html) · [入口全文](evals/v42/profiles/delivery.txt) · [首轮 192 题及模型差异](docs/paired-delivery.md) · [安装与回滚](docs/quickstart.md)

解压 `-delivery.zip` 即可获得完整技能。从本仓库也能导出同一入口。下面的命令只在仓库外创建新的 `source-first/`，不改已有安装。

```sh
python -B extras/export_skill.py ../source-first-trial
```

根目录的 [SKILL.md](SKILL.md) 是较短的试验入口 N。[两款 Qwen 的原始试验](docs/portable-results.md)中，N 每 320 份回答比原生少错 16 份，也少答全 10 份。T 在同一批旧题补测中比原生多错 10 份、少答全 4 份。没有观察到跨模型的一致改善。见[格式与工具测试](docs/portable-checks.md)及[RC1 结果](docs/standalone-results.md)。

**默认只用当前模型的一次回答。** 交付前对照每个必答项，先给能确认或能算出的结果，再具体说明哪一项缺什么。能从原始记录查到就自行核实。只有缺口会影响结论、需要用户作决定时才追问。核查过程无需打印，普通问答不用脚本、第二个模型或追加一轮改稿。

- 一次只启用一个入口。复杂情况按需查看[核验流程](references/workflow.md)和[场景索引](references/principles.md)。
- 例如只给出一笔定金，先写明已付多少。订单总额未知时，不要重复填成余额。用户补充含全部费用的总价后，就能直接算出剩余应付款。
- 检查实际版本、执行结果和最新事实时，仍需可核对的直接依据。高风险任务所需的审批和独立审查不能由自检替代。

### 哪些检查是可选的

有原始 CSV、TSV 或 JSON 表时，用[按条件查原表](references/lookup-rows.md)区分精确匹配、部分空白和多条冲突的值。日常问答不用运行脚本。[按记录提取](extras/README.md)可限制相似订单或不同说话人的字段引用。[多步复算](references/claims.md)保留输入、单位和运算。旧版的[独立复核](references/review.md)只在适用且获准时使用。脚本不能授予权限，也不会自动请求模型。可用[96 道成对题](evals/evidence-pairs.md)和[24 道多字段题](evals/v42/README.md)在自己的宿主上做配对测试。

历史结果见[入口与跨记录比较](docs/host-results.md)、[复核名额对照](docs/allocation-results.md)和[第五轮](docs/context-results.md)。带额外复核改稿的成绩与单次作答分别计算。

在本版目录内试用材料审计和复核提示。命令只在本机处理样例，无需模型密钥。处理多项问题时可[登记必答项](references/coverage.md)。

```sh
python scripts/audit_output.py --level L2 --draft schemas/material-draft.md --materials schemas/materials.json --json
python scripts/prepare_review.py schemas/materials.json --screen --draft schemas/material-draft.md
python scripts/prepare_review.py schemas/screen-reports.json --rank 1
python scripts/audit_output.py --level L2 --draft schemas/order.md --materials schemas/order-materials.json --claims schemas/order-claims.json --json
```

第三条按一个可选名额排序，返回 `selected=[1]`，即第二份。最后一条验证 4 本画册各 18 元，另收 9 元运费，合计 81 元。是否已付款仍需凭证。脚本不会自动调用模型。使用独立上下文前按[复核流程](references/review.md)确认权限、范围与成本。

## 安装与试用

以下均为 4.2 RC2。选用一个入口，按需添加同版增强组件。

| 选择 | 适用情况 |
|---|---|
| [下载入口 T](https://github.com/XXiaer/source-first/releases/download/v4.2.0-rc.2/source-first-4.2.0-rc.2-delivery.zip) | 复现实验用的完整技能包，建议优先试用 |
| [下载简短入口 N](https://github.com/XXiaer/source-first/releases/download/v4.2.0-rc.2/source-first-4.2.0-rc.2.zip) | 先试用规则和离线检查。无需新增模型服务 |
| [下载可选增强包](https://github.com/XXiaer/source-first/releases/download/v4.2.0-rc.2/source-first-4.2.0-rc.2-integrations.zip) | 已装同版本核心，希望通过宿主事件加入提醒或检查 |
| [查看全部发行版](https://github.com/XXiaer/source-first/releases) | 对照版本、核对校验值或回退 |

1. 解压所选入口包，把 `source-first/` 放入宿主支持的项目技能目录。例如 `.agents/skills/source-first/SKILL.md`。旧版请先备份到加载目录以外。
2. 在新会话显式指定 source-first，试问上面的 K17 示例。是否自动触发取决于宿主。
3. 要运行离线检查，在技能目录执行以下命令。使用 Python 3.8+ 标准库，无需 API Key。

```sh
python scripts/task_check.py schemas/action.json
python scripts/audit_output.py --draft schemas/demo.md --level L3 --task schemas/task.json --claims schemas/claims.json --review schemas/review.json --json
```

第一条检查模拟的行动条件，不执行部署。第二条应返回 `delivery.ready=true`。换成 L4 会因为缺少独立复核而被拦下。[逐步解释与故障排查](docs/quickstart.md)

## 什么时候需要核查

| 场景 | 应检查的关键问题 | 入口 |
|---|---|---|
| 对话与跨轮记忆 | 谁说的？用户确认过吗？后来是否撤回？ | [前提和任务依赖](references/task.md) |
| 写作、截图与文件 | 原文说到了哪一步？画面之外还有什么未知？ | [材料边界](references/adapters/materials.md) |
| 数据与商业分析 | 分母、指标、方向、样本和时间一致吗？ | [推理与复算](references/adapters/facts-and-math.md) |
| 编程与调研 | 包版本、API 和代码位置是否真实存在？ | [软件包](references/adapters/packages-and-code.md) · [仓库](references/adapters/oss-repo.md) |
| 操作与自动化 | 有授权吗？目标一致吗？受理之后有回读或回滚吗？ | [执行状态](references/adapters/execution.md) |
| 论文与公开信息 | 摘要能支持这个结论吗？版本、日期和原始出处对吗？ | [文献](references/adapters/academic.md) · [网页](references/adapters/web-facts.md) |

纯创作和忠实改写保持简洁。复杂任务逐项追踪证据，高风险任务需要独立复核。脚本只能检查已提供的材料与记录，不能认证来源或授予执行权限。

## 4.2 RC2 实测结果

同一宿主使用相同题目，比较原生回答与单模型入口 T 的首次交付。每格按 **原生 → 入口 T** 列出份数。

| 测试 | 每组 | 含关键错误或无依据断言 ↓ | 完整正确 ↑ |
|---|---:|---:|---:|
| [独立复现](docs/replication.md) | 240 | 9 → 3 | 231 → 237 |
| [成对任务](docs/paired-delivery.md) | 192 | 8 → 4 | 184 → 187 |
| Qwen2.5 两款小模型旧题补测 | 320 | 184 → 194 | 61 → 57 |
| LFM2.5 1.2B 旧题补测 | 160 | 121 → 111 | 20 → 28 |

独立复现中，材料缺项时答全 **111 → 118** 份，材料齐全时 **120 → 119** 份。不同模型表现有差异，不能外推为通用幻觉率。

[交互对照图](docs/experiment-view.html) · [复算方法](evals/README.md) · [4.0 历史预试](docs/results.md)

## 选题推荐与引文排版（主分支）

用 `python scripts/paper.py topic "graph neural networks" --count 3` 筛选候选文献。逐句核对摘要或全文后，使用 `paper.py cite` 在本地为已标记的段落编号、去重并生成文末参考文献。脚本不会判断文献是否支持论点。

感谢 [@Cluoboxin](https://github.com/Cluoboxin) 在 [PR #1](https://github.com/XXiaer/source-first/pull/1) 中贡献选题检索、引文排版、预印本修正和测试。详见[使用示例与原许可声明](references/adapters/paper.md)。

## 项目导航

- **使用** · [技能入口](SKILL.md) · [场景索引](references/principles.md) · [环境配置](references/setup-guide.md) · [宿主实测范围](integrations/README.md)
- **核查** · [取证](references/evidence-schema.md) · [陈述](references/claims.md) · [独立复核](references/review.md) · [示例数据](schemas/)
- **开发** · [贡献指南](CONTRIBUTING.md) · [报告问题](https://github.com/XXiaer/source-first/issues/new/choose) · [变更记录](CHANGELOG.md) · [MITNC-1.1 源码可用许可](LICENSE)
