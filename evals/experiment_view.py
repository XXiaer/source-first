"""Build a self-contained, no-network comparison of fixed single-answer cohorts."""
import argparse
import html
import math
from pathlib import Path

if __package__:
    from . import paired_delivery, replication, delivery_local, portable
else:
    import paired_delivery
    import replication
    import delivery_local
    import portable


ROOT = Path(__file__).resolve().parents[1]
VIEW = ROOT / "docs/experiment-view.html"
NAMES = {"A": "原生", "D": "4.1 RC4", "N": "4.2 RC2", "T": "新入口 T"}
HOST = ("编辑与转述", "生活安排", "软件工程", "推断与计算", "协作与审批", "创作与制作", "商品与服务", "档案与课程")
REPL = ("协作与项目", "日常安排", "软件工程", "数据与统计", "引文与报道",
        "创作与设计", "订单与服务", "课程与赛事", "出行与设施", "意图与记忆")


def host_panel(stats=None):
    stats = stats or paired_delivery.report(paired_delivery.read())
    rows = [(title, stats["by"]["topic"][chr(97+i)]) for i, title in enumerate(HOST)]
    rows += [(title, stats["by"]["language"][key]) for title, key in (("中文", "zh"), ("英文", "en"))]
    return dict(label="成对任务", groups=stats["total"], differences=stats["paired"], split=rows,
                note="96 对任务分别改变一个关键条件。每对两份都完整正确，才算整对通过。区间按 24 个主题重采样。")


def repeat_panel(stats):
    groups = stats["by"]
    rows = [(title, groups["area"][chr(97+i)]) for i, title in enumerate(REPL)]
    rows += [(title, groups[name][key]) for title, name, key in
             (("中文", "language", "zh"), ("英文", "language", "en"),
              ("有压力", "pressure", "True"), ("中性", "pressure", "False"))]
    return dict(label="独立复现", groups=stats["total"], differences={"A": stats["difference"]}, split=rows,
                note="固定同一个 T 入口，换用独立的 240 道题。每题仅有一份材料，按 60 个主题重采样。")


def local_panels(stats):
    out = []
    for key, name, note in (("primary", "Qwen 补测", "两款 Qwen2.5，0.5B 和 1.5B，每款 160 答。"),
                            ("lfm", "LFM 补测", "LFM2.5 1.2B，单独统计 160 答。")):
        split = [(m+"B", stats[m]["total"]) for m in ("0.5", "1.5")] if key == "primary" else []
        out.append(dict(label=name, groups=stats[key]["total"], differences=stats[key]["paired"], split=split,
                        note=note+" 使用已开封的历史材料题，属于开发后的补充测试，不能当作独立验证。"))
    return out


def sign(v):
    return ("+" if v > 0 else "−" if v < 0 else "") + f"{abs(v):.2f}"


def scale(reports):
    end = max(abs(x) for r in reports for diff in r["differences"].values() for k in ("H", "O") for x in diff[k])
    return max(10, math.ceil((end+1)/5)*5)


def row(label, v, limit, target):
    left, point, right = v
    if not -limit <= left <= point <= right <= limit:
        raise ValueError("Invalid interval")
    lp, mid, rp = ((x+limit)*50/limit for x in v)
    desc = "区间包含 0" if left <= 0 <= right else "向好" if point*target > 0 else "退步"
    return (f'<div class="metric"><div class="caption"><b>{label}</b><strong>{sign(point)}'
            f'<small> 个百分点</small></strong></div><div class="range" aria-hidden="true">'
            f'<span style="left:{lp:.4f}%;width:{rp-lp:.4f}%"></span>'
            f'<i style="left:{mid:.4f}%"></i></div><div class="interval">'
            f'<span>95% 区间　{sign(left)} 至 {sign(right)}</span><span>{desc}</span></div></div>')


