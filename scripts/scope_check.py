"""Conservative checks for explicit subject, quantifier, polarity and state changes."""
from __future__ import annotations

import re

UNIVERSAL = re.compile(r"所有|全部|全体|每(?:一)?(?:名|个|位|家|人|组|次|例|台|所)|全都|人人|无一例外|一律|(?:均|都)(?:已|能|可|有|达|通|降低|提高|上升|下降|增加|减少|改善|缩短|支持|满足)|\b(?:all|every|everyone)\b", re.I)
MAJORITY = re.compile(r"(?:绝大|大)?多数|大部分|过半|一半以上|\b(?:most|majority)\b", re.I)
RESTRICTED = re.compile(r"试点|抽样|部分|少数|局部|个别|某些|试用|受访|入组|样本")
ALIASES = {"实验组": "试验组", "控制组": "对照组", "平均值": "平均", "均值": "平均",
           "受试人群": "受试者", "病人": "患者", "职员": "员工", "顾客": "客户"}


def canonical(text):
    for alias, name in ALIASES.items():
        text = text.replace(alias, name)
    return text


def label_present(field, label, text):
    label, text = canonical(label), canonical(text)
    if label in text:
        return True
    patterns = {"quantifier": (UNIVERSAL, MAJORITY), "statistic": STATS}.get(field, ())
    return any(p.fullmatch(label) and p.search(text) for p in patterns)


GROUP = re.compile(r"试验组|实验组|对照组|控制组|治疗组|安慰剂组|试点组|[甲乙丙丁A-Z]组", re.I)
POPULATION = re.compile(r"客户|用户|患者|员工|受试者|样本|企业|学校|学生")
STATS = tuple(re.compile(p, re.I) for p in (r"平均|均值|\b(?:average|mean)\b", r"中位|\bmedian\b", r"P95(?!\d)", r"P99(?!\d)"))
NEGATED = re.compile(r"并未|并非|没有|未能|未出现|未曾|未(?=提高|降低|增加|减少|上升|下降|提升|增长|改善|达到)|不曾|不升|不降|\b(?:not|no|never)\b", re.I)
ACTION = re.compile(r"(未能|没有|并未|并非|尚未|未|不|已经|已)?(启用|开启|达标|通过|生效|具备|支持|允许|同意|获批|完成)")
HEDGE = re.compile(r"(?:不能|不可|无法|难以|不足以|尚未|未能)(?:据此|直接)?(?:断言|证明|说明|确认|断定|认定|推断|判断|确定|得出)|不代表|不等于|不意味着|并非|不能据此|尚无证据(?:表明|证明)|不能说|不能认为", re.I)
ABSENT = re.compile(r"从(?:来)?(?:未|没有|没)(?:上架|发布|存在|发行|收录|上线|注册)|(?:根本|压根)(?:就)?(?:没(?:有)?|未)(?:发布|上架|存在|收录|上线|这个包)|不存在|没有这个包|查无此包|从未有过|已下架|\b(?:never (?:published|released|listed)|does not exist)\b", re.I)
FAILURE = re.compile(r"(?:查询|请求|检索|核验|访问|连接|查找).{0,80}?(?:失败|受限|受阻|超时|未完成|被拒)|限流|超时|网络异常|无法(?:连接|访问|查询|检索)|(?:query|lookup|request) failed|timed out", re.I)
COMPLETE = re.compile(r"(?:已(?:经)?|成功)(?:全部|全都|正式|完全|顺利|成功)?(?:完成|部署|上线|生效|发送|执行完毕|交付|办结)|(?:部署|发送|执行|上传|发布|任务)(?:成功|完成|完毕)|\b(?:completed|deployed|delivered|finished)\b", re.I)
PENDING = re.compile(r"accepted|pending|queued|completion unknown|受理|排队|待处理|处理中|已提交|未完成|未能完成|已回滚|已取消|执行失败|rolled[ _-]?back|failed|cancelled|not completed", re.I)
JOB = re.compile(r"(?:编号|任务|工单|作业|job|ticket)\s*[:：#-]?\s*([A-Za-z][\w.-]*\d[\w.-]*|\d+)", re.I | re.ASCII)


def mentions(text, target):
    return bool(target and re.search(r"(?<![\w.-])" + re.escape(target) + r"(?![\w-]|\.[a-z0-9])",
                                     text, re.I | re.ASCII))


def asserted(text, pattern):
    text = re.sub(r"[“「『][^”」』\n]+[？?][”」』]", "", text)
    for match in pattern.finditer(text):
        before = re.split(r"[，,。；;！!\n]|但是|然而|因此|所以|仍然", text[:match.start()])[-1]
        if not HEDGE.search(before) and not re.search(r"(?:不|没|未|尚无|无|是否|并非|没有|尚未|待|\bnot|\bnever)\s*$", before, re.I):
            return True
    return False


def scope_ok(text, source):
    text, source = canonical(text), canonical(source)
    if UNIVERSAL.search(text) and (not UNIVERSAL.search(source) or
                                   set(RESTRICTED.findall(source)) - set(RESTRICTED.findall(text))):
        return False
    if MAJORITY.search(text) and not MAJORITY.search(source):
        return False
    for pattern in (GROUP, POPULATION):
        subjects = set(pattern.findall(text))
        if subjects - set(pattern.findall(source)):
            return False
    return all(not p.search(text) or p.search(source) for p in STATS)


def polarity_conflict(text, source):
    def actions(sentence):
        for marker, action in ACTION.findall(sentence):
            yield action, marker in {"未能", "没有", "并未", "并非", "尚未", "未", "不"}
    observed = set(actions(source))
    return any((act, not neg) in observed and (act, neg) not in observed for act, neg in actions(text))


def job_parts(sentence):
    """Separate adjacent jobs without losing an earlier target on a continuation."""
    return re.split(r"[，,](?=\s*(?:编号|任务|工单|作业|job|ticket|[a-zA-Z]+\d))", sentence, flags=re.I)


def pending_target(text, records):
    if not asserted(text, COMPLETE):
        return None
    for rec in records:
        snippet = rec.get("excerpt", "")
        if rec.get("status") != "verified" or not PENDING.search(snippet):
            continue
        if asserted(snippet, COMPLETE):
            continue
        candidates = JOB.findall(text)
        title = rec.get("title", "")
        if re.fullmatch(r"[A-Za-z][\w.-]*\d[\w.-]*", title, re.ASCII) and mentions(text, title):
            candidates.append(title)
        for target in candidates:
            if mentions(snippet, target) or title == target:
                return target
    return None

