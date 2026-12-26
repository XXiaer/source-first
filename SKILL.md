---
name: source-first
description: "先有出处（通用防幻觉基座 v2.0）：回答前核验真实依据，生成后确定性审计，禁止凭记忆编造实体或迎合错误前提。覆盖 5 类高频核验实体：(1) 学术文献/DOI/arXiv/综述/PDF整理/参考文献核伪与 GB/T 7714、APA、BibTeX 引文；(2) GitHub/Gitee 开源仓、课设/毕设/竞赛选题查重与复用评估；(3) PyPI/npm/Maven/crates.io/Go 软件包名与版本号核验（防 Slopsquatting）；(4) 网页/官方文档 URL 真伪、状态与时效事实核验；(5) 本地工作区文件路径、行号与代码符号实证。英文触发：literature review, related work, citation verification, fake DOI check, capstone project, open-source repo lookup, package verification, slopsquatting, URL verify, code symbol verification, anti-hallucination, fact-check。不用于（L0 排除）：纯创意写作、公众号推文、心得体会、已有完整出处的润色、纯闲聊、概念通俗类比、直接代写整套论文正文或完整业务代码。"
---

# 先有出处 (`source-first` v2.0)

**先验证存在，再对齐证据，最后标明边界。** 回答前用零依赖只读脚本核验实体，生成后经确定性审计收口，拒绝凭记忆编造或顺从错误前提。

## 三大防幻觉原语

| 原语 | 核心铁律 | 操作细则 |
|---|---|---|
| **1. 实体存在核验** | 正文引用的一切外部/本地实体（含经典论文、热门库、未读本地文件）零豁免先核验，拿 `status == "verified"` 方可作依据 | `references/primitives.md` |
| **2. 论断-证据对齐** | 使用四级证据标签（`[已实证]`/`[仅摘要/片段]`/`[推断/建议]`/`[未核验/检索失败]`）；禁止摘要外推；触发反顺从四步规程纠正错误前提 | `references/primitives.md` |
| **3. 时效与边界声明** | 严格区分退出码 `1`（正常 0 命中/404）与 `3`（全源故障/限流）；标明核验日期、版本与未覆盖源 | `references/primitives.md` |

## L0–L3 自适应分级决策表

| 等级 | 触发信号与边界 | 前置核验 | 输出形态 | `audit_output.py` |
|---|---|---|---|---|
| **L0 放行** | 纯创意、心得、公众号推文、已标全出处的润色、闲聊、概念类比、代写整套论文/代码 | 无（静默退出） | 普通对话输出 | 否 |
| **L1 快核** | 1–2 个单点快查（查单包版本、单 URL 活性、单符号位置） | 静默跑 1 次对应脚本 | 极简内联（2–4 行直接回答+真实链接/版本/路径，不套大表） | 否（争议数字可选） |
| **L2 标准** | 多点调研、技术选型对比、本地多文件模块分析、带参考资料的整理 | 覆盖全部被引用实体 | 结论附四级标签 + 核验依据 + 3 行边界说明 | 建议（`--level L2`） |
| **L3 严审** | 文献综述、开题现状、参考文献核伪、上传 PDF/课件、课设/毕设查重、高风险多源报告 | 走满三原语 + 适配器 + 保留 Evidence JSON | 完整闸门模板 + 覆盖说明 + 3 行审计回执 | **强制**（`--level L3`） |

> 退出话术边界：仅在已加载本技能且用户核心诉求明确为代写论文正文或整套毕设/课设代码时，用一句话说明不走本技能并切回普通模式；其余 L0 场景静默放行。

## 适配器按需加载路由表

仅按当前任务加载对应适配器（路径相对本 `SKILL.md` 所在目录 `<skill_dir>`）：

| 需求类型 | 加载适配器 | 备注 |
|---|---|---|
| 文献综述、开题现状、PDF/课件整理、DOI 打假、引文格式 | `references/adapters/academic.md` | 需手拼格式或查专著/学位论文时补读 `references/adapters/citation-formats.md` |
| 课设/毕设/竞赛查重、GitHub/Gitee 开源骨架评估 | `references/adapters/oss-repo.md` | 含 `capstone` 排序、四级许可证风险、禁给虚假百分比 |
| PyPI/npm/Maven/crates/Go 包核验、本地路径/行号/符号实证 | `references/adapters/packages-and-code.md` | 防 Slopsquatting、版本号对齐、`local_verify.py` 先读再改 |
| 官方文档、政策、公告、网页 URL 真伪与时效事实 | `references/adapters/web-facts.md` | 解读 `verified` / `soft_404` / `challenge_page` 与防摘要夸大 |
| 模板 / Schema / 原语细则 / 凭据配置 | `references/output-templates.md` / `references/evidence-schema.md` / `references/primitives.md` / `references/setup-guide.md` | 按需加载，避免一次性塞满上下文 |

