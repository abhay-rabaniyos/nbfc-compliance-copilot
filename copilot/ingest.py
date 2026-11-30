"""Turn source sections into citeable passages."""
from dataclasses import dataclass
from functools import lru_cache
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
from urllib.parse import quote, urldefrag

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
LOCAL = ROOT / ".local"
HEADING = re.compile(r"^(?:\d+(?:\.\d+)+\s+\S|(?:chapter|part|annex(?:ure)?)\s+[IVXLCDM\d]+\b)", re.I)


@dataclass(frozen=True)
class Passage:
    id: str
    document: str
    title: str
    status: str
    page: int | None
    section: str
    text: str
    source_url: str | None = None


class SectionHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.sections = []
        self.section = "Overview"
        self.anchor = None
        self.heading_anchor = None
        self.tag = None
        self.parts = []
        self.cells = []

    def handle_starttag(self, tag, attrs):
        if tag in {"h1", "h2", "h3", "p", "li", "th", "td"}:
            self.tag = tag
            self.parts = []
            if tag.startswith("h"):
                self.heading_anchor = dict(attrs).get("id")
        if tag == "a" and self.tag in {"h1", "h2", "h3"}:
            self.heading_anchor = dict(attrs).get("id") or self.heading_anchor
        if tag == "br" and self.tag:
            self.parts.append(" ")

    def handle_data(self, data):
        if self.tag:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag == "tr":
            if self.cells:
                self.sections.append((None, self.section, " | ".join(self.cells), self.anchor))
                self.cells = []
        if tag != self.tag:
            return
        value = " ".join("".join(self.parts).split())
        if tag.startswith("h"):
            self.section = value
            self.anchor = self.heading_anchor
        elif tag in {"th", "td"}:
            self.cells.append(value)
        elif value:
            self.sections.append((None, self.section, value, self.anchor))
        self.tag = None


@lru_cache(maxsize=1)
def rapid_ocr():
    try:
        from rapidocr_onnxruntime import RapidOCR
    except ImportError as error:
        raise RuntimeError("Install requirements-ocr.txt or provide a local Tesseract executable.") from error
    english = LOCAL / "ocr" / "english.onnx"
    if english.is_file() and english.stat().st_size == 7_653_044:
        return RapidOCR(rec_model_path=str(english))
    return RapidOCR()


def ocr_page(page):
    executable = os.environ.get("COPILOT_TESSERACT") or shutil.which("tesseract")
    if not executable:
        engine = rapid_ocr()
        import numpy as np

        raster = page.to_image(resolution=250).original.convert("RGB")
        lines, _ = engine(np.asarray(raster)[:, :, ::-1].copy(), use_cls=False)
        return "\n".join(text for _, text, _ in lines or [])
    LOCAL.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=LOCAL) as directory:
        image = Path(directory) / "page.png"
        page.to_image(resolution=250).save(image)
        command = [executable, str(image), "stdout", "-l", "eng"]
        try:
            result = subprocess.run(
                command, check=True, capture_output=True, encoding="utf-8",
                errors="replace", timeout=90,
            )
        except FileNotFoundError as error:
            raise RuntimeError("The configured OCR executable could not be found.") from error
        except subprocess.CalledProcessError as error:
            raise RuntimeError(f"Local OCR failed: {error.stderr.strip()}") from error
        return result.stdout


def pdf_sections(path):
    import pdfplumber

    section = "Overview"
    with pdfplumber.open(path) as pdf:
        for number, page in enumerate(pdf.pages, 1):
            body = page.extract_text() or ""
            if len(body.strip()) < 32:
                body = ocr_page(page)
            tables = page.find_tables()
            if tables:
                body = page.filter(
                    lambda obj: not any(
                        table.bbox[0] <= obj.get("x0", -1) <= table.bbox[2]
                        and table.bbox[1] <= obj.get("top", -1) <= table.bbox[3]
                        for table in tables
                    )
                ).extract_text() or body
            lines = []
            for line in body.splitlines():
                if HEADING.match(line):
                    if lines:
                        yield number, section, " ".join(lines)
                    section, lines = line.strip(), []
                else:
                    lines.append(line)
            if lines:
                yield number, section, " ".join(lines)
            for table in tables:
                rows = [" | ".join(" ".join((cell or "").split()) for cell in row)
                        for row in table.extract()]
                yield number, section, "\n".join(rows)


def source_sections(path):
    if path.suffix.lower() == ".html":
        parser = SectionHTML()
        parser.feed(path.read_text(encoding="utf-8"))
        return parser.sections
    if path.suffix.lower() == ".pdf":
        return pdf_sections(path)
    if path.suffix.lower() == ".docx":
        from docx import Document

        document = Document(path)
        section = "Overview"
        result = []
        for paragraph in document.paragraphs:
            if paragraph.style.name.startswith("Heading"):
                section = paragraph.text
            elif paragraph.text.strip():
                result.append((None, section, paragraph.text))
        for table in document.tables:
            rows = [" | ".join(cell.text for cell in row.cells) for row in table.rows]
            result.append((None, "Table", "\n".join(rows)))
        return result
    raise ValueError(f"Unsupported file type: {path.suffix}")


def split_text(text, size=300, overlap=40):
    if not 0 <= overlap < size:
        raise ValueError("Overlap must be smaller than chunk size.")
    words = text.split()
    if "|" in text and len(words) <= size:
        yield text.strip()
        return
    for start in range(0, len(words), size - overlap):
        yield " ".join(words[start:start + size])
        if start + size >= len(words):
            break


def load_passages(catalog=DATA / "catalog.json", document_ids=None):
    documents = json.loads(catalog.read_text(encoding="utf-8"))
    if document_ids:
        requested = set(document_ids)
        unknown = requested - {item["id"] for item in documents}
        if unknown:
            raise ValueError(f"Unknown document IDs: {', '.join(sorted(unknown))}")
        documents = [item for item in documents if item["id"] in requested]
    for item in documents:
        path = catalog.parent / item["path"]
        if path.stat().st_size > 25 * 1024 * 1024:
            raise ValueError(f"Document exceeds 25 MiB: {path.name}")
        yield from document_passages(path, item)


def document_passages(path, item):
    index = 0
    for page, section, text, *anchors in source_sections(path):
        url = item.get("source_url")
        if url and anchors and anchors[0]:
            url = urldefrag(url).url + "#" + quote(anchors[0], safe="")
        for chunk in split_text(text):
            index += 1
            yield Passage(f'{item["id"]}:{index}', item["id"], item["title"],
                          item["status"], page, section, chunk, url)
