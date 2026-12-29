# Codex 项目接入

[官方接口](https://learn.chatgpt.com/docs/hooks#stop) · [配置模板](example.json) · [脱敏事件](../../tests/fixtures/integrations/codex.json)

适用于能从可信项目加载 Stop 且带 turn_id 和 stop_hook_active 的版本。按会话和回合去重。decision 为 block 时，宿主可把修正要求作为新提示继续处理。桌面版和 CLI 需分别验证。

## 启用与卸载

在组件父目录运行以下命令预览 `.codex/hooks.json`。将 `./demo` 换为目标项目。核对后追加 `--apply` 启用，卸载时追加 `--remove --apply`。模板含占位符，需通过生成器填入本机路径。已有设置和可选续跑参数见[共用说明](../README.md)。

```sh
python -IB integrations/configure.py codex --project ./demo
```

## CLI 实测与前置提醒

[UserPromptSubmit](https://learn.chatgpt.com/docs/hooks#userpromptsubmit) 读取 [prompt 样例](../../tests/fixtures/integrations/codex-start.json)，用 additionalContext 加入提醒。Windows CLI 0.179.0 的 [app-server](https://learn.chatgpt.com/docs/app-server) 在临时目录发现两项同名技能，通过显式路径选中测试副本，请求中出现技能正文标记。项目未授信，hooks/list 只列出临时用户目录内的 UserPromptSubmit 和 Stop，均为 untrusted，实际请求无提醒。未验证已授信后的运行与返修。[官方信任说明](https://learn.chatgpt.com/docs/hooks#review-and-trust-hooks) 解释了发现与执行的区别。

## 绑定单份交付任务

只在离线诊断时用 --task-file 显式指定已获准读取的本地普通文件，--run-id 对应 session_id。下面的 PowerShell 样例应得到 task_check.status 为 evaluated、ready 为 true。正文静态检查和任务检查各自报告，任一结果都不能单独证明交付成功。

```powershell
Get-Content -Raw -Encoding UTF8 tests/fixtures/integrations/codex-deliver.json | python -IB integrations/bridge.py codex --inspect --run-id isolated --task-file tests/fixtures/integrations/codex-task.json
```

只检查 v4.0 的 deliver 阶段。run_id、turn_id、按答复原文 UTF-8 字节计算的 SHA-256 必须全部匹配。错配返回 unbound。文件无效、被重定向或大于 1 MiB 时返回 unavailable。诊断仅列状态、是否就绪和问题数。事件里的任务、文件路径和会话日志均不读取。不能与自动续跑同时启用。

## 离线验证记录

空正文返回 no_draft，单独的未登记链接返回 review 且不请求续跑。启用返修后，三份并发的同一 R08 事件仅产生一个请求。 配置创建、重复安装和移除已在临时项目验证。此处只报告本地模拟，不据此承诺任何客户端具体版本通过真机验收。
