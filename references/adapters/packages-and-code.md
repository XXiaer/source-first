# 软件包与本地代码核对

检查依赖名称和版本、函数行为、文件引用与运行结果时，分别核对原始依据。可在没有 Python 的宿主中使用等效的原始记录。[证据范围](../primitives.md)和[字段定义](../evidence-schema.md)说明了什么可以作为依据。

## 核实依赖

先看项目清单、锁文件和实际加载的版本。推荐用户安装前，还要核实目标生态中的包、发布者和指定版本。仅出现在对话里的名称不能当成真实依赖。可运行 `pkg_lookup.py` 时逐条检查结果。离线时仍可确认项目引用了什么，未能核实发布信息就不承诺可安装。

### 生态核验顺序与特殊编码说明

| 生态 (`--ecosystem`) | 传入格式要求 | 核验命令示例 | 协议/编码注意点 |
|---|---|---|---|
| `pypi` | 包名或 `name==ver` | `python <skill_dir>/scripts/pkg_lookup.py pydantic --ecosystem pypi --version 2.10.0 --json` | 按 PEP 503 规范化（转小写，`[-_.]+` 折成 `-`）；关注 `yanked` 标记 |
| `npm` | 包名或 `@scope/pkg` | `python <skill_dir>/scripts/pkg_lookup.py @types/node --ecosystem npm --json` | scoped 包保留 `@` 并将 `/` 编码为 `%2F`（勿手拼未转义 URL 误报 404）；关注 `deprecated` |
| `maven` | **强制 `groupId:artifactId`** | `python <skill_dir>/scripts/pkg_lookup.py org.slf4j:slf4j-api --ecosystem maven --json` | 缺冒号返回退出码 `2`；可加 `--version` 查指定版本 |
| `crates` | crate 名 | `python <skill_dir>/scripts/pkg_lookup.py serde --ecosystem crates --json` | crates.io 要求合规 `User-Agent`（可用 `SOURCE_FIRST_CONTACT` 附加联系方式）；关注 `yanked` |
| `go` | module path | `python <skill_dir>/scripts/pkg_lookup.py github.com/BurntSushi/toml --ecosystem go --json` | Go Proxy 强制将大写字母转义为 `!`+小写（脚本已自动处理）；`canonical_url` 指向 `pkg.go.dev` |

一次最多查询 10 个包。`--batch` 中一项成功就可能返回 0，仍须逐项检查 `evidence[].status`。指定版本未找到时结论只限于该版本。网络故障、身份不符、版本响应缺失或记录不完整，都无法证明包不存在。

### 版本的三个来源

- `requested_version` 是请求值。`status` 为 `verified` 时，`version_or_date` 才能作为本条已核版本。用户写下的版本号本身不能用来验证版本存在。
- `latest_version` 需要独立的最新版本信息。只核验了指定旧版时，最新版本可能未知。即使都已核实，也不能用另一版本的文档推断当前 API。
- 先对照 [PyPI 项目和发布元数据](https://docs.pypi.org/api/json/)及[项目名规范](https://packaging.python.org/en/latest/specifications/name-normalization/)。[Go 模块代理记录](https://go.dev/ref/mod#go-proxy-protocol)的版本响应与版本列表承担不同作用。脚本对指定版本按字符串严格比较。遇到同义版本写法时，先查清生态的规范化规则，不能自行放宽匹配。
- `unknown_risk_flags` 说明还缺信息。缺少撤回标记、发布时间或完整版本列表时，不要宣称未撤回、刚发布或只有一个版本。

### 风险提示

`evidence[].risk_flags` 出现以下任意标签时，**严禁默认推荐“直接安装”**，必须在回复中点名警示：

| `risk_flags` | 风险含义 | 应对动作 |
|---|---|---|
| `yanked` | PyPI / crates.io 已撤回该版本 | 拒绝推荐该版本；核查最新稳定非 yanked 版本 |
| `deprecated` | 注册表元数据标示已弃用 | 提示弃用原因（见 `raw_ref`），核查替代包 |
| `single_release` | 本次获取的版本列表中至多一项 | 提示“单次发布”，不等于必然是假包，但需人工核对作者与官网 |
| `new_package` | 现有记录提示近期首次发布 | 结合拼写相似度警示可能的抢注/幻觉包风险 |
| `no_repo_url` | 缺少公开源码仓库链接 | 提示无法溯源源码，生产环境谨慎引入 |

### 使用指定版本
- 核对指定版本时传 `--version`。结合 `raw_ref.version_exists`、撤回和弃用标记判断。报告旧环境实际用过的版本时如实注明，别将它自动当作新项目的推荐版本。
- **不凭记忆拼主版本 API**：不同大版本破坏性变更明显（如 Pydantic v1 vs v2、Spring Boot 2 vs 3），引用 API 行为须结合版本与已核验文档/源码。
- **时效锚点**：输出包版本结论时必须附带核验日期（来自 `checked_at`）。

---

## 本地文件与代码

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

`--lines` 可以独立指定文件与行号，和 `--paths` 一起传入时合并检查。在技能根目录运行下面的示例。

```sh
python scripts/local_verify.py --workspace . --lines "SKILL.md:1-3" --json
```

### 安全边界与结果解读
- **严格防穿越**：越界路径（如 `../../etc/passwd`）会被 `resolve()` + workspace 边界校验拦截并标 `status: "blocked"`，绝不读取。
- **敏感与二进制保护**：`.env`（不含 `.example`/`.template`）、`*.pem`、`*.key`、`id_rsa*`、`credentials*.json`、`secrets.*` 标记 `sensitive_skipped`（仅判存在，绝不读取或回显内容）；二进制文件标 `binary_skipped`。
- **行号越界**：当 `:L1-L2` 超出真实总行数时返回 `status: "not_found"` 并在 `raw_ref.line_count` 给出真实行数，必须修正或删除错误引用。
- **符号解析差异**：
  - `.py` 文件走标准库 `ast.parse()` **精准匹配**，命中为 `verified`，未命中为 `not_found`。
  - `.js`/`.ts`/`.tsx`/`.jsx`/`.java`/`.go`/`.rs` 走保守正则（`raw_ref.parser = "regex_conservative"`），未命中时记 `status: "ambiguous"` 而非武断 `not_found`——此时需直接读取原文件人工确认，避免误报。
- **后置 R07 联动**：在 L2/L3 审查含本地代码引用的草稿时，向 `audit_output.py` 传入 `--workspace <dir>` 自动激活 R07 复核。

---

## 先核对前提

- 用户要求“用 `pandas.read_magic()` 读取”→ 先查真实文档/当前环境版本，若不存在第一时间纠正，说明实际核对的版本和依据，给出已核实的真实函数。
- 用户给一个拟新建文件的规划表 → 在表内明确标注“拟新建/示例路径”，避免 R07 误判为幻觉引用。

## 查询回退与记录范围

npm 响应超限或超时后，按请求目标取单版本。历史发布时间、发布总数等可能未知，应检查 `raw_ref.unknown_risk_flags`。精确版本只能由相同版本的核验记录支持，不能用 latest 替代。Maven 优先辨别稳定版与预发布版，参考 `latest_stable_version`、`latest_version`、`is_prerelease`、`fallback_reason` 和 `source_url`。不明标签不能冒充稳定版。

本地查验遇到部分资料未找到也可返回 1。逐条核对记录。定义位置须覆盖该版本的符号定义行。导入函数不等于在本文件定义。
