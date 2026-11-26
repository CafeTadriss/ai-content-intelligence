# CaféTadris — AI Content Intelligence & Production System

**Product Requirements & Technical Specification**

| Property | Value |
|---|---|
| Product | CaféTadris AI Content Intelligence & Production System |
| Document | SPEC.md |
| Version | 2.0 |
| Status | MVP Development Specification |
| Internal Language | English |
| Generated Content Language | Persian (Farsi) |
| Architecture | Modular Monolith |
| Backend | Python + FastAPI |
| Frontend | Next.js + TypeScript |
| Database | PostgreSQL |
| Containerization | Docker + Docker Compose |

---

# 1. Product Vision

## 1.1. Overview

CaféTadris AI Content Intelligence & Production System is an internal platform for discovering content opportunities, researching selected topics, and producing high-quality Persian content for multiple publishing channels.

The platform transforms a manually intensive content workflow into a structured, semi-automated production pipeline.

The system combines:

- Keyword-based discovery.
- Search engine integration.
- Topic extraction and normalization.
- AI-assisted topic evaluation.
- Human editorial approval.
- Deep research.
- Research Brief generation.
- Specialized content writers.
- Content quality control.
- Content review and export.

The system must maintain human control over important editorial decisions.

## 1.2. Primary Goal

The business goal is to produce 30 weekly content packages:

- 15 AI content packages.
- 15 Academic content packages.

Each package produces one Telegram post.

Additionally, 14 selected packages receive long-form production for both Blog and YouTube.

Another 14 topics are independently selected for Instagram Reels.

The final weekly output is exactly 72 content items.

## 1.3. Product Principles

1. Research before generation.
2. Human-in-the-loop editorial decisions.
3. One shared Research Brief as the source of truth.
4. Independent channel-specific writers.
5. Strict Persian writing guidelines.
6. Traceability of claims and sources.
7. Reusable research and content data.
8. Modular and extensible architecture.
9. Reliable workflow execution.
10. No unnecessary infrastructure in the MVP.

---

# 2. Final Weekly Content Requirements

The following numbers are authoritative business requirements.

| Content Channel | Weekly Output | AI | Academic |
|---|---:|---:|---:|
| Telegram | 30 | 15 | 15 |
| Instagram Reels | 14 | 7 | 7 |
| Blog | 14 | 7 | 7 |
| YouTube | 14 | 7 | 7 |
| **Total** | **72** | **36** | **36** |

## 2.1. Content Package Concept

A Content Package represents one approved topic and its associated research and generated content.

There are 30 Content Packages per week:

- 15 AI packages.
- 15 Academic packages.

Each Content Package produces:

- One Telegram post.

Fourteen of these packages are additionally selected for Long-form production.

Each Long-form package produces:

- One Blog article.
- One YouTube script.

This means the 14 Long-form selections generate 28 additional content items.

The Reels selection is independent and generates 14 additional scripts.

Therefore:

- 30 Telegram posts.
- 14 Reels scripts.
- 14 Blog articles.
- 14 YouTube scripts.

Total: 72 content items.

## 2.2. Important Selection Rules

The same topic may appear in multiple channels.

For example:

A topic can be selected for:

- Telegram.
- Reels.
- Long-form.

If selected for Long-form, it produces both Blog and YouTube outputs.

The system must not treat these as mutually exclusive selections.

Long-form is a shared selection group, not two separate selections.

Blog and YouTube must always use the same Long-form topic set.

Reels selection remains independent.

---

# 3. End-to-End Business Workflow

The complete workflow consists of the following stages:

1. Keyword Management.
2. Topic Discovery.
3. Topic Processing and Scoring.
4. Human Topic Approval.
5. Reels Selection.
6. Long-form Selection.
7. Deep Research.
8. Research Brief Generation.
9. Content Production.
10. Quality Control.
11. Human Content Review.
12. Export.

## 3.1. Stage One — Keyword Management

The system stores categories and their associated keywords in PostgreSQL.

Initial categories:

- AI.
- Academic.

Keywords must be editable through the application.

The search service must never contain hardcoded keyword lists.

The initial seed data is defined in Section 8.

## 3.2. Stage Two — Topic Discovery

The system discovers 60 topic candidates per weekly cycle.

| Category | Target |
|---|---:|
| AI | 30 |
| Academic | 30 |
| Total | 60 |

Initial discovery provider:

**DuckDuckGo Search**

Discovery workflow:

1. Retrieve active keywords.
2. Group keywords by category.
3. Execute search queries.
4. Collect search result titles, URLs, snippets, and metadata.
5. Normalize results.
6. Extract candidate topic information.
7. Associate candidates with their originating keywords.
8. Persist results.
9. Display candidates in the dashboard.

