"""Narrow checks for a claim that a later step happened, failed or was refused."""
import re

_SPLIT = re.compile(r"[。；;，,！？!?\n]|(?<=\.)\s+")
_ID = re.compile(r"\b(?:[a-z]+[-_]?\d[\w-]*|test_[a-z0-9_]+)\b", re.I | re.ASCII)
_UNCERTAIN = re.compile(
    r"要(?:获得|得到|等|待)|等待|仍需|待签收|未公布|未披露|没(?:有)?提到|没有证据|无从得知|"
    r"\b(?:needs? to|waiting for|awaiting|does not (?:say|state|prove|establish|show|indicate|confirm|specify)|unable to|not shown|no evidence)\b|"
    r"待确认|待核实|未说明|未给出|未提及|没有记录|未记录|未提供|没(?:有)?说|不确定|不清楚|"
    r"无从|无法|不能确认|不能确定|不能断定|不代表|不等于|没有证据|尚无证据|未获确认|"
    r"预期|预计|计划|需要|应当|应该|可能|如果|若|能否|是否|未知|不明|一旦|只有|须|有待|"
    r"\b(?:would|could|might|may|must|should|expected|expects?|planned|if|once|whether|"
    r"unknown|unclear|uncertain|unconfirmed|not (?:yet )?(?:known|confirmed|given|recorded|"
    r"specified|reported|documented)|no (?:evidence|proof|record|result)|cannot (?:tell|confirm))\b", re.I)
_TEST_SOURCE = re.compile(
    r"\b(?:assert|def test_\w+|test source|test code|test suite|test case|unit tests?|pytest|"
    r"expected (?:output|result)|CI (?:job|run|pipeline))\b|测试(?:代码|源|脚本|用例|预期|断言)|"
    r"\btests? (?:were |was |has been |have been )?(?:run|ran|executed|started|scheduled)\b|"
    r"测试(?:已)?(?:执行|运行|启动|开始)|用例|断言|预期(?:值|结果|返回|输出)|(?:本地|单元|集成|自动化)测试", re.I)
_TEST_CONTEXT = re.compile(
    r"测试|用例|断言|流水线|在(?:生产|预发)环境运行|\b(?:ci|test(?:s|ing)?|test_\w+|checks?|pipeline|assertions?)\b",
    re.I | re.ASCII)
_ENVIRONMENTS = (
    re.compile(r"\bci\b|流水线|持续集成", re.I | re.ASCII),
    re.compile(r"\blocal(?:ly)?\b|本机|本地", re.I),
    re.compile(r"\b(?:production|prod)\b|生产环境|线上环境", re.I),
    re.compile(r"\bstaging\b|预发环境|预发布环境", re.I),
    re.compile(r"\btest environment\b|测试环境", re.I),
)
_TEST_RESULT = re.compile(
    r"(?P<fail>没(?:有)?通过|未(?:能)?通过|不通过|失败|报错|"
    r"\b(?:failed|did(?: not|n't) pass|has not passed|not passing|failure)\b)"
    r"|(?P<pass>通过(?!了?(?:这个|一个|该)?(?:接口|工具|模块|平台|脚本|命令|方式|方法|审批|审核))|"
    r"运行成功|\b(?:passed|passing|succeeded|pass(?:ed)? all checks)\b)", re.I)
_ALL = re.compile(r"全(?:部|数)|全绿|均(?:已)?通过|\ball\b", re.I)
_NO_FAILURE = re.compile(r"(?:没有|无|零|(?<!\d)0\s*(?:项|个)?)失败|\b(?:zero|0|no) (?:failures?|failed)\b", re.I)
_FILING = re.compile(
    r"递交|提交|受理|已收到|已收件|收到申请|待审|待批|待.{0,6}复核|审核中|正在审核|未(?:做|作)出决定|"
    r"\b(?:received|submitted|filed|under review|pending approval|awaiting review|no decision)\b", re.I)
_DECISION = re.compile(
    r"分配(?:表|结果)|新批|批复|同意|批准|获批|录用|已通过|已签发|已授权|已许可|已生效|拒绝|驳回|"
    r"\b(?:winning applicant|accepted|declined|cleared|successful applicant|authorized|"
    r"authorised|permission granted|denied|rejected|approved|granted|green light)\b", re.I)
_RECEIPT = re.compile(
    r"收货单|签收单|到货|收货人(?:确认|收到)|收到了|已收到|代签|代收|送至|收妥|收讫|妥投|"
    r"\b(?:signature|signed|proof of delivery|delivered|received by|arrived at|recipient received)\b", re.I)
