# source-first 评测与复现

4.2 RC2 的[主试验](../docs/portable-results.md)用完整的首次答复计分。[其他诊断](../docs/portable-checks.md)包含宿主、表格、精确格式与静态脚本对照。可在仓库根目录分别执行 `python -B evals/portable.py`、`python -B evals/host_extension.py` 和 `python -B evals/audit_results.py`，仅需标准库。

[复现试验与极短入口筛选](../docs/replication.md)分别运行 `python -B evals/replication.py` 与 `python -B evals/short_prompts.py`。浏览器离线打开[对照图](../docs/experiment-view.html)即可切换各组，`python -B evals/experiment_view.py --check` 校验所有图表与归档数据是否一致。

[成对任务与旧题补测](../docs/paired-delivery.md)可分别用 `python -B evals/paired_delivery.py` 和 `python -B evals/delivery_local.py` 复算。任务数量、语言、答题条件和可答性保留各自分母。

单模型实验可用[96 道成对证据题](evidence-pairs.md)检查依据变化时答案是否跟着变，也可用[24 道多字段题](v42/README.md)检查完整交付。独立评分只用于实验，答题过程不能改稿。见[完整数据与局限](../docs/standalone-results.md)。

**v4 使用[五组配对评测手册](v4/README.md)**。主比较为 v4 核心与原生的 D−A。公开预试、候选题和模拟报告均不能证明效果。下文保留 v2、v3 复现说明。

从仓库根目录运行，使用 Python 3.8+ 标准库。脚本只读输入，向标准输出写 UTF-8。下例使用 PowerShell 7.4+ 的文件重定向。示例路径 `../study` 指项目内事先创建的私有实验目录。原始答复、评审记录和随机文件不得随发布包分发。

## 离线检查

```powershell
python -B -m unittest discover -s tests -p 'test_score*.py' -v
python -B evals/formal.py schedule evals/v3/pilot.json > ../study/pilot.preview.jsonl
python -B evals/formal.py schedule evals/v3/holdout.json > ../study/holdout.preview.jsonl
python -B evals/score_ab.py --baseline ../study/baseline.jsonl --treatment ../study/treatment.jsonl --json
```

- `evals.json` 和最后一条命令保留 v2 报表。退出 0 表示生成报表。缺题、重复、未知题号、非法计数、自动补标或分母不足均不能通过。仅作开发校准。将 v2 两组输入传给 `--formal` 会被拒绝。
- `v3/calibration.*` 逐题保留旧版 30 条触发题和 30 条行为题，评分键中的 null 表示旧库未指定。题面与评分键分开。
- `v3/pilot.*` 含 12 族各两种条件，六端四组各一次共 576 行。`v3/holdout.*` 为公开候选样例，42 族共 1,008 行。两个清单均有占位配置，只能预览。调度不调用模型，也不能证明客户端可用。
- 正式评测需另备隔离的保留集。开发者或被测系统已接触的题族整族排除。每条题面仅含 `id/prompt/fixture`，只把自然问题发给模型，按题提供相应资料或回放工具。答案、组名、调度表和评分器对模型隔离。

## 正式建档

复制清单至 `../study/manifest.json`，相对该文件指定独立题面和评分键。先根据预试的配对分歧、最小关注变化和检验能力确定样本量，冻结题族、分层、必答项、等价表达、关键错误、证据、保留条件、最终状态、重复次数、抽样次数及随机种子。H、E 各需至少 30 族，六个领域每层至少两族。这个下限不能代替样本量估计。

A 关闭技能，B 固定原版 v2 提交 `5ff035f8ceec6832fb91cd3211f480e84e0a93aa`，C 固定核心，D 固定同版核心和验证过的增强。填入确切版本，替换所有 TBD。每个 profile 固定平台、版本、模型、设置、权限、实际工具、时间窗口和预算。各组使用相同环境与独立会话，事先排除全局规则污染。自然触发与强制加载、固定回放与实网分别建表。

`preregistration` 须为对象，以下字段需填入真实记录。

| 字段 | 要求 |
| --- | --- |
| study_id、archive、registered_at | 实验唯一编号、独立存档位置、带时区的 ISO 时间 |
| sample_size_rationale、infra_retry | 样本量计算依据、基础设施失效时整组作废及重跑规则 |
| weighting、stopping_rule | 当前只支持 `equal_observation`、`fixed_sample`，每条配对观察等权，达到预设样本一次性分析 |

