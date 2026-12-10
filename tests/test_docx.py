"""docx 解析测试：用标准库手工构造最小 docx，验证零依赖读取。"""

import zipfile
from pathlib import Path

from medqc_auditor.document import read_docx

DOC_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:body>
    <w:p><w:r><w:t>1. 整机重量为 4.25kg。</w:t></w:r></w:p>
    <w:p><w:r><w:t>2. 报修响应 2 小时内到场。</w:t></w:r></w:p>
  </w:body>
</w:document>"""


def _make_docx(path: Path) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("[Content_Types].xml", '<?xml version="1.0"?><Types/>')
        zf.writestr("word/document.xml", DOC_XML)
    return path


def test_read_docx(tmp_path):
    p = _make_docx(tmp_path / "spec.docx")
    text = read_docx(p)
    assert "4.25kg" in text
    assert "2 小时内到场" in text
    assert text.count("\n") == 1


def test_read_docx_via_dispatch(tmp_path):
    p = _make_docx(tmp_path / "spec.docx")
    text = read_document_dispatch(p)
    assert "4.25kg" in text


def read_document_dispatch(path):
    from medqc_auditor.document import read_document
    return read_document(path)


def test_docx_audited(tmp_path):
    from medqc_auditor.engine import audit_document

    p = _make_docx(tmp_path / "spec.docx")
    r = audit_document(read_docx(p))
    assert any(f.rule_id == "FIXED_VALUE" for f in r.findings)