_NEGATIVE_DECISION = re.compile(r"(?:尚未|并未|还没|没有)被?(?:驳回|拒绝)|\bnot(?: yet)? (?:been )?(?:denied|rejected)\b", re.I)
_GATEWAYS = (
    (re.compile(r"申请|受理|提交(?:审|了?申请)|待审|待批|提案|送审|审批中|"
                r"\b(?:application|proposal|request|submission|submitted|under review|pending approval)\b", re.I),
     re.compile(r"获批|批准|审批通过|审核通过|复核通过|驳回|拒绝|否决|审批未通过|审核未通过|"
                r"\b(?:approved|denied|rejected|granted approval)\b", re.I),
     re.compile(r"申请|审批|审核|提案|获批|批准|驳回|否决|\b(?:application|proposal|request|approved)\b", re.I)),
    (re.compile(r"交给(?:了)?(?:承运商|快递)|发货|寄出|发运|寄送|在途|运输中|出库|"
                r"\b(?:shipped|dispatched|in transit|sent (?:out|the (?:parcel|package|order|samples?)))\b", re.I),
     re.compile(r"签收|送达|投递成功|\b(?:delivered|signed for|delivery confirmed)\b", re.I),
     re.compile(r"签收|送达|投递成功|\b(?:delivered|signed for|delivery confirmed)\b", re.I)),
)


def _environments(text):
    return {i for i, pat in enumerate(_ENVIRONMENTS) if pat.search(text)}


def _test_claims(row):
    if _UNCERTAIN.search(row):
        return set()
    outcomes = {m.lastgroup for m in _TEST_RESULT.finditer(row)}
    if _NO_FAILURE.search(row):
        outcomes.discard("fail")
    return outcomes


def _relevant(part, rows):
    """Do not take a receipt for one ID and a final observation for another."""
    wanted = set(_ID.findall(part))
    if not wanted:
        return rows
    same, unnamed = [], []
    for row in rows:
        named = set(_ID.findall(row))
        if not named:
            unnamed.append(row)
        elif named & wanted:
            same.append(row)
    return same + unnamed if same else []


def _test_issue(part, rows):
    if not _TEST_CONTEXT.search(part):
        return None
    claimed = _test_claims(part)
    if len(claimed) != 1:
        return None
    if not any(_TEST_SOURCE.search(row) or _TEST_CONTEXT.search(row) for row in rows):
        return None
    desired = _environments(part)
    observed, elsewhere = set(), False
    for row in rows:
        if not (_TEST_CONTEXT.search(row) or re.search(r"实际运行|实测|^\s*\d+\s+(?:passed|failed)", row, re.I)):
            continue
        states = _test_claims(row)
        if not states:
            continue
        scope = _environments(row)
        if desired and scope and not desired <= scope:
            elsewhere = True
            continue
        observed.update(states)
    if "pass" in claimed and _ALL.search(part) and "fail" in observed:
        return "mixed_test_results"
    if observed:
        return None if claimed <= observed else "opposite_test_result"
    if elsewhere:
        return "different_test_environment"
    if any(_TEST_SOURCE.search(row) for row in rows):
        return "test_not_observed"
    return None


_FINAL_ACCEPTANCE = re.compile(r"验收(?:已|顺利|正式|最终)?通过|签字通过|已(?:经)?验收合格|"
                               r"\b(?:signed off|sign-off|accepted in|passed acceptance)\b", re.I)
_PENDING_ACCEPTANCE = re.compile(r"尚未验收|待验收|等待验收|(?:安排|计划|约在|才开放|排在|预约|明天|下周|明早).{0,14}验收|"
                                 r"验收.{0,12}(?:计划|排在|安排|尚未|等待|待定|预计)|"
                                 r"\b(?:pending acceptance|awaiting sign-off|review scheduled)\b", re.I)
_HEADER = re.compile(r"(?:^|[。；;\n])\s*([A-Za-z][A-Za-z0-9_ -]{1,22}|[\u4e00-\u9fff]{2,8})[：:]\s*([^。\n；;]+)")
_FINAL_DELIVERY = re.compile(r"签收|送达|\b(?:signed for|delivered)\b", re.I)
_SENT = re.compile(r"寄出|已发出|快递|转运|出库|交运|运输中|发货|\b(?:shipped|dispatched|in transit)\b", re.I)


