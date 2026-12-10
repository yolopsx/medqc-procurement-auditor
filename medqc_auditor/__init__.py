"""medqc-procurement-auditor: 确定性医疗设备采购参数合规审查工具包。

纯标准库实现，离线可用。规则引擎不做语义猜测，所有命中均给出可回溯的
条款行号、规则编号与依据，便于内部会审逐条复核。
"""

__version__ = "0.1.0"

from .engine import AuditResult, Finding, audit_document
from .tco import TcoResult, compute_tco

__all__ = ["AuditResult", "Finding", "TcoResult", "audit_document", "compute_tco", "__version__"]
