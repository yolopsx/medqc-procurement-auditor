"""模块 A：确定性规则引擎测试。"""

import pytest

from medqc_auditor.engine import (
    audit_document,
    detect_device_kind,
    split_clauses,
)


def rule_ids(result):
    return [f.rule_id for f in result.findings]


def highlights(result):
    return [f.highlight for f in result.findings]


class TestFixedValue:
    """定值无区间拦截：正则必须命中，区间表述不得误报。"""

    def test_weight_fixed(self):
        r = audit_document("整机重量为 4.25kg。")
        assert "FIXED_VALUE" in rule_ids(r)
        assert any("4.25kg" in h for h in highlights(r))

    def test_screen_fixed(self):
        r = audit_document("屏幕尺寸 12.1 英寸。")
        assert "FIXED_VALUE" in rule_ids(r)
        assert any("12.1 英寸" in h for h in highlights(r))

    def test_dimension_fixed(self):
        r = audit_document("外形尺寸 315×220×180mm。")
        assert "FIXED_VALUE" in rule_ids(r)
        assert any("315×220×180mm" in h for h in highlights(r))

    def test_resolution_fixed(self):
        r = audit_document("分辨率 1280×800。")
        assert "FIXED_VALUE" in rule_ids(r)
        finding = next(f for f in r.findings if f.rule_id == "FIXED_VALUE")
        assert "显示分辨率" in finding.suggestion
        assert "外形尺寸" not in finding.suggestion

    def test_dimensions_do_not_reuse_the_sample_measurement(self):
        r = audit_document("屏幕尺寸 13.3 英寸，外形尺寸 410×260×190mm。")
        suggestions = [f.suggestion for f in r.findings if f.rule_id == "FIXED_VALUE"]
        assert len(suggestions) == 2
        assert all("12.1" not in suggestion and "315×220×180" not in suggestion for suggestion in suggestions)

    def test_upper_bound_not_flagged(self):
        """“≤/不小于/≥”属于区间或下限，不应报定值。"""
        for text in ("整机重量≤4.25kg", "屏幕尺寸≥12.1英寸", "外形尺寸不超过315×220×180mm"):
            r = audit_document(text)
            assert "FIXED_VALUE" not in rule_ids(r), text

    def test_tolerance_not_flagged(self):
        r = audit_document("重量为 4.25kg±0.05kg，误差不超过 2%。")
        assert "FIXED_VALUE" not in rule_ids(r)

    def test_multiple_hits_same_line(self):
        r = audit_document("屏幕尺寸 12.1 英寸，分辨率 1280×800。")
        assert rule_ids(r).count("FIXED_VALUE") == 2


class TestExclusive:
    """品牌/专利/专有词拦截。"""

    def test_registered_mark(self):
        r = audit_document("设备应采用某公司® 专利降噪算法。")
        assert "EXCLUSIVE_BRAND" in rule_ids(r) or "EXCLUSIVE_PATENT" in rule_ids(r)

    def test_explicit_brand(self):
        r = audit_document("为保证与现有系统一致，设备品牌为 GE。")
        assert "EXCLUSIVE_BRAND" in rule_ids(r)
        assert "品牌为 GE" in highlights(r)

    def test_proprietary_term(self):
        r = audit_document("图像重建采用专利算法重建引擎。")
        assert "EXCLUSIVE_PATENT" in rule_ids(r)

    def test_equivalent_not_flagged(self):
        """已加“或相当于”的功能描述不应报排他。"""
        r = audit_document("设备应支持某专有算法或相当于的等效功能。")
        assert "EXCLUSIVE_PATENT" not in rule_ids(r)
        assert "EXCLUSIVE_BRAND" not in rule_ids(r)

    def test_vague_brand_reference(self):
        r = audit_document("设备应与我院现有某品牌中央站实现无缝对接。")
        assert "EXCLUSIVE_BRAND" in rule_ids(r)


