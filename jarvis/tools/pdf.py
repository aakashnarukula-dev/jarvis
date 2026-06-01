from __future__ import annotations

import os
from typing import Any

from jarvis.tools.base import Tool
from jarvis.types import Risk, ToolResult

_MISSING = "install pypdf: pip install pypdf"


def _parse_pages(spec: str, total: int) -> list[int]:
    """Resolve a 1-based page spec ("1-3", "1,3,5", "2") to 0-based indices."""
    indices: list[int] = []
    for part in str(spec).split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            lo_s, hi_s = part.split("-", 1)
            lo, hi = int(lo_s), int(hi_s)
        else:
            lo = hi = int(part)
        for p in range(lo, hi + 1):
            if 1 <= p <= total:
                indices.append(p - 1)
    return indices


class PdfReadTool(Tool):
    name = "pdf_read"
    description = "Extract text from a PDF, optionally limited to a page range like '1-3'."
    input_schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Path to the PDF file."},
            "pages": {
                "type": "string",
                "description": "Optional page range/list (1-based), e.g. '1-3' or '1,4'.",
            },
        },
        "required": ["path"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            from pypdf import PdfReader
        except ImportError:
            return ToolResult(ok=False, error=_MISSING)
        try:
            reader = PdfReader(args["path"])
            total = len(reader.pages)
            if args.get("pages"):
                idxs = _parse_pages(args["pages"], total)
            else:
                idxs = list(range(total))
            text = "\n".join(reader.pages[i].extract_text() or "" for i in idxs)
            return ToolResult(ok=True, output=text, meta={"pages": len(idxs)})
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


class PdfMergeTool(Tool):
    name = "pdf_merge"
    description = "Merge several PDFs (in order) into a single output PDF."
    input_schema = {
        "type": "object",
        "properties": {
            "paths": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Paths of the PDFs to merge, in order.",
            },
            "out": {"type": "string", "description": "Path to write the merged PDF."},
        },
        "required": ["paths", "out"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            from pypdf import PdfReader, PdfWriter
        except ImportError:
            return ToolResult(ok=False, error=_MISSING)
        try:
            writer = PdfWriter()
            for path in args["paths"]:
                for page in PdfReader(path).pages:
                    writer.add_page(page)
            out = args["out"]
            parent = os.path.dirname(out)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(out, "wb") as f:
                writer.write(f)
            return ToolResult(
                ok=True, output=out, meta={"pages": len(writer.pages)}
            )
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


class PdfSplitTool(Tool):
    name = "pdf_split"
    description = "Split a PDF into one single-page PDF per page; returns the written paths."
    input_schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Path to the PDF to split."},
            "out_dir": {
                "type": "string",
                "description": "Directory for the page files; defaults to the PDF's directory.",
            },
        },
        "required": ["path"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            from pypdf import PdfReader, PdfWriter
        except ImportError:
            return ToolResult(ok=False, error=_MISSING)
        try:
            path = args["path"]
            reader = PdfReader(path)
            out_dir = args.get("out_dir") or os.path.dirname(path) or "."
            os.makedirs(out_dir, exist_ok=True)
            stem = os.path.splitext(os.path.basename(path))[0]
            written: list[str] = []
            for i, page in enumerate(reader.pages, start=1):
                writer = PdfWriter()
                writer.add_page(page)
                dest = os.path.join(out_dir, f"{stem}_p{i}.pdf")
                with open(dest, "wb") as f:
                    writer.write(f)
                written.append(dest)
            return ToolResult(
                ok=True, output="\n".join(written), meta={"paths": written}
            )
        except Exception as e:
            return ToolResult(ok=False, error=str(e))


class PdfExtractPagesTool(Tool):
    name = "pdf_extract"
    description = "Write a new PDF containing only the given pages (range/list, 1-based)."
    input_schema = {
        "type": "object",
        "properties": {
            "path": {"type": "string", "description": "Path to the source PDF."},
            "pages": {
                "type": "string",
                "description": "Pages to keep (1-based), e.g. '1-3' or '1,4,5'.",
            },
            "out": {"type": "string", "description": "Path to write the extracted PDF."},
        },
        "required": ["path", "pages", "out"],
    }

    def risk(self, args: dict[str, Any]) -> Risk:
        return Risk.AUTO

    def run(self, args: dict[str, Any]) -> ToolResult:
        try:
            from pypdf import PdfReader, PdfWriter
        except ImportError:
            return ToolResult(ok=False, error=_MISSING)
        try:
            reader = PdfReader(args["path"])
            idxs = _parse_pages(args["pages"], len(reader.pages))
            if not idxs:
                return ToolResult(ok=False, error="no valid pages selected")
            writer = PdfWriter()
            for i in idxs:
                writer.add_page(reader.pages[i])
            out = args["out"]
            parent = os.path.dirname(out)
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(out, "wb") as f:
                writer.write(f)
            return ToolResult(ok=True, output=out, meta={"pages": len(idxs)})
        except Exception as e:
            return ToolResult(ok=False, error=str(e))
