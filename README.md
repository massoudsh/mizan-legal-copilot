# میزان (Mizan)

کوپایلوت مدیریت ریسک‌های حقوقی و رگولاتوری برای سازمان‌های ایرانی.

## معماری

- `backend/` — FastAPI، OCR، تحلیل ریسک، RBAC و دادهٔ چندمستأجری
- `landing/` — لندینگ RTL، فرم واقعی درخواست دمو و داشبورد وب
- `backend/database/postgres.sql` — schema production برای PostgreSQL، RLS و `pgvector`
- `backend/evals/golden.json` — مجموعهٔ ارزیابی regression برای تحلیل ریسک

## راه‌اندازی محلی

```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8000
```

در production متغیرهای `MIZAN_API_KEY`، `CORS_ORIGINS` و `MIZAN_DATA_ENCRYPTION_KEY` اجباری هستند.

## امنیت و tenancy

- APIهای سازمانی با `Authorization: Bearer <access token>` محافظت می‌شوند.
- نقش‌ها: `owner`، `admin`، `analyst` و `viewer`؛ هر query سازمانی تنها با `organization_id` استخراج‌شده از توکن اجرا می‌شود.
- ساخت سازمان و صدور توکن یک‌بارمصرف کاربر از endpointهای مدیریتی و با `X-API-Key` انجام می‌شود.
- اطلاعات تماس درخواست دمو با Fernet در SQLite رمزنگاری می‌شوند؛ فقط شناسه و زمان ثبت به client برمی‌گردد.
- connectorها تنها `secret_reference` نگه می‌دارند، نه secret واقعی.

## APIهای اصلی

| مسیر | نقش لازم | کاربرد |
|---|---|---|
| `POST /demo-requests` | عمومی | ثبت امن درخواست دمو با honeypot ضداسپم |
| `POST /admin/organizations` | کلید مدیریتی | ایجاد سازمان |
| `POST /admin/organizations/{id}/users` | کلید مدیریتی | صدور توکن کاربر و تخصیص نقش |
| `PUT/GET /profile` | admin+ / همه | پروفایل ریسک tenant |
| `POST/GET /decisions` | analyst+ / همه | دفتر تصمیم tenant |
| `POST /analyze` | analyst+ | تحلیل سند در بستر tenant |
| `POST/GET /regulations` | admin+ / همه | ingestion نسخه‌دار و بازیابی مقررات معتبر |
| `POST/GET /connectors` | admin | connector مالی یا HR با secret reference |
| `GET /dashboard` | همه | روند تصمیم‌ها، ریسک‌های بحرانی و هشدارها |

## RAG و رصد مقررات

در حالت local، بازیابی مقررات با FTS5 و فیلتر بازهٔ اجرا انجام می‌شود. `backend/database/postgres.sql` مسیر production را با `pgvector`، ایندکس HNSW و RLS آماده می‌کند؛ embeddingها باید هنگام ingestion توسط سرویس embedding سازمان پر شوند. منابع معتبر JSON با `POST /regulatory-sources` ثبت و با اجرای زمان‌بندی‌شدهٔ `python -m app.regulatory_sync` پایش می‌شوند؛ تنها hostهای تعریف‌شده در `MIZAN_REGULATORY_SOURCE_HOSTS` مجازند. نسخهٔ تازه برای همهٔ tenantها هشدار ایجاد می‌کند.

## Observability و کیفیت

- با تنظیم `OTEL_EXPORTER_OTLP_ENDPOINT`، traceهای FastAPI به OTLP صادر می‌شوند.
- CI شامل lint، تست، gitleaks، Dependabot و artifact SBOM CycloneDX است.
- ارزیابی regression: `pytest tests/test_evals.py -v`.

## قابلیت‌های متمایز CLM ایرانی

بررسی رقبا نشان داد بازار ایران بیشتر روی پاسخ‌گویی حقوقی و review سند متمرکز است؛ شکاف قابل‌دفاع، workflow سازمانی contract-lifecycle است. پنج قابلیت اضافه‌شده:

