"""文档读取：txt / md / docx（docx 使用标准库 zipfile + XML 解析，零依赖）。"""

from __future__ import annotations

import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

_W_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def read_document(path: str | Path) -> str:
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix in {".txt", ".md", ".markdown"}:
        return p.read_text(encoding="utf-8")
    if suffix == ".docx":
        return read_docx(p)
    raise ValueError(f"不支持的文件类型：{suffix}（支持 .txt / .md / .docx）")


def read_docx(path: str | Path) -> str:
    """提取 docx 正文与表格文字，按段落换行。"""
    with zipfile.ZipFile(path) as zf:
        xml = zf.read("word/document.xml")
    root = ET.fromstring(xml)
    paragraphs: list[str] = []
    for para in root.iter(f"{_W_NS}p"):
        texts = [t.text or "" for t in para.iter(f"{_W_NS}t")]
        line = "".join(texts).strip()
        if line:
            paragraphs.append(line)
    return "\n".join(paragraphs)


def normalize(text: str) -> str:
    """统一全角数字/符号，便于规则匹配。"""
    fullwidth = "０１２３４５６７８９％．：（）ｋｇＫＧｍｍｃｍｍＬｍｌＷＶＡ"
    halfwidth = "0123456789%.:()kgKGmmcmMLmlWVA"
    table = str.maketrans(fullwidth, halfwidth)
    return text.translate(table)


__all__ = ["read_document", "read_docx", "normalize"]
