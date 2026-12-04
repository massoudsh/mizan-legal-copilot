"""Iran compliance workbench: review evidence before creating tenant tasks."""

import csv
import difflib
import json
import sqlite3
from datetime import date, datetime, timedelta
from urllib.parse import urlsplit
from zipfile import BadZipFile

from docx.opc.exceptions import PackageNotFoundError
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from lxml.etree import XMLSyntaxError
from pydantic import BaseModel, EmailStr, Field
from pypdf.errors import PyPdfError

from app import storage
from app.auth import Principal, Role, require_role
from app.intelligence import normalize
from app.workbench_files import inspect_document, reconcile, tracked_change

router = APIRouter(prefix="/workbench", tags=["Iran compliance workbench"])
write = require_role(Role.OWNER, Role.ADMIN, Role.ANALYST)
read = require_role(Role.OWNER, Role.ADMIN, Role.ANALYST, Role.VIEWER)
UPLOAD_LIMIT = 5 * 1024 * 1024
OFFICIAL_HOSTS = {"law.tamin.ir", "dotic.ir", "www.dotic.ir"}
FILE_ERRORS = (ValueError, KeyError, BadZipFile, PackageNotFoundError, XMLSyntaxError, PyPdfError, csv.Error)


class ImpactQuery(BaseModel):
    previous_id: int = Field(gt=0)
    current_id: int = Field(gt=0)
    terms: list[str] = Field(min_length=1, max_length=10)


class ImpactConfirmation(ImpactQuery):
    contract_id: int = Field(gt=0)
    owner_email: EmailStr
    due_on: date
    verified: bool


class RenewalInput(BaseModel):
    contract_key: str = Field(min_length=1, max_length=120)
    version: str = Field(min_length=1, max_length=100)
    term_end: date
    notice_days: int = Field(ge=0, le=730)
    evidence: str = Field(min_length=8, max_length=1000)
    owner_email: EmailStr
    verified: bool


def invalid(message, status=422):
    return HTTPException(status_code=status, detail=message)


def official(row):
    try:
        url = urlsplit(row["source_url"] or "")
        return url.scheme == "https" and url.hostname in OFFICIAL_HOSTS and url.username is None and url.port in (None, 443)
    except ValueError:
        return False


def regulation(row):
    return {key: row[key] for key in ("id", "title", "source_url", "source_version", "effective_from")}


@router.get("/impact/sources")
def list_impact_sources(_: Principal = Depends(read)):
    with storage.connection() as db:
        rows = db.execute("SELECT id,title,source_url,source_version,effective_from FROM regulations ORDER BY id DESC").fetchall()
    return [regulation(row) for row in rows if official(row)][:100]


def impact_sources(db, value):
    rows = db.execute("SELECT * FROM regulations WHERE id IN (?,?)", (value.previous_id, value.current_id)).fetchall()
    if len(rows) != 2 or not all(official(row) for row in rows) or rows[0]["source_name"] != rows[1]["source_name"]:
        raise invalid("دو نسخهٔ متمایز از یک منبع رسمی در دامنهٔ پایلوت انتخاب کنید.")
    versions = {row["id"]: row for row in rows}
    old, new = versions[value.previous_id], versions[value.current_id]
    if old["effective_from"] and new["effective_from"] and old["effective_from"] > new["effective_from"]:
        raise invalid("ترتیب تاریخ اجرای نسخه‌ها را بررسی کنید.")
    return old, new


def search_terms(value):
    terms = list(dict.fromkeys(normalize(term).strip() for term in value.terms))
    if any(not 3 <= len(term) <= 80 for term in terms):
        raise invalid("کلیدواژه باید بین ۳ و ۸۰ نویسه باشد.")
    return terms


def matches(body, terms):
    result = []
    for number, line in enumerate(body.splitlines(), 1):
        line = line.strip()
        normalized = normalize(line)
        position = next((normalized.find(term) for term in terms if term in normalized), -1)
        if position >= 0:
            start = max(0, position - 100)
            result.append({"line": number, "excerpt": line[start:start + 320]})
            if len(result) == 3:
                break
    return result


