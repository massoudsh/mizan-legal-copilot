"""Exercise the inbox through the same HTTP routes as the dashboard."""

import os
import sys
from datetime import datetime, timedelta, timezone
from uuid import uuid4

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
os.environ["ENVIRONMENT"] = "development"
os.environ["MIZAN_API_KEY"] = "test-secret-key"

from fastapi.testclient import TestClient  # noqa: E402

from app import storage  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)
PLATFORM = {"X-API-Key": "test-secret-key"}
INTAKE = "/legal-requests"
EXAMPLE = {"title": "بررسی قرارداد حمل", "description": "واحد تدارکات برای شرط تحویل به بررسی نیاز دارد.", "category": "contract"}


def organization():
    response = client.post("/admin/organizations", headers=PLATFORM, json={"name": "شرکت نمونه"})
    assert response.status_code == 200
    return response.json()["organization_id"]


def member(org, role="analyst"):
    response = client.post(f"/admin/organizations/{org}/users", headers=PLATFORM, json={
        "email": f"{uuid4()}@example.com", "role": role,
    })
    assert response.status_code == 201
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    return headers, client.get("/me", headers=headers).json()["user_id"]


def submit(headers, **extra):
    response = client.post(INTAKE, headers=headers, json={**EXAMPLE, **extra})
    assert response.status_code == 201
    return response.json()


def test_intake_history_and_revision_guards():
    org = organization()
    admin, _ = member(org, "admin")
    requester, requester_id = member(org)
    reviewer, reviewer_id = member(org)
    result = submit(requester)
    path = f"{INTAKE}/{result['id']}"

    def update(headers, action, revision, **kwargs):
        return client.put(path, headers=headers, json={"action": action, "revision": revision, **kwargs})

    assert result["created_by"] == requester_id
    assert result["status"] == "submitted"
    assert client.get(path, headers=reviewer).status_code == 404
    assert update(requester, "assign", 1, assignee_id=reviewer_id).status_code == 403
    assigned = update(admin, "assign", 1, assignee_id=reviewer_id).json()
    assert assigned["status"] == "in_review"
    assert assigned["revision"] == 2
    assert update(reviewer, "resolve", 1, note="پاسخ اولیه").status_code == 409
    assert update(admin, "resolve", 2, note="پاسخ بدون ارجاع").status_code == 403
    assert update(reviewer, "request_info", 2, note="پیوست دوم لازم است.").json()["status"] == "needs_info"
    assert update(reviewer, "resolve", 3, note="زودهنگام").status_code == 409
    assert update(reviewer, "provide_info", 3, note="پاسخ نامعتبر").status_code == 403
    assert update(requester, "provide_info", 3, note="پیوست دوم بررسی شد.").json()["status"] == "in_review"
    assert update(reviewer, "resolve", 4, note="   ").status_code == 422
    assert update(reviewer, "resolve", 4, note="نتیجه مستند شد.").json()["status"] == "resolved"
    assert update(admin, "assign", 5, assignee_id=requester_id).status_code == 409
    detail = client.get(path, headers=requester).json()
    assert [(event["revision"], event["action"]) for event in detail["events"]] == list(enumerate(
        ["submit", "assign", "request_info", "provide_info", "resolve"], start=1,
    ))
    assert detail["events"][-1]["actor_id"] == reviewer_id
    assert detail["events"][-1]["note"] == "نتیجه مستند شد."


def test_private_queue_contract_binding_and_assignee_scope():
    org, foreign = organization(), organization()
    admin, _ = member(org, "owner")
    requester, _ = member(org)
    viewer, viewer_id = member(org, "viewer")
    foreign_admin, foreign_id = member(foreign, "admin")
    assert client.get(INTAKE).status_code == 401
    assert client.get(INTAKE, headers=viewer).status_code == 403
    assert client.get(f"{INTAKE}/assignees", headers=requester).status_code == 403
    roster = client.get(f"{INTAKE}/assignees", headers=admin).json()
    assert len(roster) == 2
    assert all(row["id"] not in (foreign_id, viewer_id) for row in roster)
    contract = {"contract_key": "c-1", "version": "1", "body": "متن ساختگی برای تست گردش حقوقی و گردش ثبت درخواست."}
    assert client.post("/contract-versions", json=contract, headers=foreign_admin).status_code == 201
    link = {"key": "c-1", "version": "1"}
    assert client.post(INTAKE, headers=requester, json={**EXAMPLE, "contract": link}).status_code == 404
    assert client.post("/contract-versions", json=contract, headers=admin).status_code == 201
    row = submit(requester, contract=link)
    assert (row["contract_key"], row["version"]) == ("c-1", "1")
    path = f"{INTAKE}/{row['id']}"
    for ineligible in (viewer_id, foreign_id):
        assert client.put(path, headers=admin, json={"action": "assign", "revision": 1, "assignee_id": ineligible}).status_code == 404
    assert client.get(path, headers=foreign_admin).status_code == 404
    assert client.put(path, headers=foreign_admin, json={"action": "assign", "revision": 1, "assignee_id": foreign_id}).status_code == 404
    assert client.get(INTAKE, headers=foreign_admin).json()["items"] == []
    assert client.get(path, headers=admin).json()["revision"] == 1
    assert "description" not in client.get(INTAKE, headers=admin).json()["items"][0]


