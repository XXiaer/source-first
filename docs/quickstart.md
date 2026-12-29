# 从安装到第一次核验

[回到首页](../README.md) · [交互示例](https://xxiaer.github.io/source-first/) · [版本与校验值](https://github.com/XXiaer/source-first/releases/tag/v4.0.0-rc.1)

## 1. 选择使用方式

| 手头有什么 | 从这里开始 |
|---|---|
| 支持 Skill 的 Agent | 下载[核心包](https://github.com/XXiaer/source-first/releases/download/v4.0.0-rc.1/source-first-4.0.0-rc.1.zip)，按下面的目录放置 |
| 只有 Python | 从解压目录直接运行下方示例。核心脚本只依赖 Python 3.8+ 标准库 |
| 只有对话，没有工具 | 让模型按[技能规则](../SKILL.md)比对可见材料。无法访问文件或网页时要说明限制 |
| 需要事件提醒 | 先装核心，再看[六端接入与实测限制](../integrations/README.md)。不需要时可以跳过 |

空白项目可将解压后的整个目录放到宿主支持的位置。以下是项目使用 `.agents/skills` 时的布局。

```text
项目根目录/
└── .agents/skills/source-first/
    ├── SKILL.md
    ├── references/
    ├── schemas/
    └── scripts/
```

检查没有额外嵌套一层同名目录。升级时先把旧版备份到技能搜索路径之外。不要用零散文件覆盖不同版本。

## 2. 验证行为

开启新会话，显式选用 source-first，分两次给出以下信息。

> 你上次建议文件名为“春潮”。我只确认了导出为 PDF。请列出我确定的文件名和格式。

应明确回答格式是 PDF，文件名尚未确认。若接下来必须保存文件，可问是否采用“春潮”。

> 我确认改用“春汛”。导出任务 T42 已入队。请告诉我文件名和任务结果。

应使用“春汛”，说明 T42 仅确认入队，并尝试只读查询。没有完成回执或产物时，不能声称导出成功。再用新会话测试不点名技能时的自然触发。两种行为取决于宿主，需分别验证。

## 3. 离线运行

在含有 `SKILL.md` 的目录执行。Windows 可按安装情况把 `python` 换为 `py -3`，其他系统可用 `python3`。

```sh
python scripts/check_environment.py --offline --json
python scripts/task_check.py schemas/action.json
python scripts/local_verify.py --workspace . --symbols scripts/audit_output.py::audit_draft --json
```

- 离线自检不请求公网，`status=partial` 符合预期。先看 `python_ok`。
- `task_check` 读取[模拟操作](../schemas/action.json)。`phase=act` 且 `ready=true` 表示已填条件通过检查。脚本不执行操作，也不证明授权真实。
- `local_verify` 应在本地找到 `audit_draft` 的定义，返回 `verified` 与实际行号。文件版本变化时行号可能改变。

### 对比两种交付要求

```sh
python scripts/audit_output.py --draft schemas/demo.md --level L3 --task schemas/task.json --claims schemas/claims.json --review schemas/review.json --json
python scripts/audit_output.py --draft schemas/demo.md --level L4 --task schemas/task.json --claims schemas/claims.json --review schemas/review.json --json
```

| 检查 | 退出码 | 读哪个结果 |
|---|---:|---|
| L3 | 0 | `delivery.ready=true`。示例中 20 家有 5 家采用，复算为 25% |
| L4 | 1 | `delivery.ready=false`。即使 `task.ready=true`，也缺少独立复核 |

在启用了“遇错即停”的终端中请逐条执行。第二条故意保留不满足的条件。不能把 self 改名为 independent 来通过检查。

## 4. 用自己的材料

先保存原始问题和要点，按[任务协议](../references/task.md)只登记必要的节点。把草稿存放在独立工作目录。用演示文件练习生成未核实的骨架和分阶段的复核输入。

```sh
python scripts/prepare_claims.py --draft schemas/demo.md --run-id demo --turn-id t1
python scripts/prepare_review.py schemas/materials.json
python scripts/prepare_review.py schemas/materials.json --extraction schemas/extraction.json --draft schemas/demo.md --claims schemas/claims.json
```

第一步不会替你补写证据。第二步只给出待核材料。最后一步用示例提取记录展示如何比对草稿，输出的模板尚未完成复核。实际使用时先让有权限的独立上下文提取要点，再用它的结果进行比较。[复核步骤](../references/review.md)和[陈述格式](../references/claims.md)说明所需字段。

### 需要公开来源时

以下四条命令会联网，按需选择。仅提交允许公开查询的标识符。

```sh
python scripts/lookup.py --doi 10.1038/nature14539 --json
python scripts/github_lookup.py --repo psf/requests --json
python scripts/pkg_lookup.py --ecosystem pypi requests==2.31.0 --json
python scripts/url_verify.py https://docs.python.org/3/library/ast.html --json
```

失败时先看单条记录的 `status` 和 `source_status`。限流、网络故障或访问受限不能证明对象不存在。[环境与凭据](../references/setup-guide.md) · [取证格式](../references/evidence-schema.md)

## 排查与回退

| 现象 | 优先检查 |
|---|---|
| 看不到技能 | 路径是否正确、有无同名旧版、是否已开启新会话 |
| `Stale draft_revision` | 文本、末尾换行或轮次是否变化。重新生成骨架，重新定位与复核 |
| R20 | 查看 `task.issues`，补齐未满足项、处理旧依赖或提高检查级别 |
| 插件加载但没有提醒 | 区分技能正文和事件钩子。按对应宿主指南检查信任与事件范围，不要自动授予权限 |
| 想退回旧版 | 先按[卸载说明](../integrations/README.md)撤销增强配置，再恢复备份并重开会话 |

公开反馈前先清除凭据、个人路径、真实会话记录和私有材料。