1. `POST/GET /obligations` — تعهدات، مالک و سررسید قابل پیگیری.
2. `POST/GET /reviews` — ارجاع تصمیم به بررسی انسانی و وضعیت approval.
3. `POST /contract-versions` و `GET /contract-diff` — مقایسهٔ نسخه‌های قرارداد در سطح خط.
4. `GET /audit-export` — خروجی کامل تصمیم‌ها، review و تعهدات، بدون سقف ۵۰ رکورد.
5. `trust_score` در مقررات — امتیاز ثبت‌شدهٔ کیفیت منبع در کنار تاریخ اعتبار؛ این امتیاز ارزیابی خودکار اعتبار نیست.

بررسی جدید همیشه `pending` است و فقط به کاربر عضو همان سازمان با نقش قابل‌نوشتن ارجاع می‌شود. `PUT /reviews/{id}` فقط برای بررسی‌کنندهٔ تعیین‌شده مجاز است و نتیجهٔ `approved` یا `rejected` نهایی می‌ماند؛ تغییر مجدد پاسخ ۴۰۹ می‌دهد. `PUT /obligations/{id}/status` وضعیت تعهد را در محدودهٔ همان tenant تغییر می‌دهد. داشبورد وب این کنترل‌ها و دانلود حسابرسی را با توجه به هویت `GET /me` نمایش می‌دهد.

در شروع سرویس، دیتابیس‌های موجود فاقد `trust_score` بدون حذف داده با مقدار پیش‌فرض ۵۰ ارتقا می‌یابند. اتصال‌های SQLite همگی foreign key را اعمال می‌کنند.

این‌ها در کنار درخواست دمو، RBAC، tenant isolation، OCR، connectorهای HR/مالی و داشبورد، میزان را از یک legal chatbot به یک workspace عملیاتی نزدیک می‌کند.

## Contract intelligence (rival gap closure)

Five capabilities were added after comparing Iranian products (ZharfAI, ThinkPilot, Haghparvar) with international leaders (Ironclad, Spellbook, Luminance):

1. **Clause playbooks** — `POST/GET /clause-rules` and `DELETE /clause-rules/{key}` store tenant positions with forbidden terms, required clauses, preferred wording, and severity.
2. **Redline suggestions** — `POST /contracts/{key}/review?version=` returns replace/delete/insert proposals with a reason and a 0–100 compliance score.
3. **Persian field extraction** — the same review returns amount, parties, Jalali dates, national ID, contract number, duration, and governing law, each with a line number and confidence; missing fields are omitted instead of guessed.
4. **Market benchmarks** — `POST /contracts/{key}/benchmark?version=` compares the contract with the seeded reference set, returning present/missing/forbidden plus frequency and source.
5. **Portfolio view** — `GET /portfolio` aggregates contracts, versions, pending reviews, and overdue obligations per tenant.

Rules and benchmarks are deterministic keyword checks, not trained models, and the seeded benchmark percentages are an internal reference to be replaced with sourced market data. The dashboard exposes the portfolio and a playbook review panel.

## Contract Rehearsal — try it with fictional data

Open `/rehearsal.html` from the homepage. Pick a fictional Persian cloud-support or warehousing contract, then change the decision and the time until action. The case uses a fixed as-of date so the same choices always produce the same result.

