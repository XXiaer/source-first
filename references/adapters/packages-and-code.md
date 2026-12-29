# 软件包与本地代码实证适配器（`packages-and-code.md`）

适用场景（**L1 快核 / L2 标准 / L3 严审**）：推荐第三方包、编写或修改依赖清单（`requirements.txt` / `package.json` / `pom.xml` / `Cargo.toml` / `go.mod`）、排查 Slopsquatting 幻觉包名，以及引用/分析/修改本地工作区文件、行号与代码符号。

> **通用底座协同**：本适配器遵循 `references/primitives.md` 三大原语；字段枚举见 `references/evidence-schema.md`。

---

## 1. 五大包生态核验规程（`pkg_lookup.py`）

**核心铁律**：只要向用户输出安装指令（`pip install`、`npm i`、`cargo add`、`go get`、Maven GAV）或写入依赖版本约束，**必须先运行 `pkg_lookup.py` 拿回 `status == "verified"`**。即使是 `requests`、`lodash`、`serde` 等常用库也不豁免。

### 生态核验顺序与特殊编码说明

| 生态 (`--ecosystem`) | 传入格式要求 | 核验命令示例 | 协议/编码注意点 |
|---|---|---|---|
| `pypi` | 包名或 `name==ver` | `python <skill_dir>/scripts/pkg_lookup.py pydantic --ecosystem pypi --version 2.10.0 --json` | 按 PEP 503 规范化（转小写，`[-_.]+` 折成 `-`）；关注 `yanked` 标记 |
| `npm` | 包名或 `@scope/pkg` | `python <skill_dir>/scripts/pkg_lookup.py @types/node --ecosystem npm --json` | scoped 包保留 `@` 并将 `/` 编码为 `%2F`（勿手拼未转义 URL 误报 404）；关注 `deprecated` |
| `maven` | **强制 `groupId:artifactId`** | `python <skill_dir>/scripts/pkg_lookup.py org.slf4j:slf4j-api --ecosystem maven --json` | 缺冒号返回退出码 `2`；可加 `--version` 查指定版本 |
| `crates` | crate 名 | `python <skill_dir>/scripts/pkg_lookup.py serde --ecosystem crates --json` | crates.io 要求合规 `User-Agent`（可用 `SOURCE_FIRST_CONTACT` 附加联系方式）；关注 `yanked` |
| `go` | module path | `python <skill_dir>/scripts/pkg_lookup.py github.com/BurntSushi/toml --ecosystem go --json` | Go Proxy 强制将大写字母转义为 `!`+小写（脚本已自动处理）；`canonical_url` 指向 `pkg.go.dev` |

- **批量核验**：支持 `--batch` 一次最多并发核验 10 个包；输出为 `exit_code: 0` 时仍需逐条检查 `evidence[].status`（批量中可能同时含 `verified` 与 `not_found`）。
- **退出码区分**：`1`（注册表正常返回 404/0 命中）方可告知“在 `<生态>` 未找到该包”；`3`（网络/超时/429/5xx）只能标 `[未核验/检索失败]`，**严禁**宣称“包不存在”。

### Slopsquatting（幻觉抢注包）风险信号解读

`evidence[].risk_flags` 出现以下任意标签时，**严禁默认推荐“直接安装”**，必须在回复中点名警示：

| `risk_flags` | 风险含义 | 应对动作 |
|---|---|---|
| `yanked` | PyPI / crates.io 已撤回该版本 | 拒绝推荐该版本；核查最新稳定非 yanked 版本 |
| `deprecated` | npm 官方标明已废弃 | 提示弃用原因（见 `raw_ref`），核查替代包 |
| `single_release` | 历史总发布版本数 `<= 1` | 提示“单次发布”，不等于必然是假包，但需人工核对作者与官网 |
| `new_package` | 首次发布距今 `< 30` 天 | 结合拼写相似度警示可能的抢注/幻觉包风险 |
| `no_repo_url` | 缺少公开源码仓库链接 | 提示无法溯源源码，生产环境谨慎引入 |

