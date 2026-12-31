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

## 对照不同语言和数值推算

- 数量旁的单位和口径必须成对保留。`USD`、`EUR` 和 `CNY` 分别核对。只写 `$` 时不要擅自指定币种。人数、人次、问卷份数和订单数不能混用。`percentage points` 表示百分点。序号“第二份”不能证明数量是两份。
- 对照计划与结果时，把条件句完整保留。用相同任务编号、版本、功能或发言人定位原句。即使一个版本支持导出，也不能把相邻版本的导入能力写到该版本上。
- 离线检查器可识别部分明确写出的均分、整单加减项、同日时间差、抽样与回收、到场与去重。先查是否还有损耗、跨日、税费、折扣上限、不同分母或交叠人群。缺输入时说明缺口。需要外部事实时不能用数字恰好相等代替核实。
- 用原始记录独立复算。整单运费仅加一次，净时长只扣实际休息，去重人数只减有依据的交集。计算看似正确时，还要回查主体、时间与适用人群。静态提示和放行都可能出错。关键推算用下方的结构化输入核对，再按[复核协议](review.md)检查语义。

## 先绑定材料，再判断支持程度

`--materials` 启用封闭材料检查。仅在 L2 及以上离线使用。不要混入 `--evidence` 或 `--live-check`。与陈述包合用时，所有观察的编号和原文都必须匹配输入材料，不能用另一来源的 `evidence_id` 覆盖。用户问题中的暗示不参与核对。材料包不能替代真实操作的工具回读。需要外部取证时改用常规证据模式。

计算可声明与两个 `operands` 一一对应的 `operand_units` 和 `operand_refs`。例如观察 `o1` 记录 20 家中有 5 家采用，计算 `5 ÷ 20` 的输入依次为 `["5", "20"]`、`["家", "家"]`、`["o1", "o1"]`。两个等值输入仍需两个原文位置。加减法要求输入和输出同单位。比例及增长比较要使用相同输入单位。百分点差使用两个百分比。复杂换算、含税口径和不同币种先按实际依据转换或保留疑问，不得只为通过而替换单位。

草稿中一条核实过的句子不能替另一条未核实的状态、用户确认或数字担保。引语应保留否定、可能性和原说话人。出现 R19、R21 或 R22 时复查相关原文和[必答项](coverage.md)。只看到一项命中并不能证明其他句子正确。

## 从单步换算到多步计算

[原文](../schemas/length-materials.json)给出 6 段绳子、每段 1.25 米，不计损耗。[草稿](../schemas/length.md)写总长 7.5 米。第一条命令现在能识别这个明确的单步乘法。正确答案通过静态检查，但 `delivery.ready` 仍为空。改成 8.5 会触发 R19。再用[计算记录](../schemas/length-claims.json)复算同一份草稿。第二条命令应得到 `delivery.ready=true`。把结果改为 8.5 并按新稿重建对应的修订号和记录，乘法仍不成立，会得到 `contradicted`。

```sh
python scripts/audit_output.py --level L2 --draft schemas/length.md --materials schemas/length-materials.json --json
python scripts/audit_output.py --level L2 --draft schemas/length.md --materials schemas/length-materials.json --claims schemas/length-claims.json --json
```

计算器负责核对字面输入和算术。每段单价、每人份额、天数或长度的物理意义仍需复核。只有从原始材料确实能推导时才登记计算，不能用猜测补齐缺失的分母、倍数、折算关系或关联条件。对多步推导，按真实证据拆分并分别核查。风险较高时还要独立复核。

### 数量乘单价再加运费

[原始订单](../schemas/order-materials.json)约定 4 本画册、每本 18 元、整单运费 9 元。[草稿](../schemas/order.md)只写了 81 元。不要为了让数字能在原文中找到而改写原始材料。先核实运费按整单收取，再按[计算记录](../schemas/order-claims.json)把每本价格乘数量，加一次运费。

```sh
python scripts/audit_output.py --level L2 --draft schemas/order.md --materials schemas/order-materials.json --claims schemas/order-claims.json --json
```

这份记录中的 `steps` 是可复算的公式。每项只含 `operation`、`unit`、`inputs`。第一步引用同一观察中的 4 本和 18 元，输出为元。第二步以 `{"step": 0}` 引用第一步的精确结果，再加观察中明确出现的 9 元。若把运费、税费或币种换成另一份材料的值，仍需重新验证原始订单和适用条件。

- 观察输入为 `{"ref":"order","value":"18","unit":"元"}`。每个输入应能在对应原文唯一定位。若同一条记录里同值同单位出现多次，先按真实位置拆分原文，保留必要的标签与上下文。不得伪造或复制凭据。
- 最多 12 步，后一步只能引用之前的结果。所有已列观察和中间值都必须用到。禁止重复计入同一数值位置。简单的二元 `operands` 写法仍可用，不能与 `steps` 混填。
- 加减须同单位。件数乘单价、两条同单位长度相乘、费率与相应数量相乘要核对结果单位。`convert` 只接受一个输入，只做已定义同量纲换算。`ratio_percent` 要求兼容分母，`percentage_points` 两项都须为百分比。算式使用精确分数，只有最终结果按可选 `decimal_places` 舍入。
- 每个计算范围只写一个数值结论。是否获批、是否已经付款、适用对象和时点要另外取证。算式不能证明业务定义、公式选择、原始数据或最终状态一定正确。计算结果和草稿相悖为 `contradicted`。依据不足、单位不兼容、引用异常、除零等均不能通过。

## 结果与限制

`--level L4` 使用 L3 静态规则，再强制要求独立意见。`requested_level` 记录请求强度，`level` 表示静态等级。`static_passed` 只表示静态规则无 error。没有 `--claims` 时 `delivery.ready` 为空，不能宣称全面核验。传入陈述后，`passed` 与退出码反映综合结果，`delivery` 列出每条判断、遗漏行号、动作和修订号。退出码 0 为本次范围内通过，1 为需处置，2 为输入有误，3 为在线补查全部失败。

脚本依赖宿主忠实填写观察和复核意见，无法认证模型身份。文本扫描只能发现局部模式。长句、多主体、表格、翻译、多步计算和否定句尤其需要人工或模型复查。不要通过扩大 span、伪造结果或删除必答项获得通过。