The discovery service must attempt to reach the target of 30 candidates per category.

If insufficient candidates are found, report the shortage. Never invent topics to fill the quota.

The discovery provider must be implemented behind an interface.

## 3.3. Stage Three — Topic Processing and Scoring

Each candidate should be processed into a structured content opportunity.

Evaluate the following dimensions:

| Criterion | Description |
|---|---|
| Trend Score | Freshness and current relevance |
| Relevance Score | Relevance to CaféTadris |
| Educational Value | Educational usefulness |
| Audience Interest | Potential interest among Persian-speaking audiences |
| Course Relevance | Relationship with available courses |

Each candidate should contain:

- Topic title.
- Category.
- Original keyword.
- Search metadata.
- Supporting sources.
- Individual evaluation scores.
- Overall score.
- Explanation of why it is recommended.
- Suggested content angle.
- Long-form suitability recommendation.

For the initial MVP, scoring should be explainable.

Do not introduce complex machine-learning ranking infrastructure.

The scoring system must be configurable and testable.

## 3.4. Stage Four — Human Topic Approval

The content team reviews the 60 candidates.

Exactly 30 topics must be approved.

| Category | Approved Topics |
|---|---:|
| AI | 15 |
| Academic | 15 |
| Total | 30 |

Reviewers must be able to:

- Approve a topic.
- Reject a topic.
- Keep a topic for further review.
- View supporting sources.
- View scoring details.
- View the long-form suitability recommendation.

The application must prevent approval if the category distribution is invalid.

Approval decisions must be persisted.

Only approved topics can proceed to the next stages.

## 3.5. Stage Five — Reels Selection

The reviewer independently selects 14 topics from the 30 approved topics.

Required distribution:

- 7 AI topics.
- 7 Academic topics.

These selections are exclusively for Instagram Reels.

A selected Reels topic does not automatically become a Long-form topic.

A Long-form topic does not automatically become a Reels topic.

The same topic may belong to both selections.

The system must validate the 7/7 distribution before submission.

## 3.6. Stage Six — Long-form Selection

The reviewer independently selects 14 topics from the same 30 approved topics.

Required distribution:

- 7 AI topics.
- 7 Academic topics.

This is a single shared Long-form selection.

The selected topics must be used by both:

- Blog Writer.
- YouTube Writer.

The system must not implement independent Blog and YouTube topic selection in this workflow.

One Long-form selection creates two channel-generation tasks per selected topic.

The same 14 topics must be used for both channels.

## 3.7. Stage Seven — Telegram Assignment

All 30 approved topics receive Telegram content production.

Distribution:

- 15 AI Telegram posts.
- 15 Academic Telegram posts.

Telegram selection is not dependent on Reels or Long-form selection.

A topic selected for Reels, Long-form, both, or neither still receives its Telegram post.

## 3.8. Stage Eight — Deep Research

Research is performed on approved topics required for content generation.

The Research Engine must create one reusable Research Brief per topic.

A topic used by multiple channels must not require completely independent research for each channel.

Research workflow:

1. Receive an approved topic.
2. Retrieve associated keywords and discovery sources.
3. Search DuckDuckGo for additional sources.
4. Retrieve accessible public webpages.
5. Extract webpage text.
6. Normalize and clean extracted content.
7. Identify important facts and claims.
8. Extract examples and useful explanations.
9. Identify relevant audience questions.
10. Assess source quality.
11. Determine the best content angle.
12. Build a structured Research Brief.
13. Persist all sources and research results.

Primary extraction library:

- Trafilatura.

Fallback:

- BeautifulSoup.

Search and extraction must be separate services.

Research must be reusable across all writers.

## 3.9. Research Brief Structure

Each Research Brief must include:

- Topic.
- Category.
- Research summary.
- Why the topic matters.
- Key facts.
- Important claims.
- Supporting evidence.
- Practical examples.
- Important numbers and statistics.
- Audience questions.
- Recommended content angle.
- Relevant course.
- Suggested CTA.
- Source list.
- Research timestamp.

Every important factual claim should be traceable to at least one source.

For Academic topics, claims about learning science and study techniques must be supported by credible research.

Never allow an LLM to invent citations or fabricate evidence.

## 3.10. Stage Nine — Content Production

The system has four independent writers:

1. Telegram Writer.
2. Reels Writer.
3. Blog Writer.
4. YouTube Writer.

Each writer receives:

- Research Brief.
- Category information.
- Channel-specific guideline.
- Channel-specific template.
- Relevant course information.
- Shared Persian writing rules.

Each writer produces a structured output.

The writers must not share channel-specific prompts or templates.

They can share common generation infrastructure.

---

# 4. Content Generation Architecture

