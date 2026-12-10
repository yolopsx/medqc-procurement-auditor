"""模块 C/D：无 Key 离线降级、受控 Prompt 生成、导出表字段完整性。"""

import json

import pytest

from medqc_auditor.document import normalize, read_document
from medqc_auditor.engine import audit_document
from medqc_auditor.prompt import SYSTEM_PROMPT, build_prompt, validate_review
from medqc_auditor.server import Handler, SAMPLES_ROOT, result_to_dict


class TestOfflineDegradation:
    """无 API Key 时，纯规则引擎必须完整可用。"""

    def test_audit_needs_no_key(self, sample1):
        r = audit_document(sample1)
        assert r.summary["total"] >= 10

    def test_prompt_generated_without_key(self, sample1):
        r = audit_document(sample1)
        prompt = build_prompt(r, sample1)
        assert "待审查采购技术参数" in prompt
        assert "确定性规则引擎已命中" in prompt
        assert "请输出" in prompt

    def test_prompt_contains_guardrails(self, sample1):
        prompt = build_prompt(audit_document(sample1), sample1)
        assert "不得编造" in prompt
        assert "待核实" in prompt
        assert "不得输出任何真实预算" in prompt

    def test_prompt_rejects_long_document_without_silent_truncation(self):
        long_text = "采购 CT 一台。\n" * 5000
        with pytest.raises(ValueError, match="请按设备或采购包分段"):
            build_prompt(audit_document(long_text), long_text)

    def test_review_checks_original_line_and_maps_only_known_references(self):
        text = "设备机架孔径为 720mm。\n\n设备质保期为 3 年。"
        item = {"line": 1, "quote": "机架孔径为 720mm", "issue": "核查限定", "suggestion": "补充依据", "owner": "采购"}
        content = json.dumps({"findings": [
            {**item, "evidence": "PROC20"},
            {**item, "line": 2},
            {**item, "issue": "核查验收", "evidence": "自行编造"},
        ]})
        review = validate_review(content, text)
        assert review["discarded"] == 1
        assert review["findings"][0]["evidence"]["url"].startswith("https://xzfg.moj.gov.cn/")
        assert review["findings"][1]["evidence"] is None

    def test_local_qwen_rows_keep_quotes_and_discard_unmatched_lines(self):
        text = '冷却方式为"风冷"。\n支持多级报警。'
        prompt = build_prompt(audit_document(text), text, "rows")
        assert "全角竖线" in prompt
        content = (
            '行1｜冷却方式为"风冷"｜需核实限定依据｜PROC20｜写明可测验收条件｜采购\n'
            '第 2 行|冷却方式为"风冷"|核实验收|null|补充方法|医工'
        )
        review = validate_review(content, text, "rows")
        assert review["corrected"] == 1
        assert review["findings"][1]["line"] == 1
        assert review["findings"][0]["quote"] == '冷却方式为"风冷"'
        assert validate_review("无发现。", text, "rows") == {"findings": [], "discarded": 0, "corrected": 0}
        repeated = '9｜支持多级报警｜核实验收｜null｜补充方法｜医工'
        assert validate_review(repeated, f"{text}\n支持多级报警。", "rows")["discarded"] == 1
        with pytest.raises(ValueError, match="逐行格式"):
            validate_review("模型生成了说明文字", text, "rows")

    def test_result_serializable(self, sample1):
        payload = result_to_dict(audit_document(sample1))
        text = json.dumps(payload, ensure_ascii=False)
        assert "findings" in text

    def test_server_has_no_ai_key_endpoint(self):
        """服务端不提供 Key 存储接口：Key 只应留在浏览器。"""
        forbidden = [n for n in dir(Handler) if "key" in n.lower() and "ai" in n.lower()]
        assert not forbidden


class TestSystemPrompt:
    def test_system_prompt_guardrails(self):
        assert "不得编造法规条款号" in SYSTEM_PROMPT
        assert "无法确认的事实写成" in SYSTEM_PROMPT
        assert "不得输出任何真实预算" in SYSTEM_PROMPT


class TestDocumentReaders:
    def test_read_md(self, sample1):
        text = read_document(SAMPLES_ROOT / "sample1_中央监护系统.md")
        assert "中央监护系统" in text

    def test_read_txt(self, tmp_path):
        p = tmp_path / "a.txt"
        p.write_text("重量为 4.25kg", encoding="utf-8")
        assert read_document(p) == "重量为 4.25kg"

    def test_read_unsupported(self, tmp_path):
        p = tmp_path / "a.pdf"
        p.write_bytes(b"%PDF")
        with pytest.raises(ValueError):
            read_document(p)

    def test_normalize_fullwidth_digits(self):
        assert normalize("重量为 ４．２５ｋｇ") == "重量为 4.25kg"

    def test_normalize_keeps_content(self, sample1):
        normalized = normalize(sample1)
        assert len(normalized) == len(sample1)
        assert "4.25kg" in normalized
        assert "315×220×180mm" in normalized