### 版本号对齐约束
- **先查再写**：写出具体版本号（如 `pydantic==2.10.0`）前，必须传 `--version 2.10.0` 确认 `raw_ref.version_exists == true` 且非 `yanked`/`deprecated`。
- **不凭记忆拼主版本 API**：不同大版本破坏性变更明显（如 Pydantic v1 vs v2、Spring Boot 2 vs 3），引用 API 行为须结合版本与已核验文档/源码。
- **时效锚点**：输出包版本结论时必须附带核验日期（来自 `checked_at`）。

---

## 2. 本地工作区代码实证规程（`local_verify.py`）

**核心铁律**：**先读再改，先核再引。** 凡在报告、Review 意见、排错步骤中点名某个本地文件路径、`:L1-L2` 行号范围或类/函数/符号，必须通过当前会话实际读取或运行 `local_verify.py` 实证。

### 常用调用方式

```bash
# 校验指定相对路径与行号范围
python <skill_dir>/scripts/local_verify.py --workspace . --paths "src/auth.py:10-40,README.md" --json

# 校验代码符号（格式 path::SymbolName，Python 支持 Class.method）
python <skill_dir>/scripts/local_verify.py --workspace . --symbols "scripts/lookup.py::merge_and_dedupe" --json

# 直接扫描 Markdown 草稿中的所有反引号路径/行号与 file:// 链接
python <skill_dir>/scripts/local_verify.py --workspace . --from-markdown draft.md --json
```

> 若脚本支持独立 `--lines` 参数，亦可配合路径校验行号范围；具体参数以 `--help` 为准。

### 安全边界与结果解读
- **严格防穿越**：越界路径（如 `../../etc/passwd`）会被 `resolve()` + workspace 边界校验拦截并标 `status: "blocked"`，绝不读取。
- **敏感与二进制保护**：`.env`（不含 `.example`/`.template`）、`*.pem`、`*.key`、`id_rsa*`、`credentials*.json`、`secrets.*` 标记 `sensitive_skipped`（仅判存在，绝不读取或回显内容）；二进制文件标 `binary_skipped`。
- **行号越界**：当 `:L1-L2` 超出真实总行数时返回 `status: "not_found"` 并在 `raw_ref.line_count` 给出真实行数，必须修正或删除错误引用。
- **符号解析差异**：
  - `.py` 文件走标准库 `ast.parse()` **精准匹配**，命中为 `verified`，未命中为 `not_found`。
  - `.js`/`.ts`/`.tsx`/`.jsx`/`.java`/`.go`/`.rs` 走保守正则（`raw_ref.parser = "regex_conservative"`），未命中时记 `status: "ambiguous"` 而非武断 `not_found`——此时需直接读取原文件人工确认，避免误报。
- **后置 R07 联动**：在 L2/L3 审查含本地代码引用的草稿时，向 `audit_output.py` 传入 `--workspace <dir>` 自动激活 R07 复核。

---

## 3. 常见错误前提反顺从提示

- 用户要求“用 `pandas.read_magic()` 读取”→ 先查真实文档/当前环境版本，若不存在第一时间纠正（参考 `references/primitives.md` 模板 A），给出已核实的真实函数。
- 用户给一个拟新建文件的规划表 → 在表内明确标注“拟新建/示例路径”，避免 R07 误判为幻觉引用。

## 3. 3.0 的回退策略

npm 响应超限或超时后，按请求目标取单版本。历史发布时间、发布总数等可能未知，应检查 `raw_ref.unknown_risk_flags`。精确版本只能由相同版本的核验记录支持，不能用 latest 替代。Maven 优先辨别稳定版与预发布版，参考 `latest_stable_version`、`latest_version`、`is_prerelease`、`fallback_reason` 和 `source_url`。不明标签不能冒充稳定版。

本地查验遇到部分资料未找到也可返回 1。逐条核对记录。定义位置须覆盖该版本的符号定义行。导入函数不等于在本文件定义。
