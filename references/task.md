# 任务检查协议 4.0

先按[核验流程](workflow.md)定级。交付涉及多项材料时可预先声明[必答项](coverage.md)。只在需要追踪多项依赖、记忆或操作状态时建包。简单问答直接使用[核验索引](principles.md)。宿主负责提供可核对的真实材料。脚本无网络、无持久化、无操作权限，不会修改任何目标。

## 最小流程

在技能根目录运行。所有示例只使用虚构记录。

```sh
python scripts/task_check.py schemas/action.json
python scripts/task_check.py schemas/task.json
python scripts/audit_output.py --draft schemas/demo.md --level L3 --task schemas/task.json --claims schemas/claims.json --review schemas/review.json --json
```

[行动示例](../schemas/action.json)模拟已明确授权的测试环境部署，检查通过也不会部署。[交付示例](../schemas/task.json)与演示稿绑定。把其中 `report` 改成 `pending` 后任务返回 1，交付审计产生 R20。换稿、换轮或换任务却复用旧记录会返回 2。把第三条命令改为 L4 时示例缺少独立复核。

`task_check.py -` 从标准输入读 UTF-8 JSON。退出 0 表示本阶段所需节点通过，1 表示有待处置项，2 表示输入无效。`level` 是规则建议的最低等级，`signals` 给命中原因。关键词可能误报或遗漏。宿主应依据真实后果补充风险。`ready` 只覆盖已登记的本阶段条件，不能代替事实验证、人工授权或最终审计。

## 维护任务记录

使用[结构定义](../schemas/task.schema.json)。声明 `schema_version="4.0"`、`run_id`、`turn_id`、`project`、`phase`、`nodes`、`required`。ID 使用字母、数字、点、下划线或连字符，最长 96 字符。节点数 1–4096，`id` 唯一。`depends_on` 只写直接前置 ID，不可成环。`required` 列本阶段必须成立的结果，自动追溯其依赖。新一轮更新 `turn_id`。取消设 `cancelled=true`，立刻停止。

- `plan` 核对需求与前提，允许尚未交付的工作存在。`act` 将本次要做的动作放入 required，重新检查该目标与授权。`deliver` 逐项核对结果，必须带当前草稿的 `draft_revision`，生成方式见[陈述协议](claims.md)。
- 按需传入 `prompt` 和节点级 `risk`。如果含时间记录，传入可信的 `as_of`。全部时间使用带时区 ISO 8601。`valid_from` 含起点，`expires_at` 不含终点。不要用机器猜测的日期或刷新旧数据的时间戳来续期。
- `issues` 给出节点、动作和原因，`invalidated` 指依赖失效的节点。`independent` 是本轮所需集合以外、当前未阻塞的节点，仍需独立判断有无执行权限。`questions` 是去重后的问题建议。展示前按场景合并，避免暴露内部 ID。
- `stop` 停止相关动作。`correct` 更正错误并复查受影响结论。`ask` 询问用户才能提供的信息。`verify` 自主核实。`complete` 补交已确认的缺项。`recheck` 在更新依赖后重算。`proceed` 仅表示本阶段没有检出阻塞。

## 按节点类型填报

| kind | 记录方法 |
|---|---|
| requirement | `state` 为 confirmed、fulfilled、pending、ambiguous、superseded。ambiguous 必填 question。交付时必须 fulfilled，包括已明确说明无法完成的部分是否满足请求，需要宿主判断 |
| memory | 保存 speaker、scope、source、key、value、seq。只采纳 user 与 `user:原消息位置` 一致的当前项目或 global 记录。同一 key 按全局非负整数 seq 排序。撤回填 revoked。到期、撤回、同序冲突均不得悄悄恢复旧偏好 |
| evidence | origin 是原始来源标识，location 是出处位置，subject 是精确字段，status 沿用取证状态。verified 需字符串 value。失败记录只有 use=disclose 能用于披露失败，不能支持事实。可写 scope、observed_at、valid_from、expires_at、superseded |
| assumption | state 为 verified、unknown、refuted、conflict、superseded。已核实的前提必须有关联依据 |
| decision | state 为 supported、unknown、rejected、superseded。事实依赖直接 evidence。偏好声明 basis=preference，并用 key、value 对照用户记忆。推导用 basis=derivation，依赖已核前提或决定，另写 rule。脚本仅检查依赖和规则是否存在，逻辑正确性另行复算 |
| action | project、target、version、verb、operation_id、goal 必填。详见下节 |

一个 evidence 代表一个原子字段。优先为结论填写 subject 与 value，明确 population、relation、quantifier、metric、unit、direction、period、version 等范围。不同计量口径先换算再比较。`min_sources` 按不同 origin 去重，转载和原文使用同一 origin。`fresh_after` 要求来源有不早于该时刻的 observed_at。相同范围有冲突时补查，保留旧记录并标明已被哪条证据取代。不要为通过检查删掉反证。

图像通道用 pixels 或 ocr，视频用 frames、sound 或 subtitles，音频用 sound 或 transcript，PDF 用 page、text 或 ocr，表格用 cell、values 或 formula。填写 modality、asset 和 channel。音视频传秒数区间 `interval=[起点,终点]`，左闭右开。PDF 和表格另填 region，图片局部观察也应填。结论只可使用覆盖它的区间和相同区域、通道。脚本不解码原始媒体。

## 防止重复操作和虚报完成

1. `authorizations` 各条包含与动作完全相同的 project、target、version、verb，status 为 granted 或 revoked，授权出处为 `user:位置`。撤销优先。不同目标、环境、版本或操作需重新核对。示例字段没有证明力，必须核实实际授权。
2. 对 irreversible=true、动作风险为 L4 或命中高风险提示的动作，`preflight` 需指向直接依赖中的当前回读 evidence。要求 scope 为当前项目、target 和 version 一致、origin=readback、value=ready，并带 observed_at、expires_at 与任务 as_of。宿主负责判断准备条件和独立复核是否真实满足。普通动作也可显式要求 preflight。
3. `events` 逐条保留同一范围、operation_id、非负整数 seq、source 和 status。状态用 attempted、accepted、timeout、tested、verified、failed、rolled_back 或 cancelled。来源用 `tool:位置` 或 `readback:位置`。编号不能复用。超时先查原操作，相同范围换号也不能绕过未决请求。
4. goal=accepted 只承诺提交，goal=verified 要求真实回读后才能记录 verified。交付时同项目同目标最新事件必须唯一且与本次操作匹配。其他版本的后续发布、撤销、回滚都会使旧成功记录失效。陈述包中最终成功对应 confirmed 与 readback。不要把任务包的 verified 直接复制成陈述观察。
5. 记录缺失就明确说明已知状态。重新检查前先取当前读数。状态报告本身不要求补做一次原操作。
