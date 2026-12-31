# 可选的宿主接入

核心 Skill 可独立使用。此目录把六种宿主事件送入同一套本地规则，默认关闭自动续跑。请把它和同版本的 `scripts/` 放在同一父目录，在该父目录执行下列命令。需要 Python 3.8+ 和标准库 SQLite。桥接器不联网、不调用模型、不需要额外密钥。宿主接受续跑请求后，可能产生新的模型用量。

## 选择一个客户端

| 接入说明及样例 | 桥接器能读取的内容 | 配置提供的动作 |
| --- | --- | --- |
| [Codex](codex/README.md) | UserPromptSubmit 的提示、Stop 的最新答复 | 加入提醒，静态检查，可选续跑 |
| [Claude Code](claude-code/README.md) | UserPromptSubmit 的提示、Stop 主答复或 SubagentStop 收尾文本 | 加入提醒，分开检查，共享会话返修预算，可选续跑 |
| [Cursor](cursor/README.md) | sessionStart、afterAgentResponse 消息和 stop 状态 | 加入提醒，关联相同会话与生成编号，可选续跑 |
| [Antigravity](antigravity/README.md) | 会话启动、初次调用、结束原因、后台空闲状态 | 注入提醒，区分等待和结束 |
| [GitHub Copilot CLI](github-copilot/README.md) | 会话启动及初始提示、主任务结束信号、部分子任务答复 | 加入提醒，只检查带正文的子任务 |
| [OpenCode V2 与 V1 试验模板](opencode/README.md) | 请求上下文、工具执行状态 | 加入提醒，V2 另观察成功或失败信号 |

前置提醒优先利用已有信息，只在缺口影响结果或风险时提问，继续不受影响的工作。涉及外部操作时，先核对授权、对象和成功条件，再只读确认结果。仅有回执时保留待确认状态。支持读取提示的事件通过中英文关键词选择指代、操作范围、避免重复执行、材料、数字、记忆和操作结果七类固定语句。这些信号可能漏报或误报，不会授予权限、执行操作或复制用户原话。提醒独立于核心技能，加载提醒不等于加载整份技能。

4.1 的事件只加入匹配的固定提示。回放不会下载原始材料，也不会代为执行 `--screen`、传送草稿或调用独立复核者。使用宿主已经获准访问的材料时，另按[复核流程](../references/review.md)准备独立输入。下方历史记录对应 4.0 预发布版，4.1 的桥接逻辑通过离线事件测试。

## Windows CLI 实测边界

2026-12-29 在临时项目和临时用户目录运行下列真实客户端，用本机回环地址提供固定响应。只检查请求包含的标记、事件顺序和配置移除结果。未连接真实模型、变更项目或钩子信任、访问外部来源或实际部署。各页另列离线事件回放，不能由此推断自然触发率、独立复核效果、其他版本或桌面端表现。

| 客户端 | 实际观察 | 限制 |
| --- | --- | --- |
| Codex CLI 0.179.0 | app-server 显式指定技能后请求含正文标记 | 临时用户钩子未授信，未见提醒 |
| Claude Code 2.1.322 | 项目提醒生效，显式技能与一次返修均可观察 | 首段文本已先于返修事件输出 |
| GitHub Copilot CLI 1.0.98 | 临时用户钩子加入提醒，显式 skill 工具加载正文 | 单独项目配置未见提醒，主答复无正文 |
| OpenCode CLI 1.18.19 | 见 [V1 和 V2 记录](opencode/README.md) | 两种接口须分开验证 |
| Cursor、Antigravity | 仅本地事件回放 | 未运行原生客户端 |

任何一端都不保证在首次展示前拦截。打开续跑会产生新的请求，无法撤回已发出的文本。

## 安装、升级与回退

1. 选择已存在的可信项目目录，用下列命令预览文件路径、拟执行动作和完整内容。把 `./demo` 换成项目目录，把 `codex` 换成上表相应目录名。
2. 核对 Python 和桥接器的绝对路径，再用 `--apply` 写入。重新加载宿主，在其项目设置中确认钩子已获准运行。不要把含本机路径的文件和本地状态提交到共享仓库。
3. 相同内容重复安装返回 `unchanged`。遇到不同配置会拒绝写入或删除，先备份原文件，按预览在对应事件数组中手工合并，卸载时只撤销自己加的项。若移动了本组件或 Python，先从原位置按原参数卸载，再在新位置生成配置。
4. 卸载时先预览，再执行最后一行。重新加载后检查原钩子和核心技能。工具保留状态库和空目录，全部相关会话结束后才可清理本组件创建的状态库。升级前保留原版目录，回退时按相同流程重新启用原版。

```sh
python -IB integrations/configure.py codex --project ./demo
python -IB integrations/configure.py codex --project ./demo --apply
python -IB integrations/configure.py codex --project ./demo --remove
python -IB integrations/configure.py codex --project ./demo --remove --apply
```

## 诊断与返修

`bridge.py` 从标准输入接收一个不超过 1 MiB 的 UTF-8 JSON 对象。标准输出只写宿主响应，标准错误提供状态及最多三处行号和规则编号。宿主可能隐藏标准错误。调试时用 `--inspect` 查看完整诊断，不能把该格式接入宿主。以下命令适用于 PowerShell。

```powershell
Get-Content -Raw -Encoding UTF8 tests/fixtures/integrations/codex.json | python -IB integrations/bridge.py codex --inspect
python -IB -m unittest discover -s tests -p "test_integrations*.py" -v
```

- 有正文时运行 L2 静态检查。`checked` 仅表示未发现静态错误。`review` 表示有待核对项。事件不提供证据索引，未登记的链接、包版本、代码位置或数字只提示，不单独触发续跑。需要证据核验时另运行 `python scripts/audit_output.py --draft draft.md --evidence evidence.json --level L2 --json`。
- 仅前三端可在配置命令的预览、安装和卸载时都追加 `--allow-followup --used-repairs 1`。这里的 1 表示此前已用一轮，可取 0、1、2，默认 0。配置值固定，宿主无法自动得知核心或其他端的实时消耗。只在预算已知且能预留剩余轮数时启用，无法可靠同步时保持默认。直接运行桥接器还需指定 `--state`。仅 R08 的敏感令牌、检索或相似度声明可请求复核，反馈只携带位置、规则号和固定要求。
- 每个目标最多请求一次，累计两轮停止。状态保存在项目根目录 `.source-first-<平台>.sqlite`，仅含标识摘要、稿件摘要、计数和诊断，不存原文。不要在会话中途切换或删除状态库。无正文、归属不明、取消或已续跑的事件不请求继续。非法输入、数据库异常或审计异常仅诊断，宿主仍可能展示原答复。
- 真机验收请分别记录客户端及版本、系统、模型、日期、启用方式、自动和手动触发、首次可见文本、最终答复、实际工具状态、耗用轮次及卸载结果。用隔离部署样例区分只有任务号和已有目标环境回读两种情形。另测取消、超时、断网、并发和脚本缺失。不可观测的字段写明未知。
