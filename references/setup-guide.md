# 环境与凭据配置指南

`source-first` 的全部脚本仅使用 Python `>=3.8` 标准库、默认严格只读运行，**不写入本地配置文件，也不读取任何凭据文件**。以下环境变量均为可选配置，但配置后可显著减少限流并提升 API 礼貌池稳定性。

## 1. GitHub Token（强烈建议配置，用于开源仓库线）

未认证时 GitHub 搜索接口限流 10 次/分钟、仓库目录接口仅 60 次/小时，共享出口 IP 下极易触发 403/429。

- **申请入口**：GitHub → `Settings` → `Developer settings` → `Personal access tokens` → `Tokens (classic)` 或 `Fine-grained tokens`
- **最小权限**：仅勾选公开仓库只读权限（`public_repo` 只读，无需写权限或管理员权限）
- **配置方式**（仅设为环境变量，切勿写入代码或仓库）：
  - PowerShell：`$env:GITHUB_TOKEN = "ghp_你的Token"`
  - Bash / Zsh：`export GITHUB_TOKEN="ghp_你的Token"`
- **轮换与撤销**：在 GitHub Token 设置页随时可点击 `Regenerate` 或 `Revoke`。

## 2. OpenAlex API Key（可选，用于文献线）

OpenAlex 无 Key 时按 IP 共享每日 0.10 美元额度，云端或密集检索易返回 429；申请免费 Key 后每日额度提升至 1 美元。

- **申请入口**：`https://openalex.org/upgrade`
- **配置方式**：设置环境变量 `OPENALEX_API_KEY`。

## 3. Crossref 礼貌池邮箱（可选，用于文献线）

Crossref 不需要 Key，但在 `User-Agent` 中附带联系邮箱可进入礼貌池（Polite Pool），连接更稳定。

- **配置方式**：设置环境变量 `CROSSREF_MAILTO="your_email@example.com"`（仅填邮箱即可）。

## 4. Semantic Scholar API Key（可选，用于文献线）

Semantic Scholar 无 Key 时经常返回 429，因此脚本默认不主动查询它。

- **申请入口**：`https://www.semanticscholar.org/product/api`
- **配置方式**：设置环境变量 `S2_API_KEY`（配置后自动激活，或通过 `--sources semanticscholar` 显式调用）。

## 5. 通用联系信息 `SOURCE_FIRST_CONTACT`（可选，v2.0 新增）

`scripts/_evidence.py` 中的 `make_user_agent()` 在构造合规 `User-Agent` 时支持读取 `SOURCE_FIRST_CONTACT`（如联系邮箱或主页 URL）。特别是 **crates.io** API 要求 `User-Agent` 包含工具名与有效联系方式；未设置时脚本会使用默认项目地址，若高频调用或需标识自用实例，可显式设置：

- PowerShell：`$env:SOURCE_FIRST_CONTACT = "your_email@example.com"`
- Bash / Zsh：`export SOURCE_FIRST_CONTACT="your_email@example.com"`

> 若未配置 `CROSSREF_MAILTO`，亦可在文献线单独使用 `CROSSREF_MAILTO`；两者互不冲突，且均不会回显在报错信息中。

## 6. 环境验证

运行只读自检脚本验证 Python 版本、环境变量配置状态（仅检测是否存在，**绝不回显任何密钥值**）及各公开学术/仓库/包注册表端点连通性：

```bash
python <skill_dir>/scripts/check_environment.py
python <skill_dir>/scripts/check_environment.py --offline   # 仅检查本地环境，不发网络请求
python <skill_dir>/scripts/check_environment.py --strict    # CI 严格模式（仅核心必选端点失败报错）
```

## 7. 后置审计脚本 `audit_output.py` 用法示例

生成草稿并保留前置核验 `--json` 证据后，执行确定性审计（建议把草稿与证据放在宿主安全临时目录，或使用 `--draft -` 走 stdin，勿写入用户业务仓库根目录）：

**Windows PowerShell**：

```powershell
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

# 基础 L3 静态 + 证据交叉比对（零联网）
python "$skillDir\scripts\audit_output.py" --draft "$draftPath" --evidence "$evPaper" --evidence "$evPkg" --level L3 --json

# 附加本地代码路径/符号校验（激活 R07）与在线偷渡实体兜底（上限 10 条）
python "$skillDir\scripts\audit_output.py" --draft "$draftPath" --evidence "$evAll" --workspace "$repoRoot" --level L3 --live-check --max-live 10 --json
```

**Bash / Zsh（macOS / Linux）**：

```bash
python3 "$SKILL_DIR/scripts/audit_output.py" --draft - --evidence "$EV1" --level L3 --json < "$DRAFT"
```
