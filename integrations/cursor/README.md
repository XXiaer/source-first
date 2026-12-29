# Cursor 项目接入

[官方接口](https://cursor.com/docs/hooks) · [配置模板](example.json) · [脱敏事件](../../tests/fixtures/integrations/cursor.json)

[sessionStart 样例](../../tests/fixtures/integrations/cursor-start.json) 通过 additional_context 加入基础提醒，无用户原文。兼容目标为 hooks.json v1。官方入口现重定向至 Grok Build Agents Window，必须先核对目标 Cursor 本地版本的事件名、顺序和字段。云端未验证。

## 启用与卸载

在组件父目录运行以下命令预览 `.cursor/hooks.json`。将 `./demo` 换为目标项目。核对后追加 `--apply` 启用，卸载时追加 `--remove --apply`。模板含占位符，需通过生成器填入本机路径。已有设置和可选续跑参数见[共用说明](../README.md)。

```sh
python -IB integrations/configure.py cursor --project ./demo
```

## 离线验证记录

afterAgentResponse 与 [stop 样例](../../tests/fixtures/integrations/cursor-stop.json) 依靠 conversation_id 和 generation_id 配对。仅 completed 且 loop_count 为 0 时允许请求一次。取消后晚到的正文不能重启该轮。 配置创建、重复安装和移除已在临时项目验证。此处只报告本地模拟，不据此承诺任何客户端具体版本通过真机验收。