## 4.1. Writer Architecture

Use specialized application-level writers.

These writers are separate modules with clear responsibilities.

They do not need to be autonomous agents.

Suggested interface:

`ContentWriter`

Conceptual input:

- ResearchBrief.
- ContentCategory.
- WriterGuideline.
- ChannelTemplate.
- GenerationConfiguration.

Conceptual output:

- StructuredContent.
- GenerationMetadata.
- TokenUsage.
- ModelInformation.

Each writer must validate its output using Pydantic schemas.

## 4.2. Shared Prompt Structure

Build prompts from separate components:

1. Shared system instructions.
2. Persian writing rules.
3. Category-specific instructions.
4. Channel-specific instructions.
5. Channel template.
6. Research Brief.
7. Structured output schema.

Keep prompt templates outside business logic.

Use versioned prompt templates.

Store the prompt version with each generated content item.

## 4.3. Language Requirements

All technical implementation, identifiers, variable names, and internal documentation must use English.

All final content intended for CaféTadris must be generated in Persian.

The model must be explicitly instructed to produce natural Persian rather than literal translations.

---

# 5. Channel Guidelines and Templates

The supplementary reference slides are the authoritative source for initial content guidelines.

Do not replace their requirements with generic AI writing conventions.

## 5.1. Shared Persian Writing Rules

All writers must follow these rules:

- Use Persian half-spaces correctly.
- Use the correct Ezafe form: دوره‌ی، نتیجه‌ی، نسخه‌ی.
- Use Persian numerals in Persian prose.
- Use Persian quotation marks: «».
- Maintain consistent terminology.
- Avoid unnatural literal translations.
- Keep sentences readable.
- Use English technical terms according to channel-specific rules.
- Avoid unsupported claims.
- Avoid exaggerated marketing language.

One term must have one consistent Persian equivalent throughout a content item.

## 5.2. Telegram AI Writer

### Voice

- Friendly and conversational.
- Address the reader using «تو».
- Written conversational Persian.
- Clear and technically accurate.
- Practical and explanatory.

### Length

- Maximum approximately 1200 characters for the main post.
- Target approximately 720 characters.
- Infographic caption: 250–500 characters.

### Required behavior

Every post must include:

- One clear topic.
- A useful explanation.
- A practical example where appropriate.
- A limitation or important note using 💡 or 📌.
- A clear conclusion using 🎯.
- Real source links for news, tools, and projects.

### Writing formats

Support two formats:

**A. Explanatory Post**

Suitable for:

- News.
- Tools.
- Comparisons.
- Protocols.
- Technical explanations.

The output includes a cover-image brief and a complete caption.

**B. Infographic Post**

The main information is designed for the infographic.

The caption should be short and approximately 250–500 characters.

### Signature

Use:

`کانال هوش‌مصنوعی کافه‌تدریس: @Cafetadrispro`

Do not invent URLs or product capabilities.

## 5.3. Telegram Academic Writer

### Series

The main Academic Telegram series is:

`چراغ مطالعه`

### Voice

- Warm.
- Empathetic.
- Conversational.
- Address the audience inclusively using «ما».
- Avoid judgment and blame.
- Avoid unrealistic motivational language.

### Length

Approximately 550–850 characters.

### Template

1. Three short title options, approximately eight words maximum.
2. Empathetic hook, 1–3 lines.
3. Reframing of the problem, 1–2 lines.
4. Main explanation or 3–4 practical points.
5. Warm conclusion using 🌱.
6. Two to four relevant previous-episode links when available.
7. Correct department signature.

Suggested recurring closing:

«بیایید با هم یاد بگیریم چطور بهتر یاد بگیریم.»

### Signature

For MBA:

`@konkoorMBA | دپارتمان MBA`

Other department handles must come from real application configuration.

Never fabricate handles or episode URLs.

## 5.4. Blog Writer

### Voice

- Formal but friendly.
- Address the reader using «شما».
- Educational.
- Practical.
- Clear and structured.

### Length

Approximately 1200–2600 Persian words.

### Required structure

The Blog output must contain all eight structural sections:

1. Three title suggestions.
2. Recommended title.
3. Introduction.
4. Main article with structured H2 and H3 headings.
5. Practical examples and applications.
6. Frequently Asked Questions.
7. Conclusion and CTA.
8. Sources.

### SEO requirements

- Primary keyword.
- Natural keyword usage in title and introduction.
- Relevant H2 heading.
- Natural meta description.
- Internal links only when real URLs are supplied.
- No keyword stuffing.
- Three to five FAQ questions.
- Two to four relevant internal links when available.
- A source section.

Do not invent internal links.

## 5.5. YouTube Writer

### Voice