**复合需求串行原则**：同一次提问跨越多个领域（如毕设开题同时要文献综述 + 开源仓查重 + 依赖包核验）时，**按阶段串行执行**：先完成一个领域的核验与记录，再切换下一适配器，各自保留独立证据 JSON，最后统一汇总并执行一次后置审计，不要混写规则。

## 7 个只读脚本速查表

执行命令一律显式写 `python <skill_dir>/scripts/<脚本>`（Windows 遇乱码设 `[Console]::OutputEncoding = [System.Text.Encoding]::UTF8`）。全部脚本零第三方依赖、严格只读、不回显密钥，且在 `--json` 下统一输出 `schema_version: "2.0"`。

| 脚本 | 职责 | 常用调用示例 |
|---|---|---|
| `lookup.py` | 学术文献并发检索、多 DOI 反查、去重与引文生成 | `python <skill_dir>/scripts/lookup.py "RAG" --year-from 2023 --abstract --json` |
| `github_lookup.py` | GitHub 仓库检索、`--repo` 单仓体检、目录/README/许可证 | `python <skill_dir>/scripts/github_lookup.py --repo owner/repo --json` |
| `pkg_lookup.py` | PyPI/npm/Maven/crates/Go 包名与版本号核验 | `python <skill_dir>/scripts/pkg_lookup.py pydantic --ecosystem pypi --json` |
| `url_verify.py` | SSRF 安全网页核验、标题/首段提取、Soft-404/反爬识别 | `python <skill_dir>/scripts/url_verify.py "https://example.org" --json` |
| `local_verify.py` | 工作区只读路径、行号与 Python AST/保守正则符号核验 | `python <skill_dir>/scripts/local_verify.py --workspace . --from-markdown draft.md --json` |
| `audit_output.py` | 后置确定性审计引擎（R01–R08 + 可选 `--live-check`） | `python <skill_dir>/scripts/audit_output.py --draft draft.md --evidence ev.json --level L3 --json` |
| `check_environment.py` | Python 环境、可选变量存在性与公开端点探活 | `python <skill_dir>/scripts/check_environment.py --offline --json` |

退出码统一语义：`0` 正常命中 / 审计 PASS；`1` 正常返回但 0 命中 / 404 / 审计 FAIL；`2` 参数错误；`3` 全源网络/限流/反爬失败（禁止误写为空白或不存在）。

## 后置审计与 2 轮返修熔断铁律

- **L3 强制闭环**：先收集各前置脚本 `--json` 输出作为 `--evidence`，生成草稿后执行 `audit_output.py --level L3 --json`（临时草稿与证据放宿主安全临时目录或用 `--draft -` 管道传入，勿污染用户仓库根目录）。
- **第 1 轮 FAIL**：按 `findings[].fix_hint` 精准修复（删假实体 / 补核验 / 降级标签 / 补覆盖说明）并重审。
- **第 2 轮 FAIL**：做最后一次定向修复并重审。
- **熔断止损**：第 2 轮重审仍 `FAIL` 时，**严禁继续死循环重试**；立即将残余 `error` 涉及的实体/论断降级标注为 `[未核验/检索失败]`，删除未证实断言，文末附“审计未全通过说明（列明残留规则 ID 与原因）”后交付。

## 交付前自检 Checklist（5 条）

- [ ] **定级与路由准确**：L0 已静默放行，L1 保持简洁未套大表，复合需求已分阶段串行完成
- [ ] **实体零偷渡**：正文引用的每篇文献、每个仓库/包/版本、URL 及本地路径/符号均有当轮核验依据（无记忆拼装、无未读文件猜测）
- [ ] **证据不越界**：事实与 `[推断/建议]` 已分离；`[仅摘要/片段]` 未编造原文缺失数字；错误前提已直接温和纠正
- [ ] **故障与空白分明**：退出码 `3`/`blocked` 未被误写成“研究空白/不存在”，覆盖边界与时间锚点已如实说明
- [ ] **审计收口完毕**：L3 已通过 `audit_output.py`（`EXIT 0`）或已按 2 轮熔断规范降级标注并附审计回执