@router.post("/impact/preview")
def impact_preview(value: ImpactQuery, principal: Principal = Depends(read)):
    terms = search_terms(value)
    with storage.connection() as db:
        old, new = impact_sources(db, value)
        rows = db.execute("""SELECT c.id,c.contract_key,c.version,c.body,t.obligation_id FROM contract_versions c
            LEFT JOIN regulatory_impact_tasks t ON t.organization_id=c.organization_id AND t.contract_id=c.id AND t.regulation_id=?
            WHERE c.organization_id=? AND c.id IN (SELECT MAX(id) FROM contract_versions WHERE organization_id=? GROUP BY contract_key)
            ORDER BY c.id DESC LIMIT 201""", (new["id"], principal.organization_id, principal.organization_id)).fetchall()
    old_lines, new_lines = old["body"][:12_000].splitlines(), new["body"][:12_000].splitlines()
    diff = list(difflib.unified_diff(old_lines, new_lines, lineterm="", n=2))
    candidates = []
    for row in rows[:200]:
        evidence = matches(row["body"], terms)
        if evidence:
            candidates.append({key: row[key] for key in ("id", "contract_key", "version", "obligation_id")} | {"evidence": evidence})
    return {"previous": regulation(old), "current": regulation(new), "previous_text": old["body"][:12_000],
            "current_text": new["body"][:12_000], "diff": diff[:100], "candidates": candidates,
            "truncated": len(rows) > 200 or len(diff) > 100 or max(len(old["body"]), len(new["body"])) > 12_000}


def add_task(db, principal, owner, title, description, due):
    found = db.execute("SELECT email FROM users WHERE organization_id=? AND email=? COLLATE NOCASE AND role!='viewer'",
                       (principal.organization_id, str(owner))).fetchone()
    if not found:
        raise invalid("مسئول باید عضو قابل‌ویرایش سازمان باشد.", 404)
    return db.execute("""INSERT INTO obligations(organization_id,title,description,due_on,owner_email,status,created_at)
        VALUES(?,?,?,?,?,'open',?)""", (principal.organization_id, title[:300], description[:4000], due.isoformat(),
                                    found["email"], storage.now().isoformat())).lastrowid


@router.post("/impact/confirm", status_code=201)
def confirm_impact(value: ImpactConfirmation, principal: Principal = Depends(write)):
    if not value.verified:
        raise invalid("اثر مقررات و تطابق نسخه‌ها باید تأیید شده باشد.")
    terms = search_terms(value)
    try:
        with storage.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            _, new = impact_sources(db, value)
            contract = db.execute("""SELECT c.* FROM contract_versions c WHERE c.organization_id=? AND c.id=?
                AND c.id=(SELECT MAX(id) FROM contract_versions WHERE organization_id=c.organization_id AND contract_key=c.contract_key)""",
                (principal.organization_id, value.contract_id)).fetchone()
            if not contract:
                raise invalid("نسخهٔ جاری قرارداد در این سازمان یافت نشد.", 404)
            evidence = matches(contract["body"], terms)
            if not evidence:
                raise invalid("قرارداد بر اساس عبارت‌های واردشده شاهدی ندارد.")
            task = add_task(db, principal, value.owner_email, f"بررسی اثر مقررات: {contract['contract_key']}",
                            f"{new['title']}\n{new['source_url']}\n" + "\n".join(item["excerpt"] for item in evidence), value.due_on)
            db.execute("INSERT INTO regulatory_impact_tasks VALUES(?,?,?,?,?,?,?)", (principal.organization_id,
                       value.current_id, value.previous_id, contract["id"], task, principal.user_id, json.dumps(terms, ensure_ascii=False)))
    except sqlite3.IntegrityError as exc:
        raise invalid("برای این تغییر و نسخهٔ قرارداد قبلاً وظیفه ثبت شده است.", 409) from exc
    return {"obligation_id": task}


@router.post("/renewals", status_code=201)
def confirm_renewal(value: RenewalInput, principal: Principal = Depends(write)):
    if not value.verified:
        raise invalid("بند و تاریخ‌ها باید تأیید شده باشند.")
    try:
        deadline = value.term_end - timedelta(days=value.notice_days)
    except OverflowError as exc:
        raise invalid("تاریخ اخطار نامعتبر است.") from exc
    evidence = value.evidence.strip()
    try:
        with storage.connection() as db:
            contract = db.execute("SELECT id,body FROM contract_versions WHERE organization_id=? AND contract_key=? AND version=?",
                                  (principal.organization_id, value.contract_key, value.version)).fetchone()
            if not contract:
                raise invalid("نسخهٔ قرارداد یافت نشد.", 404)
            if len(evidence) < 8 or evidence not in contract["body"]:
                raise invalid("شاهد باید عیناً در متن نسخهٔ قرارداد باشد.")
            task = add_task(db, principal, value.owner_email, f"مهلت اخطار تمدید: {value.contract_key}", evidence, deadline)
            db.execute("INSERT INTO renewal_tracking VALUES(?,?,?,?,?,?,?)", (principal.organization_id, contract["id"], task,
                       principal.user_id, value.term_end.isoformat(), value.notice_days, evidence))
    except sqlite3.IntegrityError as exc:
        raise invalid("مهلت این نسخه قبلاً ثبت شده است.", 409) from exc
    return {"obligation_id": task, "notice_deadline": deadline, "term_end": value.term_end}


def reminder_stage(days):
    return "overdue" if days < 0 else "due" if days == 0 else "urgent" if days <= 7 else "upcoming" if days <= 30 else "scheduled"


