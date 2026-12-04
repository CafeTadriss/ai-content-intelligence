# صورت‌اصلاح جامع Promptها و دستورالعمل‌های مدل

> این گزارش فقط شناسایی و مستندسازی است. در جریان آماده‌سازی این گزارش هیچ Prompt موجودی بازنویسی یا تغییر داده نشد. تغییرات تسک ۱۲ (فارسی‌سازی) فقط متن‌های قطعی/رابط کاربری و برچسب‌های کنترل کیفیت را هدف گرفته‌اند، نه فایل‌های Prompt.

## ۱. خلاصه اجرایی

- تنها مسیرهایی که واقعاً به مدل زبانی (LLM) درخواست می‌فرستند عبارت‌اند از:
  1. تولید **Research Brief** (یک System Prompt + یک User Prompt قالب‌دار)
  2. چهار **نویسنده‌ی کانال** (تلگرام هوش مصنوعی، تلگرام آکادمیک، ریلز، بلاگ، یوتیوب) که هر کدام از چند فایل Prompt ترکیبی می‌سازند.
- **کشف موضوع، امتیازدهی، خوشه‌بندی، حذف تکراری، کنترل کیفیت، اصلاح خودکار، ساخت Visual Brief و ساخت Image Prompt هیچ Prompt مدلی ندارند** و به‌صورت قطعی (deterministic) در کد پیاده شده‌اند. بنابراین «Prompt مدل کشف موضوع» یا «Prompt کنترل کیفیت» در این مخزن وجود ندارد؛ منطق آن‌ها در سرویس‌های پایتون است.
- هیچ چارچوب Agent مستقل، فایل YAML/JSON حاوی Prompt، یا Prompt پیش‌فرض/Fallback جداگانه‌ای در مخزن پیدا نشد.
- Promptهای فایلی در زمان اجرا مستقیماً از دیسک خوانده می‌شوند. جدول `prompt_templates` در پایگاه داده یک **نسخه‌ی قابل بازرسی** از همان فایل‌هاست و در مسیر اجرا استفاده نمی‌شود.
- مدل پیش‌فرض توسعه `mock` است؛ در محیط عملیاتی با `LLM_PROVIDER=openai_compatible` و `LLM_MODEL` به یک سرویس سازگار با OpenAI وصل می‌شود. تصویر نیز Provider مستقل خود را دارد (`image_provider_type` / `image_model_name` یا ردیف فعال `image_provider_configs`).
- در این نسخه همه‌ی دستورالعمل‌ها **انگلیسی** نوشته شده‌اند تا کیفیت دستور به مدل حفظ شود؛ اما Promptهای نویسنده صریحاً خروجی فارسی می‌خواهند و قواعد نگارش فارسی در `persian_rules_v1.md` اعمال می‌شود.

## ۲. جدول اصلی