- Natural spoken Persian.
- Educational and engaging.
- Address the audience using «شما» in the spoken script.
- Direct and conversational hooks.
- Suitable for a presenter.

### Length

- Target duration: 6–10 minutes.
- Approximately 850–1400 words.

### Required structure

1. Hook in the first 10–15 seconds.
2. Presenter introduction.
3. Clear promise of what the viewer will learn.
4. Main explanation divided into sections.
5. Transition sentences between sections.
6. Practical examples or demonstrations.
7. Balanced explanation of advantages and limitations.
8. Useful resources where verified.
9. Complete conclusion.
10. CTA.

### Supported patterns

- Tool tutorials.
- Learning skills.
- Industry and career explanations.

Avoid:

- Long introductions before the main promise.
- Unsupported guarantees.
- Unrealistic claims.
- Fake free resources.

## 5.6. Instagram Reels Writer

The Reels writer follows the spoken style of CaféTadris YouTube content but uses a shorter structure.

### Required structure

1. Hook: one sentence for the first three seconds.
2. Four to six scenes.
3. Visual suggestion for each scene.
4. On-screen text.
5. Voice-over for each scene.
6. Suggested B-roll, shot, or graphic.
7. One CTA.
8. Short caption with title and CTA.

### Content constraints

- Focus on one central idea.
- Avoid multiple unrelated sections.
- Use direct and conversational Persian.
- The presenter introduction should be short or omitted.
- On-screen text must support silent viewing.
- Avoid unnecessary explanation.

The output should include a structured visual brief.

Image generation itself is not required in the initial MVP.

---

# 6. Quality Control

Every generated content item must pass through a quality review stage.

Four primary dimensions:

1. Guideline Compliance.
2. Template Compliance.
3. Research Fidelity.
4. Duplicate Content Detection.

The QC layer must check:

- Correct category.
- Correct channel.
- Correct language.
- Correct tone and audience address.
- Required sections.
- Approximate length.
- Unsupported claims.
- Missing source references.
- Repeated content within the same channel.
- Broken or fabricated URLs.

For Academic content:

- Check scientific claims against the Research Brief.
- Avoid medical or psychological diagnosis.
- Avoid prescriptions or specific medical dosages.

For AI content:

- Check model and tool names.
- Check capability claims.
- Include dates for time-sensitive news.
- Prefer official sources for product announcements.

QC should return:

- Pass/fail status.
- Individual check results.
- Explanation of failures.
- Suggested corrections.

Human reviewers retain final approval authority.

If content is rejected, it should return to the appropriate generation or editing stage with the rejection reason.

---

# 7. MVP Scope

## 7.1. Included in MVP

The initial MVP must implement:

- PostgreSQL persistence.
- Category management.
- Keyword management.
- DuckDuckGo discovery.
- 60 topic candidates.
- Candidate processing.
- Topic scoring.
- Human approval of 30 topics.
- Reels selection of 14 topics.
- Long-form selection of 14 topics.
- Deep research.
- Webpage extraction.
- Research Brief generation.
- Four content writers.
- Structured outputs.
- Basic QC.
- Content review and editing.
- Dashboard.
- Docker Compose.

## 7.2. Initial Search and Research Provider

Use DuckDuckGo for initial discovery and deep research.

Implement a provider abstraction to support future providers.

Do not introduce multiple social-media integrations in the first implementation.

## 7.3. Explicitly Deferred Features

Do not implement the following in the initial MVP:

- Instagram scraping.
- BoxAPI integration.
- YouTube transcript extraction.
- YouTube Data API.
- Speech-to-text.
- Reddit API.
- RSS ingestion.
- Automated social media publishing.
- Image generation.
- Image generation API integration.
- Advanced trend prediction.
- Vector database.
- Advanced semantic memory.
- Multi-agent orchestration framework.
- Microservices.

These features may be added in later phases.

Keep the architecture extensible without implementing them prematurely.

---

# 8. Initial Seed Data

The following information must be represented as database seed data.

Do not hardcode business data in service logic.

## 8.1. Categories

Initial categories:

- AI
- Academic

Categories must be extensible.

## 8.2. AI Keywords

Seed these 31 keywords:

1. AI Agent
2. Agentic AI
3. Agentic Workflow
4. Multi-Agent System
5. MCP (Model Context Protocol)
6. Browser Agent / Computer Use
7. Voice AI Agent
8. Artificial Intelligence
9. Machine Learning
10. Data Science
11. RAG
12. Prompt Engineering
13. Fine-tuning
14. Open-source LLM
15. Claude AI
16. AI Tools
17. Claude Code
18. Vibe Coding
19. AI for Business
20. AI Customer Support Agent
21. AI Sales Agent
22. AI Productivity
23. AI at Work
24. AI for Content Creation
25. AI for Marketing
26. AI for Data Analysis
27. AI Startups
28. AI for Beginners
29. AI Roadmap
30. AI Skills
31. AI Engineer Career

