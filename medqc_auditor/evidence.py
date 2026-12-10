"""经核对的条文索引。摘要用于提示复核，原文以官方链接为准。"""

EVIDENCE = {
    "PROC20": {
        "title": "《政府采购法实施条例》第二十条",
        "url": "https://xzfg.moj.gov.cn/mobile/law/detail?LawID=417",
        "summary": "核查技术条件是否与实际需求相称，是否指向特定产品或限定特定专利、商标、品牌、供应商。",
    },
    "MOF11": {
        "title": "财政部令第87号第十一条",
        "url": "https://www.mof.gov.cn/zcsjtsgb/gztsgb/201707/t20170711_3578382.htm",
        "summary": "采购需求应完整明确，涵盖功能、技术与安全要求、数量、服务要求及验收标准。",
    },
    "PIPL51": {
        "title": "《个人信息保护法》第五十一条",
        "url": "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/bgt/art/2023/art_f374e8245320413181742e6d1baf4366.html",
        "summary": "个人信息处理者应采取相应安全措施，包括合理确定操作权限。",
    },
}

RULE_EVIDENCE = {
    "EXCLUSIVE_BRAND": "PROC20",
    "EXCLUSIVE_PATENT": "PROC20",
    "EXCLUSIVE_ALGO": "PROC20",
    "SUPPLY_LOCKIN": "PROC20",
    "FIXED_VALUE": "MOF11",
    "UNIT_BASIS": "MOF11",
    "AUTHZ_DATA": "PIPL51",
}

_GOV_LAW = "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/bgt/art/2023/art_47b5807c40c040368eb5f13b489d6c43.html"
_GOV_REG = "https://jdjc.mof.gov.cn/fgzd/202202/t20220225_3790482.htm"
_DEMAND = "https://gks.mof.gov.cn/guizhangzhidu/202105/P020210510621177265265.pdf"
_ORDER_87 = EVIDENCE["MOF11"]["url"]
_TENDER = "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/bgt/art/2023/art_1f79dd79321441a0831f3aed697b4535.html"
_DEVICE = "https://www.samr.gov.cn/zw/zfxxgk/fdzdgknr/fgs/art/2023/art_70607fc4160041a383e68ff6bfb2826f.html"

