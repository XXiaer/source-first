# 学术文献适配器（`academic.md`）

整合自 v1.6 文献线规范与公开文献接口清单。适用场景（通常为 **L3 严审**）：文献综述、研究现状、开题报告、课程/读书笔记、上传 PDF/课件整理、参考文献真伪核验与引文生成。

遵循[证据范围](../primitives.md)。从原文核实引用是否支持论点，再按[参考文献格式](citation-formats.md)排版。

---

需要按选题推荐文献或给已有段落补引时，参照[选题与引文排版](paper.md)。先核对下列证据要求，再用 `paper.py` 排版。

## 1. 引用闸门（核心铁律）

每一条引用必须来自本次任务中的一次真实检索或上传材料。

**五步流程**：
1. **拆论点**：把要写的内容拆成若干条论断，一条一句。
2. **生成检索词**：每条论断配 2–3 个专业检索词，中英文各试一次。
3. **调接口拿记录**：优先运行 `python <skill_dir>/scripts/lookup.py "<关键词>" --abstract --json`（近几年进展加 `--year-from <YYYY>`），或按文末 API 端点清单直接查询，拿回真实标题、作者、年份、DOI 或 arXiv 编号。
4. **只引用检索结果里的条目**：模型记忆中的文献一律不算——**包括 *Attention Is All You Need* 这类经典论文**，也必须走本次检索取回真实元数据再引用。
5. **从接口元数据生成参考文献表**：严禁手打；优先直接使用 `lookup.py --json` 返回的 `citation_gbt7714` / `citation_apa`（或 `--format gbt7714` / `--format apa` / `--bibtex`），格式与手拼规则见 [citation-formats.md](citation-formats.md)。

**四条禁令**：
- 检索不到就明写“这段没有找到公开文献支持”，降级为 `[推断/建议]` 或删去。
- 禁用“研究表明”“有学者指出”“大量文献证实”等无具体编号的笼统话术（受 R03 拦截）。
- 不凑数：不把只沾边的文献塞进参考文献表，三条扎实的强于十条勉强的。
- 作者、年份、刊名、卷期页码全部原样取自接口返回，改一个字都不行。

---

## 2. 三档流程

输入现状决定档位：有材料先走**第一档**（仅当用户明确要求补外部文献时再衔接第二档）；无材料直走**第二档**；确认有源正常返回但 0 命中时才入**第三档**。

### 第一档：有材料（上传 PDF / 课件 / 论文 / 图片）
1. 读材料提取章节骨架（一级/二级标题）。**长文档须按目录或分页分段完整提取，严禁只读前几页就概括全文**；提取结果为空白（无文字层纯扫描件/图片课件）时立即打断提醒用户。
2. 沿用材料原本骨架组织内容，不另起一套结构。
3. 每条观点出处精确到章节或页码：`（《文件名》第 3 章）`。
4. 联网条件下抽取材料自带的参考文献，用 `python <skill_dir>/scripts/lookup.py --doi "10.xxx,10.yyy" --json` 批量并发反查；无 DOI 时按关键词检索，**标题、第一作者、年份**三者一致才算“找到”。核不到的单独列出提醒用户。
5. **离线规则**：离线或接口不可达时跳过第 4 步在线核验，在核验表对应行写“未核验（离线未连网）”`[未核验/检索失败]`，**严禁**写成“未找到”。材料有什么写什么，不补材料外知识。