## 8.3. Academic Keywords

Seed these 27 keywords:

1. Study Techniques
2. How to Study Effectively
3. Mind Mapping
4. Learning How to Learn
5. Focus / Concentration
6. Deep Work
7. Time Management for Students
8. Study Routine
9. Study Motivation
10. Habit Building
11. Discipline vs Motivation
12. Growth Mindset
13. Exam Preparation
14. Exam Strategy
15. Practice Tests
16. Study Plan
17. AI for Studying
18. کنکور ارشد
19. برنامه‌ریزی کنکور ارشد
20. منابع کنکور ارشد
21. آزمون آزمایشی
22. انتخاب رشته ارشد
23. روش مطالعه
24. تست‌زنی
25. جمع‌بندی کنکور
26. تمرکز در مطالعه
27. مطالعه هم‌زمان با کار

Important:

Persian Academic keywords are initially intended for Persian YouTube discovery.

Do not assume they should automatically be used in every discovery source.

The keyword system must support language and source-specific configuration.

## 8.4. Course Catalog

Initial course data:

### Computer Department

1. ساختمان داده
2. طراحی الگوریتم
3. مدار منطقی
4. معماری کامپیوتر
5. مبانی کامپیوتر و برنامه‌سازی
6. نظریه زبان‌ها و ماشین‌ها
7. هوش مصنوعی
8. سیستم‌عامل
9. ریاضیات گسسته
10. آمار و احتمالات مهندسی
11. جبر خطی
12. زبان عمومی

### MBA Department

1. زبان انگلیسی
2. استعداد تحصیلی (جیمت)
3. ریاضی عمومی

### AI Department

1. ایجنت‌های هوش مصنوعی
2. هوش مصنوعی در مارکتینگ

Each course may contain:

- Course name.
- Department.
- Description.
- Real URL, if provided.
- Related keywords.
- Active status.
- Course type.

Computer and MBA courses may have:

- درس.
- نکته و تست.

AI courses may have the same course-type structure when applicable.

Do not invent URLs.

Course catalog data should be editable through database seed/configuration and eventually through the management interface.

---

# 9. Technical Stack

## 9.1. Backend

- Python 3.12+
- FastAPI
- Pydantic
- SQLAlchemy 2.x
- Alembic

## 9.2. Frontend

- Next.js
- React
- TypeScript
- App Router

## 9.3. Database

- PostgreSQL

Use relational database design.

Use JSONB only for flexible metadata and structured model outputs where justified.

## 9.4. Search

- DuckDuckGo adapter.

Keep search logic behind an interface.

## 9.5. Extraction

- Trafilatura.
- BeautifulSoup fallback.

## 9.6. LLM

Use a provider-independent LLM integration layer.

Do not bind business logic to one model vendor.

Support:

- Model configuration.
- Prompt versioning.
- Structured output.
- Usage tracking.
- Error handling.
- Retry policies.

## 9.7. Containerization

- Docker.
- Docker Compose.

## 9.8. Background Execution

Start with a simple persisted background execution mechanism.

Do not introduce Celery and Redis unless the existing workload or reliability requirements justify them.

Design the execution layer so that a proper task queue can replace it later.

## 9.9. Testing

- Pytest.
- HTTPX.
- Playwright for critical frontend workflows.

---

# 10. Suggested Backend Modules

Use Modular Monolith architecture.

Suggested business modules:

- categories
- keywords
- courses
- discovery
- topics
- approvals
- selections
- research
- content
- writers
- quality
- workflows

Suggested infrastructure modules:

- database
- search providers
- extraction providers
- LLM providers
- configuration
- logging
- task execution

Do not create unnecessary modules or abstractions.

Keep business rules independent of external provider implementations.

---

# 11. Database Model

Suggested logical entities:

## Category

- id
- name
- slug
- description
- is_active
- created_at
- updated_at

## Keyword

- id
- category_id
- keyword
- language
- is_active
- created_at
- updated_at

## DiscoveryCycle

- id
- status
- target_ai_count
- target_academic_count
- started_at
- completed_at
- created_at

## Topic

- id
- discovery_cycle_id
- category_id
- title
- normalized_title
- original_keyword_id
- description
- source_metadata
- scores
- recommendation_reason
- long_form_suitability
- status
- created_at
- updated_at

## TopicSource

- id
- topic_id
- url
- title
- snippet
- provider
- metadata
- created_at

## TopicApproval

- id
- topic_id
- decision
- reviewer_id
- review_note
- reviewed_at