| International product pattern | How Mizan applies it in the rehearsal |
| --- | --- |
| [Juro — contract date tracking](https://juro.com/track) | Jalali timeline separating the notice cutoff from the end of the current term. |
| [Sirion — obligation dependencies](https://www.sirion.ai/sirion-university/manage/contracting-use-cases/obligations/) | An ordered obligation chain that changes when the agreement switches from exit to renewal. |
| [Icertis — contract performance](https://www.icertis.com/products/platform/contract-performance/) | Side-by-side exit and renewal costs in toman, including the gap and the simulated outcome. |
| [Agiloft — configurable approval workflows](https://help.agiloft.com/space/SDA2603/521274901) | A sample internal approval route based on decision, cost threshold, and missed notice. |
| [Harvey — source-linked contract review](https://www.harvey.ai/blog/auto-renewal-clause) | Links from the timeline, obligation chain, and costs to the fictional clauses behind them. |

This is a deterministic, browser-only sandbox. It needs no account or API calls, stores nothing, and does not send notices, record approvals, or modify live contracts. The cases, amounts, clauses, and policies are illustrative, not legal or market data.

## Organizational Decision Lab

Open `/scenario-lab.html` from the homepage or Contract Rehearsal. Four interactive cases compare two organizational decisions: contractor clearance (Iranian Social Security Law Article 38), breach notification (GDPR Article 33), service recovery (NIST RTO), and cargo delivery (ICC FCA). Each case separates its public reference from fictional assumptions and exports a local UTF-8 decision brief. No account, external requests, or persistent storage are needed for simulation.

## Iran Compliance Workbench (API only, pilot)

This pilot is backend-only: it ships no page or JavaScript bundle. Call it with an organization bearer token. Analysts, admins, and owners can confirm tasks or process files; viewers can preview regulatory impact and see renewal reminders. Contract versions are registered through `POST /contract-versions`.

| Endpoint | Purpose |
| --- | --- |
| `GET /workbench/impact/sources` | Registered regulations from the official-source allowlist. |
| `POST /workbench/impact/preview` | Text diff plus contracts whose wording matches reviewer-supplied terms. |
| `POST /workbench/impact/confirm` | Creates one tenant obligation with evidence and an owner. |
| `POST /workbench/renewals` | Stores a reviewer-confirmed notice cutoff tied to a stored contract version. |
| `GET /workbench/renewals` | Open reminders with 30-day, 7-day, due, and overdue stages. |
| `GET /workbench/renewals/{id}/calendar` | Downloadable `.ics` event with 30/7/1-day alerts. |
| `POST /workbench/intake` | Persian field extraction with page/line evidence; nothing is saved. |
| `POST /workbench/redline` | Returns a `.docx` with native tracked changes. |
| `POST /workbench/reconciliation` | Read-only comparison of approved milestones and recorded payments. |

Pilot boundaries:

- **Regulatory impact:** Register two versions of the same circular through the existing regulation ingestion flow. The allowlist covers `law.tamin.ir` and `dotic.ir`; matching the host does not authenticate the ingested text, so reviewers must verify the source and version pairing before confirming.
- **Verified Persian intake:** Upload a document to review amounts, dates and contract references against page/line evidence. The preview does not save the source file or approve dates automatically. PDF text is extracted per page, with OCR fallback for blank pages when installed.
- **Renewals:** The quoted clause must exist verbatim in the stored version. Reminders are returned by the API and can be exported as a calendar file; no email or external notice is sent.
- **Word:** One exact phrase per request. Ambiguous phrases and edits spanning multiple Word runs are rejected, and the original file is unchanged.
- **Reconciliation:** Two UTF-8 CSV files with columns `contract_key,milestone,amount_toman` (or `شناسه قرارداد,مرحله,مبلغ تومان`). One approved row per contract/milestone is required; actual payments may repeat. No ERP connection is required and no file or result is persisted.

## صندوق درخواست‌های حقوقی

در `/dashboard.html` با نقش `owner`، `admin` یا `analyst` وارد شوید. برای یک تمرین با دادهٔ ساختگی، درخواست «بررسی شرط تحویل محمولهٔ نمونه» را با موضوع قرارداد و اولویت فوری ثبت کنید. مدیر آن را به یک مسئول ارجاع می‌دهد؛ مسئول می‌تواند اطلاعات تکمیلی بخواهد و پس از پاسخ ثبت‌کننده، بررسی را با یادداشت نتیجه ببندد. در صورت نیاز، شناسه و نسخهٔ یک قرارداد ثبت‌شده در همان سازمان را پیوند دهید.

| مسیر | کاربرد |
| --- | --- |
| `POST /legal-requests` | ثبت عنوان، شرح، موضوع، اولویت و نسخهٔ اختیاری قرارداد |
| `GET /legal-requests` | صف صفحه‌بندی‌شده با فیلترهای `status`، `category`، `priority` و `view`؛ موارد باز بر اساس سررسید مرتب می‌شوند |
| `POST /legal-requests/search` | همان صف و فیلترها با `q` در بدنهٔ JSON؛ جست‌وجوی عنوان با یکسان‌سازی ی/ک، ارقام و نیم‌فاصله |
| `GET /legal-requests/assignees` | فهرست افراد قابل‌ارجاع در همان سازمان، فقط مدیران |
| `GET /legal-requests/{id}` | شرح و تاریخچهٔ مرتب‌شده به ترتیب تغییر |
| `PUT /legal-requests/{id}` | اقدام `assign`، `request_info`، `provide_info` یا `resolve` با `revision` فعلی؛ نسخهٔ قدیمی `409` می‌گیرد |

تحلیلگر فقط درخواست‌های خودش یا موارد ارجاع‌شده به خودش را می‌بیند؛ مدیران صف همان سازمان را می‌بینند و نقش `viewer` به صندوق دسترسی ندارد. تنها مسئول فعلی نتیجه را ثبت می‌کند. مهلت‌های ۲۴، ۷۲ و ۱۶۸ ساعت **هدف عملیاتی داخلی** هستند، نه مهلت قانونی؛ با درخواست اطلاعات متوقف نمی‌شوند. سررسید در داشبورد به زمان تهران و تقویم شمسی نمایش داده می‌شود. هیچ اعلان خارجی ارسال نمی‌شود. شرح و یادداشت‌ها در SQLite ذخیره می‌شوند؛ برای اطلاعات حساس، حفاظت از volume و سیاست نگهداری داده را مطابق نیاز سازمان تنظیم کنید.

الگوی گردش تأیید و ردپای تغییر از [DocuSign CLM](https://www.docusign.com/products/clm) و [Zoho Contracts](https://www.zoho.com/contracts/) الهام گرفته شده است. [ژرف](https://zharf.ai/en/tools/persian-ocr) و [تینک‌پایلوت](https://thinkpilot.ir/ai-legal-contracts.html) نمونه‌های محلی پردازش سند و تحلیل قرارداد فارسی‌اند؛ این صندوق بر پیگیری انسانی بعد از ورود سند تمرکز دارد.

در مقایسهٔ تکمیلی، [ژرف](https://zharf.ai/en/services/document-automation) و [آیین هوش](https://www.ayinhoosh.com/en) نقطهٔ مقایسه برای عملیات سند و تجربهٔ حقوقی فارسی‌اند؛ [Ironclad](https://support.ironcladapp.com/hc/en-us) و [Jira Service Management](https://www.atlassian.com/software/jira/service-management/features/service-request-management) الگوی گردش پرونده و دسته‌بندی درخواست‌ها هستند. در میزان، موضوع انتخاب‌شده راهنمای ثبت را تغییر می‌دهد، بدون اینکه شرح کاربر را بازنویسی کند. نمای `view` یکی از `assigned_to_me`، `unassigned`، `due_soon` یا `overdue` است و فقط پرونده‌های باز را شامل می‌شود. «نزدیک» یعنی بعد از اکنون تا حداکثر ۲۴ ساعت آینده، و «گذشته از هدف» از خود سررسید شروع می‌شود. `counts` شمارندهٔ کل پرونده‌های باز قابل‌مشاهده است، مستقل از فیلتر و صفحه‌بندی. جست‌وجو فقط عنوان را می‌خواند، نه شرح یا یادداشت‌ها.

## بررسی ساختار repository

`docs/wiki/` مستندات commit‌شدهٔ repository است و `.noqte/wiki/` context اجرایی پنل؛ این دو نقش متفاوت دارند و حذف یکی بدون مهاجرت integrationها خطرناک است.
در audit فعلی فایل تکراری اجرایی یا flow بلااستفاده پیدا نشد؛ مسیرهای قدیمی سازمانی با API tenant-scoped جایگزین شده‌اند و هیچ `mailto` placeholder در landing باقی نمانده است.
## تست

```bash
cd backend
python -m pytest -v
ruff check app tests
```

Frontend tests (no browser required), from the project root: `node --test landing/*.test.cjs`.

## Docker

One image serves the API and the original frontend: the landing page at `/`, the dashboard at `/dashboard.html`, and the contract rehearsal at `/rehearsal.html`. No separate frontend container or build is needed.

### Run it

```bash
cp backend/.env.example backend/.env      # compose reads this file
docker compose up --build -d
curl -fsS http://localhost:8000/health
```

Use the Docker host's published port (8000 by default) and open `/` for the landing page. Set `MIZAN_PORT` to publish a different port.

### If the API works but the frontend is missing

Use the updated `main` checkout and rebuild from the repository root, not from `backend/`. A running container does not pick up a new checkout automatically:

```bash
git pull --ff-only && docker compose up -d --build --force-recreate --wait --wait-timeout 60 api
```

The `&&` prevents rebuilding stale code if the Git fetch fails. `--wait` waits for the image health check rather than stopping at “Started.” If the service does not become healthy, run `docker compose ps -a api` and `docker compose logs --tail=80 api`. To check an existing container by hand, run `docker compose exec api python -m app.container_health --wait 30` on the updated image.

The image health check verifies the API, frontend pages (including the Decision Lab), and their CSS/JavaScript. If the published port is already in use, stop the old container or choose a different `MIZAN_PORT`. Keep your existing Compose project name if you intend to reuse its named volume; don't delete the volume to refresh the image.

SQLite lives in the `mizan-data` volume at `/data/mizan.db`, so `docker compose down` keeps data; `docker compose down -v` deletes it.

### Production settings

Generate a Fernet key for demo-contact encryption:

```bash
docker compose run --rm --no-deps api python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Then set these values in `backend/.env` and recreate the container:

```dotenv
ENVIRONMENT=production
MIZAN_API_KEY=<long random value>
MIZAN_DATA_ENCRYPTION_KEY=<fernet key>
CORS_ORIGINS=https://your-domain.example
```

`docker compose up -d --force-recreate api` fails fast if a required value is missing.

### Bootstrap an organization and its first user

```bash
export MIZAN_API_KEY=<your key>
ORG=$(curl -fsS -X POST http://localhost:8000/admin/organizations \
  -H "X-API-Key: $MIZAN_API_KEY" -H 'Content-Type: application/json' \
  -d '{"name":"ACME"}' | python -c 'import json,sys;print(json.load(sys.stdin)["organization_id"])')

curl -fsS -X POST "http://localhost:8000/admin/organizations/$ORG/users" \
  -H "X-API-Key: $MIZAN_API_KEY" -H 'Content-Type: application/json' \
  -d '{"email":"owner@example.com","role":"owner"}'
```

The response contains a one-time bearer token; only its hash is stored.

### Operate it

```bash
docker compose logs -f api                                      # logs
docker compose --profile jobs run --rm regulatory-sync          # one regulation sync pass
docker compose up -d --build                                    # rebuild after code changes
docker compose exec api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health').read())"
```

The image runs as the unprivileged `mizan` user, installs Tesseract (`fas+eng`) and Poppler for OCR, and includes a `HEALTHCHECK` on `/health`. `.dockerignore` keeps tests, `.env`, and agent metadata out of the build context.
