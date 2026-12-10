import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from medqc_auditor.server import SAMPLES_ROOT


@pytest.fixture
def sample1() -> str:
    return (SAMPLES_ROOT / "sample1_中央监护系统.md").read_text(encoding="utf-8")


@pytest.fixture
def sample2() -> str:
    return (SAMPLES_ROOT / "sample2_螺旋CT.md").read_text(encoding="utf-8")