### 第二档：只有主题
1. 拆论点。
2. 并发检索：`lookup.py` 默认查 Crossref（书目）、OpenAlex（开放获取链接）、arXiv（理工科预印本）、DBLP（计算机/AI 顶会期刊）；需人文社科或冷门开放期刊补充时显式加 `--sources ...,doaj`。
   - **中文核心期刊双通道补救**：当需要中文文献或国内研究现状，且 `lookup.py` 未检出带摘要的中文核心论文时，若环境具备网页搜索工具（`search_web`），**必须主动执行 1 轮定向检索**（如 `site:jos.org.cn`、`site:cjc.ict.ac.cn`、`site:crad.ict.ac.cn`、`site:cipsc.org.cn`、`site:aas.net.cn` 或 `"<关键词>" ("软件学报" OR "计算机学报" OR "中文信息学报" OR "10.13328" OR "10.11897")`）。候选优先用 `lookup.py --doi` 交叉核验；若属万方等未被 Crossref 收录的中文 DOI（如 `10.3969/...`），必须确认检索结果已返回真实标题、作者、刊期年份与摘要核心结论才可引用并附可点击链接。
3. **只基于摘要与可得全文写作**：摘要未说的细节严禁外推；仅有题录无摘要且无全文时，只列题录，严禁凭标题脑补方法或实验结论。
4. 输出综述框架：论点、论据、每条论据挂单条精确编号（附四级证据标签）。
5. 附覆盖说明：查了哪些源、命中/采用条数、空白子方向；若经双通道仍未覆盖中文核心，**必须在覆盖说明中附上一条为当前主题定制的知网专业检索式**（如 `SU=('检索增强生成' + 'RAG') * SU=('医疗' + '临床') * SU=('幻觉')`，提示勾选北大核心/CSCD 并选 PDF 下载）。

### 第三档：检索不到
**退出码前置条件**：**仅当至少一个检索源正常返回（脚本退出码为 `0` 或 `1`）时才可进入第三档。** 若所有源均因断网、超时或 429/403 失败（退出码 `3`），**严禁**写“公开文献很少”或“研究空白”，必须如实报告检索未完成及失败源。

进入第三档后：
1. 直接说明“这个方向公开文献很少”。
2. 给出三条替代路径：换检索词、换语言（中英互换）、放大或缩小范围。
3. 不拿相近领域文献充数，不提高抽象层次硬凑段落。

---

## 3. 文献线硬规则与打断条件

**专属硬规则**：
1. 摘要是摘要：摘要没写的实现细节、数据集、实验数字一个字都不能编。
2. 中文缺口如实说：知网/万方/维普需要机构账号，进不去就写“中文文献本轮未覆盖”，不拿英文假装覆盖国内研究。
3. 文献观点与用户观点分开：`[推断/建议]` 与查到的事实严格区分。
4. 数量服务于论证：一段话两条扎实引用即可，不堆到八条。
5. 每条引用都可点击：有 DOI 给 `https://doi.org/<DOI>`，有 arXiv 给 `https://arxiv.org/abs/<ID>`。
6. 预印本（arXiv、DBLP `CoRR`）必须显式标注为预印本，禁止冒充期刊或顶会论文。

**需要一次性打断用户的三种情况**：
- 主题过宽（如“人工智能”），先问清课程/子方向。
- 上传材料读不出文字（扫描件、加密 PDF），或上传了**知网 `.caj` 专有格式文件**（无法直接读取），提醒用户**在知网下载页面改选“PDF 下载”或用 CAJViewer 转为 PDF 后再上传**。
- 需要用户自行下载中文文献时，一次说清原因与定制检索式。

---

## 4. 公开文献 API 端点清单（无 Python 环境备用）

有 Python 环境时优先运行 `python <skill_dir>/scripts/lookup.py`（自动并发、双索引去重互补、配置说明见 `references/setup-guide.md`）。各端点实测基准记录于 2026-11-19：