| شماره | نام Prompt | وظیفه | مسیر دقیق فایل | نام تابع یا متغیر | محل فراخوانی | مدل | ورودی | خروجی | ثابت/Dynamic | وابستگی | نسخه |
|---|---|---|---|---|---|---|---|---|---|---|---|
| ۱ | Research Brief — System | ساخت سند شواهد داخلی از منابع نامعتبر | `backend/app/prompts/research_brief/system_v2.md` | `render_prompt_file("research_brief/system_v2.md")` در `ResearchService._build_brief` | `backend/app/services/research.py` → `_build_brief` | LLM فعال (`LLM_PROVIDER`/`LLM_MODEL`) | دستور ثابت + قرارداد JSON ده‌کلیدی | `ResearchBriefDraft` (JSON) | ثابت | ندارد؛ مستقل از Promptهای نویسنده | v2 |
| ۲ | Research Brief — User | تزریق موضوع، دسته، کلیدواژه، دوره و بلوک منابع | `backend/app/prompts/research_brief/user_v2.md` | `render_prompt_file("research_brief/user_v2.md", topic=..., ...)` | همان `_build_brief` | همان LLM | موضوع، دسته، کلیدواژه، زاویه محتوا، دوره، فهرست منابع | همان JSON | Dynamic (جای‌گذاری `$topic`، `$source_blocks` و …) | وابسته به Prompt ۱ | v2 |
| ۳ | Writer — Base System | هویت نویسنده، قواعد عدم جعل، وابستگی به Research Brief | `backend/app/writers/base/prompts/system_v1.md` | `read_writer_prompt(self.base_system_file)` در `BaseContentWriter.build_system_prompt` | `backend/app/writers/base/writer.py` → `build_system_prompt` | LLM فعال | متن ثابت | بخشی از System Prompt | ثابت | پایه‌ی همه‌ی نویسنده‌ها | v1 |
| ۴ | Writer — Persian Rules | نیم‌فاصله، اعداد فارسی، گیومه، یکدستی اصطلاحات | `backend/app/writers/base/prompts/persian_rules_v1.md` | `read_writer_prompt(self.persian_rules_file)` | همان `build_system_prompt` | LLM فعال | متن ثابت | بخشی از System Prompt | ثابت | پایه‌ی همه‌ی نویسنده‌ها | v1 |
| ۵ | Telegram AI Writer | تولید پست تلگرام دسته‌ی هوش مصنوعی | `backend/app/writers/telegram/prompts/system_v1.md` + `ai_guideline_v1.md` + `template_v1.md` + `user_v1.md` | `TelegramAIWriter` / `prompt_name="telegram_ai"` | `build_writer(...)` در `ContentGenerationService._prepare_task` → `writer.generate` | LLM فعال | موضوع، دسته، خلاصه‌ی Research Brief، منابع، دوره، امضا | `TelegramAIDraft` → عنوان و بدنه | System ثابت، User تزریقی | پایه + قواعد فارسی | v1 |
| ۶ | Telegram Academic Writer | تولید پست تلگرام دسته‌ی آکادمیک | `backend/app/writers/telegram/prompts/system_v1.md` + `academic_guideline_v1.md` + `template_v1.md` + `user_v1.md` | `TelegramAcademicWriter` / `prompt_name="telegram_academic"` | همان مسیر | LLM فعال | همان ورودی‌ها + نام مجموعه و جمله‌ی پایانی | `TelegramAcademicDraft` → عنوان‌ها و بدنه | System ثابت، User تزریقی | پایه + قواعد فارسی | v1 |
| ۷ | Reels Writer | تولید سناریوی ریلز اینستاگرام | `backend/app/writers/reels/prompts/system_v1.md` + `guideline_v1.md` + `template_v1.md` + `user_v1.md` | `ReelsWriter` / `prompt_name="reels"` | همان مسیر | LLM فعال | Research Brief، موضوع، منابع، دوره | `ReelsDraft` → قلاب، صحنه‌ها، CTA، کپشن، Visual Brief | System ثابت، User تزریقی | پایه + قواعد فارسی | v1 |
| ۸ | Blog Writer | تولید مقاله‌ی کامل بلاگ | `backend/app/writers/blog/prompts/system_v1.md` + `guideline_v1.md` + `template_v1.md` + `user_v1.md` | `BlogWriter` / `prompt_name="blog"` | همان مسیر | LLM فعال | Research Brief، موضوع، منابع، دوره | `BlogDraft` → عنوان، خلاصه، بدنه‌ی Markdown، متادیتا | System ثابت، User تزریقی | پایه + قواعد فارسی | v1 |
| ۹ | YouTube Writer | تولید سناریوی یوتیوب | `backend/app/writers/youtube/prompts/system_v1.md` + `guideline_v1.md` + `template_v1.md` + `user_v1.md` | `YouTubeWriter` / `prompt_name="youtube"` | همان مسیر | LLM فعال | Research Brief، موضوع، منابع، دوره | `YouTubeDraft` → قلاب، معرفی مجری، وعده، بخش‌ها، CTA | System ثابت، User تزریقی | پایه + قواعد فارسی | v1 |
| ۱۰ | Image Prompt (Visual Brief) | ساخت متن دستور تولید تصویر از داده‌ی ذخیره‌شده | `backend/app/services/visual.py` (`_compose_prompt`) | `VisualService._compose_prompt` | `backend/app/services/visual.py` → `create_brief` | مدل تصویر فعال (`image_model_name` یا Provider فعال) | عنوان موضوع، خلاصه‌ی Research Brief، قواعد ImageGuideline | یک متن ثابت/قابل ویرایش (حداکثر ۴۰۰۰ نویسه) | Dynamic (از داده‌ی ذخیره‌شده ساخته می‌شود) | Research Brief؛ مستقل از Promptهای LLM | کد فعلی |
| ۱۱ | Quality Control | ارزیابی قطعی محتوا در برابر قالب، زبان، منابع و تکرار | `backend/app/services/quality.py` | `QualityControlService.evaluate_item` | `backend/app/services/workflows.py` → `execute_quality_check_workflow` | بدون LLM | عنوان، بدنه، کانال، دسته، Research Brief، محتواهای قبلی | `QualityEvaluation` (checks/explanation/corrections) | ثابت/الگوریتمی | Research Brief و قواعد کانال | کد فعلی |
| ۱۲ | Content Revision | بازتولید با بازخورد انسانی/QC | `backend/app/services/revision.py` + همان Promptهای نویسنده | `RevisionService.request_revision` → `writer.generate` با `feedback` | `backend/app/api/v1/content.py` → `request_content_revision` | LLM فعال | نسخه‌ی فعلی + ایرادها + یادداشت انسانی | نسخه‌ی جدید + تاریخچه | Dynamic (بازخورد به User Prompt اضافه می‌شود) | Promptهای نویسنده‌ی همان کانال | v1 |
| ۱۳ | Discovery / Scoring / Clustering | کشف، امتیازدهی، خوشه‌بندی و حذف تکراری | `backend/app/services/discovery.py`، `backend/app/services/topic_processing.py` | `DiscoveryService`، `ScoringEngine.score`، `_recommendation_reason`، `_content_angle` | Workflow کشف | بدون LLM | منابع/کلیدواژه‌ها | موضوع، امتیاز، دلیل و زاویه | قطعی/الگوریتمی | منابع و دسته‌بندی | کد فعلی |
| ۱۴ | Retry / Schema Repair | اصلاح خروجی نامعتبر مدل | `backend/app/providers/llm/client.py` | `StructuredLLMClient.generate` | همه‌ی فراخوانی‌های LLM | همان LLM | خطاهای اعتبارسنجی + JSON Schema | درخواست اصلاح‌شده | Dynamic | Prompt اصلی همان فراخوانی | کد فعلی |
| ۱۵ | Writer Validation Feedback | بازخورد قواعد نویسنده در تلاش بعدی | `backend/app/writers/base/writer.py` | `BaseContentWriter.generate` | همه‌ی نویسنده‌ها | همان LLM | فهرست خطاهای اعتبارسنجی | User Prompt اصلاح‌شده | Dynamic | Prompt نویسنده | کد فعلی |