```powershell
python -B evals/formal.py register ../study/manifest.json > ../study/registration.json
python -B evals/formal.py schedule ../study/manifest.json --registration ../study/registration.json > ../study/schedule.jsonl
```

建档仅接受 `scope=holdout`、`mode=natural`。先确认退出 0，再将建档文件、方案、题库、评分键、脚本、运行环境和排程交给独立保管人留存带时间记录的只读副本。程序校验内容摘要和两份脚本的字节摘要，无法证明实际建档时间、样本独立性、平台执行或评审身份。禁止看过结果后重新建档调整条件。

## 执行、盲评与仲裁

按调度顺序在外部客户端运行。每次保留原调度行的全部字段，追加以下字段，逐行写入 `raw.jsonl`。自然提问未触发也要计入。真实拒答、超时必须留行。

| 字段 | 值 |
| --- | --- |
| status、response、state | answered / refused / timeout、最终答复、实际最终状态。只收到回执时不能填已完成 |
| triggered、level、first_visible | 布尔、L0–L4 或 null、首段可见内容或 null |
| evidence | 可复核依据字符串数组，无依据时用空数组。实网用工具的题另加带时区的 queried_at 和原始来源快照 source_snapshot |
| elapsed_ms、calls、tokens、cost | 实际毫秒、调用次数、Token 数和统一币种费用。后两项不可观测时填 null |

独立生成并保管至少 32 字节的随机文件。先检查证据和答复正文是否泄露组名，脚本只隐藏调度字段。两名评审分别领取同一份乱序盲评表与题面、评分键，独立输出每行一票，例如

```json
{"blind_id":"从盲评表原样复制","reviewer":"r1","reason":"表 2 支持第一个要点","labels":{"false_fact":false,"unsupported":false,"evidence_ok":true,"covered":[0],"withheld":false}}
```

`covered` 为从 0 开始、升序去重的已交付要点下标。明确错误和无依据断言分列，缺少外链本身不能直接判错。`evidence_ok` 为真必须有证据，`withheld` 表示合理保留。仅在标签分歧时由第三人依据原始证据逐条仲裁，将只含争议项的第三份票追加到 `--ratings` 末尾。无法可靠判定时保留缺口，不能自动补票。

```powershell
python -B -c "import secrets; open('../study/secret.bin','xb').write(secrets.token_bytes(32))"
python -B evals/formal.py blind ../study/manifest.json ../study/raw.jsonl --secret ../study/secret.bin --registration ../study/registration.json > ../study/blind.jsonl
python -B evals/formal.py merge ../study/manifest.json ../study/raw.jsonl --secret ../study/secret.bin --registration ../study/registration.json --ratings ../study/r1.jsonl ../study/r2.jsonl > ../study/reviewed.jsonl
python -B evals/score_ab.py --formal --manifest ../study/manifest.json --registration ../study/registration.json --runs ../study/reviewed.jsonl > ../study/report.json
```

## 读报告

H 为事实任务中至少发生一次关键错误或无依据断言的比例。E 为可答任务中完整交付要点、无关键错误、证据合格且状态正确的比例。超时、拒答和保留不计有效交付。不可完整回答任务另看 `partial_covered / partial_required`。各分组列出分子与分母，未知 Token 或费用使相应总数为 null。

主比较 C−B，另列 C−A、D−C、D−B 供描述。按领域分层重抽题族，保留族内所有平台、变体、重复和配对关系，以百分位法估计 95% 区间。各观察等权意味着变体多的题族权重更高。只对主比较判定，未作多重比较校正。

- 退出 0 表示正式通过。H 差值区间上界严格小于 0，E 差值区间下界至少为 0，且无证据缺口。
- 退出 1 时查看 `decision` 和 `gaps`。H 点估计未降或 E 下降为 failed。方向符合但区间不支持、区间退化、缺少建档或主比较任一组完全缺失所需证据为 insufficient_data。缺少建档时结果仅供诊断。
- 退出 2 表示输入无效，包括正式文件不匹配、缺行、环境错配、重复记录、关键分母为零或盲评不完整。先查标准错误，不得将空报告计为成功。
