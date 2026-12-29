# GitHub Copilot CLI 项目接入

[官方接口](https://docs.github.com/en/copilot/reference/hooks-reference) · [配置模板](example.json) · [脱敏事件](../../tests/fixtures/integrations/github-copilot.json)

适用于支持 exec 和 args 的 CLI 原生 v1 配置。agentStop 可能允许继续，但其事件缺少主答复正文。本组件不读 transcriptPath，不替换子任务答复，不请求续跑。IDE 与云端需另测。

## 启用与卸载

在组件父目录运行以下命令预览 `.github/hooks/source-first.json`。将 `./demo` 换为目标项目。核对后追加 `--apply` 启用，卸载时追加 `--remove --apply`。模板含占位符，需通过生成器填入本机路径。已有设置和可选续跑参数见[共用说明](../README.md)。

```sh
python -IB integrations/configure.py github-copilot --project ./demo
```

## CLI 实测与前置提醒

[sessionStart](https://docs.github.com/en/copilot/reference/hooks-reference) 从 [initialPrompt 样例](../../tests/fixtures/integrations/github-copilot-start.json) 选择固定提醒，缺少初始提示时仅加入基础提醒。Windows CLI 1.0.98 在未授信项目仅放置项目配置时，未见提醒或桥接器日志。将同一配置复制到隔离的临时用户目录后，请求中出现防重复操作提醒，agentStop 日志为 no_draft。让固定响应显式调用 skill 工具后，第二次请求才出现技能正文标记。生成器不写入用户目录，不能由临时用户目录测试推断项目钩子已启用。

## 离线验证记录

生成的命令均已用本地 Python 执行。主事件返回 no_draft，[子任务样例](../../tests/fixtures/integrations/github-copilot-child.json) 的 response 独立检查并标记 subagent。 配置创建、重复安装和移除已在临时项目验证。此处只报告本地模拟，不据此承诺任何客户端具体版本通过真机验收。