## ۳. جزئیات هر Prompt

### ۳-۱. Research Brief (Promptهای ۱ و ۲)

- **مسیر:** `backend/app/prompts/research_brief/system_v2.md` و `user_v2.md`
- **نسخه‌ی فعال:** `RESEARCH_PROMPT_VERSION = 2` در `backend/app/services/research.py`؛ نسخه‌های `v1` نیز در مخزن باقی مانده‌اند اما فراخوانی نمی‌شوند.
- **تابع سازنده:** `ResearchService._build_brief` (حدود خط ۱۲۱۹) با `render_prompt_file`.
- **ورودی User Prompt:** `$topic`، `$category`، `$keyword`، `$content_angle`، `$course_block`، `$source_count`، `$source_blocks`.
- **خروجی:** JSON دقیقاً با کلیدهای `summary`, `why_matters`, `key_facts`, `claims`, `evidence`, `examples`, `statistics`, `audience_questions`, `content_angle`, `suggested_cta` که با `ResearchBriefDraft` اعتبارسنجی می‌شود.
- **نکته‌ی زبانی:** این Prompt صریحاً می‌خواهد سند شواهد به انگلیسی نوشته شود تا نویسنده‌های فارسی آن را مصرف کنند. این یک تصمیم طراحی داخلی است و در گزارش نهایی به‌عنوان محدودیت تسک ۱۲ ثبت شده است؛ طبق تسک ۱۳ تغییر نکرد.
- **چک‌سام SHA-256 (۱۲ نویسه‌ی اول):** `system_v2.md` = `03786808119c`، `user_v2.md` = `32a0c2c2872e`.

