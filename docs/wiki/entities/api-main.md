# API — FastAPI App

> لایهٔ HTTP میزان؛ نقطهٔ ورود آپلود سند و بازگرداندن تحلیل ریسک.

## مسئولیت‌ها
- `GET /health` — health check ساده (`{"status": "ok"}`)، بدون auth
- `POST /analyze` — دریافت فایل (multipart) + فیلدهای اختیاری پروفایل سازمان، بازگرداندن `RiskAnalysisResult`. پشت `require_api_key` (هدر `X-API-Key`).
- اعتبارسنجی: فایل خالی → 400، حجم بیش از `MIZAN_MAX_UPLOAD_BYTES` → 413، فرمت پشتیبانی‌نشده → 400، متن استخراج‌نشده (مثلاً PDF اسکن‌شده) → 422
- Auth: `require_api_key` dependency — اگر `MIZAN_API_KEY` ست نشده (فقط در `ENVIRONMENT=development` ممکن است)، بدون auth رد می‌شود؛ در غیر این صورت هدر `X-API-Key` باید دقیقاً برابر باشد وگرنه 401.
- Startup fail-closed: اگر `ENVIRONMENT=production` باشد و `MIZAN_API_KEY` یا `CORS_ORIGINS` ست نشده باشند، اپ اصلاً بالا نمی‌آید (`RuntimeError`).
- CORS: allowlist صریح از `CORS_ORIGINS` (comma-separated)؛ در dev پیش‌فرض `localhost:3000`/`127.0.0.1:3000`؛ `allow_credentials=False`، فقط متدهای `GET`/`POST` و هدرهای `Content-Type`/`X-API-Key`.

## ورودی `/analyze`
| فیلد | نوع | الزامی |
|---|---|---|
| `X-API-Key` (header) | str | در production همیشه، در dev فقط اگر `MIZAN_API_KEY` ست شده |
| `file` | UploadFile (pdf/docx/txt/md, ≤`MIZAN_MAX_UPLOAD_BYTES`) | بله |
| `industry` | str | خیر |
| `employee_count` | int | خیر |
| `contractor_ratio_pct` | float | خیر |
| `monthly_revenue_toman` | float | خیر |

## Environment Variables
| متغیر | پیش‌فرض | نکته |
|---|---|---|
| `ENVIRONMENT` | `development` | `production` fail-closed را فعال می‌کند |
| `MIZAN_API_KEY` | (خالی) | الزامی در production |
| `CORS_ORIGINS` | dev: `localhost:3000`/`127.0.0.1:3000` | الزامی و بدون wildcard در production |
| `MIZAN_MAX_UPLOAD_BYTES` | `15728640` (۱۵MB) | باعث 413 در صورت عبور |

## وابستگی‌ها
- [[entities/document-parser]] — استخراج متن از فایل آپلودشده
- [[entities/risk-engine]] — تحلیل ریسک روی متن استخراج‌شده
- [[entities/schemas]] — `OrgProfile`, `RiskAnalysisResult`
- [[concepts/risk-analysis-flow]] — جریان کامل درخواست

## قراردادها / Edge cases
- محدودیت حجم آپلود اکنون **دو لایه** است: (۱) middleware سطح ASGI (`reject_oversized_uploads`) هدر `Content-Length` را قبل از پارس‌شدن بدنه‌ی multipart توسط Starlette چک می‌کند و در صورت عبور از `MIZAN_MAX_UPLOAD_BYTES` بلافاصله 413 برمی‌گرداند — بدون این‌که بدنه اصلاً خوانده/بافر شود؛ (۲) چک دوم بعد از `await file.read()` در خود endpoint، به‌عنوان دفاع‌درعمق برای کلاینت‌هایی که `Content-Length` نمی‌فرستند (مثلاً chunked transfer-encoding).
- بدون rate-limit — فاز بعد.
- Docker از ریشهٔ مخزن build می‌شود و Compose مسیر `/app/landing` را مشخص می‌کند. مسیر صریح بدون `index.html` باعث خطای راه‌اندازی می‌شود. healthcheck تصویر، API و سه صفحهٔ اصلی و فایل‌های CSS/JS را بررسی می‌کند. اجرای دستی با `--wait 30` فقط در صورت رد اتصال اولیه منتظر می‌ماند؛ خطاهای HTTP با مسیر ناموفق گزارش می‌شوند.
- محدودیت طول سند برای LLM: فقط ۱۲٬۰۰۰ کاراکتر اول متن استخراج‌شده به مدل ارسال می‌شود (`risk_engine.py`) — در README مستند شده.

## Iran Compliance Workbench
- Backend-only: no page, JavaScript bundle, or homepage link is shipped for this pilot.
- `/workbench/impact` compares selected versions with registered official-source links; analyst confirmation creates a tenant task with evidence. Link allowlisting does not authenticate the ingested text.
- `/workbench/renewals` stores reviewer-confirmed notice cutoffs and provides status bands and an `.ics` reminder. The stored contract version must contain the quoted clause.
- Intake, tracked Word changes and CSV reconciliation process files without persisting them. See `backend/app/workbench.py` and `backend/app/workbench_files.py`.

## صندوق درخواست حقوقی

- `backend/app/legal_requests.py`: ثبت و فهرست در `/legal-requests`، جزئیات و تغییر وضعیت در `/{id}` و فهرست افراد قابل‌ارجاع در `/assignees`.
- مدیر فقط در سازمان خود ارجاع می‌دهد؛ تحلیلگر تنها پروندهٔ ثبت‌شده یا ارجاع‌شده به خودش را می‌بیند. نقش viewer به صندوق دسترسی ندارد.
- تغییر وضعیت و رویداد آن در تراکنش واحد ثبت می‌شوند؛ `revision` قدیمی خطای ۴۰۹ دارد. نسخهٔ قرارداد باید متعلق به همان سازمان باشد.
- صف با `status`، `category`، `priority` و `view` فیلتر می‌شود. `POST /legal-requests/search` همین فیلترها و عبارت `q` را در JSON می‌گیرد و فقط عنوان را با نرمال‌سازی فارسی جست‌وجو می‌کند. پاسخ `counts` همهٔ موارد باز قابل‌مشاهده را مستقل از فیلتر و صفحه می‌شمارد؛ `due_soon` به معنی `now < due_at <= now + 24h` است.

## منابع کد
- `backend/app/main.py` — endpoint `/analyze`، middleware `reject_oversized_uploads`
- `backend/app/main.py` — endpoint `/health`
- `backend/Dockerfile`, `docker-compose.yml`, `.github/workflows/ci.yml`
