# Log

## [2026-08-16] update | راه‌اندازی اولیهٔ ویکی دانش پروژه بعد از MVP اول (PRD، معماری، backend، لندینگ)
## [2026-08-16] update | sync با کامیت امنیتی خارجی ac168a6 (auth، CORS allowlist، سقف آپلود، لاگ ساختاریافته fallback، دفاع prompt-injection) — api-main و risk-engine و overview به‌روز شدند
## [2026-08-16] update | تلاش برای فعال‌سازی GitHub Wiki از طریق API ناموفق بود (`has_wiki` با PATCH ست نمی‌شود، push به `.wiki.git` → «Repository not found»)؛ نیاز به فعال‌سازی دستی یک‌باره از تنظیمات ریپو + ساخت اولین صفحه — نگاه کن [[overview]]
## [2026-08-16] update | کاربر ویکی گیت‌هاب را دستی فعال کرد و اولین صفحه (Home) را ساخت؛ `.wiki.git` clone شد و کل `docs/wiki/` (overview, index, log, schema, entities/*, concepts/*) به آن push شد — GitHub Wiki اکنون کاملاً sync است
## [2026-08-16] update | پیاده‌سازی آیتم‌های باز TASKS.md برای این ریپو: middleware دو-لایه‌ی محدودیت آپلود (`Content-Length` پیش از خواندن بدنه)، ۱۴ تست جدید (`test_api.py` ۸ مورد، `test_document_parser.py` ۶ مورد)، `backend/Dockerfile` + `docker-compose.yml` با healthcheck، `requirements-dev.txt`، `LICENSE` (Apache-2.0)، مستندسازی truncation ۱۲٬۰۰۰ کاراکتری در README — نگاه کن [[entities/api-main]]
## [2026-08-16] update | فایل `.github/workflows/ci.yml` push نشد چون توکن فعلی scope گیت‌هابی `workflow` ندارد (رد شد با «refusing to allow an OAuth App ... without workflow scope»)؛ فایل محلی موجود است، ثبت شد به‌عنوان GitHub Issue #1 برای اقدام دستی صاحب پروژه
## [2026-10-25] update | افزودن پنج قابلیت CLM شامل تعهدات، review انسانی، مقایسه نسخه قرارداد، audit export و trust/freshness مقررات؛ بازبینی duplicateهای wiki و flowهای قدیمی
## [2026-08-22] update | افزودن اتاق تمرین قرارداد با پرونده‌های ساختگی، شبیه‌سازی اخطار و هزینه، و شواهد بندها
## [2026-08-22] update | افزودن میز کار تطبیق با بررسی اثر مقررات، استخراج مستند، یادآوری تمدید، ردگیری Word و تطبیق CSV
## [2026-08-22] update | حذف فرانت‌اند میز کار تطبیق؛ قابلیت فقط API است
## [2026-08-09] update | تثبیت مسیر فرانت‌اند اصلی در Compose و بررسی صفحات و فایل‌های استاتیک در healthcheck تصویر
## [2026-12-14] update | افزودن انتظار محدود برای شروع API و گزارش مسیر ناموفق در بررسی سلامت Docker
## [2026-08-09] update | افزودن آزمایشگاه تصمیم سازمانی با چهار سناریو، منابع عمومی و خروجی متنی
## [2026-12-20] update | ثبت، ارجاع و پیگیری درخواست‌های حقوقی در داشبورد و API سازمانی
## [2026-12-20] update | افزودن نمای تریاژ، جست‌وجوی عنوان فارسی، شاخص‌های صف و راهنمای ثبت درخواست حقوقی