### ۳-۲. نویسنده‌های کانال (Promptهای ۳ تا ۹)

- **سازنده‌ی ترکیب:** `BaseContentWriter.build_system_prompt` در `backend/app/writers/base/writer.py` به ترتیب زیر می‌چسباند:
  1. `base/prompts/system_v1.md`
  2. `base/prompts/persian_rules_v1.md`
  3. `system_file` کانال
  4. راهنمای دسته (فقط تلگرام: `ai_guideline_v1.md` یا `academic_guideline_v1.md`)
  5. `template_file` کانال
- **User Prompt:** `build_user_prompt` با `render_writer_prompt(self.user_file, **self.prompt_values(context))`.
- **ورودی مشترک:** `topic`, `category`, `category_name`, `brief_block`, `source_list`, `course_block`, `signature`, `series`, `closing` (در `_common_prompt_values`).
- **خروجی:** Schema اختصاصی هر نویسنده؛ سپس `render` عنوان/بدنه را می‌سازد.
- **اعتبارسنجی:** `validate` هر نویسنده + `StructuredLLMClient` (حداکثر `writer_max_attempts` تلاش) و بازخورد اصلاحی.
- **مسیر انتخاب نویسنده:** `build_writer` در `backend/app/writers/__init__.py`؛ فراخوانی در `ContentGenerationService._prepare_task` (`backend/app/services/content.py`).
- **چک‌سام‌ها:**

| فایل | SHA-256 (۱۲ نویسه) |
|---|---|
| `base/prompts/system_v1.md` | `df81df73aa49` |
| `base/prompts/persian_rules_v1.md` | `d26a88622647` |
| `telegram/prompts/system_v1.md` | `d44bc2a16929` |
| `telegram/prompts/ai_guideline_v1.md` | `cf6e519fa9e4` |
| `telegram/prompts/academic_guideline_v1.md` | `14e76bb40215` |
| `telegram/prompts/template_v1.md` | `140e257debf5` |
| `telegram/prompts/user_v1.md` | `e18b28824bfd` |
| `reels/prompts/system_v1.md` | `7b62bc9d5303` |
| `reels/prompts/guideline_v1.md` | `d250da770d5e` |
| `reels/prompts/template_v1.md` | `2be8c47fcc10` |
| `reels/prompts/user_v1.md` | `64312cd2f342` |
| `blog/prompts/system_v1.md` | `e06dc31026dc` |
| `blog/prompts/guideline_v1.md` | `788ce950b162` |
| `blog/prompts/template_v1.md` | `cf706a2270a2` |
| `blog/prompts/user_v1.md` | `5610196b2474` |
| `youtube/prompts/system_v1.md` | `5706033f759a` |
| `youtube/prompts/guideline_v1.md` | `30848392c330` |
| `youtube/prompts/template_v1.md` | `85fa303f2a1a` |
| `youtube/prompts/user_v1.md` | `9d67ba76f842` |

### ۳-۳. Image Prompt (Prompt شماره ۱۰)

