# 结构化陈述与复核协议 4.0（兼容 3.0）

取证继续使用 [Evidence 2.0](evidence-schema.md)。每一轮审计绑定一版 UTF-8 草稿、一份陈述记录、零到多份取证 JSON 和可选的一份复核结果。协议校验结构和已提供内容的一致性，不能证明输入来源真实。原始工具事件、用户授权和最终状态由宿主核实。

## 实际运行

在技能目录下运行。用隔离目录保存稿件。以下示例使用包内的演示资料，数值只用于演示。

```sh
python scripts/prepare_claims.py --draft schemas/demo.md --run-id demo --turn-id t1
python scripts/audit_output.py --draft schemas/demo.md --level L3 --claims schemas/claims.json --review schemas/review.json --json
python scripts/audit_output.py --draft schemas/demo.md --level L4 --claims schemas/claims.json --review schemas/review.json --json
```

第一条命令仅生成待填写的骨架，没有证据且不能直接通过。第二条应通过。第三条因只有自检而要求返修。新稿用第一条命令生成修订号和候选范围，按语义拆分复合句，移除不含事实的标题、说明等候选项，补全主体和证据。修改正文后重建定位及复核记录。不要手猜修订号。

## 数据约定

- 陈述和复核必须使用相同的 `schema_version`，可取 `4.0` 或 `3.0`、`run_id`、`turn_id`、`draft_revision`。修订号为将 CRLF 统一成 LF 后的完整草稿 UTF-8 SHA-256，小写十六进制，末尾换行计入。ID 使用字母、数字、下划线、点和连字符，最多 96 字符。
- 陈述文件包含 `claims`、`observations`、非空 `required`。后者列必答陈述 ID。所有已登记陈述均检查。可用 `author_id` 标明起草者。可带 `used_repairs`、`changed`、`cancelled`。脚本不能从草稿还原没被写出来的用户要求，宿主必须对照原问题补查遗漏。
- 每条陈述指定 `claim_id`、`subject`、`predicate`、`kind`、`span` 和 `evidence_refs`。位置为 Unicode 码点的零基左闭右开区间，引用为观察 ID 列表。可带 `conditions`、`risk` 和 `as_of`。后者为 ISO 8601 带时区的最低取证时间，也用于核对适用时点。观察或原记录可带含起点、不含终点的 `valid_from` 和 `valid_until`。未指定 `as_of` 时使用观察时间。
- 每条观察指定 `observation_id`、`origin`、`location`、`observed_at` 和 `outcome`。状态沿用取证枚举。直接观察可来自 material、user、browser、tool、readback，填入最短必要 `text` 或经核对的状态。脚本取证则指定 `evidence_id` 并传入相应 `--evidence`，以原记录和其证据范围为准。匹配为空或重复均不能支持结论。
- 复核文件的 `reviews` 按条写明 `claim_id`、`review_mode`、`verdict`、`reason` 和相同的 `evidence_refs`。同模式多位复核者需各有 `reviewer_id`。判断为 supported、contradicted、insufficient 或 conflict。不要保存内部思维链。复核内容必须与当前证据一致，证据变化后重新复核。

## 陈述类型

| kind | 必须补充 | 判断方式 |
|---|---|---|
| fact、inference | 证据文本及语义复核 | 检查关键数值，复核原文支持、限制条件和推理 |
| quote | 原文，必要时 value | 逐字匹配。引用之外的结论还需语义复核 |
| field | field、value 字符串 | 对照题录或 raw_ref 的同一字段。可用 title、version_or_date、year、authors、author_count、license、latest_version、lineno |
| calculation | operation、两个十进制字符串 operands、结果字符串 value、unit | sum、difference、product、ratio、ratio_percent、growth_percent、percentage_points。增长与百分点按起点到终点，其余按输入顺序。可选 decimal_places 为 0–12，按偶数舍入。分母为零时保留意见 |
| execution | 陈述与观察的 target、state | attempted、accepted、tested、failed、rolled_back、cancelled、confirmed。confirmed 需要 readback。工具观察字段只能来自本任务实际事件 |
| lookup_failure | 单条失败观察 | 仅说明指定目标本次 source_failed 或 blocked，兼容旧稿 fact 类型的明确失败披露 |

## 如何绑定草稿和证据

- 生成器默认产生 4.0 骨架。升级旧稿时同时更新陈述、复核两份文件的版本，并按 [独立复核约定](review.md) 登记反证检查。4.0 的任务包可与 3.0 陈述一起使用。
- 可在上述审计命令追加 `--task task.json`。只接受 `phase=deliver`、修订号与本稿相同的任务。若附陈述，任务和陈述的 `run_id`、`turn_id` 也必须相同。格式或绑定错误返回 2。任务未满足触发 R20，返回 1，按 `task.issues` 处理。
- 对事实和推断，可填 `population`、`statistic`、`quantifier` 指出原句中的人群、统计口径及量词。需同时在草稿与证据中找到。允许常用同义词，如“实验组”和“试验组”、“平均”和“均值”。“试点用户均通过”不能直接外推成“所有用户通过”。
- 数值需在同一分句中核对指标、方向、单位和范围。三成和百分之三十对应 30%，千分之五对应 0.5%，一万二千人对应 12000 人，翻一番按增长 100% 处理。百分点与百分比有别。口语省略如“一百二”不猜数值，需改写后复核。
- “查询 coralbox 失败，暂不判断”可以由相应失败观察支持。另起陈述登记其他结论。不得用失败证明从未上架。执行类按同目标全部可用事件的时间排序，同一最新时间状态矛盾记 conflict。受理不证明完成，后续回滚或取消也会阻止使用旧成功回执。
- L2 以上的静态审计会检查相应的范围越界、受理冒充完成、查询失败后断言不存在，分别使用 R16、R17、R18。传入陈述后，由逐项绑定的结构化检查处理数值和执行状态，未获支持记 R13。R14 仅提示部分可识别的漏登内容。

## 结果与限制

`--level L4` 使用 L3 静态规则，再强制要求独立意见。`requested_level` 记录请求强度，`level` 表示静态等级。`static_passed` 只表示静态规则无 error。没有 `--claims` 时 `delivery.ready` 为空，不能宣称全面核验。传入陈述后，`passed` 与退出码反映综合结果，`delivery` 列出每条判断、遗漏行号、动作和修订号。退出码 0 为本次范围内通过，1 为需处置，2 为输入有误，3 为在线补查全部失败。

脚本依赖宿主忠实填写观察和复核意见，无法认证模型身份。文本扫描只能发现局部模式。长句、多主体、表格、翻译、多步计算和否定句尤其需要人工或模型复查。不要通过扩大 span、伪造结果或删除必答项获得通过。