def test_queue_prioritizes_due_dates_and_paginates(monkeypatch):
    headers, _ = member(organization(), "admin")
    timestamp = datetime(2026, 11, 12, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(storage, "now", lambda: timestamp)
    low, urgent = [submit(headers, priority=priority) for priority in ("low", "urgent")]
    assert datetime.fromisoformat(urgent["due_at"]) - timestamp == timedelta(hours=24)
    assert datetime.fromisoformat(low["due_at"]) - timestamp == timedelta(days=7)
    assert client.get(INTAKE, headers=headers, params={"status": "resolved"}).json()["items"] == []
    timestamp += timedelta(hours=24)
    page = client.get(INTAKE, headers=headers, params={"limit": 1}).json()
    assert page["next_offset"] == 1
    assert page["items"][0]["id"] == urgent["id"]
    assert page["items"][0]["overdue"] is True
    second = client.get(INTAKE, headers=headers, params={"offset": 1, "limit": 1}).json()
    assert second["next_offset"] is None
    assert second["items"][0]["id"] == low["id"]
    assert second["items"][0]["overdue"] is False


def test_queue_counts_and_views_share_visibility_and_deadline_boundaries(monkeypatch):
    org = organization()
    admin, admin_id = member(org, "admin")
    analyst, analyst_id = member(org)
    outsider, _ = member(organization(), "owner")
    now = datetime(2026, 12, 20, 12, tzinfo=timezone.utc)
    monkeypatch.setattr(storage, "now", lambda: now)
    overdue = submit(analyst, priority="urgent")
    resolved = submit(admin, priority="urgent")
    for row, reviewer in ((overdue, analyst_id), (resolved, admin_id)):
        assert client.put(f"{INTAKE}/{row['id']}", headers=admin, json={
            "action": "assign", "revision": 1, "assignee_id": reviewer,
        }).status_code == 200
    assert client.put(f"{INTAKE}/{resolved['id']}", headers=admin, json={
        "action": "resolve", "revision": 2, "note": "بررسی و مختومه شد",
    }).status_code == 200
    assert client.put(f"{INTAKE}/{overdue['id']}", headers=analyst, json={
        "action": "request_info", "revision": 2, "note": "مدارک تکمیلی لازم است",
    }).status_code == 200
    now += timedelta(days=1)
    soon = submit(admin, priority="urgent")
    submit(outsider, priority="urgent")
    admin_queue = client.get(INTAKE, headers=admin, params={"view": "due_soon", "limit": 1}).json()
    assert [row["id"] for row in admin_queue["items"]] == [soon["id"]]
    assert admin_queue["items"][0]["due_soon"] is True
    assert admin_queue["counts"] == {"open": 2, "needs_info": 1, "unassigned": 1, "due_soon": 1, "overdue": 1}
    for view, expected in (("assigned_to_me", [overdue["id"]]), ("overdue", [overdue["id"]]), ("unassigned", [])):
        page = client.get(INTAKE, headers=analyst, params={"view": view}).json()
        assert [row["id"] for row in page["items"]] == expected
        assert page["counts"] == {"open": 1, "needs_info": 1, "unassigned": 0, "due_soon": 0, "overdue": 1}


def test_persian_title_search_combines_filters_without_disclosing_hidden_requests():
    org = organization()
    admin, _ = member(org, "admin")
    analyst, _ = member(org)
    foreign, _ = member(organization(), "owner")
    title = "بررسي همکاري\u200cپیمانکار ۱۴۰۵"
    matched = submit(analyst, title=title, category="employment", priority="urgent")
    submit(admin, title=title, category="contract", priority="urgent")
    submit(admin, title=title, category="employment", priority="urgent")
    submit(foreign, title=title, category="employment", priority="urgent")
    submit(analyst, description=f"یادداشت درباره {title}", category="employment", priority="urgent")
    body = {"q": "همکاری پیمانکار ١٤٠٥", "category": "employment", "priority": "urgent"}
    result = client.post(f"{INTAKE}/search", headers=analyst, json=body)
    assert result.status_code == 200
    assert [row["id"] for row in result.json()["items"]] == [matched["id"]]
    assert result.json()["counts"]["open"] == 2
    assert client.post(f"{INTAKE}/search", headers=analyst, json={**body, "q": "%"}).json()["items"] == []
    assert client.post(f"{INTAKE}/search", headers=analyst, json={**body, "q": "x" * 121}).status_code == 422