- **مکان:** `VisualService._compose_prompt` در `backend/app/services/visual.py` (حدود خط ۷۹۶).
- **نوع:** Prompt مدل زبانی نیست؛ یک دستور متنی برای مدل تولید تصویر است که به‌صورت قطعی از عنوان موضوع، خلاصه‌ی Research Brief و قواعد فعال `ImageGuideline` ساخته می‌شود.
- **ورودی:** `ContentItem`، `ImageGuideline` (اختیاری)، خلاصه‌ی Research Brief.
- **خروجی:** متن نهایی `prompt_text` (حداکثر ۴۰۰۰ نویسه) که کاربر می‌تواند آن را ویرایش و تأیید کند؛ تولید تصویر فقط از Prompt تأییدشده انجام می‌شود.
- **فراخوانی:** `VisualService.create_brief` → `_compose_prompt`؛ سپس `approve_prompt` و `generate`.
- **مدل تصویر:** Provider فعال از `image_provider_configs` یا تنظیمات `IMAGE_PROVIDER_TYPE` / `IMAGE_MODEL_NAME` (پیش‌فرض `gpt-image-1`).

### ۳-۴. کنترل کیفیت (Prompt شماره ۱۱)

- **واقعیت:** هیچ Prompt مدلی وجود ندارد. `QualityControlService.evaluate_item` در `backend/app/services/quality.py` یک ارزیاب قطعی است.
- **بررسی‌ها:** دسته، کانال، نسبت حروف فارسی، لحن/مخاطب، طول، قالب، نشانی‌ها، وفاداری به Research Brief، تکرار، ادعاهای اغراق‌شده، ایمنی آکادمیک.
- **خروجی:** `QualityEvaluation` شامل `checks`، `explanation` و `suggested_corrections`. برچسب‌ها و توضیحات این خروجی در تسک ۱۲ به فارسی ترجمه شدند.
- **فراخوانی:** `execute_quality_check_workflow` در `backend/app/services/workflows.py`.

### ۳-۵. اصلاح محتوا (Prompt شماره ۱۲)

- **مکان:** `backend/app/services/revision.py` → `RevisionService.request_revision`.
- **نوع:** Prompt مستقل ندارد؛ از همان نویسنده‌ی کانال استفاده می‌کند و بازخورد (ایرادهای QC و یادداشت انسانی) را به User Prompt اضافه می‌کند.
- **جریان:** نسخه‌ی فعلی در `content_revisions` snapshot می‌شود، سپس نویسنده با `feedback` دوباره اجرا می‌شود و نسخه‌ی جدید دوباره وارد QC می‌شود.
- **محدودیت:** تعداد اصلاح خودکار با `content_max_revisions` محدود است.

### ۳-۶. کشف، امتیازدهی و خوشه‌بندی (Prompt شماره ۱۳)

- **واقعیت:** Prompt مدلی ندارد.
- **کشف:** `DiscoveryService` در `backend/app/services/discovery.py` از Search Provider و قواعد کلیدواژه استفاده می‌کند.
- **امتیازدهی و دلیل پیشنهاد:** `ScoringEngine.score`، `_recommendation_reason` و `_content_angle` در `backend/app/services/topic_processing.py`. در تسک ۱۲ متن دلیل و زاویه به فارسی بازنویسی شد.
- **خوشه‌بندی/تکرار:** منطق قطعی + شباهت برداری در سرویس‌های مربوطه؛ بدون LLM.

## ۴. دستورالعمل‌های Dynamic (خارج از فایل Prompt)

1. **بازخورد اعتبارسنجی نویسنده** — `BaseContentWriter.generate` (`backend/app/writers/base/writer.py`): در تلاش بعدی، بخش «IMPORTANT CORRECTIONS» با فهرست خطاها به User Prompt اضافه می‌شود.
2. **تعمیر Schema** — `StructuredLLMClient.generate` (`backend/app/providers/llm/client.py`): در صورت رد شدن JSON، خطاهای اعتبارسنجی و JSON Schema کامل به User Prompt اضافه می‌شود.
3. **بلوک منابع Research** — `ResearchService._build_brief`: ساخت `[SOURCE n]`ها، بودجه‌ی نویسه و برچسب «EXTRACTED/UNVERIFIED» به‌صورت Dynamic.
4. **بلوک Research Brief برای نویسنده** — `BriefContext.render` در `backend/app/writers/base/context.py`: خلاصه، ادعاها، شواهد، آمار و منابع را برای Prompt نویسنده آماده می‌کند.
5. **Visual Image Prompt** — `VisualService._compose_prompt` (توضیح در ۳-۳).
6. **قواعد دسته‌ی تلگرام** — انتخاب بین `ai_guideline_v1.md` و `academic_guideline_v1.md` در `TelegramAIWriter.build_category_guideline` / `TelegramAcademicWriter.build_category_guideline`.

