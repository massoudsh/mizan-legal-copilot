"""Confidential legal intake, routing, and append-only workflow history."""

from datetime import datetime, timedelta
from typing import Annotated, Literal
from unicodedata import normalize

from fastapi import APIRouter, Depends, HTTPException, Path, Query
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app import storage
from app.auth import Principal, Role, require_role

router = APIRouter(prefix="/legal-requests", tags=["Legal intake"])
MANAGERS = (Role.OWNER, Role.ADMIN)
PARTICIPANTS = (*MANAGERS, Role.ANALYST)
Member = Annotated[Principal, Depends(require_role(*PARTICIPANTS))]
Manager = Annotated[Principal, Depends(require_role(*MANAGERS))]
RequestId = Annotated[int, Path(ge=1, le=2**63 - 1)]
Stage = Literal["submitted", "in_review", "needs_info", "resolved"]
Action = Literal["assign", "request_info", "provide_info", "resolve"]
Priority = Literal["urgent", "standard", "low"]
Category = Literal["contract", "compliance", "employment", "other"]
QueueView = Literal["assigned_to_me", "unassigned", "due_soon", "overdue"]
TARGET_HOURS = {"urgent": 24, "standard": 72, "low": 168}
TITLE_FOLD = str.maketrans("كيى۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩\u200c", "کیی01234567890123456789 ", "ـ")
PROJECTION = """r.id,r.title,r.category,r.priority,r.status,r.due_at,r.revision,r.created_at,
    r.created_by,r.assignee_id,c.contract_key,c.version"""
CONTRACT_JOIN = "LEFT JOIN contract_versions c ON c.id=r.contract_id AND c.organization_id=r.organization_id"


