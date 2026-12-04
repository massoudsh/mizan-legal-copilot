"""Bounded, non-persistent document and finance operations for the workbench."""

import csv
import io
import re
from collections import defaultdict
from copy import deepcopy
from zipfile import ZipFile

from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.run import Run
from pypdf import PdfReader

from app.document_parser import OCR_MAX_PAGES, _ocr_pdf_pages, extract_text
from app.intelligence import extract_fields, normalize
from app.storage import now


def open_word(content: bytes):
    with ZipFile(io.BytesIO(content)) as archive:
        members = archive.infolist()
        if len(members) > 1_000 or sum(item.file_size for item in members) > 30 * 1024 * 1024:
            raise ValueError("بستهٔ Word بیش از حد بزرگ است.")
        if any("vbaproject" in item.filename.lower() for item in members):
            raise ValueError("فایل Word دارای ماکرو پشتیبانی نمی‌شود.")
    return Document(io.BytesIO(content))


def inspect_document(name: str, content: bytes) -> dict:
    lower = name.lower()
    if lower.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(content))
        count = len(reader.pages)
        limit = min(OCR_MAX_PAGES, 20)
        pages = [reader.pages[index].extract_text() or "" for index in range(min(count, limit))]
        if any(not text.strip() for text in pages):
            ocr = _ocr_pdf_pages(content, limit=limit)
            pages = [text if text.strip() else (ocr[index] if index < len(ocr) else "") for index, text in enumerate(pages)]
    elif lower.endswith(".docx"):
        pages = ["\n".join("".join(p.xpath(".//w:t/text()")) for p in open_word(content).element.body.xpath(".//w:p"))]
        count = 1
    else:
        pages = [extract_text(name, content)]
        count = 1
    candidates, excerpts = [], []
    truncated = count > len(pages)
    for number, page in enumerate(pages, 1):
        truncated |= len(page) > 12_000
        excerpts.append({"page": number, "text": page[:12_000]})
        for line_no, text in enumerate(page[:12_000].splitlines(), 1):
            for field in extract_fields(text):
                if field.key in {"amount", "date", "end_date", "contract_number"} and len(candidates) < 100:
                    candidates.append({**field.model_dump(), "page": number, "line": line_no,
                                       "evidence": text.strip()[:500], "verification_required": True})
    if not any(item["text"].strip() for item in excerpts):
        raise ValueError("متنی استخراج نشد؛ کیفیت فایل یا دسترسی به OCR را بررسی کنید.")
    return {"excerpts": excerpts, "candidates": candidates, "truncated": truncated}


def tracked_change(content: bytes, old: str, new: str) -> bytes:
    if not old.strip() or old == new or any(char in old + new for char in "\r\n\t"):
        raise ValueError("اصلاح باید یک عبارت تک‌خطی و متفاوت باشد.")
    document = open_word(content)
    body = document.element.body
    paras = body.xpath(".//w:p")
    occurrences = sum("".join(p.xpath("./w:r/w:t/text() | ./w:hyperlink/w:r/w:t/text() | ./w:ins/w:r/w:t/text()")).count(old) for p in paras)
    matches = [run for run in body.xpath(".//w:p/w:r") if old in "".join(run.xpath("./w:t/text()"))]
    if occurrences != 1 or len(matches) != 1:
        raise ValueError("عبارت باید دقیقاً یک‌بار و در یک قطعهٔ متنی ساده از سند دیده شود.")
    run = matches[0]
    if any(child.tag not in {qn("w:rPr"), qn("w:t")} for child in run):
        raise ValueError("قطعه شامل ساختار Word غیرمتنی است.")
    before, _, after = "".join(run.xpath("./w:t/text()")).partition(old)
    existing_ids = [int(value) for value in body.xpath(".//@w:id") if re.fullmatch(r"[0-9]{1,10}", value)]
    change_id = max(existing_ids, default=0) + 1

    def insert(text, kind=None):
        if not text:
            return
        element = OxmlElement("w:r")
        if run.rPr is not None:
            element.append(deepcopy(run.rPr))
        Run(element, None).text = text
        if not kind:
            run.addprevious(element)
            return
        if kind == "del":
            for node in element.xpath("./w:t"):
                node.tag = qn("w:delText")
        revision = OxmlElement(f"w:{kind}")
        revision.set(qn("w:id"), str(change_id + (kind == "ins")))
        revision.set(qn("w:author"), "Mizan")
        revision.set(qn("w:date"), now().isoformat(timespec="seconds").replace("+00:00", "Z"))
        revision.append(element)
        run.addprevious(revision)

    insert(before)
    insert(old, "del")
    insert(new, "ins")
    insert(after)
    run.getparent().remove(run)
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


COLUMNS = (("contract_key", "شناسه قرارداد"), ("milestone", "مرحله"), ("amount_toman", "مبلغ تومان"))


def read_toman_csv(data: bytes, *, payments: bool) -> tuple[dict, list[str]]:
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    headers = [header.strip() for header in (reader.fieldnames or [])]
    reader.fieldnames = headers
    mapping = [[name for name in aliases if name in headers] for aliases in COLUMNS]
    if len(set(headers)) != len(headers) or any(len(names) != 1 for names in mapping):
        raise ValueError("ستون‌های شناسه قرارداد، مرحله و مبلغ تومان باید هرکدام یک‌بار موجود باشند.")
    fields = [names[0] for names in mapping]
    amounts = defaultdict(int)
    for index, row in enumerate(reader, 2):
        if index > 5_001:
            raise ValueError("حداکثر ۵۰۰۰ ردیف در هر فایل مجاز است.")
        if None in row or not all(row.get(field) for field in fields):
            raise ValueError(f"ردیف {index} ناقص است.")
        contract, milestone, amount = (row[field].strip() for field in fields)
        amount = normalize(amount)
        if not contract or not milestone or max(len(contract), len(milestone)) > 120 or not re.fullmatch(r"(?:[0-9]{1,15}|[0-9]{1,3}(?:[,٬][0-9]{3}){1,4})", amount):
            raise ValueError(f"شناسه یا مبلغ تومان در ردیف {index} نامعتبر است.")
        key = (contract, milestone)
        if not payments and key in amounts:
            raise ValueError(f"مرحلهٔ مصوب تکراری در ردیف {index}.")
        amounts[key] += int(amount.replace(",", "").replace("٬", ""))
        if amounts[key] > 9_007_199_254_740_991:
            raise ValueError(f"جمع مرحله در ردیف {index} بیش از بازهٔ قابل نمایش است.")
    if not amounts:
        raise ValueError("فایل CSV هیچ ردیف داده‌ای ندارد.")
    return amounts, fields


def reconcile(approved: bytes, actual: bytes) -> dict:
    planned, approved_fields = read_toman_csv(approved, payments=False)
    paid, actual_fields = read_toman_csv(actual, payments=True)
    rows = []
    for contract, milestone in sorted(planned.keys() | paid.keys()):
        key = (contract, milestone)
        expected, received = planned.get(key, 0), paid.get(key, 0)
        status = ("unplanned" if key not in planned else "match" if received == expected else
                  "missing" if key not in paid else "underpaid" if received < expected else "overpaid")
        rows.append(dict(contract_key=contract, milestone=milestone, expected_toman=expected, paid_toman=received,
                         variance_toman=received - expected, status=status))
    return {"approved_columns": approved_fields, "payment_columns": actual_fields, "rows": rows}