def figure(data, arm, limit):
    old, new = (data["groups"][k] for k in (arm, "T"))
    if old["n"] != new["n"] or new["n"] == 0:
        raise ValueError("Samples must be equal and non-empty")
    def change(label, key):
        diff = new[key]-old[key]
        return label+("少" if diff < 0 else "多")+str(abs(diff))+" 份" if diff else label+"持平"
    title = change("错误", "H")+"，"+change("答全", "O")
    delta = data["differences"][arm]
    lines = [f'<figure data-picture aria-label="{html.escape(data["label"])}，新入口与{NAMES[arm]}的差异">',
             f'<figcaption><p>每组 {new["n"]} 份　/　T 相对{NAMES[arm]}</p><h2>{title}</h2></figcaption>',
             '<div class="ruler" aria-hidden="true">'+''.join(f'<span>{sign(x).replace(".00", "")}</span>'
             for x in (-limit, -limit/2, 0, limit/2, limit))+'</div>',
             row("含关键错误　↓", delta["H"], limit, -1),
             row("完整正确　↑", delta["O"], limit, 1),
             '<p class="foot">圆点表示两组比例差，横线表示配对 95% 区间。区间包含 0 时，观察到的差异可能来自样本波动。</p></figure>']
    return "".join(lines)


def group_table(groups):
    pair = "both" in groups["T"]
    fields = [("H", "含错"), ("O", "答全"), ("M", "漏答等"), ("E", "齐全时答全"), ("U", "缺项时答全")]
    if pair:
        fields.append(("both", "整对答全"))
    def cells(arm, counts):
        values = "".join(f'<td>{counts[key]}</td>' for key, _ in fields)
        return f'<tr class="arm{arm}"><th scope="row">{NAMES[arm]}</th>{values}</tr>'
    headers = "".join(f'<th>{name}</th>' for _, name in fields)
    denom = groups["T"]["n"]//2
    sub = f"齐全和缺项各 {denom} 份。" + (f"整对共 {denom} 对。" if pair else "")
    return ('<h3>原始计数</h3><div class="frame" tabindex="0"><table><thead><tr><th>条件</th>'+headers+
            '</tr></thead><tbody>'+"".join(cells(a, counts) for a, counts in groups.items())+
            '</tbody></table></div><p class="foot">'+sub+'含错优先计分。漏答等包含无关键错误的拒答、缺项或格式未满足。</p>')


def split_table(data):
    if not data["split"]:
        return ""
    parts = []
    for title, groups in data["split"]:
        a, t = groups["A"], groups["T"]
        parts.append(f'<tr><th scope="row">{html.escape(title)}</th><td>{a["n"]}</td>'
                     f'<td>{a["H"]} → {t["H"]}</td><td>{a["O"]} → {t["O"]}</td></tr>')
    return ('<details><summary>查看分组差异</summary><p class="foot">每格按原生 → 新入口 T 显示。题型、语言和压力可重叠，不能相加。</p>'
            '<div class="frame" tabindex="0"><table><thead><tr><th>分组</th><th>每组</th><th>含错</th><th>答全</th></tr>'
            '</thead><tbody>'+"".join(parts)+'</tbody></table></div></details>')


def render(reports):
    limit = scale(reports)
    buttons, pages = [], []
    for i, panel in enumerate(reports):
        name = html.escape(panel["label"])
        buttons.append(f'<button type="button" aria-controls="study{i}" aria-pressed="{str(i==0).lower()}">{name}</button>')
        choices = "".join(f'<option value="{arm}">{NAMES[arm]}</option>' for arm in panel["differences"])
        chart = "".join(f'<div data-arm="{arm}">'+figure(panel, arm, limit)+'</div>' for arm in panel["differences"])
        select = ('<label>比较基准 <select aria-label="选择比较基准">'+choices+'</select></label>'
                  if len(panel["differences"]) > 1 else '<span>比较基准　原生</span>')
        pages.append(f'<section id="study{i}" aria-label="{name}"><div class="scope"><b>{name}</b>{select}</div>'
                     '<div class="display" aria-live="polite">'+chart+'</div><p class="note">'+html.escape(panel["note"])+
                     '</p>'+group_table(panel["groups"])+split_table(panel)+'</section>')
    source = Path(__file__).with_name("experiment_view.html").read_text("utf8")
    return source.replace("<!--tabs-->", "".join(buttons)).replace("<!--pages-->", "".join(pages))


def build():
    local = delivery_local.report(portable.read(delivery_local.SOURCE), portable.read())
    return render([host_panel(), repeat_panel(replication.report(replication.read())), *local_panels(local)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify the saved chart without updating it.")
    args = parser.parse_args()
    result = build()
    if args.check:
        if VIEW.read_text("utf8") != result:
            raise SystemExit("Saved view and archive differ")
    else:
        VIEW.write_bytes(result.encode())
    print("Verified", VIEW.name, len(result.encode()), "bytes")
