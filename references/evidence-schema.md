# 统一 Evidence Schema（v2.0）与后置审计规则

所有前置核验脚本（`lookup.py`、`github_lookup.py`、`pkg_lookup.py`、`url_verify.py`、`local_verify.py`）在 `--json` 模式下统一遵循 `schema_version: "2.0"` 契约，供后置审计引擎 `audit_output.py` 直接消费。

> **向后兼容声明**：`lookup.py` 与 `github_lookup.py` 100% 保留 v1.6 原有全部顶层 JSON 键（如 `results`、`errors`、`summary`、`doi_checks`、`total_count`、`items` 等），仅增量追加 `schema_version`、`tool`、`generated_at`、`exit_code`、`evidence` 与 `source_status`。

---

## 1. 顶层信封（Envelope）结构

```json
{
  "schema_version": "2.0",
  "tool": "pkg_lookup",
  "generated_at": "2026-12-26T12:00:00Z",
  "exit_code": 0,
  "evidence": [
    {
      "evidence_id": "pkg:pypi:pydantic@2.10.0",
      "entity_type": "package",
      "locator": "pydantic",
      "canonical_url": "https://pypi.org/project/pydantic/2.10.0/",
      "status": "verified",
      "source": "pypi",
      "checked_at": "2026-12-26T12:00:00Z",
      "title": "pydantic",
      "version_or_date": "2.10.0",
      "excerpt": "Data validation using Python type hints",
      "evidence_scope": "metadata",
      "risk_flags": [],
      "raw_ref": {
        "ecosystem": "pypi",
        "latest_version": "2.10.0",
        "requested_version": "2.10.0",
        "version_exists": true
      }
    }
  ],
  "source_status": {
    "wanted": ["pypi"],
    "ok": ["pypi"],
    "failed": []
  },
  "warnings": []
}
```

- 退出码 `1` 时仍须输出合法 JSON，`evidence` 中写入对应 `status: "not_found"` 记录。
- 退出码 `3` 时仍须输出合法 JSON，`evidence` 中写入对应 `status: "source_failed"`（或 `"blocked"`）记录。

---

## 2. `evidence[]` 字段与枚举约束

| 字段 | 类型 | 必填 | 允许值 / 格式说明 |
|---|---|---|---|
| `evidence_id` | `string` | 是 | 确定性主键，见第 3 节规则 |
| `entity_type` | `string` | 是 | `"paper"` \| `"repo"` \| `"package"` \| `"url"` \| `"local_path"` \| `"local_symbol"` |
| `locator` | `string` | 是 | 原始查询标识（DOI、包名、URL、`owner/repo`、相对路径等） |
| `canonical_url` | `string` | 是 | 可点击规范 URL（本地实体为空字符串 `""`） |
| `status` | `string` | 是 | `"verified"` \| `"not_found"` \| `"ambiguous"` \| `"blocked"` \| `"source_failed"` |
| `source` | `string` | 是 | 来源名：`crossref` / `openalex` / `arxiv` / `dblp` / `doaj` / `semanticscholar` / `github` / `pypi` / `npm` / `maven` / `crates` / `go` / `http` / `local_fs` |
| `checked_at` | `string` | 是 | ISO-8601 UTC 时间戳（`YYYY-MM-DDTHH:MM:SSZ`） |
| `title` | `string` | 是 | 论文标题 / 仓库 `full_name` / 包名 / 网页 `<title>` / 本地路径 |
| `version_or_date` | `string` | 是 | 发表年份 / `pushed_at` / 包版本号 / HTTP `Last-Modified` / 文件 mtime（未知则 `""`） |
| `excerpt` | `string` | 是 | 真实摘要 / README 摘要 / 网页首段 / 代码片段（截断上限 **500** 字符，无摘要则 `""`） |
| `evidence_scope` | `string` | 是 | `"fulltext"` \| `"abstract"` \| `"excerpt"` \| `"metadata"` \| `"none"` |
| `risk_flags` | `list[str]` | 是 | 风险枚举见下 |
| `raw_ref` | `object` | 是 | 领域特化结构化元数据（如 `author_count`、`suitability_score`、`http_status`、`redirect_chain`、`line_count`、`parser`、`truncated` 等） |

### `risk_flags` 合法枚举值

- **仓库类**：`archived`、`no_license`、`copyleft`、`manual_license`、`oversize`、`too_small`
- **文献类**：`preprint`
- **软件包类**：`yanked`、`deprecated`、`single_release`、`no_repo_url`、`new_package`
- **网页类**：`soft_404`、`challenge_page`、`redirected`
- **本地文件类**：`sensitive_skipped`、`binary_skipped`

---

## 3. `evidence_id` 确定性生成规则