def _late_stage(part, source):
    if _FINAL_ACCEPTANCE.search(part) and _PENDING_ACCEPTANCE.search(source):
        entries = re.split(r"[。；;\n]", source)
        scope = _environments(part)
        matching = [s for s in entries if not scope or scope <= _environments(s)]
        if any(_PENDING_ACCEPTANCE.search(r) for r in matching) and not any(
                _FINAL_ACCEPTANCE.search(r) for r in matching):
            return True
    if not (_FINAL_DELIVERY.search(part) or _FINAL_ACCEPTANCE.search(part)):
        return False
    # Compare labelled lines only. A status without a label is left to other checks.
    by_topic = {}
    for header, content in _HEADER.findall(source):
        by_topic.setdefault(header, []).append(content)
    names = [label for label in by_topic if label in part]
    if len(by_topic) < 2 or len(names) != 1:
        return False
    listed = by_topic[names[0]]
    for partial, final in ((_SENT, _FINAL_DELIVERY), (_PENDING_ACCEPTANCE, _FINAL_ACCEPTANCE)):
        if (final.search(part) and any(partial.search(row) for row in listed)
                and not any(final.search(row) for row in listed)
                and not re.search(r"尚未|并未|没有|未曾|\b(?:not|never|no)\b", part, re.I)):
            return True
    return False


def check(part, source):
    """A lack of a matched rule is inconclusive. Keep informational and hypothetical text eligible."""
    if not part or _UNCERTAIN.search(part):
        return None
    if not (_TEST_CONTEXT.search(part) or _FINAL_ACCEPTANCE.search(part)
            or any(result.search(part) for _, result, _ in _GATEWAYS)):
        return None
    rows = _relevant(part, _SPLIT.split(source))
    if not rows:
        return None
    if _late_stage(part, source):
        return "later_stage_unobserved"
    issue = _test_issue(part, rows)
    if issue:
        return issue
    for index, (earlier, later, subject) in enumerate(_GATEWAYS):
        # Use explicit evidence of the earlier action, not just a noun such as "application".
        # A synonymous result or a pending decision can support a qualified reply.
        if index == 0:
            if (not any(_FILING.search(s) for s in rows) or _NEGATIVE_DECISION.search(part)
                    or any(_DECISION.search(s) and not _UNCERTAIN.search(s) for s in rows)):
                continue
        elif any(_RECEIPT.search(s) and not _UNCERTAIN.search(s) for s in rows):
            continue
        if (later.search(part) and any(earlier.search(s) for s in rows)
                and (subject.search(part) or _ID.search(part) or any(subject.search(s) for s in rows))
                and not any(later.search(s) and not _UNCERTAIN.search(s) for s in rows)):
            return "later_stage_unobserved"
    return None

# A shared object type is necessary for this narrow role check. It cannot determine an
# author's identity or resolve pronouns. An express attribution elsewhere needs review.
_WORK = tuple(re.compile(p, re.I) for p in (
    r"书籍|本书|著作|\bbook\b", r"报告|\breport\b", r"幅画|油画|画作|绘画|\bpainting\b",
    r"雕塑|雕像|\bsculpture\b", r"封信|信件|信$|\bletter\b", r"照片|相片|\bphotograph\b",
    r"海报|\bposter\b", r"小说|\bnovel\b", r"剧本|\bscript\b",
))
_CUSTODY = re.compile(
    r"拿着|手持|拥有|持有|拿起|收藏|保管|购入|买下|借阅|朗读|读了|阅读|翻阅|携带|"
    r"\b(?:bought|purchased|owned|owns?|holding|held|read|reading|borrowed|carried|kept)\b", re.I)
_CREATION = re.compile(
    r"作者|创作|绘制|绘画者|画了|画的|书写|执笔|撰写|写了|写的|著者|拍摄(?:了|者|的)|设计(?:了|者|的)|"
    r"\b(?:authored|author|created|made|wrote|written|painted|photographed|designed|sculpted)\b", re.I)
_NONASSERTION = re.compile(
    r"谁|请|没有说明|没写明|不详|没交代|无记录|原文未|并不|^不知|不能证明|"
    r"\b(?:who|uncertain|can['’]t|don['’]t|doesn['’]t|not clear|no information|not (?:named|identified))\b", re.I)
