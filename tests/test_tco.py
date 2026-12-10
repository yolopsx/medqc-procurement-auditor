"""模块 B：TCO 冰山测算测试（确定性算术）。"""

import pytest

from medqc_auditor.tco import DEFAULT_RATE_RED_LINE, TcoInput, compute_tco


class TestTcoArithmetic:
    def test_basic_total(self):
        r = compute_tco(TcoInput(budget=320, years=8, warranty_years=2,
                                 service_rate=0.085, parts_cost=12, consumables_cost=6))
        # 保外 6 年 × 320 × 8.5% = 163.2
        assert r.post_cost == pytest.approx(163.2 + 96 + 48, rel=1e-6)
        assert r.total == pytest.approx(627.2, rel=1e-6)
        assert r.water_line_ratio == pytest.approx(307.2 / 627.2, rel=1e-6)

    def test_water_line_ratio_is_post_over_total(self):
        r = compute_tco(TcoInput(budget=100, years=10, warranty_years=0,
                                 service_rate=0.1, parts_cost=0, consumables_cost=0))
        assert r.post_cost == pytest.approx(100)
        assert r.total == pytest.approx(200)
        assert r.water_line_ratio == pytest.approx(0.5)

    def test_no_out_of_warranty_years(self):
        r = compute_tco(TcoInput(budget=100, years=5, warranty_years=5, service_rate=0.5))
        assert r.post_cost == 0
        assert r.total == 100
        assert r.water_line_ratio == 0

    def test_rate_over_redline_flag(self):
        r = compute_tco(TcoInput(budget=680, years=8, warranty_years=3, service_rate=0.095))
        assert r.service_rate_over_redline is True
        assert any("预警红线" in w for w in r.warnings)

    def test_rate_under_redline_no_flag(self):
        r = compute_tco(TcoInput(budget=680, years=8, warranty_years=3, service_rate=0.06))
        assert r.service_rate_over_redline is False
        assert not any("预警红线" in w for w in r.warnings)

    def test_parts_warning_threshold(self):
        r = compute_tco(TcoInput(budget=100, years=8, warranty_years=2,
                                 service_rate=0.05, parts_cost=5, consumables_cost=0))
        assert any("备件" in w for w in r.warnings)

    def test_consumables_warning_threshold(self):
        r = compute_tco(TcoInput(budget=100, years=8, warranty_years=2,
                                 service_rate=0.05, parts_cost=0, consumables_cost=10))
        assert any("耗材" in w for w in r.warnings)

    def test_ratio_breakdown_sums_to_one(self):
        r = compute_tco(TcoInput(budget=500, years=10, warranty_years=2,
                                 service_rate=0.07, parts_cost=8, consumables_cost=3))
        assert sum(i.ratio for i in r.items) == pytest.approx(1.0, rel=1e-6)
        assert sum(i.amount for i in r.items) == pytest.approx(r.total, rel=1e-6)


class TestTcoValidation:
    def test_zero_budget_rejected(self):
        with pytest.raises(ValueError):
            compute_tco(TcoInput(budget=0))

    def test_negative_years_rejected(self):
        with pytest.raises(ValueError):
            compute_tco(TcoInput(budget=100, years=-1))

    def test_warranty_exceeds_years_rejected(self):
        with pytest.raises(ValueError):
            compute_tco(TcoInput(budget=100, years=3, warranty_years=5))

    def test_rate_out_of_range_rejected(self):
        with pytest.raises(ValueError):
            compute_tco(TcoInput(budget=100, service_rate=1.5))

    def test_negative_parts_rejected(self):
        with pytest.raises(ValueError):
            compute_tco(TcoInput(budget=100, parts_cost=-1))


def test_red_line_default_value():
    assert DEFAULT_RATE_RED_LINE == 0.08
