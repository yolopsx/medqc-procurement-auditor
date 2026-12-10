"""模块 A：确定性规则引擎。

设计原则
--------
1. **零幻觉**：只做正则与条款关系匹配，命中项必须能回溯到原文行号与字符区间。
2. **可解释**：每条规则携带 `rule_id`、风险等级、规则依据与建议修改表述。
3. **防漏检**：除"有问题"的规则外，还设"缺失型"规则（联网/监护/软件类设备的
   远程操作授权留痕、附件数量计量基准），把"没写"也变成一条可核实的发现。
4. **不误判**：带区间/容差/公差的定值不报；已加"或相当于"的专有词不报。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable
from .document import normalize
from .evidence import DEFAULT_FRAMEWORK, FRAMEWORKS, RULE_EVIDENCE, SCOPES, applicable_code, evidence_for
from .procurement import COVERAGE, RULES

# --------------------------------------------------------------------------
# 数据结构
# --------------------------------------------------------------------------


@dataclass
class Finding:
    """一条审查发现。"""

    rule_id: str
    category: str          # 高危排他 / 逻辑冲突 / 权限留痕缺失 / TCO 预警 / 表述风险
    severity: str          # high / medium / low
    line_no: int
    excerpt: str
    basis: str             # 规则依据
    suggestion: str        # 建议修改表述
    owner: str             # 临床 / 医工 / 采购 / 信息
    highlight: str = ""    # 需要高亮的关键词
    meta: dict = field(default_factory=dict)

    @property
    def severity_label(self) -> str:
        return {"high": "高危", "medium": "中风险", "low": "提示"}.get(self.severity, self.severity)

    @property
    def is_absence(self) -> bool:
        """缺失型发现（全文未检索到相关条款）：无具体原文可定位，列表中靠后排列。"""
        return bool(self.meta.get("missing")) or self.excerpt.startswith("（全文未检索到相关条款）")

    @property
    def location_label(self) -> str:
        """前端/导出统一使用的位置文案。"""
        return "输入未见" if self.is_absence else f"第 {self.line_no} 行"


@dataclass
class AuditResult:
    findings: list[Finding]
    line_count: int
    char_count: int
    scanned_rules: int
    device_kind: str
    summary: dict
    framework: str = DEFAULT_FRAMEWORK
    scope: str = "excerpt"


# --------------------------------------------------------------------------
# 规则依据库（公开法规与通用规范，不含任何院内特征）
# --------------------------------------------------------------------------

BASIS = {
    "EXCLUSIVE_BRAND": (
        "核查技术要求是否限定了特定品牌或供应商，结合兼容性、实际需要和市场调查复核。"
    ),
    "EXCLUSIVE_PATENT": (
        "复核是否指定特定专利或指向特定产品，结合实际用途、必要性与市场调研判断。"
    ),
    "EXCLUSIVE_ALGO": (
        "复核产品指向。优先按可比较的功能、性能与安全需求表述。"
    ),
    "FIXED_VALUE": (
        "参数应描述功能目标与性能边界，而非某一具体机型的精确值；精确到小数点的"
        "尺寸、重量、屏幕对角线等属于典型机型指纹，容易形成排他。"
    ),
    "CONFLICT": (
        "同一采购文件对同一事项应保持唯一口径；前后条款冲突将导致投标响应与验收"
        "依据不唯一，易引发质疑投诉。"
    ),
    "AUTHZ_REMOTE": (
        "安全设计复核项：针对具体远程访问或操作，核查授权范围和审计记录。"
    ),
    "AUTHZ_DATA": (
        "《个人信息保护法》第五十一条要求采取相应保护措施。"
        "结合实际操作核查权限范围和记录要求。"
    ),
    "AUTHZ_ALARM": (
        "临床安全复核项：根据设备用途、适用标准和院内制度核查报警操作的授权和记录。"
    ),
    "UNIT_BASIS": (
        "附件与耗材数量应写明计量基准（每套/每台/总计/全包），否则投标报价与验收"
        "数量无法核对，易产生履约争议。"
    ),
    "WARRANTY_AMBIGUITY": (
        "质保条款应明确起算日、覆盖范围（整机/部件/耗材）、响应与备机安排；"
        "“终身维护”等开放式表述不可验收。"
    ),
    "SLA_AMBIGUITY": (
        "售后服务条款应区分“响应”与“到场”，明确起算时点、故障分级与超时违约责任。"
    ),
    "SUPPLY_LOCKIN": (
        "核对专用耗材、封闭试剂或指定升级路径的必要性、替代性及后续采购竞争影响。"
    ),
}


# --------------------------------------------------------------------------
# 设备类型识别（决定缺失型规则是否启用）
# --------------------------------------------------------------------------

DEVICE_PROFILES = {
    "monitor": {
        "label": "监护/联网设备",
        "keywords": ["监护", "中央站", "遥测", "床旁", "生命体征"],
        "required_controls": ["remote_measure", "patient_edit", "alarm_authz"],
    },
    "ct": {
        "label": "影像/联网设备",
        "keywords": ["CT", "X射线", "断层", "球管", "探测器", "重建"],
        "required_controls": ["remote_measure", "patient_edit", "alarm_authz"],
    },
    "software": {
        "label": "软件/信息系统",
        "keywords": ["信息系统", "信息管理软件", "数据库", "HL7", "PACS", "服务器", "本地部署"],
        "required_controls": ["patient_edit", "audit_log"],
    },
}


def detect_device_kind(text: str) -> str:
    """识别设备类型；多类型同时存在时按优先级归并。"""
    upper = text.upper()
    scores = {}
    for kind, profile in DEVICE_PROFILES.items():
        score = sum(upper.count(kw.upper()) for kw in profile["keywords"])
        scores[kind] = score
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] > 0 else "generic"


# --------------------------------------------------------------------------
# 条款切分：按行号定位，每行视为一条候选条款
# --------------------------------------------------------------------------

_NUMBERING = re.compile(r"^\s*(?:第[一二三四五六七八九十百\d]+[条章节]|[（(]?\d+(?:\.\d+)*[）)]|[一二三四五六七八九十]+、|★|▲|◆|●|■|\*|-)\s*")


def split_clauses(text: str) -> list[tuple[int, str]]:
    """保留行号，去掉行首编号用于语义匹配。"""
    clauses = []
    for idx, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if line:
            clauses.append((idx, line))
    return clauses


# --------------------------------------------------------------------------
# 规则 1：定值无区间嫌疑
# --------------------------------------------------------------------------

# 数量 + 单位，允许千分位、小数、全角数字
_NUM = r"(\d+(?:\.\d+)?|[零一二三四五六七八九十百千万]+)"
_UNIT = r"(kg|Kg|KG|g|mm|cm|m|in|inch|英寸|寸|升|L|ml|mL|μl|uL|kW|W|kVA|VA|mAh|Ah|V|A|Hz|kHz|MHz|GHz|dB|dBA|lux|lx|nits|cd/m2|nit|mmHg|kPa|bar|psi|℃|°C|°F|%|pixel|px|像素|万|个|只|台|套|件|块|条|张|瓶|支|盒|包)"

_FIXED_VALUE_PATTERNS = [
    # 重量
    re.compile(r"(?:重量|整机重量|净重|毛重)\s*(?:为|是|：|:|≈|约)?\s*" + _NUM + r"\s*" + _UNIT, re.I),
    # 尺寸（含 × x * 分隔；单位可只在末尾，如 315×220×180mm）
    re.compile(
        r"(?:外形尺寸|整机尺寸|尺寸|体积|长宽高|占地尺寸|机架尺寸)\s*(?:为|是|：|:|≈|约)?\s*"
        + _NUM + r"\s*(?:mm|cm|m)?\s*[×xX*]\s*"
        + _NUM + r"\s*(?:mm|cm|m)?\s*(?:[×xX*]\s*" + _NUM + r"\s*)?(?:mm|cm|m)",
        re.I,
    ),
    # 屏幕尺寸
    re.compile(r"(?:屏幕尺寸|显示屏尺寸|显示尺寸|屏幕对角线|对角线尺寸|显示器尺寸|显示器)\s*(?:为|是|：|:|≈|约)?\s*" + _NUM + r"\s*(?:英寸|寸|inch|in|′′|″)", re.I),
    re.compile(r"(?:屏幕|显示屏)\s*(?:为|是|：|:)?\s*" + _NUM + r"\s*(?:英寸|寸|inch|in|″)", re.I),
    # 固定分辨率/像素（常见机型指纹）
    re.compile(r"(?:分辨率|显示分辨率)\s*(?:为|是|：|:)?\s*" + _NUM + r"\s*[×xX*]\s*" + _NUM + r"\s*(?:像素|pixel|px)?", re.I),
    # 固定功耗
    re.compile(r"(?:额定功率|输入功率|整机功耗|功耗)\s*(?:为|是|：|:)?\s*" + _NUM + r"\s*(?:W|kW|VA|kVA)", re.I),
    # 固定扫描时间/转速（影像设备典型机型指纹）
    re.compile(r"(?:机架转速|机架旋转时间|扫描时间|转速)\s*(?:为|是|：|:)?\s*" + _NUM + r"\s*(?:秒|s|ms|毫秒)\s*/?\s*(?:圈|转)", re.I),
    # 固定孔径 / 承重（影像设备典型机型指纹；带“不低于/≥”等区间限定的不报）
    re.compile(r"(?:扫描孔径|机架孔径|孔径|检查孔径|成像孔径)\s*(?:为|是|：|:|≈|约)?\s*" + _NUM + r"\s*(?:mm|cm)", re.I),
    re.compile(r"(?:扫描床承重|床承重|承重|载重|最大承重|患者承重)\s*(?:为|是|：|:|≈|约)?\s*" + _NUM + r"\s*(?:kg|Kg|KG)", re.I),
]

_RANGE_HINT = re.compile(r"(≥|≤|>=|<=|不低于|不高于|不小于|不超过|以内|以上|以下|范围|区间|±|公差|误差|约|不小于|不少于|至少|Between|between)", re.I)
_QUALIFIED_BEFORE = re.compile(r"(不小于|不少于|至少|不低于|≥|>=)\s*$")
# 数值之后“紧跟”的公差/区间记号（允许少量空白）：如 4.25kg±0.05kg、720mm~760mm、720mm 至 760mm
# 注意：用 pattern.match(line, pos) 从 pos 起锚定，不能带 ^（^ 只匹配字符串开头）
_TOLERANCE_AFTER = re.compile(r"\s*(?:±|~|～|－|-|—|至|到|误差|公差|以内|以上|以下|起)")


def _match_fixed_value(line: str) -> tuple[str, str] | None:
    """返回首个 (matched_text, 说明)，或 None。"""
    hits = _match_fixed_values(line)
    return hits[0] if hits else None


def _match_fixed_values(line: str) -> list[tuple[str, str]]:
    """返回该行所有定值命中（一行可能同时有屏幕尺寸与分辨率）。"""
    hits: list[tuple[str, str]] = []
    for pattern in _FIXED_VALUE_PATTERNS:
        for m in pattern.finditer(line):
            # 允许区间/公差表述，避免误报。判定只看与该数值“紧邻”的位置，而非整行：
            # 一行含多个参数时，前一个参数的“不低于”不应掩护后一个参数的定值
            # （如“热容量不低于 8MHU，机架扫描孔径为 720mm”仍应命中孔径定值）。
            # ① 数值之前紧邻下限限定词（“不小于 4.25kg”是下限，不是定值）
            if _QUALIFIED_BEFORE.search(line[: m.start()]):
                continue
            # ② 数值之后紧跟公差/区间记号（“4.25kg±0.05kg”“720mm~760mm”）
            if _TOLERANCE_AFTER.match(line, m.end()):
                continue
            matched = m.group(0)
            hits.append((matched, _classify_fixed(matched)))
    # 去重并保持出现顺序
    seen = set()
    unique = []
    for matched, why in hits:
        if matched in seen:
            continue
        seen.add(matched)
        unique.append((matched, why))
    return unique


def _classify_fixed(matched: str) -> str:
    if "分辨率" in matched:
        return "显示分辨率写成固定像素规格，核对是否需要限制其具体数值"
    if any(k in matched for k in ("×", "x", "X", "*")):
        return "外形尺寸采用固定值，核对实际装机空间限制"
    if any(k in matched for k in ("英寸", "寸", "inch")):
        return "显示屏采用固定尺寸，核对临床可视距离和空间要求"
    if any(k in matched for k in ("kg", "Kg", "KG")):
        return "重量采用固定值，核对转运或承载约束"
    return "参数为单一精确值，未给出允许区间"


def _suggest_fixed(matched: str) -> str:
    if "分辨率" in matched:
        return "按界面可读性与临床用途明确所需的最低显示分辨率，并写明验收时的显示设置。"
    if "英寸" in matched or "寸" in matched or "inch" in matched.lower():
        return "按临床可视距离和安装空间明确显示屏对角线的下限或允许区间，说明验收方法。"
    if any(k in matched for k in ("×", "x", "X", "*")):
        return "测量装机与维护空间，按宽、深、高写明有实际约束的尺寸上限，并保留必要间距。"
    if any(k in matched for k in ("承重", "载重")):
        return "按患者体重、配置与使用场景确认最低承重要求，并注明测试工况。"
    if any(k in matched for k in ("kg", "Kg", "KG")):
        return "按转运或承载条件核定整机重量上限，并注明是否包含电池与常用附件。"
    return "改为“≥/≤ 目标值”或“目标值±允许偏差”，并写明测量工况"


# --------------------------------------------------------------------------
# 规则 2：品牌 / 独家专利 / 专有词
# --------------------------------------------------------------------------

_BRAND_MARK = re.compile(r"[®®™℠]|(?:注册商标)|(?:商标注册)")
_EXPLICIT_BRAND = re.compile(
    r"(?:品牌|商标|厂家|厂商|制造商)\s*(?:为|：|:|须为|应为|必须是|限定|指定)\s*[\u4e00-\u9fa5A-Za-z0-9·\-]{2,20}",
    re.I,
)
# 专有技术词：仅作为“疑似”提示，必须人工复核，不直接判定违规
_PROPRIETARY_TERMS = [
    "独家算法", "专利算法", "专有算法", "独家专利", "核心专利", "自主专利", "发明专利技术",
    "独家技术", "专有技术", "专利技术", "独家授权", "区域独家", "唯一指定", "仅限",
    "专有的", "专有", "独家", "专利",
]
_EQUIV = re.compile(r"(或相当于|或相当于|或同等|或同等档次|或同等产品|同等及以上|或优于|或等效)", re.I)
_BRAND_NAMES_HINT = [
    "GE", "Siemens", "Siemens Healthineers", "Philips", "迈瑞", "Mindray", "联影", "United Imaging",
    "科曼", "理邦", "飞利浦", "西门子", "GE医疗", "佳能", "Canon", "富士", "Fujifilm",
    "日立", "Hitachi", "东软", "Neusoft", "械企", "鱼跃", "Yuwell",
]


def _match_brand(line: str) -> tuple[str, str, str] | None:
    """返回 (规则ID, matched, 说明) 或 None。"""
    m = _BRAND_MARK.search(line)
    if m:
        return "EXCLUSIVE_BRAND", m.group(0), "含注册商标/注册标记，可能构成品牌指向"
    m = _EXPLICIT_BRAND.search(line)
    if m and not _EQUIV.search(line):
        return "EXCLUSIVE_BRAND", m.group(0), "直接指定品牌/厂家，且未加“或相当于”"
    vague = re.search(r"(?:某品牌|指定品牌|现有品牌|同品牌|原有品牌)", line)
    if vague and not _EQUIV.search(line):
        return "EXCLUSIVE_BRAND", vague.group(0), "以“现有品牌/某品牌”指代，实际构成品牌指向"
    for term in _PROPRIETARY_TERMS:
        if term in line and not _EQUIV.search(line):
            return "EXCLUSIVE_PATENT", term, f"含“{term}”表述，可能构成独家/专有技术指向"
    for name in _BRAND_NAMES_HINT:
        if re.search(r"(?<![A-Za-z])" + re.escape(name) + r"(?![A-Za-z])", line, re.I) and not _EQUIV.search(line):
            return "EXCLUSIVE_BRAND", name, f"正文出现具体品牌“{name}”，未标注“或相当”"
    return None


# --------------------------------------------------------------------------
# 规则 3：前后条款冲突
# --------------------------------------------------------------------------

TIME_VALUE = re.compile(
    r"(?P<verb>响应|到场|修复|解决|到达)\s*(?:时间|时限)?\s*(?:为|：|:|≤|<=|不超过|在)?\s*"
    r"(?P<num>\d+(?:\.\d+)?)\s*(?P<unit>小时|h|H|分钟|min|工作日|天|日)"
    r"|(?P<num2>\d+(?:\.\d+)?)\s*(?P<unit2>小时|h|H|分钟|min|工作日|天|日)\s*(?:内)?\s*"
    r"(?P<verb2>到场|到达|响应|修复|解决)",
    re.I,
)
WARRANTY_VALUE = re.compile(r"(?:质保|保修)(?:期|时间|年限)?\s*(?:为|：|:|≥|>=|不少于|不得少于|不低于|大于等于|至少)?\s*(\d+)\s*(年|个月|月)", re.I)
_ALARM_VALUE = re.compile(r"(?:报警|警报)\s*(?:时间|延时|延迟)?\s*(?:为|：|:|≤|<=|≤|不超过|应小于)?\s*(\d+(?:\.\d+)?)\s*(秒|s|S|ms|毫秒)", re.I)
_SERVICE_LEVEL = re.compile(r"(紧急|一般|重大|轻微|严重|普通|特急|非紧急)\s*故障")
_SERVICE_PHASE = re.compile(r"(?:质保|保修|维保)期[以之]?(内|外|后|满)")
_ALARM_LEVEL = re.compile(r"(高|中|低)(?:优先级|级)\s*(?:报警|警报)")
_WARRANTY_SUBJECT = re.compile(r"(整机|核心部件|球管|探测器|探头|附件|电池|软件|主机)\s*$")
_PACKAGE_HEADING = re.compile(r"^[ \t]*(?:#{1,6}[ \t]*)?(?:采购包|分标|标项|标段)[ \t]*[0-9一二三四五六七八九十]+[ \t]*[:：]")


def _extract_time_values(lines: list[tuple[int, str]], keyword: str) -> list[tuple[int, str, float, str]]:
    """抽取所有“响应/到场 … 小时”表述。"""
    out = []
    for line_no, line in lines:
        for m in TIME_VALUE.finditer(line):
            verb = m.group("verb") or m.group("verb2") or ""
            # “响应 2 小时内到场”实际约束的是到场时限
            if verb == "响应" and re.match(r"\s*(?:内)?\s*(?:到场|到达)", line[m.end():]):
                verb = "到场"
            if keyword not in verb:
                continue
            try:
                value = float(m.group("num") or m.group("num2"))
            except (IndexError, ValueError):
                continue
            unit = (m.group("unit") or m.group("unit2") or "").lower()
            out.append((line_no, m.group(0), value, unit))
    return out


def _time_to_minutes(value: float, unit: str) -> float | None:
    table = {"小时": 60, "h": 60, "分钟": 1, "min": 1, "工作日": 1440, "天": 1440, "日": 1440}
    return value * table[unit] if unit in table else None


def _detect_conflicts(text: str) -> list[Finding]:
    findings: list[Finding] = []
    package_lines = []
    for line_no, line in split_clauses(text):
        if _PACKAGE_HEADING.match(line):
            findings.extend(_compare_conditions(package_lines))
            package_lines = []
        else:
            package_lines.append((line_no, line))
    findings.extend(_compare_conditions(package_lines))
    return findings


def _compare_conditions(lines: list[tuple[int, str]]) -> list[Finding]:
    findings: list[Finding] = []
    by_number = dict(lines)
    # 3.1 到场/响应时限冲突
    arrival = _extract_time_values(lines, "到场") + _extract_time_values(lines, "到达")
    response = _extract_time_values(lines, "响应")
    for group, label in ((arrival, "到场时限"), (response, "响应时限")):
        groups = {}
        for line_no, matched, value, unit in group:
            key = (value, "工作日") if unit == "工作日" else (_time_to_minutes(value, unit), "分钟")
            preceding = by_number[line_no].split(matched, 1)[0]
            level = _SERVICE_LEVEL.findall(preceding)
            phase = _SERVICE_PHASE.findall(preceding)
            period = "内" if phase[-1:] == ["内"] else "后" if phase else ""
            groups.setdefault((level[-1] if level else "", period), {}).setdefault(key, (line_no, matched, f"{value:g}{unit}"))
        for distinct in groups.values():
            if len(distinct) < 2:
                continue
            sorted_keys = sorted(distinct, key=lambda k: _time_to_minutes(*k) or 0)
            vals_desc = " 与 ".join(distinct[key][2] for key in sorted_keys)
            first_line, first_match, _ = distinct[sorted_keys[0]]
            findings.append(Finding(
                rule_id="CONFLICT_SLA",
                category="逻辑冲突",
                severity="high",
                line_no=first_line,
                excerpt=first_match,
                basis=BASIS["CONFLICT"],
                suggestion=(
                    f"核对 {label} 的不同写法（{vals_desc}）是否对应同一设备、故障等级和起算条件。"
                    "同一条件下请统一表述，不同条件请写明适用范围及验收办法。"
                ),
                owner="采购",
                highlight=vals_desc,
                meta={"values": vals_desc, "group": label, "related": sorted({row[0] for row in distinct.values()})},
            ))
    # 3.2 保修期冲突
    warranty_groups = {}
    for line_no, line in lines:
        for m in WARRANTY_VALUE.finditer(line):
            value, unit = int(m.group(1)), m.group(2)
            subject = _WARRANTY_SUBJECT.search(line[:m.start()])
            key = subject[1] if subject else "整机"
            months = value * 12 if unit == "年" else value
            warranty_groups.setdefault(key, {}).setdefault(months, (line_no, m.group(0), f"{value}{unit}"))
    for warranties in warranty_groups.values():
        if len(warranties) < 2:
            continue
        keys = sorted(warranties)
        vals_desc = " 与 ".join(warranties[key][2] for key in keys)
        first_line, first_match, _ = warranties[keys[0]]
        findings.append(Finding(
            rule_id="CONFLICT_WARRANTY",
            category="逻辑冲突",
            severity="high",
            line_no=first_line,
            excerpt=first_match,
            basis=BASIS["CONFLICT"],
            suggestion=(
                f"核对 {vals_desc} 是否对应相同的设备和质保范围。"
                "统一同一范围内的期限，分别写明起算条件、覆盖部件及延保是否计入总价。"
            ),
            owner="采购",
            highlight=vals_desc,
            meta={"values": vals_desc, "related": sorted({row[0] for row in warranties.values()})},
        ))
    # 3.3 报警延时冲突
    alarm_groups = {}
    for line_no, line in lines:
        if "报警" not in line and "警报" not in line:
            continue
        for m in _ALARM_VALUE.finditer(line):
            try:
                val = float(m.group(1))
            except ValueError:
                continue
            unit = m.group(2).lower()
            level = _ALARM_LEVEL.search(line[:m.start(1)])
            key = level[1] if level else ""
            millis = val if unit in ("ms", "毫秒") else val * 1000
            alarm_groups.setdefault(key, {}).setdefault(millis, (line_no, m.group(0), f"{val:g}{unit}"))
    for alarms in alarm_groups.values():
        if len(alarms) < 2:
            continue
        keys = sorted(alarms)
        vals_desc = " 与 ".join(alarms[key][2] for key in keys)
        findings.append(Finding(
            rule_id="CONFLICT_ALARM",
            category="逻辑冲突",
            severity="medium",
            line_no=alarms[keys[0]][0],
            excerpt=alarms[keys[0]][1],
            basis=BASIS["CONFLICT"],
            suggestion=f"核对不同报警延时（{vals_desc}）的等级、工况与起算事件。按适用版本和临床用途定义判定条件。",
            owner="医工",
            highlight=vals_desc,
            meta={"related": sorted({row[0] for row in alarms.values()})},
        ))
    return findings


# --------------------------------------------------------------------------
# 规则 4：联网/监护/软件类设备的权限与留痕（防漏检专项）
# --------------------------------------------------------------------------

_CONTROL_REQUIREMENTS = [
    ("remote_measure", "远程访问或操作", ["远程测量", "远程监测", "远程数据", "远程查看", "远程访问", "远程控制", "控制监护仪", "集中升级"], "AUTHZ_REMOTE",
     "远程访问或操作", "按操作类型分别核验授权范围和留痕。"),
    ("patient_edit", "患者信息修改", ["患者信息", "病人信息", "患者资料"], "AUTHZ_DATA",
     "患者信息修改", "患者信息属敏感个人信息，修改应分级授权并留痕；"
                     "是否存在配套控制条款待核实。"),
    ("alarm_authz", "报警参数操作", ["报警参数", "报警设置", "报警限值", "报警上下限", "报警暂停", "报警复位", "报警开关"], "AUTHZ_ALARM",
     "报警参数操作", "报警参数属关键安全操作，应限授权人员修改并保留操作记录。"),
    ("audit_log", "审计留痕", ["审计", "日志", "留痕"], "AUTHZ_REMOTE",
     "审计留痕", "按适用制度确定日志范围、防篡改机制及保存期限。"),
]

_AUTHZ_WORDS = ("授权", "权限", "角色")
_AUDIT_WORDS = ("审计", "日志", "留痕", "记录操作")


def _detect_missing_controls(text: str, device_kind: str) -> list[Finding]:
    findings: list[Finding] = []
    required = DEVICE_PROFILES.get(device_kind, {}).get("required_controls", [])
    lines = split_clauses(text)
    for key, label, keywords, rule_id, title, why in _CONTROL_REQUIREMENTS:
        if key == "audit_log" and key not in required:
            continue
        # 找出最相关的条款作为锚点
        anchor: tuple[int, str] | None = None
        for line_no, line in lines:
            if any(kw in line for kw in keywords) and not re.search(r"(?:禁止|不允许)远程", line):
                anchor = (line_no, line)
                break
        # 若全文都没有出现相关主题词，则也提示（缺失型发现）
        if anchor is None:
            if key not in required:
                continue
            findings.append(Finding(
                rule_id=rule_id,
                category="权限留痕缺失",
                severity="medium",
                line_no=1,
                excerpt="（本次提交的文本中未检索到相关条款）",
                basis=f"{BASIS[rule_id]} {why}",
                suggestion=f"补充“{title}”条款：明确授权角色、可操作范围、审计日志字段与保存期限。",
                owner="信息",
                highlight=title,
                meta={"control": key, "missing": True},
            ))
            continue
        anchor_line_no, anchor_line = anchor
        context = "\n".join(
            line for no, line in lines
            if abs(no - anchor_line_no) <= 2 and any(term in line for term in keywords)
        )
        authorized = any(word in context for word in _AUTHZ_WORDS)
        logged = any(word in context for word in _AUDIT_WORDS)
        if not (authorized and logged if key != "audit_log" else logged):
            findings.append(Finding(
                rule_id=rule_id,
                category="权限留痕缺失",
                severity="high" if key != "alarm_authz" or re.search(r"暂停|修改|调整|开关|复位", anchor_line) else "medium",
                line_no=anchor_line_no,
                excerpt=anchor_line[:120],
                basis=f"{BASIS[rule_id]} {why}",
                suggestion=(
                    f"核对第 {anchor_line_no} 行及配套条款。对{title}明确角色与操作范围、"
                    "应记录的操作和可查询字段，日志保存期限按适用要求确定。"
                ),
                owner="信息",
                highlight=title,
                meta={"control": key, "anchor": anchor_line[:60]},
            ))
    return findings


# --------------------------------------------------------------------------
# 规则 5：附件数量单位基准
# --------------------------------------------------------------------------

_QTY_PATTERN = re.compile(
    r"(≥|<=|≤|不少于|不低于|至少|共|合计)?\s*(\d+)\s*(个|只|件|套|台|块|条|张|支|盒|包|根|卷|瓶)",
    re.I,
)
_QTY_BASIS_HINT = re.compile(r"(每套|每台|每件|每个|每组|每床|每排|总计|合计|全包|共\s*\d+|总数|总量|单人|单床|单机)", re.I)
_QTY_SUBJECT = re.compile(r"(附件|耗材|配套|保护套|电极|导联|探头|电池|打印纸|球管|探测器)")


def _detect_quantity_ambiguity(text: str) -> list[Finding]:
    findings = []
    lines = split_clauses(text)
    for line_no, line in lines:
        if not _QTY_SUBJECT.search(line):
            continue
        if _QTY_BASIS_HINT.search(line):
            continue
        # 只检查带下限修饰（≥ / 不少于 / 至少）的数量；裸数量如“32 个”通常已由前文明示归属
        candidates = [m for m in _QTY_PATTERN.finditer(line) if m.group(1)]
        if not candidates:
            continue
        m = candidates[0]
        findings.append(Finding(
            rule_id="UNIT_BASIS",
            category="表述风险",
            severity="medium",
            line_no=line_no,
            excerpt=line[:120],
            basis=BASIS["UNIT_BASIS"],
            suggestion=(
                f"先确认“{m.group(0).strip()}”的计数口径属于单台、每套或整包。"
                "保留原数量上下限，补充供货总数及验收计数方式。"
            ),
            owner="采购",
            highlight=m.group(0).strip(),
            meta={"basis_hint": "每套/每台/总计", "quantity": m.group(0).strip()},
        ))
    return findings


# --------------------------------------------------------------------------
# 规则 6：售后/质保表述风险
# --------------------------------------------------------------------------

_LIFETIME = re.compile(r"(终身维护|终身保修|永久维护|永久免费|终身免费)", re.I)
_LOCKIN = re.compile(r"(必须使用|仅能使用|只能使用|须使用|专用耗材|封闭试剂|唯一耗材|指定耗材|原厂耗材|专机耗材)", re.I)


def _detect_service_risks(text: str) -> list[Finding]:
    findings = []
    for line_no, line in split_clauses(text):
        m = _LIFETIME.search(line)
        if m:
            findings.append(Finding(
                rule_id="LIFETIME_SERVICE",
                category="表述风险",
                severity="medium",
                line_no=line_no,
                excerpt=line[:120],
                basis=BASIS["WARRANTY_AMBIGUITY"],
                suggestion=(
                    f"将“{m.group(0)}”改成可验收的承诺，明确起算条件、服务期限、"
                    "维修和备件范围、费用承担与停产后的供应安排。"
                ),
                owner="采购",
                highlight=m.group(0),
            ))
        m = _LOCKIN.search(line)
        if m and not _EQUIV.search(line):
            findings.append(Finding(
                rule_id="SUPPLY_LOCKIN",
                category="高危排他",
                severity="medium",
                line_no=line_no,
                excerpt=line[:120],
                basis=BASIS["SUPPLY_LOCKIN"],
                suggestion=(
                    f"“{m.group(0)}”可能构成耗材锁定。改为“在满足性能与安全的前提下，"
                    "应兼容经合规评估的等效耗材”，并单独列明耗材单价与年用量。"
                ),
                owner="采购",
                highlight=m.group(0),
            ))
    return findings


# --------------------------------------------------------------------------
# 主入口
# --------------------------------------------------------------------------

def _procurement_findings(lines: list[tuple[int, str]], text: str, scope: str) -> list[Finding]:
    findings = []
    for line_no, line in lines:
        for rule in RULES:
            hit = rule.trigger.search(line)
            if not hit or rule.exception.search(line):
                continue
            findings.append(Finding(
                rule.key, rule.category, rule.severity, line_no, line[:220],
                f"条款触发「{rule.topic}」复核。", rule.action, rule.owner, hit.group(),
                {"topic": rule.topic, "evidence": rule.source},
            ))
    if scope == "complete":
        for key, topic, pattern, action in COVERAGE:
            if not re.search(pattern, text):
                findings.append(Finding(
                    "COVERAGE_" + key, "需求完整性", "low", 1, f"（本次提交的文本未检索到{topic}）",
                    "关键字段核对线索，附件或合同中的约定需要合并核实。", action, "采购",
                    meta={"topic": topic, "evidence": "PROC15", "missing": True},
                ))
    return findings


def audit_document(text: str, framework: str = DEFAULT_FRAMEWORK, scope: str = "excerpt") -> AuditResult:
    """对采购技术参数全文做确定性审查。"""
    if not isinstance(framework, str) or framework not in FRAMEWORKS:
        raise ValueError("未知的采购适用制度")
    if not isinstance(scope, str) or scope not in SCOPES:
        raise ValueError("未知的材料范围")
    original_lines = dict(split_clauses(text))
    text = normalize(text)
    lines = split_clauses(text)
    normalized_lines = dict(lines)
    findings: list[Finding] = []
    device_kind = detect_device_kind(text)

    # 1. 定值
    for line_no, line in lines:
        for matched, why in _match_fixed_values(line):
            findings.append(Finding(
                rule_id="FIXED_VALUE",
                category="高危排他",
                severity="medium",
                line_no=line_no,
                excerpt=line[:120],
                basis=f"{BASIS['FIXED_VALUE']}（{why}）",
                suggestion=_suggest_fixed(matched),
                owner="医工",
                highlight=matched,
            ))
    # 2. 品牌/专利
    for line_no, line in lines:
        hit = _match_brand(line)
        if hit:
            rule_id, matched, why = hit
            findings.append(Finding(
                rule_id=rule_id,
                category="高危排他",
                severity="high",
                line_no=line_no,
                excerpt=line[:120],
                basis=f"{BASIS[rule_id]}（{why}）",
                suggestion=(
                    "删除品牌指向，改为功能性描述；确需引用特定技术时补充“或相当于/或同等档次”，"
                    "并附市场调研与必要性论证。"
                ),
                owner="采购",
                highlight=matched,
            ))
    # 3. 冲突
    findings.extend(_detect_conflicts(text))
    # 4. 防漏检
    findings.extend(_detect_missing_controls(text, device_kind))
    # 5. 数量基准
    findings.extend(_detect_quantity_ambiguity(text))
    # 6. 售后
    findings.extend(_detect_service_risks(text))
    findings.extend(_procurement_findings(lines, text, scope))

    # 去重：同一 rule_id + line_no 只保留一条
    seen = set()
    deduped: list[Finding] = []
    for f in findings:
        key = (f.rule_id, f.line_no, f.highlight)
        if key in seen:
            continue
        seen.add(key)
        code = applicable_code(f.meta.get("evidence", RULE_EVIDENCE.get(f.rule_id)), framework)
        f.meta["evidence"] = code
        source = evidence_for(code, framework)
        if source and f.meta.get("topic"):
            f.basis += source["summary"]
        if not f.is_absence:
            original = original_lines[f.line_no]
            normalized = normalized_lines[f.line_no]
            position = normalized.find(f.excerpt)
            if position >= 0:
                f.excerpt = original[position:position + len(f.excerpt)]
            position = normalized.find(f.highlight) if f.highlight else -1
            if position >= 0:
                f.highlight = original[position:position + len(f.highlight)]
        deduped.append(f)
    # 排序：严重度 → 有具体原文的高危条款在前、缺失型（全文缺漏）靠后 → 行号
    order = {"high": 0, "medium": 1, "low": 2}
    deduped.sort(key=lambda f: (order.get(f.severity, 3), 1 if f.is_absence else 0, f.line_no))
    summary = {
        "total": len(deduped),
        "high": sum(1 for f in deduped if f.severity == "high"),
        "medium": sum(1 for f in deduped if f.severity == "medium"),
        "low": sum(1 for f in deduped if f.severity == "low"),
        "by_category": _count_by(deduped, lambda f: f.category),
        "by_owner": _count_by(deduped, lambda f: f.owner),
        "device_kind": device_kind,
    }
    return AuditResult(
        findings=deduped,
        line_count=len(lines),
        char_count=len(text),
        scanned_rules=6 + len(RULES) + (len(COVERAGE) if scope == "complete" else 0),
        device_kind=device_kind,
        summary=summary,
        framework=framework,
        scope=scope,
    )


def _count_by(items: Iterable[Finding], key) -> dict:
    counts: dict = {}
    for item in items:
        counts[key(item)] = counts.get(key(item), 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: -kv[1]))


__all__ = ["Finding", "AuditResult", "audit_document", "split_clauses", "detect_device_kind", "BASIS"]