@router.get("/renewals")
def list_renewals(principal: Principal = Depends(read)):
    from zoneinfo import ZoneInfo

    today = datetime.now(ZoneInfo("Asia/Tehran")).date()
    with storage.connection() as db:
        rows = db.execute("""SELECT c.contract_key,c.version,o.id AS obligation_id,o.due_on AS notice_deadline,
            o.owner_email,o.status,r.term_end,r.evidence FROM renewal_tracking r
            JOIN contract_versions c ON c.organization_id=r.organization_id AND c.id=r.contract_id
            JOIN obligations o ON o.organization_id=r.organization_id AND o.id=r.obligation_id
            WHERE r.organization_id=? AND o.status!='done' ORDER BY o.due_on,o.id LIMIT 200""", (principal.organization_id,)).fetchall()
    results = []
    for row in rows:
        days = (date.fromisoformat(row["notice_deadline"]) - today).days
        results.append(dict(row) | {"days_to_notice": days, "stage": reminder_stage(days)})
    return results


@router.get("/renewals/{obligation_id}/calendar")
def renewal_calendar(obligation_id: int, principal: Principal = Depends(read)):
    with storage.connection() as db:
        row = db.execute("""SELECT o.due_on,o.created_at FROM renewal_tracking r JOIN obligations o
            ON o.organization_id=r.organization_id AND o.id=r.obligation_id
            WHERE r.organization_id=? AND o.id=? AND o.status!='done'""",
            (principal.organization_id, obligation_id)).fetchone()
    if not row:
        raise invalid("یادآوری فعال یافت نشد.", 404)
    stamp = datetime.fromisoformat(row["created_at"]).strftime("%Y%m%dT%H%M%SZ")
    start = date.fromisoformat(row["due_on"]).strftime("%Y%m%d")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Mizan//Renewal Workbench//EN", "BEGIN:VEVENT",
             f"UID:renewal-{obligation_id}-{stamp}@mizan", f"DTSTAMP:{stamp}", f"DTSTART;VALUE=DATE:{start}",
             f"SUMMARY:Mizan renewal notice deadline (task {obligation_id})"]
    for days in (30, 7, 1):
        lines.extend(["BEGIN:VALARM", "ACTION:DISPLAY", f"TRIGGER:-P{days}D", "DESCRIPTION:Review renewal notice deadline", "END:VALARM"])
    lines.extend(["END:VEVENT", "END:VCALENDAR", ""])
    return Response("\r\n".join(lines), media_type="text/calendar",
                    headers={"Content-Disposition": 'attachment; filename="mizan-renewal.ics"', "Cache-Control": "no-store"})


async def file_bytes(file: UploadFile) -> bytes:
    data = await file.read(UPLOAD_LIMIT + 1)
    if len(data) > UPLOAD_LIMIT:
        raise invalid("حداکثر حجم هر فایل ۵ مگابایت است.", 413)
    if not data:
        raise invalid("فایل خالی است.")
    return data


@router.post("/intake")
def intake(file: UploadFile = File(...), _: Principal = Depends(write)):
    try:
        data = file.file.read(UPLOAD_LIMIT + 1)
        if not data or len(data) > UPLOAD_LIMIT:
            raise invalid("فایل خالی یا بیش از ۵ مگابایت است.", 413 if data else 422)
        return inspect_document(file.filename or "", data)
    except FILE_ERRORS as exc:
        message = str(exc) if type(exc) is ValueError else "فایل سالم نیست یا نوع آن پشتیبانی نمی‌شود."
        raise invalid(message) from exc


@router.post("/redline")
def word_redline(file: UploadFile = File(...), old: str = Form(min_length=1, max_length=1000),
                 new: str = Form(default="", max_length=1000), _: Principal = Depends(write)):
    if not (file.filename or "").lower().endswith(".docx"):
        raise invalid("فقط فایل DOCX پشتیبانی می‌شود.")
    data = file.file.read(UPLOAD_LIMIT + 1)
    if len(data) > UPLOAD_LIMIT:
        raise invalid("حداکثر حجم هر فایل ۵ مگابایت است.", 413)
    try:
        result = tracked_change(data, old, new)
    except FILE_ERRORS as exc:
        raise invalid(str(exc) if type(exc) is ValueError else "سند Word معتبر نیست.") from exc
    return Response(result, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": 'attachment; filename="mizan-redline.docx"', "Cache-Control": "no-store"})


@router.post("/reconciliation")
async def payment_preview(approved: UploadFile = File(...), actual: UploadFile = File(...), _: Principal = Depends(write)):
    try:
        return reconcile(await file_bytes(approved), await file_bytes(actual))
    except UnicodeError as exc:
        raise invalid("فایل‌ها باید CSV با کدگذاری UTF-8 باشند.") from exc
    except (ValueError, csv.Error) as exc:
        raise invalid(str(exc)) from exc
