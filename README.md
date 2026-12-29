# 先有出处 · source-first 4.0.0-rc.1

通用的事实核验与交付检查技能。模型按任务风险选择检查强度，脚本负责取证、字段比对和计算，宿主负责如实提供材料、工具事件和复核意见。候选版尚未完成跨平台正式效果实验。

**效果边界**　这版可以检查已提供的证据、状态和任务依赖。两种本地 Qwen2.5 小模型的 22 题配对预试中，原生组有 18/44 条回答包含错误或无依据断言，加载完整 v4 文本后为 21/44。可答题完整答对从 11/22 降至 7/22。另一次 33 题独立上下文测试两组均答对。未证明通用降幅，不建议把长提示词强制注入所有模型。建议先在目标宿主小范围试用，优先使用可核实的实际记录。

## 什么时候用

- 写作、翻译、总结和多轮任务中，区分材料原话、用户偏好、推断与外部事实。
- 查文献、仓库、依赖、网页和本地源码时，核对版本、字段、具体文件和证据范围。
- 复核数字时区分指标、单位、方向与口径。检查操作结果时区分已提交与已验证。

## 安装和升级

1. 将核心包中的 `source-first/` 放进宿主支持的项目级技能目录，例如 `.agents/skills/source-first/`。确认目录内直接有 `SKILL.md`。已安装 v2 或 v3 时先备份原目录，选择一个版本加载，避免同名技能混用。无需为核心技能新增模型服务。
2. 从新的会话显式指定 source-first 验证可用性，再分别测试自然提问。触发时机、可调用工具和读取权限由宿主决定。无 Python 时仍可读规则并核对用户材料，不能宣称运行了脚本。
3. 从技能目录运行下方离线示例。CLI 仅依赖 Python 3.8+ 标准库。环境变量、数据源和权限见 [环境说明](references/setup-guide.md)。
4. 想用平台事件检查时，将独立增强包的同名目录合并到本版，按增强包的 `integrations/README.md` 在可信项目内预览。默认不开启自动续跑，未授权不触发额外模型。回退时先撤销该项目的组件配置，再恢复原目录并重启会话。

```sh
python scripts/check_environment.py --offline --json
python scripts/task_check.py schemas/action.json
python scripts/prepare_review.py schemas/materials.json
python scripts/audit_output.py --draft schemas/demo.md --level L3 --task schemas/task.json --claims schemas/claims.json --review schemas/review.json --json
```

示例使用虚构试点数据、复算的采用率与模拟自检意见。prepare_review 只准备第一阶段的材料，后续按[复核说明](references/review.md)做独立比对。按 L3 审计应返回 `delivery.ready=true`。改为 L4 后，由于缺少独立复核应要求补查。相同数据和不同要求可以产生不同结论。

## 查证与审计

| 入口 | 用途 |
|---|---|
| [SKILL.md](SKILL.md) | 分级、按需取证、回答边界 |
| [场景索引](references/principles.md) | 纠错、追问、跨轮记忆与跨领域取证 |
| [任务协议](references/task.md) | 前提、依赖、权限、失效传播和状态回读 |
| [核验原则](references/primitives.md) | 证据支持范围和失败处理 |
| [复核与返修](references/review.md) | 独立上下文、冲突处理和两轮上限 |
| [取证格式](references/evidence-schema.md) | v2 JSON、静态规则与 R20 任务检查 |
| [陈述协议](references/claims.md) | 逐条结论、引用、执行状态、计算与示例 |

```sh
python scripts/lookup.py --doi 10.1038/nature14539 --json
python scripts/github_lookup.py --repo psf/requests --json
python scripts/pkg_lookup.py --ecosystem pypi requests==2.31.0 --json
python scripts/url_verify.py https://docs.python.org/3/library/ast.html --json
python scripts/local_verify.py --workspace . --symbols scripts/audit_output.py::audit_draft --json
python scripts/prepare_claims.py --draft schemas/demo.md --run-id demo --turn-id t1
```

上面的前四条命令需要联网。只发送获准的公开标识。工具失败、未命中、证据矛盾及没有证据分别处理。审计默认离线。静态规则只能发现已覆盖的表达形式。结构化检查依赖输入记录和复核者，无法自动识别所有漏报、伪造记录或语义错误。

## 开发与评测

在源码仓库运行 `python -B -m unittest discover -s tests -v`。源码版的 `evals/v4/README.md` 说明如何分离题目与答案、冻结对照条件、配对盲评与验证双指标。开发测试、答案、用户数据与日志不随核心技能发布。当前预试仅用于检查流程和定位问题，无法推算一般使用中的降幻觉幅度。

[版本变化](CHANGELOG.md) · [MIT 许可](LICENSE)
