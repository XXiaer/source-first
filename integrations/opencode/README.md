# OpenCode 项目接入

[官方接口](https://opencode.ai/docs/build/plugins/migrate-v1) · [配置模板](index.ts) · [脱敏事件](../../tests/fixtures/integrations/opencode.json)

默认模板仅适用于提供 @opencode/plugin、Plugin.define 和 Node 子进程接口的 V2 宿主。V1 不加载此模板。context 时加入固定提醒，[execute.after](https://opencode.ai/docs/build/plugins/server/) 只传工具状态。

## 启用与卸载

在组件父目录运行以下命令预览 `.opencode/plugins/source-first/index.ts`。将 `./demo` 换为目标项目。核对后追加 `--apply` 启用，卸载时追加 `--remove --apply`。模板含占位符，需通过生成器填入本机路径。已有设置和可选续跑参数见[共用说明](../README.md)。

```sh
python -IB integrations/configure.py opencode --project ./demo
```

## V1 兼容试验

若客户端支持 V1 的 `experimental.chat.system.transform`，用 `python -IB integrations/configure.py opencode-v1 --project ./demo` 预览 [V1 模板](v1.ts)。同样可用 `--apply` 与 `--remove --apply` 管理。它仅向系统上下文追加一次固定提醒，不接收正文，不能代替审计。一个项目一次只启用一种模板。无法确认版本时只安装核心技能。

## 验证范围

Windows 下 OpenCode CLI 1.18.19 读取项目技能，使用本地固定模型响应实测 `opencode-v1`。按项目目录生成、运行、移除配置后，两次模型请求均含固定提醒。隔离环境首次加载耗时超过一分钟。V2 模板在这一版本未观察到提醒。不能据此推断其他客户端版本、自动审计或展示前拦截可用。

桥接器的工具完成与错误状态仅做离线回放。状态为 tool_returned 仍须独立验证目标结果。