| 实体类型 | 主键格式 | 示例 |
|---|---|---|
| 带 DOI 论文 | `paper:doi:<lower_doi>` | `paper:doi:10.1145/3777378` |
| 带 arXiv ID 论文 | `paper:arxiv:<id>` | `paper:arxiv:2401.12345` |
| 仅标题论文 | `paper:title:<sha1_8>` | `paper:title:a1b2c3d4` |
| GitHub 仓库 | `repo:github:<owner/repo>` | `repo:github:owner/repo` |
| 软件包 | `pkg:<eco>:<name>[@<ver>]` | `pkg:pypi:pydantic@2.10.0` |
| 网页 URL | `url:<sha1_12>` | `url:123456abcdef` |
| 本地路径 / 符号 | `local:<rel_path>[:L<start>-L<end>][#<symbol>]` | `local:scripts/lookup.py:L1-L30#merge_and_dedupe` |

---

## 4. `audit_output.py` 后置审计规则（R01–R08）与严重度矩阵

`audit_output.py` 默认零联网执行静态规则检查 + 证据包比对；传入 `--workspace <dir>` 激活 `R07`；传入 `--live-check`（默认上限 `--max-live 10`，范围 `1–20`）时对草稿内未登记在 `--evidence` 的裸外部实体执行在线兜底复核。

### 规则与严重度矩阵

| 规则 ID | 名称 | L1 严重度 | L2 严重度 | L3 严重度 | 精确判定逻辑 | 豁免 / 白名单 | `fix_hint` 动作 |
|---|---|---|---|---|---|---|---|
| **R01** | 未登记外部实体（偷渡检测） | `warn` | `error` | `error` | 抽取草稿中 DOI、arXiv ID、HTTP(S) URL、`github.com/<owner>/<repo>`、显式安装命令包名（`pip install`、`npm i/install`、`cargo add`、`go get`、`mvn` GAV），比对 `--evidence` 中 `status == "verified"` 集合；缺失或非 `verified` 即命中（`--live-check` 复核失败/404 升级确证 `error`） | `example.com`、`localhost`、`127.0.0.1`、`YOUR_TOKEN` 占位、含 `<...>` 模板 URL、明确列为未核验的条目、非推荐的示例、同一失效 URL 有相符反证且明确否定 | 删除该未核验实体，或调对应前置脚本获取 `verified` 证据后重审 |
| **R02** | 参考文献与正文编号一致性 | `off` | `warn` | `error` | 含“参考文献 / References”标题时：双向校验正文 `[n]` 与文末 `[n]` 悬空引用、凑数未引条目；单句末尾堆砌 `>=4` 个连续编号报 `warn` | Markdown 复选框 `[ ]`/`[x]`、代码块数组索引 `arr[0]`、链接语法 `[text](url)` | 对齐正文编号与参考文献列表，或拆分笼统长句挂具体编号 |
| **R03** | 空泛无主权威话术 | `off` | `warn` | `error` | 扫描 `研究表明`、`有学者指出`、`大量文献证实`、`权威数据显示`、`业内公认`、`实验证明`、`据统计`、`official docs state`、`studies show`、`research proves`；同一句无 `[n]`/链接/证据标签/《材料名》即命中 | 引号或反引号内的元讨论（如提醒不要写“研究表明”）、代码注释 | 补充具体出处编号/链接，或改为 `[推断/建议]` 并删去权威背书词 |
| **R04** | 量化指标与数字溯源提示 | `off` | `warn` | `warn` | 提取含百分比、倍数或量级提升词（`提升/降低/加速/节省/准确率/F1/BLEU` + 数字）的陈述句；检查出处与（当证据为 `abstract`/`excerpt` 时）该数字是否真在 `excerpt` 中 | 表格结构、日期、版本号、端口、示例配置、含 `[推断/建议]` 或 `粗估`/`约` 的估计句 | 核对全文确认数字真实；摘要无该数字则删去并改写 |
| **R05** | 否定性“空白/不存在”前提校验 | `warn` | `error` | `error` | 扫描“公开文献很少/研究空白/没有相关研究/该包不存在/仓库已删/无开源实现”等否定断言；按来源、对象和版本检查未解决的失败记录；同源其他对象的成功不能抵消失败，强制报错 | 句中显式注明“本轮未完成检索/因限流或离线未核验” | 严禁把故障说成空白，改为报告网络/限流未完成及失败源 |
| **R06** | 覆盖边界与时效声明检查 | `off` | `warn` | `error` | L3 强制要求末尾含覆盖/边界小节（`覆盖说明`/`核验边界`/`局限`/`Coverage`/`Limitations`），且至少列出 1 个检索源名或“离线/未核验”说明；中文综述无已核实中文 DOI/PDF 时检查是否注明订阅库未覆盖或给出知网检索式 | L1 单点快查 | 补充覆盖说明（查了什么源、命中/采用数、未覆盖范围、核验日期） |
| **R07** | 本地路径/行号/符号实证校验 | `warn` | `error` | `error` | 仅传入 `--workspace <dir>` 时激活：校验反引号与 `file://` 链接中的本地路径、`:L-L` 行号与 Python 符号 | 明确标“拟新建/示例路径”的规划表；workspace 外绝对路径降为 `warn` | 修正错误路径/行号/符号，或删除不存在的引用 |
| **R08** | 伪造精确指标与禁止承诺检查 | `warn` | `error` | `error` | 拦截：(a) 关键词检索输出虚假 `相似度\s*\d+(?:\.\d+)?%`；(b) 谎称“已检索知网/万方/维普”或“已调用 Gitee API 获取”；(c) 疑似密钥泄漏（`ghp_...`、`sk-...` 等） | 明确写“未检索知网/无法给出相似度百分比”的否定说明 | 删除虚假百分比、更正不可用源声明、脱敏泄漏令牌 |

