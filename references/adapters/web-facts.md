# 网页、官方文档与时效事实适配器（`web-facts.md`）

适用场景（**L1 快核 / L2 标准 / L3 严审**）：核验官方文档 URL 真伪与活性、公告/政策/标准条款、产品功能页、技术规范链接，以及依赖在线网页的时效敏感事实。

> **通用底座协同**：本适配器遵循 `references/primitives.md` 三大原语；`url_verify.py` 字段规范见 `references/evidence-schema.md`。

---

## 1. 网页与文档核验命令（`url_verify.py`）

```bash
# 核验单个 URL（返回 title、meta description/首段 excerpt 与风险标记）
python <skill_dir>/scripts/url_verify.py "https://docs.python.org/3/" --excerpt-chars 400 --json

# 批量核验（最多 10 个，支持位置参数或 --stdin 每行一个 URL）
python <skill_dir>/scripts/url_verify.py --stdin --timeout 12 --json < urls.txt
```

安全内置约束（无需用户手动防）：
- **双栈 SSRF 防护**：仅放行 `http`/`https`，拦截 `file://`/`localhost`/私网/回环/链路本地 IP（IPv4/IPv6），且**每跳 HTTP 30x 重定向（上限 5 跳）都重新校验**。
- **内存与编码保护**：单页读取上限 **256KB**（超限截断记 `raw_ref.truncated: true`）；按 HTTP 头 → `<meta charset>` → `utf-8` → `gb18030` 解码中文老站；二进制资源（PDF/图片/ZIP）仅返回元数据头不解码正文。

---

## 2. `url_verify.py` 三态结果解读（防误判硬规则）

| `status` | 典型触发条件 / `risk_flags` | 允许的事实陈述 | 严禁表述 |
|---|---|---|---|
| **`verified`** | HTTP `2xx` 且 `<title>`/正文正常、未命中 Soft-404 与挑战页 | 页面当前可达，仅可依据返回 `<title>`、`excerpt`（及 `canonical_url`）范围内陈述事实；若有 `redirected` 须写明最终跳转目标 | 把首段 `excerpt` 当作完整长文进行外推 |
| **`ambiguous`** | `risk_flags` 含 `soft_404`（HTTP `200` 但标题/正文前 300 字命中 `404 Not Found`、`Page Not Found`、`页面不存在`、`找不到该页面`、`该内容已被删除`） | 明确告知“页面返回 HTTP 200，但内容疑似 **Soft-404**（页面已失效或被删除），需浏览器人工确认 `[未核验/检索失败]`” | 仅因看到 HTTP 200 就宣称“官方文档有效已实证” |
| **`blocked`** | `risk_flags` 含 `challenge_page`（HTTP `403`/`429`/`503` 且命中 Cloudflare、`Just a moment...`、`Enable JavaScript and cookies`、`verify you are human`、`人机验证` 等） | 明确告知“目标站点触发反爬/JS 挑战页，脚本未能穿透读取正文 `[未核验/检索失败]`；请用户自行在浏览器打开确认” | **严禁**把反爬拦截写成“链接已失效 / 404 / 内容不存在”，也不得试图绕过挑战页 |

其他状态：
- **`not_found`**（退出码 `1`）：目标服务器明确返回 HTTP `404`/`410` → 可陈述“该 URL 返回 404/已失效”。
- **`source_failed`**（退出码 `3`）：DNS 失败、超时、连接被拒 → 只能报告网络核验未完成 `[未核验/检索失败]`。

---

## 3. 时效锚点与防摘要夸大规程

1. **时效敏感事实必带日期锚点**：政策法规、价格套餐、API 弃用计划、软件发行公告、排行榜等随时间变化的信息，必须在结论旁标注**核验日期**（来自 `checked_at`）及页面给出的 `Last-Modified` / 发布日期（来自 `version_or_date`）；缺失发布日期时须提醒“页面未返回明确修改时间”。
2. **严禁把搜索摘要或首段 `excerpt` 吹成全文实证**：
   - `url_verify.py` 的 `evidence_scope` 默认是 `"excerpt"` 或 `"metadata"`（绝非 `"fulltext"`）。
   - 如果 `raw_ref.truncated == true`，必须说明“正文超出 256KB 已截断，仅基于前段内容判断 `[仅摘要/片段]`”。
   - 若引用具体条款、数值、限制条件而 `excerpt` 中并未出现该字样，**禁止**凭印象补全，应降级提示用户提供完整页面摘录或直接查阅原链接。
3. **官方源优先**：对比二手博客与官方文档时，优先核验官方站点域名并附权威链接；博客观点须标注 `[推断/建议]` 或区分来源性质。
4. **重定向检查**：若 `raw_ref.redirect_chain` 显示跨域名或路径大幅变化（如旧文档 URL 被 301 到首页），注意可能是旧章节已下线重排，须检查最终 `<title>` 是否仍与目标主题一致。
