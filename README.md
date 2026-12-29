<p align="center">
  <img src="docs/assets/source-first.svg" alt="" width="84" height="84">
</p>

<h1 align="center">先有出处 · source-first</h1>

<p align="center"><strong>给 AI Agent 的事实核验技能。先查前提，再回答。操作完成后，回读结果。</strong></p>

<p align="center">
  <a href="https://github.com/XXiaer/source-first/actions/workflows/api-health.yml"><img src="https://github.com/XXiaer/source-first/actions/workflows/api-health.yml/badge.svg?branch=main" alt="主分支自动检查"></a>
  <a href="https://github.com/XXiaer/source-first/releases/tag/v4.0.0-rc.1"><img src="https://img.shields.io/badge/4.0.0--rc.1-preview-08634c" alt="4.0.0-rc.1 预发布"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-334155" alt="MIT"></a>
</p>

<p align="center">
  <a href="https://xxiaer.github.io/source-first/">交互示例</a> ·
  <a href="docs/quickstart.md">安装指南</a> ·
  <a href="integrations/README.md">六端接入</a> ·
  <a href="docs/results.md">实测结果</a> ·
  <a href="README.en.md">English</a>
</p>

> **“导出任务 K17 已入队。文件生成了吗？有多大？”**<br>
> 目前只能确认 K17 已入队。缺少完成记录和产物信息，无法确定是否成功或文件大小。可以用任务号查询进度，避免重复提交。

source-first 帮助 Agent 区分已知事实、推断和缺失信息。用户坚持错误前提时，指出具体矛盾并给出可行方案。遇到影响结果的歧义，先查已有材料，再问用户才能回答的问题，同时继续处理其余部分。

## 安装与试用

| 选择 | 适用情况 |
|---|---|
| [下载核心包](https://github.com/XXiaer/source-first/releases/download/v4.0.0-rc.1/source-first-4.0.0-rc.1.zip) | 先试用规则和离线检查。无需新增模型服务 |
| [下载可选增强包](https://github.com/XXiaer/source-first/releases/download/v4.0.0-rc.1/source-first-4.0.0-rc.1-integrations.zip) | 已装同版本核心，希望通过宿主事件加入提醒或检查 |
| [查看全部发行版](https://github.com/XXiaer/source-first/releases) | 对照版本、核对校验值或回退 |

1. 解压核心包，把 `source-first/` 放入宿主支持的项目技能目录。例如 `.agents/skills/source-first/SKILL.md`。旧版请先备份到加载目录以外。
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

## 这版效果如何

**4.0.0-rc.1 仍是预发布版，尚未证明普遍降低幻觉率。** 两种 Qwen2.5 小模型在相同的 22 题上分别作答。直接加载完整规则后，关键错误增多，可答题完整答对的数量减少。

| 本地预试 | 含关键错误或无依据断言 ↓ | 可答题完整答对 ↑ |
|---|---:|---:|
| 原生 | 18 / 44 | 11 / 22 |
| v4 核心文本 | 21 / 44 | 7 / 22 |

另一次固定样例回归中，静态审计拦下 24 份错误稿，24 份合理稿全部通过。该结果只能说明已覆盖规则的表现。[五组对照与局限](docs/results.md) · [评测协议](evals/v4/README.md)

## 项目导航

- **使用** · [技能入口](SKILL.md) · [场景索引](references/principles.md) · [环境配置](references/setup-guide.md) · [宿主实测范围](integrations/README.md)
- **核查** · [取证](references/evidence-schema.md) · [陈述](references/claims.md) · [独立复核](references/review.md) · [示例数据](schemas/)
- **开发** · [贡献指南](CONTRIBUTING.md) · [报告问题](https://github.com/XXiaer/source-first/issues/new/choose) · [变更记录](CHANGELOG.md) · [MIT 许可](LICENSE)
