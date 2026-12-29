# Antigravity 项目接入

[官方接口](https://antigravity.google/docs/hooks/) · [配置模板](example.json) · [脱敏事件](../../tests/fixtures/integrations/antigravity.json)

适用于支持原生工作区 hooks.json 的受信任项目。SessionStart 注入基础提醒。[PreInvocation 样例](../../tests/fixtures/integrations/antigravity-start.json) 仅在 invocationNum 为 0 且 lastUserInput 命中关键词时追加带针对性提示的提醒。后续调用不重复注入。Stop 仅读取结束原因和 fullyIdle。本组件不请求续跑。

## 启用与卸载

在组件父目录运行以下命令预览 `.agents/hooks.json`。将 `./demo` 换为目标项目。核对后追加 `--apply` 启用，卸载时追加 `--remove --apply`。模板含占位符，需通过生成器填入本机路径。已有设置和可选续跑参数见[共用说明](../README.md)。

```sh
python -IB integrations/configure.py antigravity --project ./demo
```

## 离线验证记录

尚有后台活动时返回 pending，用户取消时返回 stopped。完全空闲但没有正文时返回 no_draft，无法据此确认工具目标已达成。 配置创建、重复安装和移除已在临时项目验证。此处只报告本地模拟，不据此承诺任何客户端具体版本通过真机验收。
