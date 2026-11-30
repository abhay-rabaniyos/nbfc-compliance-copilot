"""Download the selected official RBI PDF snapshots and build an offline catalog."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import urljoin, urlsplit

import pdfplumber
from pdfplumber.utils.exceptions import PdfminerException
from lxml import html

DATA = Path(__file__).resolve().parents[1] / "data"
DESTINATION = DATA / "rbi"
RBI_HOSTS = {"www.rbi.org.in", "rbi.org.in", "rbidocs.rbi.org.in"}


class DocumentLink(HTMLParser):
    def __init__(self):
        super().__init__()
        self.link = None
        self.pdf_links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            self.link = attrs.get("href")
        if tag == "img" and self.link:
            title = (attrs.get("alt") or "").strip()
            if title.startswith("PDF - "):
                self.pdf_links.append((self.link, title.removeprefix("PDF - ")))

    def handle_endtag(self, tag):
        if tag == "a":
            self.link = None


def download(url, path):
    uri = urlsplit(url)
    if uri.scheme != "https" or uri.hostname not in RBI_HOSTS:
        raise ValueError(f"Source URL is outside the RBI domains: {url}")
    subprocess.run(
        ["curl.exe", "-fsSL", "--proto", "=https", "--connect-timeout", "10",
         "--max-time", "30", "--output", str(path), url],
        check=True, capture_output=True, text=True,
    )


def html_snapshot(landing, slug):
    document = html.fromstring(landing.read_text(encoding="utf-8", errors="replace"))
    rows = document.xpath("//tr[contains(concat(' ', normalize-space(@class), ' '), ' tablecontent2 ')]")
    if not rows or len(rows[0].text_content()) < 2_000:
        raise ValueError("Official regulation content could not be isolated from the HTML page.")
    scope = rows[0]
    for table in scope.xpath(".//table"):
        heading = " ".join(table.text_content().split()).casefold()
        if heading.startswith(("table of contents", "index ")):
            table.drop_tree()
    for heading in scope.xpath(".//p[contains(concat(' ', normalize-space(@class), ' '), ' head ')]"):
        heading.tag = "h2"
    path = DESTINATION / f"{slug}.snapshot.html"
    path.write_text(html.tostring(scope, encoding="unicode"), encoding="utf-8")
    return path


def validate_pdf(url, path):
    partial = path.with_suffix(".pdf.partial")
    download(url, partial)
    with partial.open("rb") as stream:
        if stream.read(5) != b"%PDF-":
            raise ValueError("RBI PDF endpoint returned a non-PDF response.")
    with pdfplumber.open(partial) as pdf:
        pages = len(pdf.pages)
    if not pages:
        raise ValueError("Empty PDF")
    partial.replace(path)
    return pages


def current_pdf(source):
    slug = source["id"]
    landing = DESTINATION / f"{slug}.html"
    download(source["url"], landing)
    parser = DocumentLink()
    parser.feed(landing.read_text(encoding="utf-8", errors="replace"))
    matches = [
        (urljoin(source["url"], url), title)
        for url, title in parser.pdf_links
        if source["topic"].casefold() in title.casefold()
    ]
    if len(matches) != 1:
        raise ValueError(f"Expected one official PDF link, found {len(matches)}.")
    url, title = matches[0]
    path = DESTINATION / f"{slug}.pdf"
    try:
        pages = validate_pdf(url, path)
    except (ValueError, PdfminerException, subprocess.CalledProcessError):
        path = html_snapshot(landing, slug)
        pages = None
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    revision = re.search(r"updated as on ([^)]+)", title, re.I)
    return {
        "id": f"rbi-{slug}", "path": path.name, "title": title, "issuer": "Reserve Bank of India",
        "document_type": "regulation", "status": "active", "issue_date": source["issue_date"],
        "version": revision.group(1) if revision else source["issue_date"],
        "source_url": source["url"], "pdf_url": url, "pages": pages, "sha256": digest,
        "captured_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def try_fetch(source):
    try:
        return current_pdf(source), None
    except subprocess.CalledProcessError as error:
        return None, f'{source["id"]}: {error.stderr.strip()}'
    except (ValueError, OSError) as error:
        return None, f'{source["id"]}: {error}'


def main():
    DESTINATION.mkdir(parents=True, exist_ok=True)
    sources = json.loads((DATA / "rbi-sources.json").read_text(encoding="utf-8"))
    synthetic = json.loads((DATA / "catalog.json").read_text(encoding="utf-8"))
    scans = json.loads((DATA / "scan-catalog.json").read_text(encoding="utf-8"))
    synthetic.extend(item for item in scans if (DATA / item["path"]).is_file())
    for item in synthetic:
        item["path"] = "../" + item["path"]
    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(try_fetch, sources))
    entries = [entry for entry, _ in outcomes if entry]
    failures = [failure for _, failure in outcomes if failure]
    (DESTINATION / "catalog.json").write_text(
        json.dumps(synthetic + entries, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "official_documents": len(entries),
        "official_pdfs": sum(entry["pages"] is not None for entry in entries),
        "official_pdf_pages": sum(entry["pages"] or 0 for entry in entries),
        "failures": failures,
    }, indent=2))
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
