"""Mizan API: public demo requests and tenant-isolated risk operations."""

import os
import sqlite3
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, File, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from app import storage
from app.auth import Principal, Role, new_token, require_role, token_digest
from app.document_parser import UnsupportedFileTypeError, extract_text
from app.rate_limit import enforce_rate_limit
from app.workbench import UPLOAD_LIMIT, router as workbench_router
from app.risk_engine import analyze_document
from app.observability import configure_telemetry
from app.crypto import _fernet
from app.intelligence import check_playbook, extract_fields, normalize, risk_score
from app.legal_requests import router as legal_requests_router
from app.schemas import ObligationStatusUpdate, ReviewResolution
from app.schemas import BenchmarkComparison, ClauseRule, ClauseRuleInput, ContractReviewResult, PortfolioContract, PortfolioSummary
from app.schemas import Connector, ConnectorInput, ContractDiff, ContractVersionInput, DashboardSummary, Decision, DecisionInput, DemoRequest, DemoRequestInput, OrganizationInput, OrganizationProfile, OrganizationProfileInput, Obligation, ObligationInput, Regulation, RegulationInput, RegulatorySource, RegulatorySourceInput, Review, ReviewInput, RiskAnalysisResult, UserCreated, UserInput

_FORBIDDEN_SIGNALS = {
    "limitation-of-liability": ("بدون هیچ محدودیت", "مسئولیت نامحدود", "نامحدود"),
    "termination": ("فسخ فوری", "بدون اطلاع"),
    "confidentiality": ("افشای آزاد", "بدون محرمانگی"),
}

load_dotenv()
ENVIRONMENT = os.getenv("ENVIRONMENT", "development")
API_KEY = os.getenv("MIZAN_API_KEY")
MAX_UPLOAD_BYTES = int(os.getenv("MIZAN_MAX_UPLOAD_BYTES", str(15 * 1024 * 1024)))
if ENVIRONMENT == "production" and not API_KEY:
    raise RuntimeError("MIZAN_API_KEY must be set in production.")
origins = os.getenv("CORS_ORIGINS", "")
if ENVIRONMENT == "production" and not origins:
    raise RuntimeError("CORS_ORIGINS must be set in production.")


@asynccontextmanager
async def lifespan(_: FastAPI):
    _fernet()
    storage.initialize_database()
    yield


app = FastAPI(title="Mizan API", version="0.2.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=[x.strip() for x in origins.split(",") if x.strip()] or ["http://localhost:3000"], allow_credentials=False, allow_methods=["GET", "POST", "PUT"], allow_headers=["Content-Type", "Authorization", "X-API-Key"])
configure_telemetry(app)
app.include_router(workbench_router)
app.include_router(legal_requests_router)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "DENY")
    return response


@app.middleware("http")
async def limit_upload_size(request: Request, call_next):
    path = request.url.path
    limit = (MAX_UPLOAD_BYTES if path == "/analyze" else
             2 * UPLOAD_LIMIT + 64 * 1024 if path == "/workbench/reconciliation" else
             UPLOAD_LIMIT + 64 * 1024 if path in {"/workbench/intake", "/workbench/redline"} else None)
    if request.method == "POST" and limit is not None:
        try:
            if int(request.headers.get("content-length", "0")) > limit:
                return JSONResponse(status_code=413, content={"detail": "حجم فایل بیش از حد مجاز است."})
        except ValueError:
            pass
    return await call_next(request)


async def require_platform_key(x_api_key: str | None = Header(default=None)) -> None:
    if not API_KEY or x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="کلید مدیریتی نامعتبر است.")


@app.exception_handler(sqlite3.IntegrityError)
async def integrity_error(request: Request, exc: sqlite3.IntegrityError):
    return JSONResponse(status_code=409, content={"detail": "اطلاعات تکراری یا مرجع نامعتبر است."})


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/demo-requests", response_model=DemoRequest, status_code=201, dependencies=[Depends(enforce_rate_limit)])
def request_demo(value: DemoRequestInput) -> DemoRequest:
    if value.website:
        raise HTTPException(status_code=400, detail="درخواست نامعتبر است.")
    return storage.create_demo_request(value)


@app.post("/admin/organizations", dependencies=[Depends(require_platform_key)])
def create_organization(value: OrganizationInput) -> dict:
    organization_id = str(uuid4())
    storage.create_organization(organization_id, value.name)
    return {"organization_id": organization_id}


@app.post("/admin/organizations/{organization_id}/users", response_model=UserCreated, status_code=201, dependencies=[Depends(require_platform_key)])
def create_user(organization_id: str, value: UserInput) -> UserCreated:
    token = new_token()
    user_id = storage.create_user(organization_id, str(value.email), value.role, token_digest(token))
    return UserCreated(id=user_id, organization_id=organization_id, email=value.email, role=value.role, access_token=token)


