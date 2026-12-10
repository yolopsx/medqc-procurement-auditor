"""采购条款规则的边界及法规适用性。"""

import pytest

from medqc_auditor.document import normalize
from medqc_auditor.engine import audit_document
from medqc_auditor.prompt import build_prompt, validate_review
from medqc_auditor.server import result_to_dict


@pytest.mark.parametrize(("line", "rule"), [
    ("投标人注册资本不得低于 500 万元。", "QUAL_SCALE"),
    ("供应商须在本市注册。", "QUAL_LOCAL"),
    ("本市供货业绩加分。", "QUAL_LOCAL_RECORD"),
    ("生产厂家授权书未提供视为投标无效。", "QUAL_FACTORY"),
    ("同类供货合同不少于 3 份。", "QUAL_CONTRACT_COUNT"),
    ("仅限国产品牌投标。", "ORIGIN_POLICY"),
    ("仅认可官网截图。", "PROOF_SINGLE"),
    ("投标时提供实物样品。", "PROOF_SAMPLE"),
    ("取得经营许可证得 3 分。", "SCORE_QUALIFICATION"),
    ("方案优秀得 5 分。", "SCORE_SUBJECTIVE"),
    ("验收以采购人满意为准。", "ACCEPT_DISCRETION"),
    ("验收标准：【待定】。", "DRAFT_PLACEHOLDER"),
    ("医疗器械备案凭证需有效。", "REGISTRATION_SCOPE"),
    ("投标时须提供 FDA 认证证书。", "REGISTRATION_FOREIGN"),
    ("承担机房改造和配电改造。", "DEPLOYMENT_HANDOFF"),
    ("支持 DICOM 3.0 接口。", "INTERFACE_TEST"),
    ("支持远程诊断与维修。", "REMOTE_MAINTENANCE"),
    ("系统按年订阅。", "LICENSE_SCOPE"),
    ("须配原厂侧台板。", "ORIGINAL_COMPONENT"),
    ("氧浓度不低于≥25%。", "REPEATED_OPERATOR"),
    ("可兼容任意品牌透析液。", "COMPATIBILITY_CLAIM"),
    ("生产厂家参考实验室通过 CNAS 认证。", "CERT_TEST_LAB"),
])
def test_positive_context(line, rule):
    assert rule in {f.rule_id for f in audit_document(normalize(line)).findings}


@pytest.mark.parametrize(("line", "rule"), [
    ("注册资本是中小企业声明函填写项。", "QUAL_SCALE"),
    ("为进口货物提供原厂授权书，仅对进口产品生效。", "QUAL_FACTORY"),
    ("同类合同不少于 2 份。", "QUAL_CONTRACT_COUNT"),
    ("不接受进口产品。", "ORIGIN_POLICY"),
    ("禁止远程运维。", "REMOTE_MAINTENANCE"),
    ("支持 DICOM 3.0，并按一致性声明进行联调测试。", "INTERFACE_TEST"),
    ("闭环水路报警系统，内置电池。", "AUTHZ_REMOTE"),
])
def test_false_positive_controls(line, rule):
    assert rule not in {f.rule_id for f in audit_document(normalize(line)).findings}


def test_no_inferred_absence_from_excerpt():
    text = "样本扫描分辨率 1200×800。"
    short = audit_document(text)
    full = audit_document(text, scope="complete")
    assert not any(f.rule_id.startswith("COVERAGE_") for f in short.findings)
    assert all(f.location_label == "输入未见" for f in full.findings if f.rule_id.startswith("COVERAGE_"))
    assert any(f.rule_id == "COVERAGE_ACCEPTANCE" for f in full.findings)


def test_framework_chooses_citations_without_changing_the_observed_phrase():
    text = "投标人注册资本不得低于 500 万元。"
    for mode, fragment in (("government_tender", "第十七条"), ("government_other", "《政府采购法》"), ("engineering", "《招标投标法》")):
        found = result_to_dict(audit_document(text, framework=mode))["findings"][0]
        assert fragment in found["evidence"]["title"]
        assert found["excerpt"] == text
    assert result_to_dict(audit_document(text, framework="unknown"))["findings"][0]["evidence"] is None


def test_ai_review_uses_framework_and_exposes_recheck_actions():
    text = "仅限指定品牌参与。"
    prompt = build_prompt(audit_document(text, framework="engineering"), text, "rows")
    assert "复核或验收办法" in prompt
    assert "BID20" in prompt and "MOF55 " not in prompt
    quote = "仅限指定品牌"
    format_row = f"1｜{quote}｜存在品牌指向｜BID20｜改成验收可测试的指标｜采购｜同步评分表和验收表"
    result = validate_review(format_row, text, "rows", "engineering")["findings"][0]
    assert result["verification"] == "同步评分表和验收表"
    assert result["evidence"]["title"].startswith("《招标投标法》")
    assert validate_review(format_row, text, "rows")["findings"][0]["evidence"] is None


def test_warranty_period_is_not_a_response_conflict():
    text = "质保期内 12 小时内到场；保修期后 2 个工作日内到场。"
    assert "CONFLICT_SLA" not in {f.rule_id for f in audit_document(text).findings}


def test_registration_and_scoring_are_separate():
    text = "投标人按产品类别提供医疗器械注册证或备案凭证。"
    ids = {f.rule_id for f in audit_document(text).findings}
    assert "REGISTRATION_SCOPE" in ids
    assert "SCORE_QUALIFICATION" not in ids


def test_literal_excerpt_is_preserved_after_normalization():
    text = "2. 氧浓度不低于≥２５％，流量：１０ｍｌ/min。"
    finding = next(f for f in audit_document(text).findings if f.rule_id == "REPEATED_OPERATOR")
    assert finding.excerpt == text
    assert finding.highlight == "不低于≥"


def test_new_quantified_threshold_is_replaced_with_a_recheck():
    text = "可供观察的上升式风箱，机身自带 3 个抽屉。"
    content = "1｜机身自带 3 个抽屉｜可能指向特定配置｜DEM9/PROC20/BID20｜改为不少于2个抽屉｜医工｜核对储物空间"
    finding = validate_review(content, text, "rows")["findings"][0]
    assert finding["numericReview"]
    assert "2个" not in finding["suggestion"]
    assert len(finding["evidenceList"]) == 2
    kept = validate_review(content.replace("不少于2个", "3个"), text, "rows")["findings"][0]
    assert not kept["numericReview"] and "3个" in kept["suggestion"]