class TestConflict:
    """前后条款冲突。"""

    def test_arrival_conflict(self):
        text = "21. 报修响应 2 小时内到场。\n22. 接到报修后 24 小时到场处理。"
        r = audit_document(text)
        assert "CONFLICT_SLA" in rule_ids(r)
        finding = next(f for f in r.findings if f.rule_id == "CONFLICT_SLA")
        assert "2" in finding.highlight and "24" in finding.highlight

    def test_response_conflict(self):
        text = "18. 报修响应 30 分钟内响应。\n19. 接到报修后 2 小时内响应。"
        r = audit_document(text)
        assert "CONFLICT_SLA" in rule_ids(r)

    def test_warranty_conflict(self):
        text = "16. 整机质保 3 年。\n21. 质保期 5 年。"
        r = audit_document(text)
        assert "CONFLICT_WARRANTY" in rule_ids(r)

    def test_alarm_conflict(self):
        text = "8. 高优先级报警延时 10 秒。\n9. 高优先级报警延时 5 秒。"
        r = audit_document(text)
        assert "CONFLICT_ALARM" in rule_ids(r)

    def test_independent_scopes_and_units(self):
        text = (
            "紧急故障 2 小时到场。\n普通故障 24 小时到场。\n"
            "主机质保 1 年，电池质保 6 个月。\n主机质保 12 个月。\n"
            "高优先级报警延时 5 秒。\n普通报警延时 10 秒。\n"
            "高优先级报警延时 5000 毫秒。"
        )
        assert set(rule_ids(audit_document(text))).isdisjoint({"CONFLICT_SLA", "CONFLICT_WARRANTY", "CONFLICT_ALARM"})

    def test_separate_packages_preserve_related_line_positions(self):
        text = "采购包1：监护仪\n整机质保 1 年。\n\n采购包2：CT\n整机质保 3 年。\n整机质保 5 年。"
        conflicts = [f for f in audit_document(text).findings if f.rule_id == "CONFLICT_WARRANTY"]
        assert len(conflicts) == 1
        assert conflicts[0].meta["related"] == [5, 6]

    def test_consistent_sla_not_flagged(self):
        text = "21. 报修响应 2 小时内到场。\n22. 重大故障 2 小时内到场。"
        r = audit_document(text)
        assert "CONFLICT_SLA" not in rule_ids(r)

    def test_equivalent_time_units_and_independent_response(self):
        text = "报修响应 30 分钟，2 小时内到场。\n120 分钟内到场。"
        assert "CONFLICT_SLA" not in rule_ids(audit_document(text))

    def test_different_objects_not_conflict(self):
        """响应与到场是不同约束，不应机械判为冲突。"""
        text = "21. 报修响应 30 分钟内响应。\n22. 接到报修后 2 小时内到场。"
        r = audit_document(text)
        assert "CONFLICT_SLA" not in rule_ids(r)


class TestMissingControls:
    """防漏检专项：联网/监护/软件类设备的远程操作授权留痕。"""

    def test_monitor_missing_remote_authz(self, sample1):
        r = audit_document(sample1)
        ids = rule_ids(r)
        assert "AUTHZ_REMOTE" in ids
        assert "AUTHZ_DATA" in ids
        assert "AUTHZ_ALARM" in ids

    def test_patient_edit_without_audit(self):
        text = "支持在中央站修改患者姓名、性别、年龄等患者信息。"
        r = audit_document(text)
        assert "AUTHZ_DATA" in rule_ids(r)

    def test_remote_view_without_authz(self):
        text = "支持中央站远程查看床旁数据，便于夜间值班巡视。"
        r = audit_document(text)
        assert "AUTHZ_REMOTE" in rule_ids(r)

    def test_alarm_adjust_without_authz(self):
        text = "护士站可调整各床旁报警上下限。"
        r = audit_document(text)
        assert "AUTHZ_ALARM" in rule_ids(r)

    def test_with_authz_not_flagged(self):
        text = (
            "支持中央站远程查看床旁数据。\n"
            "远程查看应按角色分级授权，操作前二次确认，"
            "记录操作人、时间、患者标识与访问时长，审计日志保存不少于 6 个月。"
        )
        r = audit_document(text)
        assert "AUTHZ_REMOTE" not in rule_ids(r)

    def test_password_does_not_satisfy_remote_alarm_controls(self):
        text = "中央监护系统远程访问需输入密码。\n中央站可以控制监护仪报警暂停/复位。"
        findings = audit_document(text).findings
        assert any(f.rule_id == "AUTHZ_REMOTE" and f.line_no == 1 for f in findings)
        assert any(f.rule_id == "AUTHZ_ALARM" and f.line_no == 2 and not f.is_absence for f in findings)

    def test_device_kind_detection(self, sample1, sample2):
        assert detect_device_kind(sample1) == "monitor"
        assert detect_device_kind(sample2) == "ct"


