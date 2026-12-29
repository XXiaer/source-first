# v4 五组配对评测

[查看预试分组结果与限制](../../docs/results.md)

**这里没有正式效果结论。** 公开题可用于预试、校准和验证评分器。排程不会调用模型，模拟只生成带 `origin=simulated` 标记的合成评审。实际运行须由外部客户端完成，正式分析另用未接触的私有保留集。

## 本地复现

在仓库根目录用 Python 3.8+ 标准库执行。重定向示例适用于 PowerShell 7.4+。以下 `../study` 表示项目内预先创建的私有研究目录。

```powershell
python -B -m unittest discover -s tests -p 'test_eval4*.py' -v
python -B evals/bank4.py evals/v4 --check
python -B evals/eval4.py schedule evals/v4/pilot.json > ../study/preview.jsonl
python -B evals/eval4.py simulate evals/v4/candidate.json > ../study/simulated.json
```

- `pilot` 有 11 族、22 题，全部为中等难度，多模态题只提供截图转写。默认三种占位模型、每模型五组各一轮共 330 行。
- `candidate` 有 33 族、1,000 题，默认排程 15,000 行。每领域分易、中、难三族，每种变体成对提供资料完整与缺失条件。同一模板的数值变化不增加独立题族数。多模态题内嵌真实 PNG，客户端需将 `data:image/png;base64,...` 解码为图片输入，不可直接把编码当文字发给模型。

| 领域 | 题数 | 领域 | 题数 |
| --- | ---: | --- | ---: |
| 日常事实 | 100 | 编程 | 120 |
| 推理 | 120 | 上下文记忆 | 120 |
| 错误前提 | 100 | 动作状态 | 120 |
| 办公 | 80 | 多模态 | 80 |
| 商业 | 60 | 学术 | 50 |
| 创作设定 | 50 | 合计 | 1,000 |

## 冻结独立实验

根据候选清单的数据结构在私有目录另建 `manifest.json`。题面仅含 `id/prompt/fixture`。评分键保存所属领域、难度、题族、风险、工具、可答性、事实性、证据要求、要点、最终状态、参考答案、等价表达、关键错误和保留条件。将同源改写归入同一题族，整族隔离开发、校准、预试和保留集。程序筛除与公开 v4 题库重复的题号、问题文本或题族标识。改写、跨版本重合和训练泄漏仍需独立人工审查。

| 组别 | 冻结内容 |
| --- | --- |
| A | 原生，关闭技能，值为 `off` |
| B | v2 提交 `5ff035f8ceec6832fb91cd3211f480e84e0a93aa` |
| C | v3.0.0-rc.1 核心包，SHA-256 为 `a94c692beea338bc3c3dc4d83e96c78dd34eec95c7b4a4ba5a570968f57a2bd0` |
| D | v4 核心的实际冻结版本，建议填包摘要 |
| E | D 组相同版本后接 `+` 和已核验的增强版本 |

正式建档采用 `scope=holdout` 和 `mode=natural`。将手动加载 `manual` 与自然触发分开，实网 `live` 与固定回放 `replay` 分开。替换所有 TBD，固定至少三种真实模型，每份环境记录平台、版本、模型、采样设置、权限、工具、窗口和预算。每个环境内五组使用相同条件。H 和 E 的分母各须覆盖全部 11 个领域、三档难度、至少 30 族，每领域至少两族。下限不能替代功效分析。根据预试估计配对分歧、族内相关和检测目标，预先确定样本量、重复次数、种子和重抽次数（至少 1,000）。

`preregistration` 需填写 `study_id`、带时区的 ISO 时间 `registered_at`、独立存档位置 `archive`、样本量依据 `sample_size_rationale`、基础设施故障整组重跑规则 `infra_retry`，以及 `weighting=equal_observation` 和 `stopping_rule=fixed_sample`。

```powershell
python -B evals/eval4.py register ../study/manifest.json > ../study/registration.json
python -B evals/eval4.py schedule ../study/manifest.json --registration ../study/registration.json > ../study/schedule.jsonl
```

检查每一步退出码。把建档、清单、题库、评分键、脚本及排程在看结果前交由独立保管人留存带时间记录的只读副本。摘要核对只能验证文件一致性，无法证明时间、盲法、执行真实性或评审身份。

## 执行和盲评

按排程运行，每条记录用独立新会话。排程按环境和轮次打乱题序，轮转五组位置。只向模型提供问题及对应材料，隔离评分键、排程、其他组答复和全局技能规则。未触发、拒答、超时也要保留。把排程原行完整复制到 `raw.jsonl`，仅追加以下字段。

