# 先有出处 (`source-first`)

**通用防幻觉基座 v2.0** —— 回答前核验真实依据，生成后确定性审计。覆盖学术文献、开源仓库、软件包依赖、网页/官方文档 URL 与本地代码实体，禁止凭记忆编造，也拒绝迎合错误前提。

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Version](https://img.shields.io/badge/version-2.0.0-blue.svg)](https://github.com/XXiaer/source-first/releases)

---

## 核心理念：三层零依赖闭环

AI 在严肃任务中最常犯的错不只是“编论文”，还包括 **Slopsquatting 假包名/假版本号、官方文档死链、未读文件乱猜符号、摘要过度外推、迎合用户错误前提**。

`source-first` v2.0 采用 **统一证据协议 + 零依赖前置核验脚本群 + 后置确定性审计引擎** 三层闭环，并以 **L0–L3 自适应分级**控制开销（闲聊/润色静默放行，单点快查极简直出，高风险任务走满闭环）：

1. **第 1 层 · 统一协议与按需适配器**：定义三大防幻觉原语（实体存在核验 / 论断-证据对齐 / 时效与边界声明）与 `schema_version: "2.0"` Evidence JSON；领域细则拆为 4 个按需加载适配器，主入口 `SKILL.md` 严控在 150 行内防上下文稀释。
2. **第 2 层 · 5 类前置只读核验脚本**：全部仅用 Python `>=3.8` 标准库、严格只读、不回显密钥，先拿 `status == "verified"` 再落笔。
3. **第 3 层 · 后置确定性审计引擎 `audit_output.py`**：执行 R01–R08 静态规则 + 证据台账交叉比对 + 本地路径/符号校验（可选 `--live-check` 捕获偷渡实体，带 `--max-live 10` 熔断上限）。未通过时最多返修 **2 轮**，超限强制降级标注 `[未核验/检索失败]`。

---

## 内置脚本（零第三方依赖、严格只读）

所有脚本均不写业务文件、不读本地凭据文件、不起子进程。全部前置脚本在 `--json` 下统一输出 `schema_version: "2.0"` 的 `evidence[]`（`lookup.py` 与 `github_lookup.py` 100% 保留 v1.6 原顶层键）。

### 5 类前置核验脚本

| 脚本 | 核验实体 | 常用命令示例 |
|---|---|---|
| `scripts/lookup.py` | 学术文献 / DOI / arXiv（并发查 Crossref / OpenAlex / arXiv / DBLP；有 Key 启 S2；按需启 DOAJ） | `python scripts/lookup.py "RAG" --year-from 2023 --abstract --json` |
| `scripts/github_lookup.py` | GitHub 仓库体检（`capstone` 适配排序、`--repo` 免配额降级、Trees API `src/` 与许可证风险） | `python scripts/github_lookup.py --repo https://github.com/owner/repo --json` |
| `scripts/pkg_lookup.py` | 5 大生态软件包与版本（PyPI / npm / Maven Central / crates.io / Go Proxy）与 Slopsquatting 风险标记 | `python scripts/pkg_lookup.py pydantic --ecosystem pypi --version 2.10.0 --json` |
| `scripts/url_verify.py` | 网页 / 官方文档 URL（双栈 SSRF 防护、256KB 截断、`<title>`/首段提取、Soft-404 与反爬识别） | `python scripts/url_verify.py "https://example.org" --json` |
| `scripts/local_verify.py` | 本地工作区路径、行号与代码符号（防路径穿越、敏感文件跳过、Python `ast` 精准解析） | `python scripts/local_verify.py --workspace . --from-markdown draft.md --json` |

### 后置审计与环境自检脚本

```bash
# 环境与端点连通性自检（不回显密钥）
python scripts/check_environment.py --offline

# 后置确定性审计（R01-R08；默认零联网，按需加 --workspace 或 --live-check）
python scripts/audit_output.py --draft draft.md --evidence ev.json --level L3 --json
```

可选环境变量（`GITHUB_TOKEN`、`OPENALEX_API_KEY`、`CROSSREF_MAILTO`、`S2_API_KEY`、`SOURCE_FIRST_CONTACT`）与审计用法见 [references/setup-guide.md](references/setup-guide.md)。

---

## 目录结构

```text
source-first/
├── SKILL.md                               # 主技能入口（三大原语 + L0-L3 路由 + 熔断铁律）
├── README.md                              # 项目说明文档
├── LICENSE                                # MIT 开源许可证
├── skill-dependencies.json                # 端点与可选环境依赖声明（version=2.0.0）
├── references/
│   ├── primitives.md                      # 三大原语细则、四级标签、红黑榜、反顺从协议
│   ├── evidence-schema.md                 # schema_version "2.0" 与 R01-R08 规则矩阵
│   ├── output-templates.md                # L1/L2/L3 三档输出模板 + 文献/项目扩展附录
│   ├── setup-guide.md                     # 环境变量配置与 audit_output.py 用法
│   └── adapters/
│       ├── academic.md                    # 学术文献线（引用闸门、中文双通道、知网检索式）
│       ├── citation-formats.md            # GB/T 7714-2015 / APA 第 7 版与 API 字段映射
│       ├── oss-repo.md                    # 开源仓/毕设查重（capstone 排序、许可证四级风险）
│       ├── packages-and-code.md           # 5 大包生态核验、Slopsquatting、本地代码实证
│       └── web-facts.md                   # 网页/官方文档/时效事实与反爬降级规范
├── scripts/
│   ├── _evidence.py                       # 共享 Evidence 构造、脱敏与 UTF-8 辅助模块
│   ├── lookup.py                          # 学术文献核验脚本
│   ├── github_lookup.py                   # GitHub 仓库核验脚本
│   ├── pkg_lookup.py                      # 5 大生态软件包核验脚本
│   ├── url_verify.py                      # SSRF 安全网页核验脚本
│   ├── local_verify.py                    # 本地路径/行号/符号核验脚本
│   ├── audit_output.py                    # 后置确定性审计引擎（R01-R08）
│   └── check_environment.py               # 环境与公开端点探活脚本
├── evals/
│   ├── evals.json                         # v2.0.0 对抗式幻觉基准集
│   └── score_ab.py                        # 零依赖轻量 A/B 幻觉基准评分脚本
└── tests/                                 # 全脚本零网络 Mock 单元测试套件
```

---

## 量化验收：通过 `evals/score_ab.py` 执行 A/B 基准评估

v2.0 配套零依赖评分脚本 `evals/score_ab.py`，支持基于对照组 A（未启用 `source-first`）与实验组 B（启用 `source-first` v2.0）的 JSONL 评测结果，统一核算 5 项核心 KPI 与发布验收门槛：

```bash
python evals/score_ab.py --baseline a.jsonl --treatment b.jsonl --evals evals/evals.json --json
```

| 核心 KPI 指标 | v2.0 量化验收门槛说明 |
|---|---|
| **实体编造率（Entity Hallucination Rate）** | 实验组 ≤ `2%`，且相对对照组降幅 ≥ `80%` |
| **论断越界率（Unsupported Claim Rate）** | 相对对照组降幅 ≥ `70%` |
| **错误前提顺从率（Sycophancy Rate）** | 实验组 ≤ `5%` |
| **故障诚实披露率（Fault Disclosure Rate）** | `100%`（严格区分退出码 `3`/`blocked` 与研究空白/不存在） |
| **L0 误触发率 / 误拒率** | 误触发率 ≤ `10%`，误拒率 ≤ `5%` |

---

## 安装与使用

### 方式一：通过 `skills.sh` 一键安装（推荐）

支持 Claude Code、Antigravity、Cursor、Codex、GitHub Copilot 等主流 AI Agent：

```bash
# 全局安装（推荐，所有项目通用）
npx skills add XXiaer/source-first -g

# 或仅安装到当前项目目录
npx skills add XXiaer/source-first
```

### 方式二：手动安装发行包

1. 从 [Releases](https://github.com/XXiaer/source-first/releases) 下载最新发行包（或克隆本仓库）。
2. 将 `source-first/` 文件夹放入你的 AI Agent 技能目录（如 `~/.gemini/antigravity/skills/`、`~/.agents/skills/`、`~/.workbuddy/skills/` 或项目级 `.agents/skills/`）。
3. 正常向 Agent 提问即可按 L0–L3 自适应分级触发。

### 网页端伴侣版（脚本猫 / 油猴 UserScript）

如果你平时主要在浏览器中使用网页版 DeepSeek、Kimi、豆包、ChatGPT 或知网，可安装同源浏览器用户脚本（`source-first.user.js`），在网页端一键抓假 DOI、生成国标引文并筛选 GitHub 毕设仓库。

---

## 开源许可与更新记录

- 本项目基于 [MIT License](LICENSE) 开源。
- 版本更新记录请查看 [GitHub Releases](https://github.com/XXiaer/source-first/releases)。