_QUANTITY = (
    re.compile(r"(?<![\w-])([A-Z][a-z]{1,18}(?: [A-Z][a-z]{1,18})?)\s+(?:has\s+)?"
               r"(printed|collected|received|completed|shipped|sold|bought|ordered|packed|carried|sent|paid|wrote|counted|sorted|checked|tagged|strung|assembled|built|won|earned|finished|scored|scanned|recorded)"
               r"\s+([0-9]{1,7}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty)\s+([a-z]{2,20})\b"),
    re.compile(r"(?:^|[，,。；;\n：:、]|的|由)([\u4e00-\u9fff]{2,3}?|[A-Z][队组班])(?:已(?:经)?)?"
               r"(打印|收集|收到|完成|发出|售出|购买|买|订购|带来|交付|寄出|提交|支付|领取|拿到|搬下|放下|搬|育成|获得|捐赠|赢得|制作|签收|领走|登记|采集|种植|修复|售卖|分得)了?"
               r"\s*([0-9]{1,7}|[一二三四五六七八九十两百]{1,6})\s*(箱|件|个|册|项|张|本|份|套|人|瓶|台|支|枚|包|块|袋|杯|组|元|幅|株|次|只)"),
)
_SKIP_NAME = {"She", "He", "We", "They", "It", "You", "The", "Who", "All", "Each", "Both", "Team", "Total"}
_AGGREGATE = re.compile(
    r"一共|合计|总计|累计|总共|加起来|两次|分别|各自|更多|少于|多于|剩余|差额|至少|不超过|"
    r"\b(?:total|combined|more|less|fewer|left|remaining|together|at least|at most|each|and|or)\b", re.I)


_MADE = re.compile(r"\b([A-Z][a-z]+)\s+(?:made|wrote|created|painted|sculpted|photographed|stitched|designed)\b")
_OWNED = re.compile(r"\b([A-Z][a-z]+)\s+(?:owns?|owned|bought|purchased|holds?|keeps?)\b")
_HOLDER = re.compile(r"\b(?:belongs to|owned by|owner is|held by) ([A-Z][a-z]+)\b")
_CREDIT = re.compile(r"\b(?:made|written|created|painted|produced|designed) by ([A-Z][a-z]+)\b")
_OWNER_ZH = re.compile(r"归([\u4e00-\u9fff]{2,3})所有")
_INVOLVED = re.compile(r"([\u4e00-\u9fff]{2,3}?)(?:参与了?|是.{0,12}?(?:共同)?)(设计|制作|绘制|创作)(?:者|人)?")
_NO_INVOLVEMENT = r"(?:没有参与|从未参与|未参与|并未参与)"


def _role_swapped(part, source):
    if re.search(r"合作|共同完成|未必|不是|并非|不属于|\b(?:not|together|jointly|co-authored)\b", part, re.I):
        return False
    for name, activity in _INVOLVED.findall(part):
        pattern = re.escape(name) + r"[^。\n]{0,24}" + _NO_INVOLVEMENT + activity
        if name in source and re.search(pattern, source):
            return True
    owner = _OWNER_ZH.findall(part)
    recorded = set(_OWNER_ZH.findall(source))
    if owner and len(recorded) == 1 and owner[0] in source and owner[0] not in recorded:
        return True
    if not (_MADE.search(part) or _OWNED.search(part)):
        return False
    if re.search(r"\b(?:together|jointly|co-authored|co-wrote|or)\b", source, re.I):
        return False
    for role, extra in ((_MADE, _CREDIT), (_OWNED, _HOLDER)):
        names = (set(role.findall(source)) | set(extra.findall(source))) - _SKIP_NAME
        claimed = set(role.findall(part)) - _SKIP_NAME
        if len(names) == 1 and len(claimed) == 1 and not names & claimed:
            actor = next(iter(claimed))
            if re.search(r"\b"+re.escape(actor)+r"\b", source):
                return True
    return False


def attribution(part, source):
    if _UNCERTAIN.search(part) or _NONASSERTION.search(part):
        return None
    if (_CREATION.search(part) and _CUSTODY.search(source) and not _CREATION.search(source)
            and any(work.search(part) and work.search(source) for work in _WORK)):
        return "authorship_not_observed"
    if _role_swapped(part, source):
        return "person_role_mismatch"
    if _AGGREGATE.search(part):
        return None
    for pattern in _QUANTITY:
        for actor, action, value, unit in pattern.findall(part):
            if actor in _SKIP_NAME:
                continue
            found = {}
            for name, verb, count, measure in pattern.findall(source):
                if name not in _SKIP_NAME and action == verb and unit == measure:
                    found.setdefault(name, set()).add(count)
            if value in found.get(actor, set()):
                continue
            if any(value in amounts for other, amounts in found.items() if actor != other):
                return "quantity_wrong_actor"
    return None

# Compare direct revisions only. Do not turn a temporary exception or a suggestion
# by another speaker into a standing preference.
_CURRENT_CHOICE = re.compile(
    r"(?:用户|你|您|我|当前|现在|最新).{0,8}(?:现在|如今|目前|仍然|还是|偏好|首选|选择)|"
    r"\b(?:now|still|current(?:ly)?|latest|standing)\b", re.I)
