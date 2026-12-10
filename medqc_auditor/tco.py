"""模块 B：全生命周期 TCO 冰山成本测算器（确定性计算）。

冰山模型
--------
购置价只是"水面之上"的可见部分。水下部分包括：

1. 延保/全保年费（保外年份 × 预算 × 年费率）
2. 核心备件（球管/探测器/探头/电池等，按年摊销）
3. 专机耗材（按年用量 × 单价）
4. 基础维保（保内年份通常为 0，可显式给出）

输出各类占比与风险提示，所有计算均为可复核的算术。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from math import isfinite

DEFAULT_RATE_RED_LINE = 0.08  # 保外全保年费率预警红线 8%


@dataclass
class TcoInput:
    budget: float                    # 设备预算（万元）
    years: int = 8                   # 预计使用年限
    warranty_years: int = 2          # 厂商标准质保年限
    service_rate: float = 0.085      # 保外全保年费率（占购置价比例）
    parts_cost: float = 0.0          # 年均核心备件成本（万元/年）
    consumables_cost: float = 0.0    # 年均专机耗材成本（万元/年）
    include_parts: bool = True
    include_consumables: bool = True

    def validate(self) -> list[str]:
        if not all(isfinite(value) for value in (
            self.budget, self.years, self.warranty_years, self.service_rate, self.parts_cost, self.consumables_cost
        )):
            return ["TCO 输入必须为有限数值"]
        errors = []
        if self.budget <= 0:
            errors.append("设备预算必须大于 0")
        if self.years <= 0:
            errors.append("使用年限必须大于 0")
        if self.warranty_years < 0:
            errors.append("标准质保年限不能为负")
        if self.warranty_years > self.years:
            errors.append("标准质保年限不能超过使用年限")
        if self.service_rate < 0 or self.service_rate > 1:
            errors.append("保外全保年费率应在 0–100% 之间")
        if self.parts_cost < 0 or self.consumables_cost < 0:
            errors.append("备件与耗材成本不能为负")
        return errors


@dataclass
class TcoBreakdownItem:
    key: str
    label: str
    amount: float
    ratio: float
    color: str


@dataclass
class TcoResult:
    purchase: float
    post_cost: float
    total: float
    water_line_ratio: float
    items: list[TcoBreakdownItem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    service_rate_over_redline: bool = False
    inputs: dict = field(default_factory=dict)


def compute_tco(data: TcoInput) -> TcoResult:
    """计算全生命周期成本，并给出风险提示。"""
    errors = data.validate()
    if errors:
        raise ValueError("；".join(errors))

    out_years = max(data.years - data.warranty_years, 0)
    service_cost = data.budget * data.service_rate * out_years
    parts_cost = data.parts_cost * data.years if data.include_parts else 0.0
    consumables_cost = data.consumables_cost * data.years if data.include_consumables else 0.0

    post_cost = service_cost + parts_cost + consumables_cost
    total = data.budget + post_cost
    ratio = post_cost / total if total > 0 else 0.0

    items = [
        TcoBreakdownItem("purchase", "购置价（水面之上）", data.budget,
                         data.budget / total if total else 0, "#1B437A"),
        TcoBreakdownItem("service", f"保外全保（{out_years} 年 × {data.service_rate*100:.1f}%）",
                         service_cost, service_cost / total if total else 0, "#0284C7"),
    ]
    if parts_cost > 0:
        items.append(TcoBreakdownItem("parts", "核心备件（球管/探头/电池）", parts_cost,
                                      parts_cost / total if total else 0, "#F59E0B"))
    if consumables_cost > 0:
        items.append(TcoBreakdownItem("consumables", "专机耗材", consumables_cost,
                                      consumables_cost / total if total else 0, "#EF4444"))

    warnings: list[str] = []
    if data.service_rate > DEFAULT_RATE_RED_LINE:
        warnings.append(
            f"保外全保年费率 {data.service_rate*100:.1f}% 超过 {DEFAULT_RATE_RED_LINE*100:.0f}% 预警红线，"
            f"{out_years} 年累计 {service_cost:.1f} 万元，相当于购置价的 {service_cost/data.budget*100:.0f}%。"
        )
    if data.consumables_cost > 0 and data.consumables_cost * data.years > data.budget * 0.5:
        warnings.append(
            f"专机耗材 {data.years} 年累计 {consumables_cost:.1f} 万元，超过购置价 50%，"
            "存在耗材锁定与逐年现金流风险。"
        )
    if data.parts_cost > 0 and data.parts_cost * data.years > data.budget * 0.3:
        warnings.append(
            f"核心备件 {data.years} 年累计 {parts_cost:.1f} 万元，超过购置价 30%，"
            "建议在采购文件中要求供应商承诺备件单价与供应年限。"
        )
    if ratio >= 0.5:
        warnings.append(
            f"后续成本占全生命周期成本 {ratio*100:.0f}%，建议在采购文件中同步公示保外费率、"
            "备件单价与耗材价格，纳入评标比较。"
        )

    return TcoResult(
        purchase=data.budget,
        post_cost=post_cost,
        total=total,
        water_line_ratio=ratio,
        items=items,
        warnings=warnings,
        service_rate_over_redline=data.service_rate > DEFAULT_RATE_RED_LINE,
        inputs={
            "budget": data.budget,
            "years": data.years,
            "warranty_years": data.warranty_years,
            "service_rate": data.service_rate,
            "parts_cost": data.parts_cost,
            "consumables_cost": data.consumables_cost,
            "out_years": out_years,
        },
    )


__all__ = ["TcoInput", "TcoResult", "TcoBreakdownItem", "compute_tco", "DEFAULT_RATE_RED_LINE"]
