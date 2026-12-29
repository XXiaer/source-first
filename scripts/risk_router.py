"""Advisory floor based on observable signals, never an authorization decision."""
import re

SIGNALS = (
    (4, "consequential", r"删除|付款|转账|生产环境|不可逆|处方|诊断病|医疗|法律意见|delete|transfer funds|production deploy"),
    (3, "outcome", r"已(?:经)?(?:部署|提交|发布|完成)|上线|回滚|已生效|已发送|部署|执行结果|roll(?:ed)? back|deployed|shipped"),
    (2, "check", r"最近|最新|今天|昨天|当前|价格|原话|文件|版本|为什么|数字|引文|文献|截图|代码|视频|why (?:is|was)|latest|price|source code|version|\d+%"),
    (0, "creative", r"虚构|润色|翻译|fictional|translate|写诗"),
)


def classify(task, nodes):
    text = task.get("prompt", "")
    if not isinstance(text, str):
        raise ValueError("Prompt must be text")
    flags = [(n, k) for n,k,pattern in SIGNALS if re.search(pattern, text, re.I)]
    for r in nodes:
        if r["kind"] == "action":
            flags.append((4 if r.get("irreversible") else 3, "action"))
        if r["kind"] in ("evidence", "assumption", "decision", "memory"):
            flags.append((2, r["kind"]))
        if r.get("state") == "conflict" or r.get("risk") == "L4":
            flags.append((4, "critical"))
        if r.get("risk") in ("L1","L2","L3"):
            flags.append((int(r["risk"][1]),"requested"))
    return "L"+str(max((n for n,k in flags), default=1)), sorted({k for n,k in flags})