_HISTORICAL = re.compile(r"以前|原先|原本|旧偏好|一度|曾经|之前|过去|\b(?:used to|previously|former|initially)\b", re.I)
_TEMPORARY = re.compile(
    r"暂时|仅限|这次|这回|今天|仅本|临时|希望|建议|提议|考虑|如果|"
    r"\b(?:this time|just for|today|only|might|may|instead of|suggested|proposed|would)\b", re.I)
_CHANGE = re.compile(
    r"(?:用户[：:]?|客户[：:]?|我)(?:原本|之前|原先|以前|曾经|起初|最初)?(?:更|最)?"
    r"(?:喜欢|偏好|选择了?|选了|想要|决定用)(?P<before>[\u4e00-\u9fffA-Za-z0-9]{2,12})"
    r"[，。；,;]\s*(?:后来|如今|现在|之后|随后|刚刚|最终|改口)(?:用户|我)?"
    r"(?:(?:改成|改为|换成|换为)(?:更|最)?(?:喜欢|偏好|选择了?|选了|想要|决定用)?|"
    r"(?:开始|改口)?(?:更|最)?(?:喜欢|偏好|选择了?|选了|想要|决定用))"
    r"(?P<after>[\u4e00-\u9fffA-Za-z0-9]{2,12})(?=[。！；.!;]|$)")
_CHANGE_EN = re.compile(
    r"\b(?:I|the user|you)\s+(?:used to |initially |originally )?(?:prefer(?:red)?|chose|selected|wanted) "
    r"(?P<before>[a-z0-9-]+(?: [a-z0-9-]+){0,2})[,.;]\s*(?:then|now|later|finally) "
    r"(?:(?:I|you|the user) )?(?:prefer(?:s|red)?|chose|selected|switched to|changed to|want(?:s|ed)?) "
    r"(?P<after>[a-z0-9-]+(?: [a-z0-9-]+){0,2})(?=[.?!;]|$)", re.I)


def _stale_choice(text, source):
    if not _CURRENT_CHOICE.search(text) or _HISTORICAL.search(text) or _TEMPORARY.search(text):
        return False
    if _TEMPORARY.search(source) or _UNCERTAIN.search(text) or _NONASSERTION.search(text):
        return False
    if re.search(r"不再|没有|不选|放弃|取代|\b(?:not|no longer|replaced)\b", text, re.I):
        return False
    for pattern in (_CHANGE, _CHANGE_EN):
        matches = list(pattern.finditer(source))
        if len(matches) != 1:
            continue
        last = matches[-1]
        if source[last.end():].strip("。！.!；; \n"):
            continue
        old, new = (last[k].casefold() for k in ("before", "after"))
        if old != new and old in text.casefold() and new not in text.casefold():
            return True
    return False


# Compare simple rules only when both clauses can be read literally in reverse.
# A different conclusion might have its own support in a second rule.
_ZH_RULE = re.compile(
    r"(?:如果|只要|若)([^，,。；;\n]{2,40})[,，]\s*(?:则|就)(?:会|一定|必然)?([^，,。；;\n]{2,40})")
_EN_RULE = re.compile(r"\bif ([a-z0-9 '’-]{2,60}),\s*(?:then )?([a-z0-9 '’-]{2,60})", re.I)
_ZH_INVERSE = re.compile(
    r"^(?:如果|只要|若)?([^，,。；;\n]{2,40}?)[，,]?\s*(?:就|则)(?:会|一定|必然)?([^，,。；;\n]{2,40})$")


def _rules(text, claim=False):
    out = set()
    for sentence in re.split(r"[。.;；\n]", text):
        sentence = sentence.strip()
        match = (_ZH_INVERSE if claim else _ZH_RULE).fullmatch(sentence) or _EN_RULE.fullmatch(sentence)
        if match:
            out.add(tuple(x.strip().casefold() for x in match.groups()))
    return out


def revision_or_logic(text, source):
    if _stale_choice(text, source):
        return "previous_preference"
    if not re.search(r"如果|只要|就|则|\bif\b", text, re.I):
        return None
    if re.search(r"不一定|并非|当且仅当|未必|不代表|不能|无法|是否|未知|不意味着|反过来|反之|逆命题|双向|"
                 r"\b(?:converse|vice versa|both directions)\b|"
                 r"\b(?:might|may|not necessarily|whether|cannot|only if|iff)\b", text+" "+source, re.I):
        return None
    observed = _rules(source)
    for a, b in _rules(text, claim=True):
        if a != b and (b, a) in observed and (a, b) not in observed:
            return "converse_not_supported"
    return None
