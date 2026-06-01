from __future__ import annotations

import pytest

pytest.importorskip("pypdf")

from pypdf import PdfReader, PdfWriter  # noqa: E402

from jarvis.tools.pdf import (  # noqa: E402
    PdfExtractPagesTool,
    PdfMergeTool,
    PdfReadTool,
    PdfSplitTool,
)
from jarvis.types import Risk  # noqa: E402


def _make_pdf(path, pages: int = 3) -> str:
    writer = PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=200, height=200)
    with open(path, "wb") as f:
        writer.write(f)
    return str(path)


def test_pdf_read_returns_text_or_empty(tmp_path):
    src = _make_pdf(tmp_path / "doc.pdf", 3)
    res = PdfReadTool().run({"path": src})
    assert res.ok
    assert isinstance(res.output, str)
    assert res.meta["pages"] == 3


def test_pdf_read_page_range(tmp_path):
    src = _make_pdf(tmp_path / "doc.pdf", 3)
    res = PdfReadTool().run({"path": src, "pages": "1-2"})
    assert res.ok
    assert res.meta["pages"] == 2


def test_pdf_read_bad_path():
    res = PdfReadTool().run({"path": "/no/such/file.pdf"})
    assert res.ok is False
    assert res.error


def test_pdf_split_produces_n_files(tmp_path):
    src = _make_pdf(tmp_path / "doc.pdf", 3)
    res = PdfSplitTool().run({"path": src, "out_dir": str(tmp_path / "out")})
    assert res.ok
    paths = res.meta["paths"]
    assert len(paths) == 3
    for p in paths:
        assert len(PdfReader(p).pages) == 1


def test_pdf_extract_writes_requested_page_count(tmp_path):
    src = _make_pdf(tmp_path / "doc.pdf", 3)
    out = tmp_path / "extract.pdf"
    res = PdfExtractPagesTool().run({"path": src, "pages": "1,3", "out": str(out)})
    assert res.ok
    assert res.meta["pages"] == 2
    assert len(PdfReader(str(out)).pages) == 2


def test_pdf_merge_sums_pages(tmp_path):
    a = _make_pdf(tmp_path / "a.pdf", 3)
    b = _make_pdf(tmp_path / "b.pdf", 2)
    out = tmp_path / "merged.pdf"
    res = PdfMergeTool().run({"paths": [a, b], "out": str(out)})
    assert res.ok
    assert res.meta["pages"] == 5
    assert len(PdfReader(str(out)).pages) == 5


def test_pdf_merge_bad_path(tmp_path):
    a = _make_pdf(tmp_path / "a.pdf", 1)
    res = PdfMergeTool().run(
        {"paths": [a, "/no/such.pdf"], "out": str(tmp_path / "m.pdf")}
    )
    assert res.ok is False
    assert res.error


def test_pdf_tools_risk_auto(tmp_path):
    assert PdfReadTool().risk({"path": "x"}) is Risk.AUTO
    assert PdfMergeTool().risk({"paths": [], "out": "x"}) is Risk.AUTO
    assert PdfSplitTool().risk({"path": "x"}) is Risk.AUTO
    assert PdfExtractPagesTool().risk({"path": "x", "pages": "1", "out": "y"}) is Risk.AUTO