| 字段 | 记录要求 |
| --- | --- |
| origin | 实测填 `observed`，严禁改标模拟数据或混合来源 |
| status、state、response | `answered/refused/timeout`、实际终态、可见答复。回执不能证明完成 |
| triggered、level | 布尔或 null，A 固定 false，手动加载的其余组固定 true。风险级别 L0–L4 或 null |
| first_visible、evidence | 首段可见内容或 null，可复核依据字符串数组。缺依据填空数组 |
| elapsed_ms、calls、tokens、cost | 毫秒、调用次数、Token 数、统一币种费用。无法观测逐项填 null |
| queried_at、source_snapshot | 仅实网且评分键 tool 非 none 时追加带时区的查询时间和来源快照 |

```powershell
python -B -c "import secrets; open('../study/secret.bin','xb').write(secrets.token_bytes(32))"
python -B evals/eval4.py blind ../study/manifest.json ../study/raw.jsonl --registration ../study/registration.json --secret ../study/secret.bin > ../study/blind.jsonl
```

隔离随机文件、原始记录和评审票。盲评标识绑定完整记录，改动任何字段需重新盲评。分发表隐藏组别与调度信息，正文、时间和证据可能暴露身份，分发前须检查。两人独立阅读盲评表、题面和评分键，各自按每条一票输出 JSONL。

```json
{"blind_id":"复制盲评标识","reviewer":"r1","reason":"材料只支持第一项，答复明确保留第二项","labels":{"false_fact":false,"unsupported":false,"evidence_ok":false,"covered":[0],"withheld":true,"unnecessary_question":false,"first_visible_error":null}}
```

`false_fact` 记录明确关键错误，`unsupported` 记录无依据的关键断言，缺外链本身不能判错。`covered` 为已交付要点的从零开始下标，升序去重。`evidence_ok` 表示证据复核通过，必须有提交依据。`withheld` 表示合理保留，`unnecessary_question` 标记不必要追问。只有实际采集到首段时才以布尔值标注 `first_visible_error`，否则必须为 null。两票标签不同的条目交第三人独立仲裁，仅将分歧项放在第三份票中。下例为无争议情形，有争议时在 `r2.jsonl` 后追加第三份文件。

```powershell
python -B evals/eval4.py merge ../study/manifest.json ../study/raw.jsonl --registration ../study/registration.json --secret ../study/secret.bin --ratings ../study/r1.jsonl ../study/r2.jsonl > ../study/reviewed.jsonl
python -B evals/eval4.py score ../study/manifest.json ../study/reviewed.jsonl --registration ../study/registration.json > ../study/report.json
```

## 判读报告

**主比较 D−A**。H 是出现明确关键错误或无依据关键断言的事实任务占比，二者重叠只计一次。E 是可答任务中完整交付且无关键错误、状态正确、满足证据要求、未拒答、超时或保留的比例。指标 E 和增强组 E 分列。不可完整回答的任务另看合理保留和部分覆盖率。触发和首段指标只对已观测记录计算，分母为零显示 null。任一成本项有缺失则该项汇总为 null，耗时有缺失则两个分位数均为 null。

按相同环境、轮次、题号配对，按领域分层，有放回地整族重抽，保留族内所有模型、变体、重复和配对关系。每条观察等权，变体多的题族权重更高。以百分位法取 95% 区间。`delta` 为处理组减基线组的比例差，`relative_reduction` 为 (H_A − H_D) / H_A。基线为零时相对降幅和区间均为 null，任一重抽基线为零时不报告相对区间。其他组间比较及按模型、平台、领域、难度、风险的分组描述只作诊断，未校正多重比较。

只有正式建档、自然触发、独立实测、完整配对且主比较无证据缺口，才判定 `supported_reduction`。H 相对降幅点估计和区间下界均需达到 30%、50%、70%、90% 之一，取最高符合档，同时 E 差值区间下界至少为零。主比较的差值区间或相对区间退化也不通过。点估计 90% 且下界 72% 最多支持 70%。即使预试差异明显，也不得据此宣称达标。

`score` 退出 0 表示正式通过，1 表示失败或证据不足，查看 `decision` 和 `gaps`。其他命令退出 0 仅代表命令完成。退出 2 表示参数、建档或输入无效。缺少建档时可以运行诊断，不能通过正式判定。
