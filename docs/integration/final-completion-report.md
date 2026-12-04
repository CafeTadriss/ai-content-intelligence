# گزارش نهایی تکمیل ۱۳ تسک — CaféTadris

- **تاریخ:** ۴ دسامبر ۲۰۲۶
- **شاخه:** `integration/unified-product`
- **معماری:** FastAPI + SQLAlchemy + Alembic + Next.js (modular monolith)
- **آخرین Migration:** `d2e3f4a5b6c7` (والد: `c1a2b3c4d5e6`)
- **وضعیت درخت:** تغییرات این پاس هنوز کامیت نشده‌اند.

## ۱. جمع‌بندی وضعیت

| تسک | موضوع | وضعیت | توضیح کوتاه |
|---|---|---|---|
| ۱ | جداسازی مسئول هوش مصنوعی و آکادمیک | **completed** | مالکیت چرخه، فیلتر دسته در API/DB، دسترسی مدیر، اعلان و داشبورد scoped |
| ۲ | انتشار موضوعات توسط هر مسئول | **completed-with-limitations** | تلگرام و بلاگ واقعی؛ اینستاگرام/یوتیوب فقط ثبت تحویل دستی صادقانه (بدون API) |
| ۳ | ارسال تصویر همراه متن در تلگرام | **completed** | مسیر Caption + fallback متن + ثبت تلاش/خطا + جلوگیری از ارسال تکراری |
| ۴ | اعلان اختصاصی هر مسئول | **completed** | جدول `notifications`، recipient scoped، dedupe، unread/read-all، لینک مقصد |
| ۵ | حذف چرخه محتوا | **completed** | دکمه حذف، تأییدیه، حذف idempotent و کنترل‌شده‌ی وابستگی‌ها |
| ۶ | خودکارسازی چرخه | **completed** | موتور خودکار پیش‌فرض روشن؛ کنترل‌های UI از داشبورد مدیر و مانیتورینگ حذف شد |
| ۷ | بازطراحی مدیریت موضوعات | **completed** | کارت موضوع، تأیید سریع/بلند/رد واقعی، انتخاب دستی کانال مؤثر بر تولید |
| ۸ | پاک‌سازی منوی راست | **completed** | شش آیتم حذف شد؛ مسیرها از تب‌های چرخه در دسترس‌اند |
| ۹ | استودیو تصاویر | **completed** | Brief، ویرایش/تأیید Prompt، تولید واقعی، بارگذاری دستی، انتخاب دارایی، وضعیت واقعی بدون درصد جعلی |
| ۱۰ | بازبینی و کنترل کیفیت | **completed** | نمایش ایرادها/امتیاز/منابع، اصلاح با مدل، ویرایش دستی، نسخه‌بندی و QC مجدد |
| ۱۱ | بلاگ عمومی | **completed** | فهرست/جزئیات/دسته/جستجو/تصویر شاخص + استودیو انتشار با تأیید و لینک عمومی |
| ۱۲ | فارسی‌سازی کامل | **completed-with-limitations** | UI، وضعیت‌ها، نمودارها، دلیل موضوع و QC فارسی شدند؛ Research Brief عمداً سند داخلی انگلیسی است |
| ۱۳ | گزارش Promptها | **completed** | `docs/integration/prompt-inventory.md` بدون تغییر هیچ Prompt موجودی |

## ۲. تغییرات کلیدی به تفکیک تسک

### تسک ۱ — جداسازی Workspace
- ستون `discovery_cycles.workspace_category_id` و فیلدهای سازنده/مالک.
- سرویس `backend/app/services/cycle_access.py` برای فیلتر دید و `assert_cycle_allowed`.
- اعمال scope در چرخه‌ها، موضوعات، تأییدها، انتخاب‌ها، پژوهش، محتوا، کیفیت، انتشار و اعلان‌ها.
- مدیر ارشد بدون محدودیت دسته؛ مسئول هر دسته فقط داده‌ی خودش را می‌بیند.
- تست‌های جداسازی و اعلان در suite بک‌اند.

