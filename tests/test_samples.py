"""两份脱敏样例必须各自跑出丰富报告，且不含真实敏感信息。"""

import re

import pytest

from medqc_auditor.engine import audit_document
from medqc_auditor.server import SAMPLES_ROOT, WEB_ROOT


class TestSampleQuality:
    def test_sample1_rich_report(self, sample1):
        r = audit_document(sample1)
        ids = {f.rule_id for f in r.findings}
        assert r.summary["total"] >= 12
        # 四大模块的代表性规则均应命中
        assert "FIXED_VALUE" in ids
        assert "EXCLUSIVE_BRAND" in ids or "EXCLUSIVE_PATENT" in ids
        assert "CONFLICT_SLA" in ids
        assert "CONFLICT_WARRANTY" in ids
        assert "AUTHZ_REMOTE" in ids
        assert "AUTHZ_DATA" in ids
        assert "AUTHZ_ALARM" in ids
        assert "UNIT_BASIS" in ids
        assert "LIFETIME_SERVICE" in ids or "SUPPLY_LOCKIN" in ids

    def test_sample2_rich_report(self, sample2):
        r = audit_document(sample2)
        ids = {f.rule_id for f in r.findings}
        assert r.summary["total"] >= 10
        assert "FIXED_VALUE" in ids
        assert "EXCLUSIVE_BRAND" in ids
        assert "EXCLUSIVE_PATENT" in ids
        assert "CONFLICT_SLA" in ids
        assert "CONFLICT_WARRANTY" in ids
        assert "AUTHZ_REMOTE" in ids

    @pytest.mark.parametrize("name", ["sample1_中央监护系统.md", "sample2_螺旋CT.md"])
    def test_no_real_identifiers(self, name):
        text = (SAMPLES_ROOT / name).read_text(encoding="utf-8")
        # 不得出现真实医院全称、真实患者信息、密钥样式
        assert not re.search(r"[\u4e00-\u9fa5]{2,}(人民医院|中心医院)", text)
        assert not re.search(r"\b1[3-9]\d{9}\b", text)
        assert not re.search(r"(sk-[A-Za-z0-9]{16,}|api[_-]?key\s*[:=])", text, re.I)
        assert "脱敏" in text or "虚构" in text


class TestSpec09Rework:
    """Spec 09 返工回归：缺失型发现靠后、位置文案、CT 样例医学常识。"""

    def test_absence_findings_sorted_after_anchored_high(self, sample1):
        """同一严重度内，有具体原文的高危条款必须排在“全文缺漏”之前。"""
        r = audit_document(sample1)
        highs = [f for f in r.findings if f.severity == "high"]
        assert highs, "样例 1 应有高危发现"
        first_absence_idx = next((i for i, f in enumerate(highs) if f.is_absence), None)
        if first_absence_idx is not None:
            # 第一个缺失型之前不得再有缺失型（即缺失型连续靠后）
            assert all(f.is_absence for f in highs[first_absence_idx:])

    def test_absence_location_label(self):
        r = audit_document("中央监护系统应支持远程查看床旁数据。")
        absence = [f for f in r.findings if f.is_absence]
        assert absence
        assert all(f.location_label == "输入未见" for f in absence)
        anchored = [f for f in r.findings if not f.is_absence]
        assert all(f.location_label.startswith("第 ") and f.location_label.endswith(" 行") for f in anchored)

    def test_ct_sample_medical_common_sense(self, sample2):
        """CT 样例不得再把“球管重量 4.25kg”当参数；改为机架扫描孔径定值，且仍被定值规则命中。"""
        assert "球管重量为 4.25kg" not in sample2
        assert "机架扫描孔径为 720mm" in sample2
        r = audit_document(sample2)
        assert any(f.rule_id == "FIXED_VALUE" and "720mm" in f.highlight for f in r.findings)

    def test_ct_tco_config_is_ten_year_lifecycle(self):
        """CT 样例 TCO 联动配置：10 年生命周期、核心备件年均 52 万，水面占比约 39%。"""
        html = (WEB_ROOT / "index.html").read_text(encoding="utf-8")
        m = re.search(r"2: \{ name: '高端螺旋 CT'.*?budget: ([\d.]+), years: (\d+), warranty: (\d+), rate: ([\d.]+), parts: ([\d.]+), consum: ([\d.]+)", html, re.S)
        assert m, "未找到 CT 样例 TCO 配置"
        budget, years, warranty, rate, parts, consum = (float(x) for x in m.groups())
        assert years == 10 and warranty == 3
        out_years = years - warranty
        post = budget * rate / 100 * out_years + parts * years + consum * years
        water = budget / (budget + post)
        assert 0.36 <= water <= 0.42, f"水面占比 {water:.3f} 不在 36%–42% 目标区间"