@app.post("/analyze", response_model=RiskAnalysisResult, dependencies=[Depends(enforce_rate_limit)])
async def analyze(file: UploadFile = File(...), principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN, Role.ANALYST))) -> RiskAnalysisResult:
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="فایل آپلودشده خالی است.")
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="حجم فایل بیش از حد مجاز است.")
    try:
        text = extract_text(file.filename or "document", content)
    except UnsupportedFileTypeError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not text.strip():
        raise HTTPException(status_code=422, detail="متنی استخراج نشد؛ برای اسکن، OCR را روی سرور نصب کنید.")
    profile = storage.get_profile(principal) or OrganizationProfile(organization_id=principal.organization_id, updated_at=date.today())
    regulations = storage.search_regulations(text[:2000], date.today().isoformat())
    return analyze_document(file.filename or "document", text, profile, regulations)


CLM_ROLES = (Role.OWNER, Role.ADMIN, Role.ANALYST)
READ_ROLES = (*CLM_ROLES, Role.VIEWER)


@app.post("/clause-rules", response_model=ClauseRule)
def save_clause_rule(value: ClauseRuleInput, principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN))) -> ClauseRule:
    return storage.upsert_clause_rule(principal, value)


@app.get("/clause-rules", response_model=list[ClauseRule])
def clause_rules(principal: Principal = Depends(require_role(*READ_ROLES))) -> list[ClauseRule]:
    return storage.list_clause_rules(principal)


@app.delete("/clause-rules/{clause_key}", status_code=204)
def remove_clause_rule(clause_key: str, principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN))) -> None:
    if not storage.delete_clause_rule(principal, clause_key):
        raise HTTPException(status_code=404, detail="قاعده یافت نشد.")


@app.post("/contracts/{contract_key}/review", response_model=ContractReviewResult)
def review_contract(contract_key: str, version: str, principal: Principal = Depends(require_role(*CLM_ROLES))) -> ContractReviewResult:
    """First-pass playbook check, redlines, and Persian field extraction for a stored version."""
    with storage.connection() as db:
        row = db.execute("SELECT body FROM contract_versions WHERE organization_id=? AND contract_key=? AND version=?", (principal.organization_id, contract_key, version)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="نسخهٔ قرارداد یافت نشد.")
    deviations, redlines = check_playbook(row["body"], storage.list_clause_rules(principal))
    return ContractReviewResult(contract_key=contract_key, score=risk_score(deviations), deviations=deviations, redlines=redlines, fields=extract_fields(row["body"]))


@app.post("/contracts/{contract_key}/benchmark", response_model=list[BenchmarkComparison])
def benchmark_contract(contract_key: str, version: str, principal: Principal = Depends(require_role(*READ_ROLES))) -> list[BenchmarkComparison]:
    """Compare the contract's clauses against the market reference in the benchmark table."""
    with storage.connection() as db:
        row = db.execute("SELECT body FROM contract_versions WHERE organization_id=? AND contract_key=? AND version=?", (principal.organization_id, contract_key, version)).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="نسخهٔ قرارداد یافت نشد.")
    text = normalize(row["body"])
    results = []
    for entry in storage.list_benchmarks():
        present = normalize(entry.label) in text or (entry.clause_key.replace("-", " ") in text)
        status = "present" if present else "missing"
        if not present and any(word in text for word in _FORBIDDEN_SIGNALS.get(entry.clause_key, ())):
            status = "forbidden"
        results.append(BenchmarkComparison(
            clause_key=entry.clause_key, label=entry.label, status=status, practice=entry.practice,
            frequency_pct=entry.frequency_pct, source=entry.source,
            note="در بازار رایج است و در این قرارداد وجود دارد." if present else "در بازار رایج است اما در این قرارداد پیدا نشد.",
        ))
    return results


@app.get("/portfolio", response_model=PortfolioSummary)
def portfolio(principal: Principal = Depends(require_role(*READ_ROLES))) -> PortfolioSummary:
    data = storage.portfolio(principal)
    return PortfolioSummary(
        organization_id=principal.organization_id,
        contract_count=len(data["items"]), version_count=data["version_count"],
        pending_reviews=data["pending"], overdue_obligations=data["overdue"],
        contracts=[PortfolioContract(**item) for item in data["items"]],
    )


@app.get("/me")
def identity(principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN, Role.ANALYST, Role.VIEWER))) -> dict:
    return storage.get_identity(principal)


@app.put("/profile", response_model=OrganizationProfile)
def upsert_profile(value: OrganizationProfileInput, principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN))) -> OrganizationProfile:
    return storage.save_profile(principal, value)


@app.get("/profile", response_model=OrganizationProfile)
def read_profile(principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN, Role.ANALYST, Role.VIEWER))) -> OrganizationProfile:
    profile = storage.get_profile(principal)
    if not profile:
        raise HTTPException(status_code=404, detail="پروفایل سازمان یافت نشد.")
    return profile


@app.post("/decisions", response_model=Decision, status_code=201)
def add_decision(value: DecisionInput, principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN, Role.ANALYST))) -> Decision:
    return storage.create_decision(principal, value)


@app.get("/decisions", response_model=list[Decision])
def read_decisions(limit: int = Query(50, ge=1, le=200), principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN, Role.ANALYST, Role.VIEWER))) -> list[Decision]:
    return storage.list_decisions(principal, limit)