### تسک ۲ — انتشار مستقل کانال‌ها
- وضعیت انتشار هر کانال جداگانه در `publishing_jobs`.
- تلگرام: ارسال واقعی با `telegram_publishing.py`.
- بلاگ: انتشار واقعی با `blog.py` و گیت تأیید.
- اینستاگرام/یوتیوب: `POST /api/v1/publishing/items/{item_id}/mark-published` یک رکورد تحویل دستی واقعی با `publication_mode="manual"`، ارجاع خارجی، ناشر و یادداشت می‌سازد؛ ارسال خودکار ادعا نمی‌شود.

### تسک ۳ — تصویر در تلگرام
- بررسی تصویر نهایی/انتخاب‌شده پیش از ارسال.
- مسیر `sendPhoto` با Caption و محدودیت طول.
- در خطای تصویر، ارسال متن جایگزین و ثبت خطا؛ پیام از بین نمی‌رود.
- `telegram_steps` و رکورد پیام‌ها برای Retry idempotent.

### تسک ۴ — اعلان‌ها
- مدل `Notification`، سرویس `notifications.py`، API `notifications.py`.
- اعلان برای رویدادهای: ساخت چرخه، پایان کشف، پایان پژوهش، پایان تولید، نیاز به بازبینی، پایان QC، تولید/بارگذاری/خطای تصویر، تصمیم موضوع.
- فیلتر recipient بر اساس نقش و دسته، `dedupe_key` برای جلوگیری از تکرار.
- فرانت: `header.tsx` با شمارنده، لیست، خواندن تکی/همه و لینک مقصد.

### تسک ۵ — حذف چرخه
- `DELETE /api/v1/cycles/{cycle_id}` با scope و حذف کنترل‌شده.
- UI چرخه‌ها با تأییدیه و پیام فارسی موفق/خطا.

### تسک ۶ — خودکارسازی
- موتور خودکار پیش‌فرض روشن (`automation.py`) و گیت‌های انسانی حفظ شده.
- تب و پنل «خودکارسازی» از `admin/page.tsx` و `monitoring/page.tsx` حذف شد.
- جریان: کشف → تأیید/رد → پژوهش → تولید → QC → بازبینی/تصویر → انتشار.

### تسک ۷ — مدیریت موضوعات
- Migration `d2e3f4a5b6c7` ستون `topics.selected_channels` (JSONB, nullable).
- سرویس `topic_channels.py`:
  - `set_channels` با اعتبارسنجی کانال و قفل هنگام تولید فعال.
  - `quick_decision` برای `approve` / `approve_long_form` / `reject` با idempotency.
- APIها:
  - `PATCH /api/v1/cycles/{cycle_id}/topics/{topic_id}/channels`
  - `POST /api/v1/cycles/{cycle_id}/topics/{topic_id}/decision`
- برنامه‌ریزی تولید (`ContentGenerationService.build_plan`) به `selected_channels` احترام می‌گذارد؛ `NULL` یعنی رفتار قدیمی.
- UI: کارت موضوع با اقدام سریع، صفحه جزئیات کامل با امتیازها، پیشنهاد سیستم، انتخاب کانال و خلاصه پژوهش.

### تسک ۸ — منوی راست
- حذف از `sidebar.tsx`: `/discovery`, `/sources`, `/opportunities`, `/inputs`, `/library`, `/research`.
- مسیرها حذف نشدند و از شش گروه تب چرخه قابل دسترسی‌اند.

### تسک ۹ — استودیو تصاویر
- `VisualService` با وضعیت `idle/generating/completed/failed`، ثبت خطا، اعلان.
- API ویرایش Prompt، تأیید Prompt، تولید، بارگذاری، انتخاب.
- UI بدون درصد جعلی؛ وضعیت واقعی و دکمه تلاش مجدد.
- `generation_status` و زمان شروع/پایان در DB.

### تسک ۱۰ — بازبینی و QC
- صفحه `editorial-qc` با نمایش متن، کانال، ایرادها، امتیاز، پیشنهاد اصلاح و منابع.
- درخواست اصلاح با مدل از طریق `RevisionService` و بازگشت به QC.
- ویرایش دستی با نسخه‌بندی `content_revisions`.
- اعلان پایان QC.