EVIDENCE.update({
    code: {"title": title, "url": url, "summary": summary}
    for code, title, url, summary in (
        ("LAW22", "《政府采购法》第二十二条", _GOV_LAW, "特殊资格应有项目依据，不得以不合理条件差别对待供应商。"),
        ("LAW41", "《政府采购法》第四十一条", _GOV_LAW, "采购人或受委托的代理机构组织履约验收并由验收成员签字。"),
        ("PROC7", "《政府采购法实施条例》第七条", _GOV_REG, "政府采购工程及与工程建设有关的货物、服务采用招标方式时适用招标投标法体系。工程相关货物须同时满足不可分割和实现工程基本功能所必需。"),
        ("PROC15", "《政府采购法实施条例》第十五条", _GOV_REG, "采购需求原则上应完整明确，并符合相关技术、服务和安全要求。"),
        ("PROC45", "《政府采购法实施条例》第四十五条", _GOV_REG, "按合同技术、服务和安全标准逐项验收并记录履约情况。"),
        ("MOF17", "财政部令第87号第十七条", _ORDER_87, "不得以投标人规模作为资格或评分条件。复核除进口货物以外的厂家授权等材料是否被用于资格差别待遇。"),
        ("MOF20", "财政部令第87号第二十条", _ORDER_87, "招标文件载明技术、数量、服务、验收、评标和拟签合同等。实质性要求应醒目标明。"),
        ("MOF22", "财政部令第87号第二十二条", _ORDER_87, "样品一般不要求，符合例外时写明制作、检测、评审及处理安排。"),
        ("MOF55", "财政部令第87号第五十五条", _ORDER_87, "综合评分因素关联质量、细化量化并对应采购需求，资格不得计分。货物价格权重一般不得低于30%，核对固定价格等例外。"),
        ("DEM9", "《政府采购需求管理办法》第九条", _DEMAND, "技术及商务要求应清楚明确；可量化指标应明确量值、区间等。"),
        ("DEM21", "《政府采购需求管理办法》第二十一条", _DEMAND, "按需求特点设定评审和量化指标；涉及后续采购时考虑兼容性、替代性及后续供应成本。"),
        ("DEM24", "《政府采购需求管理办法》第二十四条", _DEMAND, "履约验收方案明确主体、时间、方式、程序和标准，涵盖各项技术与商务要求。"),
        ("DEM31", "《政府采购需求管理办法》第三十一条", _DEMAND, "重点审查含非歧视、竞争、政策与履约风险。超过2个同类合同须核查合理性，不能直接认定违规。"),
        ("DOM34", "国办发〔2025〕34号", "https://www.mof.gov.cn/zhengwuxinxi/caizhengxinwen/202509/t20250930_3973725.htm", "2026年起按本国产品政策复核产地与支持措施，不以供应商所有制、股权或品牌代替产品标准。"),
        ("BID18", "《招标投标法》第十八条", _TENDER, "招标资格与项目本身要求匹配，禁止以不合理条件限制、排斥或歧视潜在投标人。"),
        ("BID19", "《招标投标法》第十九条", _TENDER, "招标文件载明技术、资格、评标等实质要求和拟签合同主要条款。"),
        ("BID20", "《招标投标法》第二十条", _TENDER, "招标文件不得要求或标明特定生产供应者，或含倾向、排斥潜在投标人的内容。"),
        ("BID23", "《招标投标法》第二十三条", _TENDER, "已发文件的必要澄清或修改需按适用程序书面通知，核对提交投标文件的截止时间。"),
        ("DEV13", "《医疗器械监督管理条例》第十三条", _DEVICE, "第一类产品备案，第二、第三类产品注册；先核产品分类及准入材料。"),
        ("DEV45", "《医疗器械监督管理条例》第四十五条", _DEVICE, "购进时核查供货者合法资质和产品合格证明，留存进货查验记录。"),
    )
})

DEFAULT_FRAMEWORK = "government_tender"
FRAMEWORKS = {
    "government_tender": "政府采购货物／服务招标",
    "government_other": "政府采购其他采购方式",
    "engineering": "工程及与工程建设有关货物／服务招标（按适用性确认）",
    "unknown": "适用制度待确认",
}
SCOPES = {"excerpt": "技术或商务节选", "complete": "完整采购需求（技术及商务）"}
_COMMON = {"PIPL51", "DEV13", "DEV45", "PROC7"}
_GOV = _COMMON | {"LAW22", "LAW41", "PROC15", "PROC20", "PROC45", "DEM9", "DEM21", "DEM24", "DEM31", "DOM34"}
PROFILE_EVIDENCE = {
    "government_tender": _GOV | {"MOF11", "MOF17", "MOF20", "MOF22", "MOF55"},
    "government_other": _GOV,
    "engineering": _COMMON | {"BID18", "BID19", "BID20", "BID23"},
    "unknown": _COMMON,
}

def evidence_for(code: str | None, framework: str) -> dict | None:
    return EVIDENCE[code] if code in PROFILE_EVIDENCE[framework] else None


def applicable_code(code: str | None, framework: str) -> str | None:
    if evidence_for(code, framework):
        return code
    if framework == "government_other":
        replacements = {"MOF11": "PROC15", "MOF17": "LAW22", "MOF20": "PROC15", "MOF55": "DEM21"}
    elif framework == "engineering":
        replacements = {"LAW22": "BID18", "MOF17": "BID18", "PROC20": "BID20",
                        "MOF11": "BID19", "MOF20": "BID19", "PROC15": "BID19", "DEM9": "BID19"}
    else:
        return None
    return replacements.get(code)