## ۵. ذخیره‌سازی Promptها در پایگاه داده

- **جدول:** `prompt_templates` (مدل `PromptTemplate` در `backend/app/models/content.py`).
- **فیلدها:** `name`, `channel`, `category`, `version`, `template`, `checksum`, `is_active`, timestamps.
- **Seeder:** `backend/app/seed/prompts.py` → `seed_prompt_templates`؛ فهرست `PROMPT_MANIFEST` شش رکورد می‌سازد:
  - `research_brief` (نسخه ۱، منابع Research)
  - `telegram_ai`
  - `telegram_academic`
  - `reels`
  - `blog`
  - `youtube`
- **محتوا:** هر رکورد، الحاق فایل‌های همان Prompt با سربرگ `--- path ---` است و `checksum` از SHA-256 همان متن ساخته می‌شود.
- **دسترسی برنامه‌نویسی:** `ContentRepository.list_prompt_templates` و `get_prompt_template` در `backend/app/repositories/content.py`.
- **دسترسی اجرایی:** نویسنده‌ها و Research در زمان اجرا فایل‌های دیسک را می‌خوانند؛ جدول DB فقط برای بازرسی/مقایسه است و فعلاً Endpoint عمومی/مدیریتی برای ویرایش آن وجود ندارد.
- **دسترسی مستقیم امن (بدون افشای Secret):**
  ```sql
  SELECT name, channel, category, version, checksum, is_active, length(template)
  FROM prompt_templates
  ORDER BY name;
  ```
  برای مشاهده‌ی متن کامل یک Prompt می‌توانید `template` را در محیط امن بخوانید؛ هیچ کلید API یا Secret در این جدول ذخیره نمی‌شود.

## ۶. تنظیمات مدل

| مورد | متغیر | پیش‌فرض |
|---|---|---|
| انتخاب Provider متن | `LLM_PROVIDER` | `mock` |
| آدرس سرویس | `LLM_BASE_URL` | `https://api.openai.com/v1` |
| کلید | `LLM_API_KEY` | خالی (در production اجباری) |
| مدل | `LLM_MODEL` | `gpt-4o-mini` |
| دما | `LLM_TEMPERATURE` | `0.4` |
| سقف خروجی | `LLM_MAX_OUTPUT_TOKENS` | `4000` |
| Provider تصویر | `IMAGE_PROVIDER_TYPE` / ردیف `image_provider_configs` | `openai_images` |
| مدل تصویر | `IMAGE_MODEL_NAME` | `gpt-image-1` |

کلیدها و Secretها فقط از تنظیمات/متغیر محیطی خوانده می‌شوند و در فایل‌های Prompt یا جدول `prompt_templates` وجود ندارند.

## ۷. Promptهایی که در مخزن وجود ندارند

موارد زیر در این پروژه Prompt مدل ندارند و نباید به‌عنوان فایل گم‌شده جست‌وجو شوند:

- Prompt کشف موضوع
- Prompt امتیازدهی موضوع
- Prompt دسته‌بندی/خوشه‌بندی منابع
- Prompt کنترل کیفیت
- Prompt بررسی صحت اطلاعات (بخشی از Research Prompt است)
- Promptهای Agent مستقل
- Promptهای ابزار/Workflow جداگانه
- Prompt پیش‌فرض/Fallback جداگانه

منطق این بخش‌ها قطعی و قابل تست است و در سرویس‌های نام‌برده‌شده پیاده شده است.