### تسک ۱۱ — بلاگ عمومی
- فهرست عمومی با جستجو، دسته، تصویر شاخص، تاریخ، خلاصه و کارت‌های responsive.
- صفحه جزئیات با SEO/OpenGraph، محتوای امن، مقاله‌های مرتبط.
- استودیو: ساخت پیش‌نویس از محتوای تأییدشده، ارسال به بازبینی، تأیید، زمان‌بندی، انتشار، لغو زمان‌بندی، خروج از انتشار.
- انتشار فقط از وضعیت `approved`/`scheduled` مجاز است؛ بلاگ عمومی فقط `published` را می‌بیند.
- لینک عمومی پس از انتشار در فهرست و صفحه جزئیات نمایش داده می‌شود.

### تسک ۱۲ — فارسی‌سازی
- برچسب‌ها، وضعیت‌ها، اعلان‌ها، خطاهای عمومی API و Tooltipهای UI فارسی شدند.
- دلیل پیشنهاد موضوع و زاویه محتوایی (تولید قطعی) به فارسی بازنویسی شد.
- برچسب/توضیح/اصلاح‌های کنترل کیفیت به فارسی ترجمه شد.
- برچسب‌های وضعیت اعتبارسنجی، انتشار، دارایی تصویر و ابعاد QC فارسی شدند.
- خروجی محتوای کانال‌ها از ابتدا فارسی است (قواعد `persian_rules_v1.md` و System Promptهای نویسنده).

### تسک ۱۳ — گزارش Promptها
- فایل `docs/integration/prompt-inventory.md` شامل:
  - جدول ۱۵ ردیفی Prompt/دستورالعمل
  - مسیر، تابع، محل فراخوانی، مدل، ورودی/خروجی، ثابت/Dynamic، وابستگی و نسخه
  - چک‌سام SHA-256 هر فایل
  - دستورالعمل‌های Dynamic (بازخورد اعتبارسنجی، تعمیر Schema، بلوک منابع، Visual Prompt)
  - محل ذخیره در `prompt_templates` و روش دسترسی امن
  - فهرست Promptهایی که وجود ندارند (کشف/امتیاز/QC و …)
- هیچ Prompt موجودی تغییر نکرد.

## ۳. Migrationها

| Revision | توضیح |
|---|---|
| `c1a2b3c4d5e6` | مالکیت Workspace، اعلان‌ها، فیلدهای تحویل انتشار، وضعیت تولید تصویر |
| `d2e3f4a5b6c7` | `topics.selected_channels` برای انتخاب دستی کانال |

## ۴. APIهای جدید/مهم

- `PATCH /api/v1/cycles/{cycle_id}/topics/{topic_id}/channels`
- `POST /api/v1/cycles/{cycle_id}/topics/{topic_id}/decision`
- `GET/POST /api/v1/notifications`, `/unread-count`, `/{id}/read`, `/read-all`
- `GET /api/v1/publishing/channels` (ماتریس قابلیت واقعی کانال‌ها)
- `POST /api/v1/publishing/items/{item_id}/mark-published` (تحویل دستی IG/YouTube)
- `GET /api/v1/public/blog`, `/public/blog/{slug}`, `/public/blog/categories`, `/{slug}/related`, `/{slug}/cover`
- `POST /api/v1/blog/studio/articles/{id}/{submit|approve|reject|schedule|publish|unpublish}`

## ۵. شواهد تست

| بررسی | نتیجه |
|---|---|
| `ruff check app tests` | پاس |
| `pytest -q` (کل بک‌اند، پس از آخرین فارسی‌سازی) | **۵۵۳ تست پاس** (۳۲۳ ثانیه) |
| تست‌های هدفمند پس از فارسی‌سازی | `test_weekly_cycle` + `test_api` + `test_phase5_blog` = **۲۴ پاس**؛ `test_phase1_approval_gate` + `test_content_generation` = **۵ پاس** |
| `npm run typecheck` | پاس |
| `npm run build` | پاس |
| `test_topic_channel_selection.py` | **۸ پاس** |

> suite کامل بک‌اند پس از آخرین تغییرات (فارسی‌سازی دلیل موضوع و برچسب‌های QC) دوباره اجرا شد و **۵۵۳ تست پاس** شدند.

## ۶. محدودیت‌ها و شکاف‌های صادقانه