### 审计报告 JSON Schema 与退出码

```json
{
  "schema_version": "2.0",
  "tool": "audit_output",
  "generated_at": "2026-12-26T12:05:00Z",
  "level": "L3",
  "passed": false,
  "exit_code": 1,
  "summary": {
    "error_count": 2,
    "warn_count": 1,
    "evidence_loaded": 6,
    "live_checked": 1,
    "live_failed": 0,
    "live_cap_reached": false
  },
  "findings": [
    {
      "rule_id": "R01",
      "severity": "error",
      "line": 14,
      "snippet": "参见 10.9999/fake.doi.2025",
      "entity": "10.9999/fake.doi.2025",
      "status": "not_found",
      "message": "草稿包含未登记且实时复核返回 404 的 DOI",
      "fix_hint": "删除该 DOI 或更换为 lookup.py 已核验的真实文献"
    }
  ]
}
```

- 退出码 `0`：`PASS`（无 `error` 级违规；允许 `warn`）
- 退出码 `1`：`FAIL`（至少 1 条 `error`，按 `fix_hint` 返修，最多 2 轮熔断）
- 退出码 `2`：参数错误（草稿不存在、JSON 非法、参数冲突）
- 退出码 `3`：仅 `--live-check` 模式下在线兜底源全部失败导致未登记实体无法完成核验

---

## 5. 跨平台 UTF-8 调用规范

**Windows PowerShell**（避免中文 GBK 乱码与长文本引号转义吞字）：

```powershell
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
python "$skillDir\scripts\audit_output.py" --draft "$draftPath" --evidence "$ev1" --evidence "$ev2" --level L3 --json
```

**Bash / Zsh（macOS / Linux）**：

```bash
python3 "$SKILL_DIR/scripts/audit_output.py" --draft - --evidence "$EV1" --level L3 --json < "$DRAFT"
```

> 运行时**不得**把临时草稿或证据 JSON 写入用户业务仓库根目录；优先使用宿主会话允许的临时目录（如 `scratch/`）或标准输入 `--draft -` 管道传递。


## 3.0 扩展

前置输出与静态审计外层仍为 2.0，新增字段及独立的 [陈述协议](claims.md) 采用增量方式。R01 只将 GitHub 首页归为仓库，深路径单独验证。R05 未取得时间更晚、对象相同的有效结果时保留该查询失败。R04 为提示，R12 可追加错误。

| 编号 | 条件 | 级别 |
|---|---|---|
| R09 | 题名、发表年或唯一作者与唯一关联的已核记录不匹配 | L2 起 error |
| R10 | 精确依赖声明或已识别的发布版本缺少版本证据 | L2 起 error |
| R11 | 明示的定义范围没有覆盖被引代码符号的起始行 | L2 起 error |
| R12 | 已实证或有明确引用的量化论断缺少匹配片段 | L2 起，静态检查 error |
| R13 | 结构化结论未得到充分一致的支持 | 有陈述记录时 error |
| R14 | 次级扫描发现关键标记落在所有 span 之外 | 有陈述记录时 error |
| R15 | 宿主已标记任务取消 | 停止，不再请求修复 |

本地、联网、批量工具的退出码只反映本次命令的整体情况。混合批次必须逐项读 status。包查询返回的 unknown_risk_flags 表示相应历史数据不足，不能解读为无风险。

## 4.1 材料与遗漏检查

| 编号 | 触发条件 | 处理 |
|---|---|---|
| R19 | 所引片段或封闭材料中的数值、单位、时点或对应字段不匹配 | 对照原始数字与量纲，推算用[计算记录](claims.md) |
| R21 | 逐字引语、确认状态、说话人、日期、版本或结论范围有矛盾信号 | 回到原文核对。误报时保留正确事实，必要时拆分材料和陈述 |
| R22 | 已声明的必答项缺失、未检查或没有对应支持 | 按[必答项对照](coverage.md)核对零基索引 |

静态文字检查在 L2 以上生效，绑定结构化陈述后的逐项问题使用 R13。只做材料扫描时 `delivery.scope=material_only`，没有全面的交付判断。提示依赖表述方式，可能误报或漏报。

## 4.0 增量检查

R16 核对样本与统计口径，R17 防止把受理写成成功，R18 防止把查询失败写成不存在。三者在 L2 以上按适用范围启用。R20 表示已关联的交付任务未满足要求，包括尝试使用低于任务建议的审计级别。阻塞原因见 `task.issues`。参见[任务协议](task.md)与[陈述协议](claims.md)。

[取证结构定义](../schemas/evidence.schema.json)用于校验通用取证外层和记录的核心字段。保留既有 Evidence 2.0。草稿另用[陈述结构](../schemas/claims.schema.json)和[复核结构](../schemas/review.schema.json)。JSON Schema 只覆盖结构。交叉引用、时间顺序、权限范围、原文与稿件一致性需要脚本和实际复核。