class TestQuantityBasis:
    """附件数量单位基准。"""

    def test_ambiguous_quantity(self):
        text = "本系统配置遥测盒 32 个，另配备用导联线 ≥38 条。"
        r = audit_document(text)
        assert "UNIT_BASIS" in rule_ids(r)
        finding = next(f for f in r.findings if f.rule_id == "UNIT_BASIS")
        assert "38" in finding.highlight

    def test_clear_basis_not_flagged(self):
        text = "每套配置备用导联线 ≥3 条，共 16 套，合计 ≥48 条。"
        r = audit_document(text)
        assert "UNIT_BASIS" not in rule_ids(r)

    def test_total_basis_not_flagged(self):
        text = "附件合计 32 个（总计，含首次装机）。"
        r = audit_document(text)
        assert "UNIT_BASIS" not in rule_ids(r)

    def test_integrated_screen_and_detector_do_not_trigger_attachment_basis(self):
        text = "机架数控触摸显示屏数量≥2 个\n每排探测器物理个数≥800 个"
        assert "UNIT_BASIS" not in rule_ids(audit_document(text))


class TestServiceRisks:
    """售后/质保表述风险。"""

    def test_lifetime_service(self):
        r = audit_document("质保期后提供终身免费维护。")
        assert "LIFETIME_SERVICE" in rule_ids(r)

    def test_supply_lockin(self):
        r = audit_document("投标人应承诺备件供应不少于 5 年，并使用原厂专用耗材。")
        assert "SUPPLY_LOCKIN" in rule_ids(r)


class TestFindingShape:
    """每条发现必须具备可回溯字段。"""

    def test_all_findings_have_required_fields(self, sample1):
        r = audit_document(sample1)
        assert r.findings, "样例应至少命中一条"
        for f in r.findings:
            assert f.rule_id
            assert f.category
            assert f.severity in {"high", "medium", "low"}
            assert f.line_no >= 1
            assert f.excerpt
            assert f.basis
            assert f.suggestion
            assert f.owner in {"临床", "医工", "采购", "信息"}

    def test_no_brand_leak_in_basis(self, sample1):
        """规则依据不得包含具体厂商名，避免把审查意见变成品牌背书。"""
        r = audit_document(sample1)
        for f in r.findings:
            assert "迈瑞" not in f.basis
            assert "西门子" not in f.basis

    def test_summary_consistency(self, sample1):
        r = audit_document(sample1)
        s = r.summary
        assert s["total"] == len(r.findings)
        assert s["high"] + s["medium"] + s["low"] == s["total"]
        assert sum(s["by_owner"].values()) == s["total"]


def test_split_clauses_keeps_line_numbers():
    text = "第一行\n\n第三行"
    clauses = split_clauses(text)
    assert clauses[0][0] == 1
    assert clauses[1][0] == 3


class TestFixedValueGranularity:
    """Spec 09 返工：区间/公差豁免只看与数值紧邻的位置，不被同行其他参数“掩护”。"""

    @pytest.mark.parametrize("text", [
        "球管热容量不低于 8MHU，机架扫描孔径为 720mm。",
        "扫描床最大承重为 205kg。",
        "机架扫描孔径为 720mm。",
        "屏幕尺寸 12.1 英寸。",
    ])
    def test_fixed_value_hit_when_unqualified(self, text):
        r = audit_document(text)
        assert any(f.rule_id == "FIXED_VALUE" for f in r.findings), text

    @pytest.mark.parametrize("text", [
        "机架扫描孔径不低于 700mm。",
        "扫描床承重不低于 200kg。",
        "重量为 4.25kg±0.05kg，误差不超过 2%。",
        "孔径 720mm~760mm。",
        "孔径 720mm 至 760mm。",
        "整机重量≤4.25kg",
        "外形尺寸不超过315×220×180mm",
    ])
    def test_fixed_value_exempt_when_qualified_or_toleranced(self, text):
        r = audit_document(text)
        assert not any(f.rule_id == "FIXED_VALUE" for f in r.findings), [f.highlight for f in r.findings]