1. **ارسال خودکار اینستاگرام و یوتیوب پیاده‌سازی نشده است.** چون API/توکن رسمی در این محیط وجود ندارد، ادعای ارسال خودکار نمی‌شود. مسیر واقعی «ثبت تحویل دستی» با `publication_mode="manual"`، ارجاع خارجی، ناشر و یادداشت وجود دارد.
2. **Research Brief عمداً انگلیسی است.** طبق طراحی فعلی Prompt، این سند یک شاهد داخلی برای نویسنده‌های فارسی است. تسک ۱۳ صریحاً تغییر Prompt را ممنوع کرده بود؛ بنابراین در این پاس تغییر نکرد. متن‌های نمایشی و برچسب‌های UI آن فارسی شده‌اند، اما خود خلاصه‌ی ذخیره‌شده انگلیسی می‌ماند. برای فارسی‌کردن آن باید Prompt نسخه‌ی جدید (v3) با اجازه‌ی مالک محصول ساخته شود.
3. **برخی پیام‌های خطای دامنه در بک‌اند هنوز انگلیسی‌اند.** خطاهای عمومی API (validation/database/unknown) فارسی شدند، اما ده‌ها پیام `BusinessRuleError` تخصصی در سرویس‌های کم‌کاربرد باقی مانده‌اند. ترجمه‌ی آن‌ها نیازمند بازبینی تست‌های وابسته به متن خطاست.
4. **محیط تولید به اعتبارنامه‌های واقعی نیاز دارد:** `LLM_API_KEY`، `TELEGRAM_BOT_TOKEN`، Provider تصویر و در صورت نیاز YouTube/Instagram API. پیش‌فرض توسعه `mock` است و هیچ ارسال واقعی بدون تنظیمات انجام نمی‌شود.
5. **بررسی بصری مرورگر انجام نشده است.** صحت از طریق typecheck/build و تست‌های API تأیید شده؛ اما QA چشمی نهایی روی دستگاه/مرورگر هدف توصیه می‌شود.

## ۷. فایل‌های اصلی تغییر‌یافته

**بک‌اند — سرویس/مدل/API:**
`app/api/v1/approvals.py`، `content.py`، `discovery.py`، `publishing.py`، `router.py`، `visual.py`، `blog.py`، `notifications.py` (جدید)، `app/models/discovery.py`، `intelligence.py`، `publishing.py`، `notifications.py` (جدید)، `app/services/topic_channels.py` (جدید)، `cycle_access.py` (جدید)، `notifications.py` (جدید)، `publishing_channels.py` (جدید)، `content.py`، `workflows.py`، `visual.py`، `research.py`، `quality.py`، `topic_processing.py`، `telegram_publishing.py`، `cycle_overview.py`، `publishing_overview.py`، `automation.py`، `app/core/errors.py`، `app/schemas/approvals.py`، `discovery.py`، `visual.py`، `app/seed/prompts.py` (بدون تغییر Prompt).

**فرانت‌اند:**
`src/app/blog/page.tsx`، `blog/[slug]/page.tsx`، `blog/studio/page.tsx`، `blog/studio/[id]/page.tsx`، `cycles/[cycleId]/topics/page.tsx`، `topics/[topicId]/page.tsx`، `editorial-qc/page.tsx`، `visual-studio/page.tsx`، `publishing/page.tsx`، `admin/page.tsx`، `admin/errors/page.tsx`، `monitoring/page.tsx`، `library/page.tsx`، `manage/[slug]/page.tsx`، `research/page.tsx`، `components/sidebar.tsx`، `header.tsx`، `topic-decisions.tsx` (جدید)، `cycle-tabs.tsx`، `lib/types.ts`، `lib/format.ts`، `app/globals.css`.

**مهاجرت‌ها:**
`backend/migrations/versions/c1a2b3c4d5e6_workspaces_notifications_publication.py`
`backend/migrations/versions/d2e3f4a5b6c7_topic_selectable_channels.py`

**مستندات:**
`docs/integration/prompt-inventory.md` (جدید)
`docs/integration/final-completion-report.md` (همین فایل)

## ۸. نتیجه

هر ۱۳ تسک پیاده‌سازی یا مستندسازی شده‌اند. دو مورد به‌صورت «تکمیل با محدودیت» باقی مانده‌اند: ارسال خودکار اینستاگرام/یوتیوب (نبود API) و کامل‌نبودن فارسی‌سازی Research Brief/برخی خطاهای دامنه (به‌دلیل ممنوعیت تغییر Prompt در تسک ۱۳ و ریسک تست‌های وابسته). هیچ تسکی «انجام‌نشده» یا «نیازمند اصلاح فوری» نیست.
