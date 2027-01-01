# 论文选题推荐与写作补引

与 [学术文献适配器](academic.md) 的引用闸门一起使用。先识别用户要的是选题书单、在原稿中补引，还是两者都要。两者都要时，书单独立展示，文末只收实际引用的条目。

## 共用核验

1. 提取研究对象、问题、方法和限制。仅发送必要的公开关键词或 DOI，不把未发表的原稿、个人信息、实验数据发给检索服务。先遵守用户的来源、年份、语种和同行评审要求。主题太宽才询问方向。
2. 每个问题用精炼的中英文关键词分别检索。优先运行 `python <skill_dir>/scripts/paper.py topic "<关键词>" --count 5`，可加 `--year-from 2022`。脚本沿用 `lookup.py` 的接口，按题名和摘要的关键词粗排，最多复查目标数两倍的候选。`results` 仅保留有摘要、标题、作者、年份、可核对标识的记录。DOI 反查比对标识、题名、年份和首位作者的规范化姓名，arXiv 取本轮接口返回的编号和摘要页。姓名缩写相同可能是不同作者，需读原始记录复核。
3. 脚本只生成候选。逐篇打开来源核对题录，通读摘要或可得全文。不同版本、同名论文、出版年冲突须回原站核实。按 DOI、arXiv 编号、题名与作者跨轮去重。预印本与正式版内容相符时优先正式版，使用预印本要明确标注。撤稿、来源存疑、仅有题录或未能核实内容的条目不得用来支持论断。
4. 候选不足时换同义词、拆分子问题，按 [学术文献适配器](academic.md) 补查中文期刊官网、全文或 `lookup.py "<检索词>" --abstract --json`。已知 DOI 用 `lookup.py --doi "<DOI>" --abstract --json`。不用 Python 时按 [学术文献适配器](academic.md)中的接口清单 查询。无 DOI 的期刊官网、上传全文等仍按原闸门核对标题、首位作者、年份和原文，附稳定链接或文件页码。用户限定离线时仅定位材料原文，标明未在线核验，不冒充已核验外部文献。
5. `topic` 退出码 0 表示有候选，1 表示本轮没有合格候选，2 表示输入有误，3 表示检索或反查未完成。检查 `summary` 中失败源和反查失败项。每篇 DOI 候选的 `doi_sources` 列出反查命中的来源，`doi_failed_sources` 列出请求失败的来源。仅一个来源命中时不能声称已在多个来源交叉确认。连续两轮无新增即停。筛选未通过、接口失败均不能推断研究空白。

## 只给论文选题

按直接相关性、证据质量和互补性选 **3～5 篇**。优先覆盖选题的核心问题，再考虑背景、方法、对照研究。不要机械截取接口前五条。若仅有 1～2 篇合格就只给这些并说明缺口，零篇时报告实际情况与下一步检索词。用户仅给题目时不代拟论文正文。

每篇给出按目标格式生成的完整条目、可点击核验链接，以及一句基于摘要或全文的选用理由，说明可支持的具体观点和适用章节。最后用一行说明检索源、核验数量与缺口。推荐序号仅用于选文，不能直接当作论文引用编号。

## 在原稿或写作过程中补引

1. 保留已有段落、已写出的句子及章节结构。只有提纲时可先推荐文献，待作者提供句段再插引。若用户明确要求编辑文件，在可编辑副本上操作，保留原件、域代码、脚注、交叉引用和样式。无法直接编辑时给出可替换的段落和文献表，不声称已写入文件。
2. 先读取现有正文、文末表和学校或期刊模板。以明确指定的模板为准，其次沿用原稿；均无时中文默认 GB/T 7714-2015 顺序编码，英文默认 APA 7。若指定格式与原稿冲突且不清楚是否要全篇转换，先问。只有片段且缺少既有编号对应表时先索取文献表，或给出明确标注的段内临时编号，不猜全篇序号。
3. 把外部事实逐句拆开。每条新引文需能指出摘要中的具体依据或全文页码，核对研究对象、条件、指标、结论方向与强度。相关性无法支持因果，单个数据集的表现无法支持“普遍有效”。直接引语核对原话并按模板标页码或段落。作者自己的结果、主张无需强挂外部文献。缺少支持时原句不动，单列待核，不擅自降调、删除或编写正文。
4. 把引文插在**实际支持的分句旁**，避免整段末尾堆编号。维护本篇论文的“标识 → 首次出现位置 → 编号或作者年 → 文末条目”对应表。跨轮沿用同一稿件已核验记录，换会话重新读取稿件和来源。有旧条目先核对再复用，存疑的旧引文保留并提示。未被引用的推荐不加入文末表。
5. GB/T 按全文首次出现排序，同一篇复用同一编号。仅追加时接续最后编号；中途插入或删除后按全文重排并同步所有旧标记与文末条目。APA 按作者和年份插引，文末按作者排序，同组作者同年按题名分配 a/b 并同步正文。LaTeX 沿用原有键，新键检查冲突。具体规则见 [引用格式](citation-formats.md)。全文交付前双向检查孤立编号、重复条目、未引用新增条目与遗留占位符。

**交付**：先给保留原文的带引文段落，再给同步后的文末参考文献（只有片段时标明新增或复用）。在稿件外简述核验来源、对应句和证据位置，仅在有缺口时列出待核项。不得把核验说明混入论文正文。

## 可选的本地排版工具

`paper.py cite` 只处理排版，不发起检索，也不自动判断语义。仅使用本轮 `topic` 返回且已读过证据的原始 `results`。不要手造核验字段或把用户提交的 JSON 当作核验凭证。先将摘要与目标分句对应，再在分句末临时标 `{{cite:2}}`（从 1 起的候选序号）或 `{{cite:2,1}}`。将原始 JSON 和含标记的 `text` 字段一起经 UTF-8 标准输入传入，也可用 `--text` 提供短段落。

```bash
python <skill_dir>/scripts/paper.py cite --format gbt7714 --text "甲论断{{cite:2}}。乙论断{{cite:1,2}}。" < candidates.json
```

这里的 `candidates.json` 是已复核的检索输出。示例正文会排成“甲论断[1]。乙论断[1,2]。”，文末按候选 2、1 排列。输出 JSON 的 `text` 和 `references` 应同步使用。仅追加全新来源时可用 `--start 8` 接在 [7] 后面。`--format apa` 或 `--format bibtex` 分别生成作者年或 `\cite{...}` 及配套文献表。已有数字编号需先映射为标记，不能混排。特殊模板、跨段旧引用、仅有全文的来源或复杂作者消歧，按上述规则结合原稿人工核校，不强套脚本。

## 贡献与许可

本指南、`scripts/paper.py`、`tests/test_paper.py` 和 `scripts/lookup.py` 的预印本修正改编自 [@Cluoboxin 的 PR #1](https://github.com/XXiaer/source-first/pull/1)。以下为[原提交](https://github.com/XXiaer/source-first/commit/a35708074406905ddc6195318433b555996307a4)所含部分的许可声明。

```text
MIT License

Copyright (c) 2026 XXiaer

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```