## ContentSelection

Represents editorial selections.

Suggested fields:

- id
- topic_id
- discovery_cycle_id
- selection_type
- category_id
- selected_at

Supported selection types:

- reels
- long_form

Telegram does not require a separate editorial selection because every approved topic receives Telegram content.

Long-form selection is shared by Blog and YouTube.

Enforce uniqueness per topic, cycle, and selection type.

## ResearchRun

- id
- topic_id
- status
- started_at
- completed_at
- error_message
- created_at

## ResearchSource

- id
- research_run_id
- url
- title
- snippet
- extracted_text
- extraction_status
- metadata
- created_at

## ResearchBrief

- id
- topic_id
- research_run_id
- version
- summary
- key_facts
- claims
- examples
- audience_questions
- content_angle
- course_reference
- sources
- structured_data
- created_at
- updated_at

## ContentPackage

Represents one approved topic's content package.

- id
- topic_id
- research_brief_id
- status
- created_at
- updated_at

Each approved topic has one logical ContentPackage.

## ContentItem

Represents an individual channel output.

- id
- content_package_id
- topic_id
- channel
- status
- title
- body
- structured_output
- prompt_version
- generation_model
- token_usage
- created_at
- updated_at

Supported channels:

- telegram
- instagram_reels
- blog
- youtube

## Course

- id
- department
- title
- description
- url
- course_type
- is_active
- created_at
- updated_at

## WorkflowRun

- id
- workflow_type
- status
- progress
- started_at
- completed_at
- error_message
- metadata

## PromptTemplate

- id
- name
- channel
- category
- version
- template
- is_active
- created_at

The final ERD must be documented before implementing the full production workflow.

---

# 12. Workflow States

Use explicit workflow states.

## DiscoveryCycle

- pending
- running
- completed
- partial
- failed

## Topic

- discovered
- processed
- scored
- pending_approval
- approved
- rejected
- needs_review

## ResearchRun

- pending
- running
- completed
- partial
- failed

## ContentItem

- pending
- generating
- generated
- quality_check
- review
- approved
- rejected
- failed

Do not use loosely related boolean fields to represent workflow progression.

State transitions must be validated in application services.

---

# 13. API Requirements

The backend must expose versioned REST endpoints.

Use `/api/v1` as the API prefix.

Required endpoint groups:

## Categories

- List categories.
- Retrieve category.
- Update category configuration.

## Keywords

- List keywords.
- Create keyword.
- Update keyword.
- Activate/deactivate keyword.
- Filter by category.

## Discovery

- Start discovery cycle.
- Retrieve discovery cycle.
- Retrieve discovery progress.
- List discovered topics.
- Retrieve topic details.

## Topic Approval

- Submit approval decisions.
- Validate category counts.
- Approve selected topics.
- Reject topics.
- Retrieve approval status.

## Selections

- Retrieve Reels selection.
- Update Reels selection.
- Validate Reels selection.
- Submit Reels selection.
- Retrieve Long-form selection.
- Update Long-form selection.
- Validate Long-form selection.
- Submit Long-form selection.

Do not create separate Long-form selections for Blog and YouTube.

## Research

- Start research.
- Retrieve research status.
- List research sources.
- Retrieve Research Brief.
- Retrieve source details.

## Content

- Start content generation.
- Retrieve generation status.
- List Content Packages.
- List Content Items.
- Retrieve individual content.
- Edit content.
- Submit content review.
- Approve/reject content.
- Export content.

## Dashboard

- Retrieve cycle summary.
- Retrieve topic counts.
- Retrieve selection counts.
- Retrieve generation progress.
- Retrieve QC results.

---

# 14. Frontend Requirements

The frontend should provide the following screens:

1. Dashboard.
2. Keyword Management.
3. Category Management.
4. Discovery Cycles.
5. Topic Discovery.
6. Topic Details.
7. Topic Approval.
8. Reels Selection.
9. Long-form Selection.
10. Research Brief.
11. Content Packages.
12. Content Editor.
13. Quality Review.
14. Course Catalog.
15. Writer Configuration.

## 14.1. Dashboard

Display:

- Current content cycle.
- Discovery progress.
- 60 candidate target.
- Approval progress.
- Reels selection progress.
- Long-form selection progress.
- Research progress.
- Content generation progress.
- Number of generated outputs by channel.

## 14.2. Topic Approval

Display AI and Academic topics separately.

Show:

- Selected count.
- Required count.
- Scoring details.
- Recommendation reason.
- Source links.
- Long-form suitability.

The approval action must validate 15 AI + 15 Academic.

## 14.3. Reels Selection

Display 30 approved topics.

Allow selection of:

- 7 AI.
- 7 Academic.

