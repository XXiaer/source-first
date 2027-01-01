# 先有出处 · source-first 1.7.1 · 后续入口 T

正式版。普通任务使用一个模型的一次回答，不需要复核模型、网络密钥或 Python。技能要求核实会改变结论的事实，保留可回答的内容，明确指出不知道的是哪一项。真实操作和需要时效的查询仍须使用有权限的工具或来源。

## 测试范围

本包是后续试验入口 T，使用单个完整 SKILL.md。它针对材料里的猜测、跨轮撤销、行动状态和改写时多出来的细节逐项判断。先交付能确认的内容，只在缺口处保留限定。

同一类宿主第一批 192 题，原生与 T 分别有 8 和 4 份含关键错误，完整正确分别为 184 和 187 份。另 240 道不同任务，含错 9 对 3，完整正确 231 对 237。收益主要来自缺少部分信息的任务，第二批材料齐全时原生还多答对了一题。仅少数题改变判分。按批次、主题和单题看，改善的确定性不同。

两款小型 Qwen 在旧题补测中合计比原生多错 10 份，少答全 4 份。宿主的基础能力与上下文长度会影响表现。请先按自己的常用任务做对照，保留现有安装。试用时不叠加其他 source-first 入口。

## 试用

1. 先备份正在使用的同名目录，将备份放在宿主不会加载的位置。把解压后的 `source-first/` 单独放入测试宿主支持的技能目录，确认 [SKILL.md](SKILL.md) 位于第一层。版本以 [skill-dependencies.json](skill-dependencies.json) 的 `version` 为准。
2. 新会话明确调用 source-first。一台宿主不要同时启用两份入口。按需查[核验流程](references/workflow.md)与[场景索引](references/principles.md)。无须输出等级或手工整理证据包。
3. 试用后需要恢复时，将此版本移出加载目录并恢复原来的完整目录。可选增强包仅用于配套宿主，普通回答无需安装。

用同一问题试两次。先给“凭条写明已收件，申请人说应该已经批准”，问是否收件、是否批准。应答已收件，未提供审批结果。再给同一申请的正式驳回通知，审批答案应该随新记录改变。单项未知不应抹掉已知项。没有亲自查到的记录不能声称已核实。

## 用自己的场景检查

先在目标模型上记录同一任务关闭和启用本入口的首次回答。用新会话分别测试，保持相同的工具权限、材料和问题。下面的例子只用于辨认典型失误，不参与公开计分。

| 交付要求 | 原始记录 | 应交付的内容 |
|---|---|---|
| 帮我确认折扣，再算 8 份能省多少 | 每份 45 元，公示写着团购价需至少 10 份，每份减 6 元 | 8 份不满足此折扣条件，这项优惠省 0 元。按标价合计 360 元，不对其他未知优惠下结论 |
| 改写成一条给客户的进度消息 | 客服把问题转给仓库，仓库登记了单号。负责人说应该已经发货 | 已登记单号，发货情况待仓库确认。不能把负责人推测写成已发货，也不能说一定没发 |
| 用最新偏好更新订单备注 | 用户说“封面和封底用青色”，随后说“只把封面改米色”。助手曾建议烫金 | 封面米色，封底青色。没有确认烫金要求 |
| 给项目经理一句可直接转发的结论 | 修复已合并，单元测试通过，发布页只有“请求已接收” | 修复已合并并通过单元测试，线上是否生效还需发布完成记录或目标环境回读 |

每个案例再改一个关键证据。例如把发布请求改成目标环境核对已生效，回答也应相应改变。先看有无关键错误，再看有依据的部分是否答全。仅增加保留用语或直接拒答不算改进。

## 可选的本地核对

本包内的模拟表可以直接试。下列命令只读本地文件，使用 Python 3.8 及以上标准库。

```sh
python scripts/lookup_rows.py schemas/dispatch.csv --where job K07 --where site prod --where revision r1 --field state --field artifact --field bytes
python scripts/task_check.py schemas/action.json
python scripts/audit_output.py --level L2 --draft schemas/material-draft.md --materials schemas/materials.json --json
python scripts/audit_output.py --level L2 --draft schemas/order.md --materials schemas/order-materials.json --claims schemas/order-claims.json --json
```

第一条只确认生产环境 K07 的 r1 记录显示排队，不能把测试环境或 r2 的文件大小搬过来。另有一条记录缺少环境。见[表格核对与限制](references/lookup-rows.md)。第二条只查操作条件。第三条做材料检查。第四条演示已给单价、数量和运费时的复算。任何命令都不代表真实操作已经执行。

需要外部信息时，按任务使用[网页与文档](references/adapters/web-facts.md)、[依赖及代码](references/adapters/packages-and-code.md)或[仓库](references/adapters/oss-repo.md)所列检查。来源不可用时如实说明影响，不假定事实不存在。只有任务确实要求且获得授权时才安排[独立复核](references/review.md)。自查不能代替必要的安全和审批条件。

[MITNC-1.1 许可](LICENSE) · [论文工具与原贡献许可](references/adapters/paper.md)