@app.post("/obligations", response_model=Obligation, status_code=201)
def add_obligation(value: ObligationInput, principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN, Role.ANALYST))) -> Obligation:
    return storage.create_obligation(principal, value)


@app.get("/obligations", response_model=list[Obligation])
def obligations(status: str | None = Query(default=None), principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN, Role.ANALYST, Role.VIEWER))) -> list[Obligation]:
    return storage.list_obligations(principal, status)


@app.post("/reviews", response_model=Review, status_code=201)
def add_review(value: ReviewInput, principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN, Role.ANALYST))) -> Review:
    try:
        return storage.create_review(principal, value)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@app.put("/reviews/{review_id}", response_model=Review)
def resolve_review(review_id: int, value: ReviewResolution, principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN, Role.ANALYST))) -> Review:
    try:
        return storage.resolve_review(principal, review_id, value)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.put("/obligations/{obligation_id}/status", response_model=Obligation)
def update_obligation_status(obligation_id: int, value: ObligationStatusUpdate, principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN, Role.ANALYST))) -> Obligation:
    try:
        return storage.update_obligation_status(principal, obligation_id, value.status)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/reviews", response_model=list[Review])
def reviews(decision_id: int | None = None, principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN, Role.ANALYST, Role.VIEWER))) -> list[Review]:
    return storage.list_reviews(principal, decision_id)


@app.post("/contract-versions", status_code=201)
def add_contract_version(value: ContractVersionInput, principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN, Role.ANALYST))) -> dict:
    storage.save_contract_version(principal, value)
    return {"status": "stored"}


@app.get("/contract-diff", response_model=ContractDiff)
def contract_diff(contract_key: str, from_version: str, to_version: str, principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN, Role.ANALYST, Role.VIEWER))) -> ContractDiff:
    try:
        return storage.diff_contract_versions(principal, contract_key, from_version, to_version)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/audit-export")
def audit_export(principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN, Role.ANALYST, Role.VIEWER))):
    return storage.audit_export(principal)


@app.post("/regulations", response_model=Regulation, status_code=201)
def ingest_regulation(value: RegulationInput, principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN))) -> Regulation:
    regulation, changed = storage.create_regulation(value)
    if changed:
        storage.create_alert_for_all("نسخهٔ جدید مقرره", f"{value.title} با نسخهٔ {value.source_version} ثبت شد.")
    return regulation


@app.get("/regulations/search", response_model=list[Regulation])
def regulations(q: str = Query(min_length=1, max_length=500), on_date: date | None = None, principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN, Role.ANALYST, Role.VIEWER))) -> list[Regulation]:
    return storage.search_regulations(q, str(on_date or date.today()))


@app.post("/regulatory-sources", response_model=RegulatorySource, status_code=201)
def add_regulatory_source(value: RegulatorySourceInput, principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN))) -> RegulatorySource:
    return storage.create_regulatory_source(value)


@app.get("/regulatory-sources", response_model=list[RegulatorySource])
def regulatory_sources(principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN))) -> list[RegulatorySource]:
    return storage.list_regulatory_sources()


@app.post("/connectors", response_model=Connector, status_code=201)
def add_connector(value: ConnectorInput, principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN))) -> Connector:
    return storage.create_connector(principal, value)


@app.get("/connectors", response_model=list[Connector])
def connectors(principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN))) -> list[Connector]:
    return storage.list_connectors(principal)


@app.get("/dashboard", response_model=DashboardSummary)
def dashboard(principal: Principal = Depends(require_role(Role.OWNER, Role.ADMIN, Role.ANALYST, Role.VIEWER))) -> DashboardSummary:
    decisions, distribution, unread = storage.dashboard(principal)
    return DashboardSummary(organization_id=principal.organization_id, decision_count=len(decisions), critical_decision_count=distribution.get("critical", 0), risk_distribution=distribution, recent_decisions=decisions[:10], unread_alert_count=unread)


def _landing_directory() -> Path | None:
    """Locate the static site relative to a repo checkout or the container image."""
    configured = os.getenv("MIZAN_LANDING_DIR")
    if configured:
        directory = Path(configured)
        if not (directory / "index.html").is_file():
            raise RuntimeError(f"MIZAN_LANDING_DIR does not contain index.html: {directory}")
        return directory
    root = Path(__file__).resolve()
    candidates = (root.parents[1] / "landing", root.parents[2] / "landing")
    return next((path for path in candidates if (path / "index.html").is_file()), None)


class LandingFiles(StaticFiles):
    """Serve the marketing site and dashboard, but never test or source metadata files."""

    async def get_response(self, path: str, scope):
        if path.endswith((".cjs", ".md", ".json")):
            return PlainTextResponse("Not Found", status_code=404)
        return await super().get_response(path, scope)


LANDING_DIR = _landing_directory()
if LANDING_DIR is not None:
    app.mount("/", LandingFiles(directory=LANDING_DIR, html=True), name="landing")
