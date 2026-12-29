# Claude Code 项目接入

[官方接口](https://code.claude.com/docs/en/hooks#stop-decision-control) · [配置模板](example.json) · [脱敏事件](../../tests/fixtures/integrations/claude-code.json)

适用于带 last_assistant_message 和 stop_hook_active 的 Stop 与 SubagentStop。缺少稳定回合编号时，主答复在整个会话最多请求一次，每个子任务按 agent_id 区分。SubagentHandback 交回的报告可能与子任务收尾文本不同。

## 启用与卸载

在组件父目录运行以下命令预览 `.claude/settings.local.json`。将 `./demo` 换为目标项目。核对后追加 `--apply` 启用，卸载时追加 `--remove --apply`。模板含占位符，需通过生成器填入本机路径。已有设置和可选续跑参数见[共用说明](../README.md)。

```sh
python -IB integrations/configure.py claude-code --project ./demo
```

## CLI 实测与前置提醒

[UserPromptSubmit](https://code.claude.com/docs/en/hooks#userpromptsubmit) 按 [提示样例](../../tests/fixtures/integrations/claude-code-start.json) 选择固定提醒。Windows Claude Code 2.1.322 加载项目设置后，普通提示和显式 /source-first 两次测试均出现防重复操作提醒。普通提示未见核心技能正文。显式调用时出现正文标记，预设首答触发 Stop 的 R08，客户端收到 block 后携带反馈发出第二次请求，第二次 Stop 返回 checked。首个 text_delta 早于 block，不能保证先审后显。未实测子任务。

## 离线验证记录

有后台任务或定时任务时返回 pending。主答复和子任务分别检查，累计预算耗尽后其他子任务也不续跑。 配置创建、重复安装和移除已在临时项目验证。此处只报告本地模拟，不据此承诺任何客户端具体版本通过真机验收。