Show selection progress and prevent invalid submission.

## 14.4. Long-form Selection

Display the same 30 approved topics.

Allow selection of:

- 7 AI.
- 7 Academic.

Explain that selected topics generate both Blog and YouTube content.

## 14.5. Content Review

Display content grouped by:

- Content cycle.
- Category.
- Channel.
- Topic.
- Status.

Allow editing, review, approval, rejection, and export.

---

# 15. Reliability and Security

## 15.1. SSRF Protection

The webpage retrieval system must:

- Accept HTTP and HTTPS only.
- Reject localhost.
- Reject loopback IPs.
- Reject private networks.
- Reject link-local addresses.
- Validate resolved IP addresses.
- Revalidate redirects.
- Prevent access to internal services.
- Set connection and read timeouts.
- Limit response size.
- Validate content type.

## 15.2. External Services

Handle:

- Timeouts.
- Rate limits.
- Invalid responses.
- Provider failures.
- Extraction failures.
- LLM failures.
- Partial workflow failures.

Persist task state.

Never lose already collected research data because one source fails.

## 15.3. Idempotency

Re-running a workflow must not accidentally create duplicate topics, selections, or content items.

Use suitable uniqueness constraints and execution identifiers.

## 15.4. Traceability

Every generated content item must be traceable to:

- Its topic.
- Its Content Package.
- Its Research Brief version.
- Its sources.
- Its writer.
- Its prompt version.
- Its model configuration.

## 15.5. AI Usage Tracking

Record, when available:

- Model.
- Provider.
- Input tokens.
- Output tokens.
- Request duration.
- Estimated cost.
- Workflow ID.

Never expose provider secrets.

## 15.6. Hardening Guarantees (Phase 10)

The content pipeline treats all external and editor-supplied text as **data, never instructions**:

- Writer system prompts are assembled from fixed prompt files only; research
  briefs, fetched web text and editor fields are never interpolated into them.
  A regression suite proves a poisoned brief produces a byte-identical system
  prompt.
- Source text travels to the LLM only inside delimited data sections of the
  user prompt (`SUMMARY:`, `KEY FACTS:`, `SOURCES:`, …). Prompt templates use
  `string.Template.safe_substitute`, so `$`-placeholders inside source values
  are inserted literally and can never re-expand template variables.
- Every outbound fetch path — including the admin-configured image-provider
  connectivity probe — passes through the SSRF validator (scheme, credentials,
  ports, private/reserved/link-local addresses, DNS resolution). A blocked
  URL never triggers a network call, and probes never follow redirects.
- Asset uploads are accepted only for allow-listed image content types whose
  bytes match the declared format's magic prefix; SVG and HTML cannot enter
  the asset library, honestly declared or disguised as PNG.
- Provider secrets live only in named environment variables. API responses
  carry the variable name and a `key_configured` boolean — never a value;
  regression scans cover every admin and observability endpoint.
- The interface meets WCAG 2.2 AA contrast in light and dark themes; status
  changes use live regions (`role="status"`, `role="alert"`), progress uses
  `role="progressbar"` with value attributes, and data tables declare column
  header scope.

---

# 16. Testing Requirements

## Unit Tests

Test:

- Discovery candidate normalization.
- Scoring.
- Approval validation.
- 15/15 approval rules.
- Reels 7/7 selection.
- Long-form 7/7 selection.
- Shared Blog/YouTube selection.
- Telegram assignment to all approved topics.
- Research Brief validation.
- Writer output schemas.
- QC validation.
- Workflow state transitions.

## Integration Tests

Test:

- PostgreSQL persistence.
- Alembic migrations.
- Search adapter using mocks.
- Extraction adapter using fixtures.
- LLM provider using mocks.
- API contracts.
- Content generation persistence.
- Workflow retry behavior.

## End-to-End Tests

Test a complete cycle:

1. Create a discovery cycle.
2. Discover 60 candidates.
3. Approve 30 topics.
4. Select 14 Reels topics.
5. Select 14 Long-form topics.
6. Generate 30 Telegram posts.
7. Generate 14 Reels scripts.
8. Generate 14 Blog articles.
9. Generate 14 YouTube scripts.
10. Review and approve content.

The expected result is exactly 72 content items.

External services must be mocked in ordinary automated tests.

---

# 17. Repository Structure

Suggested structure:

```text
cafetadris/
│
├── docs/
│   ├── SPEC.md
│   └── AGENTS.md
│
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   └── v1/
│   │   ├── core/
│   │   ├── domain/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── repositories/
│   │   ├── services/
│   │   ├── providers/
│   │   │   ├── search/
│   │   │   ├── extraction/
│   │   │   └── llm/
│   │   ├── modules/
│   │   │   ├── categories/
│   │   │   ├── keywords/
│   │   │   ├── courses/
│   │   │   ├── discovery/
│   │   │   ├── topics/
│   │   │   ├── approvals/
│   │   │   ├── selections/
│   │   │   ├── research/
│   │   │   ├── content/
│   │   │   └── quality/
│   │   ├── writers/
│   │   │   ├── base/
│   │   │   ├── telegram/
│   │   │   ├── reels/
│   │   │   ├── blog/
│   │   │   └── youtube/
│   │   └── main.py
│   │
│   ├── migrations/
│   ├── tests/
│   ├── pyproject.toml
│   └── Dockerfile
│
├── frontend/
│   ├── src/
│   │   ├── app/
│   │   ├── components/
│   │   ├── features/
│   │   ├── hooks/
│   │   ├── lib/
│   │   └── types/
│   ├── package.json
│   └── Dockerfile
│
├── docker-compose.yml
├── .env.example
├── .gitignore
└── README.md
```

Adapt this structure to the actual repository when appropriate.

Do not create empty abstractions or unnecessary folders.

---

# 18. Implementation Milestones

## Milestone 1 — Project Foundation

- Repository inspection.
- Docker Compose.
- PostgreSQL.
- FastAPI.
- Next.js.
- SQLAlchemy.
- Alembic.
- Environment configuration.
- Health checks.
- Basic automated tests.

## Milestone 2 — Initial Data

- Category models.
- Keyword models.
- Course models.
- Seed data.
- Management APIs.
- Basic management UI.

## Milestone 3 — Discovery Engine

- DuckDuckGo provider.
- Keyword-driven search.
- Candidate normalization.
- Topic persistence.
- Discovery cycle management.
- Discovery UI.

## Milestone 4 — Scoring and Approval

- Scoring service.
- Recommendation explanations.
- Human approval.
- 15/15 validation.
- Approval dashboard.

## Milestone 5 — Editorial Selection

- Reels selection.
- Long-form selection.
- 7/7 validations.
- Independent selection records.
- Selection dashboard.

## Milestone 6 — Research Engine

- Search for approved topics.
- Safe webpage fetching.
- Trafilatura extraction.
- BeautifulSoup fallback.
- Research Brief construction.
- Source persistence.

## Milestone 7 — Content Production

- LLM provider abstraction.
- Shared writer interface.
- Telegram Writer.
- Reels Writer.
- Blog Writer.
- YouTube Writer.
- Output validation.
- Generation persistence.

## Milestone 8 — Quality Control and Review

- Guideline validation.
- Template validation.
- Research fidelity checks.
- Duplicate checks.
- Human content review.
- Content editing and export.

## Milestone 9 — Final Verification

- Full workflow test.
- Docker verification.
- Database migration verification.
- Reliability tests.
- Documentation.
- Production-readiness review.

---

# 19. Out of Scope

The following are not part of the initial MVP:

- Social media scraping.
- BoxAPI integration.
- YouTube transcripts.
- Speech-to-text.
- Reddit ingestion.
- RSS ingestion.
- Image generation.
- Automated publishing.
- Advanced semantic memory.
- Vector database.
- Multi-agent frameworks.
- Microservices.
- Advanced analytics.
- Automated weekly scheduling.

These may be implemented later through dedicated modules and provider interfaces.

---

# 20. Definition of Done

The MVP is complete when:

1. PostgreSQL contains the initial categories, keywords, and courses.
2. The system can discover 60 candidates.
3. Discovery targets 30 AI and 30 Academic candidates.
4. Humans can approve exactly 15 AI and 15 Academic topics.
5. Humans can independently select 14 Reels topics using 7/7 distribution.
6. Humans can select 14 Long-form topics using 7/7 distribution.
7. Blog and YouTube use exactly the same Long-form selection.
8. All 30 approved topics receive Telegram content.
9. Four independent writers produce Persian content.
10. A reusable Research Brief supports multiple writers.
11. Generated content passes structural and quality validation.
12. Humans can review and edit generated content.
13. All content is persisted and traceable.
14. Automated tests cover critical business rules.
15. The complete application runs through Docker Compose.
16. A full cycle produces exactly 72 content items.

---

# 21. Final Product Principle

Build a reliable content intelligence and production platform.

Do not turn the MVP into a complicated multi-agent research framework.

The core workflow is:

**Discover → Score → Approve → Select → Research → Generate → Quality Check → Review → Export**

The 30 approved topics are the foundation of the weekly content cycle.

The 14 Long-form topics are a shared selection for Blog and YouTube.

The 14 Reels topics are selected independently.

All 30 approved topics receive Telegram content.

The final weekly deliverable is exactly 72 content items.