| 源 | 只读 API 地址 | 关键要点与限制 |
|---|---|---|
| **Crossref**（首选书目） | `https://api.crossref.org/works?query.bibliographic=<关键词>&rows=5&select=title,author,issued,DOI,container-title,volume,issue,page,type` | 免费免 Key；建议配 `CROSSREF_MAILTO` 进礼貌池；支持 `filter=from-pub-date:<YYYY>`；关键词用 `+` 连接、中文百分号编码；字段映射见 [citation-formats.md](citation-formats.md) |
| **OpenAlex**（开放获取链接） | `https://api.openalex.org/works?search=<关键词>&per-page=5&select=title,publication_year,cited_by_count,doi,open_access,authorships,primary_location,type` | 无 Key 共享每日 $0.10 额度易 429，建议申请免费 `OPENALEX_API_KEY`；`open_access.oa_url` 给免费全文直链；支持 `filter=from_publication_date:<YYYY>-01-01` |
| **arXiv**（理工预印本） | `https://export.arxiv.org/api/query?search_query=<百分号编码查询>&start=0&max_results=5&sortBy=relevance&sortOrder=descending` | 返回 Atom XML；**空格/引号/括号须百分号编码**，直接拼 `+AND+` 会 400；一次查一个分类避免并发限流；一律标预印本 |
| **DBLP**（CS/AI 顶会期刊） | `https://dblp.org/search/publ/api?q=<关键词>&h=5&format=json` | 免费免 Key，偶发 202 排队或 SSL 校验失败时降级依赖其他源；`venue` 为 `CoRR` 时实质是 arXiv 预印本 |
| **DOAJ**（默认关闭） | `https://doaj.org/api/search/articles/<百分号编码关键词>?pageSize=5` | 相关性偏低，仅人文社科/冷门 OA 补充时用 `--sources crossref,doaj` 显式启用 |
| **Semantic Scholar**（备用） | `https://api.semanticscholar.org/graph/v1/paper/search?query=<关键词>&limit=5&fields=title,year,authors,externalIds,abstract,publicationTypes` | 无 Key 易 429，未配 `S2_API_KEY` 默认跳过；手动调用最多试 2 次 |

**检索纪律**：每条论断配 2–3 个检索词中英各试一次；每接口最多查 2 次（关键词 → 放宽）；连续 2 次空手即停；标记发表年份（`--year-from` 筛近期）并区分预印本/会议/期刊。

---

## 5. 不可用源与中文文献补充路径

### 不可用学术源（禁止在输出中承诺“已检索”）

| 源 | 状态 | 原因 |
|---|---|---|
| 知网（CNKI） | 进不去 | 机构账号 + IP 白名单 |
| 万方、维普 | 进不去 | 订阅制 |
| 国家哲学社会科学文献中心 | 403 | 拒绝脚本访问 |
| 超星、尔雅 | 需登录 | 内容在登录态后 |
| 国家高等教育智慧教育平台 | 有反爬 | JS 挑战页，仅真浏览器可过 |
| 各校图书馆、教务系统 | 进不去 | 校内网 |

### 中文文献四条补充路径（按可靠性排序）
1. **用户自下 PDF 上传**（命中率最高；提前提醒避开 `.caj` 选 PDF 下载）。
2. **Crossref + 期刊官网 `search_web` 双通道**（`site:jos.org.cn`、`site:cjc.ict.ac.cn`、`site:crad.ict.ac.cn`、`site:cipsc.org.cn`、`site:aas.net.cn`）。
3. **中国科技论文在线**（`https://www.paper.edu.cn/`）：公开可访，收录部分中文论文。
4. **ChinaXiv**（`https://chinaxiv.org/`）：前端渲染，静态抓取进不去，须浏览器访问。
- 辅助题录核验（非全文）：**NSTL**（`https://www.nstl.gov.cn/`）文摘库、**国家科技报告服务系统**（`https://www.nstrs.cn/`）。

---

## 6. 关键词匹配陷阱（必查三项）

Crossref / OpenAlex 是关键词匹配而非语义匹配。搜 `"attention is all you need"` 时，前几条命中的常常是**引用它的其他文章**，标题相似但作者、年份、期刊全不同；arXiv 全文按 relevance 排序噪音更大，第一条也必须人工核对标题。

**引用前必须核对三件事**（任一条对不上就不是目标文献）：
1. **标题**是不是目标那一篇（而非“包含这些词”的其他论文）
2. **作者**对不对
3. **年份**对不对