class ContractReference(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    key: str = Field(min_length=1, max_length=120)
    version: str = Field(min_length=1, max_length=80)


class IntakeInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(min_length=3, max_length=140)
    description: str = Field(min_length=10, max_length=4000)
    category: Category
    priority: Priority = "standard"
    contract: ContractReference | None = None


class ChangeInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    action: Action
    revision: int = Field(ge=1)
    assignee_id: int | None = Field(default=None, ge=1, le=2**63 - 1)
    note: str | None = Field(default=None, min_length=3, max_length=2000)

    @model_validator(mode="after")
    def require_action_fields(self):
        if self.action == "assign" and self.assignee_id is not None:
            return self
        if self.action != "assign" and self.assignee_id is None and self.note:
            return self
        raise ValueError("Assignment requires an assignee; other actions require a note and no assignee.")


class IntakeSummary(BaseModel):
    id: int
    title: str
    category: Category
    priority: Priority
    status: Stage
    due_at: datetime
    created_at: datetime
    revision: int
    created_by: int
    assignee_id: int | None
    contract_key: str | None
    version: str | None
    overdue: bool
    due_soon: bool


class Event(BaseModel):
    revision: int
    actor_id: int
    action: Literal["submit", "assign", "request_info", "provide_info", "resolve"]
    note: str | None
    assignee_id: int | None
    created_at: datetime


class IntakeDetail(IntakeSummary):
    description: str
    events: list[Event]


class QueueCounts(BaseModel):
    open: int
    needs_info: int
    unassigned: int
    due_soon: int
    overdue: int


class QueuePage(BaseModel):
    items: list[IntakeSummary]
    next_offset: int | None
    counts: QueueCounts


class QueueSearch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Stage | None = None
    offset: int = Field(default=0, ge=0)
    limit: int = Field(default=25, ge=1, le=100)
    category: Category | None = None
    priority: Priority | None = None
    view: QueueView | None = None
    q: str = Field(max_length=120)


class Assignee(BaseModel):
    id: int
    email: str


def _scope(principal: Principal):
    if principal.role in MANAGERS:
        return "r.organization_id=?", (principal.organization_id,)
    return "r.organization_id=? AND (r.created_by=? OR r.assignee_id=?)", (
        principal.organization_id, principal.user_id, principal.user_id,
    )


def _summary(row, timestamp: str) -> dict:
    is_open = row["status"] != "resolved"
    cutoff = (datetime.fromisoformat(timestamp) + timedelta(hours=24)).isoformat()
    return {**dict(row), "overdue": is_open and row["due_at"] <= timestamp,
            "due_soon": is_open and timestamp < row["due_at"] <= cutoff}


def _fold_title(text: str) -> str:
    return " ".join(normalize("NFKC", text).translate(TITLE_FOLD).casefold().split())


def _detail(db, principal: Principal, request_id: int, timestamp: str) -> dict:
    scope, values = _scope(principal)
    row = db.execute(
        f"SELECT {PROJECTION},r.description FROM legal_requests r {CONTRACT_JOIN} WHERE {scope} AND r.id=?",
        (*values, request_id),
    ).fetchone()
    if not row:
        raise HTTPException(404, "Legal request not found.")
    events = db.execute(
        """SELECT revision,actor_id,action,note,assignee_id,created_at FROM legal_request_events
        WHERE organization_id=? AND request_id=? ORDER BY revision""",
        (principal.organization_id, request_id),
    ).fetchall()
    return {**_summary(row, timestamp), "events": [dict(event) for event in events]}


def _event(db, principal, request_id, revision, action, timestamp, note=None, assignee_id=None):
    db.execute(
        """INSERT INTO legal_request_events
        (organization_id,request_id,revision,actor_id,action,note,assignee_id,created_at) VALUES (?,?,?,?,?,?,?,?)""",
        (principal.organization_id, request_id, revision, principal.user_id, action, note, assignee_id, timestamp),
    )


@router.get("", response_model=QueuePage)
def queue(
    principal: Member,
    status: Stage | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(25, ge=1, le=100),
    category: Category | None = None,
    priority: Priority | None = None,
    view: QueueView | None = None,
):
    return _queue(principal, status, offset, limit, category, priority, view)


@router.post("/search", response_model=QueuePage)
def search(value: QueueSearch, principal: Member):
    return _queue(principal, **value.model_dump())


def _queue(principal, status, offset, limit, category, priority, view, q=""):
    scope, values = _scope(principal)
    where, params = scope, values
    for column, value in (("status", status), ("category", category), ("priority", priority)):
        if value:
            where += f" AND r.{column}=?"
            params = (*params, value)
    now = storage.now()
    timestamp, cutoff = now.isoformat(), (now + timedelta(hours=24)).isoformat()
    if view:
        condition, args = {
            "assigned_to_me": ("r.assignee_id=?", (principal.user_id,)),
            "unassigned": ("r.assignee_id IS NULL", ()),
            "due_soon": ("r.due_at>? AND r.due_at<=?", (timestamp, cutoff)),
            "overdue": ("r.due_at<=?", (timestamp,)),
        }[view]
        where += f" AND r.status!='resolved' AND {condition}"
        params = (*params, *args)
    term = _fold_title(q) if q else ""
    if term:
        where += " AND instr(fold_title(r.title), ?) > 0"
        params = (*params, term)
    with storage.connection() as db:
        db.execute("BEGIN")
        counts = db.execute(
            f"""SELECT COUNT(*) AS open,
                COUNT(CASE WHEN r.status='needs_info' THEN 1 END) AS needs_info,
                COUNT(CASE WHEN r.assignee_id IS NULL THEN 1 END) AS unassigned,
                COUNT(CASE WHEN r.due_at>? AND r.due_at<=? THEN 1 END) AS due_soon,
                COUNT(CASE WHEN r.due_at<=? THEN 1 END) AS overdue
            FROM legal_requests r WHERE {scope} AND r.status!='resolved'""",
            (timestamp, cutoff, timestamp, *values),
        ).fetchone()
        if term:
            db.create_function("fold_title", 1, _fold_title, deterministic=True)
        rows = db.execute(
            f"""SELECT {PROJECTION} FROM legal_requests r {CONTRACT_JOIN} WHERE {where}
            ORDER BY (r.status='resolved'),r.due_at,r.id LIMIT ? OFFSET ?""",
            (*params, limit + 1, min(offset, 2**63 - 1)),
        ).fetchall()
    return {"items": [_summary(row, timestamp) for row in rows[:limit]],
            "next_offset": offset + limit if len(rows) > limit else None, "counts": dict(counts)}


@router.get("/assignees", response_model=list[Assignee])
def assignees(principal: Manager):
    with storage.connection() as db:
        return [dict(row) for row in db.execute(
            "SELECT id,email FROM users WHERE organization_id=? AND role IN ('owner','admin','analyst') ORDER BY email",
            (principal.organization_id,),
        )]


@router.post("", response_model=IntakeDetail, status_code=201)
def submit(value: IntakeInput, principal: Member):
    created = storage.now()
    timestamp = created.isoformat()
    due = (created + timedelta(hours=TARGET_HOURS[value.priority])).isoformat()
    with storage.connection() as db:
        contract_id = None
        if value.contract:
            row = db.execute(
                "SELECT id FROM contract_versions WHERE organization_id=? AND contract_key=? AND version=?",
                (principal.organization_id, value.contract.key, value.contract.version),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Contract version not found.")
            contract_id = row["id"]
        request_id = db.execute(
            """INSERT INTO legal_requests
            (organization_id,created_by,title,description,category,priority,contract_id,status,due_at,created_at)
            VALUES (?,?,?,?,?,?,?,'submitted',?,?)""",
            (principal.organization_id, principal.user_id, value.title, value.description, value.category,
             value.priority, contract_id, due, timestamp),
        ).lastrowid
        _event(db, principal, request_id, 1, "submit", timestamp)
        return _detail(db, principal, request_id, timestamp)


@router.get("/{request_id}", response_model=IntakeDetail)
def detail(request_id: RequestId, principal: Member):
    with storage.connection() as db:
        db.execute("BEGIN")
        return _detail(db, principal, request_id, storage.now().isoformat())


@router.put("/{request_id}", response_model=IntakeDetail)
def change(request_id: RequestId, value: ChangeInput, principal: Member):
    with storage.connection() as db:
        db.execute("BEGIN IMMEDIATE")
        timestamp = storage.now().isoformat()
        item = _detail(db, principal, request_id, timestamp)
        action, stage, assignee = value.action, item["status"], item["assignee_id"]
        if action == "assign" and principal.role not in MANAGERS:
            raise HTTPException(403, "Only intake managers can assign requests.")
        if action in ("request_info", "resolve") and principal.user_id != assignee:
            raise HTTPException(403, "Only the assigned reviewer can perform this action.")
        if action == "provide_info" and principal.user_id != item["created_by"]:
            raise HTTPException(403, "Only the requester can provide the requested information.")
        if value.revision != item["revision"] or stage == "resolved":
            raise HTTPException(409, "Request changed or was already resolved.")
        if action == "assign":
            row = db.execute(
                "SELECT id FROM users WHERE organization_id=? AND id=? AND role IN ('owner','admin','analyst')",
                (principal.organization_id, value.assignee_id),
            ).fetchone()
            if not row:
                raise HTTPException(404, "Eligible assignee not found.")
            if assignee == row["id"]:
                raise HTTPException(409, "This reviewer is already assigned.")
            assignee = row["id"]
            stage = "in_review" if stage == "submitted" else stage
        else:
            required, target = {
                "request_info": ("in_review", "needs_info"), "provide_info": ("needs_info", "in_review"),
                "resolve": ("in_review", "resolved"),
            }[action]
            if stage != required:
                raise HTTPException(409, "Action is not valid for the current stage.")
            stage = target
        revision = value.revision + 1
        db.execute(
            "UPDATE legal_requests SET status=?,assignee_id=?,revision=? WHERE organization_id=? AND id=?",
            (stage, assignee, revision, principal.organization_id, request_id),
        )
        _event(db, principal, request_id, revision, action, timestamp, value.note, assignee if action == "assign" else None)
        return _detail(db, principal, request_id, timestamp)
