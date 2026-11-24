"""Initial CaféTadris seed data.

This module contains business data only; service functions never hardcode
keywords or courses. All values come from SPEC.md section 8.
"""

from __future__ import annotations

from typing import TypedDict


class CategorySeed(TypedDict):
    name: str
    slug: str
    description: str
    content_profile: str


class KeywordSeed(TypedDict):
    keyword: str
    language: str
    target_source: str


class CourseSeed(TypedDict):
    department: str
    title: str
    course_type: str
    category_slug: str | None
    related_keywords: list[str]


DISCOVERY_SOURCE_DEFAULTS: dict[str, dict[str, bool]] = {
    "youtube_latest": {"enabled": True},
    "youtube_popular": {"enabled": True},
    "web_search": {"enabled": True},
    "rss": {"enabled": True},
}

DISCOVERY_DEFAULTS: dict[str, object] = {
    "languages": ["fa", "en"],
    "schedule_frequency": "weekly",
    "schedule_interval_hours": 168,
    "max_results": 20,
    "lookback_days": 30,
}


CATEGORY_SEEDS: list[CategorySeed] = [
    {
        "name": "AI",
        "slug": "ai",
        "description": "Artificial intelligence, agents, tools and applied AI for professionals.",
        "content_profile": "ai",
    },
    {
        "name": "Academic",
        "slug": "academic",
        "description": "Study skills, exam preparation and graduate entrance guidance.",
        "content_profile": "academic",
    },
]

# SPEC 8.2 — 31 AI keywords.
AI_KEYWORDS: list[str] = [
    "AI Agent",
    "Agentic AI",
    "Agentic Workflow",
    "Multi-Agent System",
    "MCP (Model Context Protocol)",
    "Browser Agent / Computer Use",
    "Voice AI Agent",
    "Artificial Intelligence",
    "Machine Learning",
    "Data Science",
    "RAG",
    "Prompt Engineering",
    "Fine-tuning",
    "Open-source LLM",
    "Claude AI",
    "AI Tools",
    "Claude Code",
    "Vibe Coding",
    "AI for Business",
    "AI Customer Support Agent",
    "AI Sales Agent",
    "AI Productivity",
    "AI at Work",
    "AI for Content Creation",
    "AI for Marketing",
    "AI for Data Analysis",
    "AI Startups",
    "AI for Beginners",
    "AI Roadmap",
    "AI Skills",
    "AI Engineer Career",
]

# SPEC 8.3 — 27 Academic keywords. The final ten are Persian and are initially
# intended for Persian YouTube discovery, not for every search source.
ACADEMIC_EN_KEYWORDS: list[str] = [
    "Study Techniques",
    "How to Study Effectively",
    "Mind Mapping",
    "Learning How to Learn",
    "Focus / Concentration",
    "Deep Work",
    "Time Management for Students",
    "Study Routine",
    "Study Motivation",
    "Habit Building",
    "Discipline vs Motivation",
    "Growth Mindset",
    "Exam Preparation",
    "Exam Strategy",
    "Practice Tests",
    "Study Plan",
    "AI for Studying",
]

ACADEMIC_FA_KEYWORDS: list[str] = [
    "کنکور ارشد",
    "برنامه‌ریزی کنکور ارشد",
    "منابع کنکور ارشد",
    "آزمون آزمایشی",
    "انتخاب رشته ارشد",
    "روش مطالعه",
    "تست‌زنی",
    "جمع‌بندی کنکور",
    "تمرکز در مطالعه",
    "مطالعه هم‌زمان با کار",
]

AI_KEYWORD_SEEDS: list[KeywordSeed] = [
    {"keyword": keyword, "language": "en", "target_source": "duckduckgo"} for keyword in AI_KEYWORDS
]

ACADEMIC_KEYWORD_SEEDS: list[KeywordSeed] = [
    {"keyword": keyword, "language": "en", "target_source": "duckduckgo"} for keyword in ACADEMIC_EN_KEYWORDS
] + [{"keyword": keyword, "language": "fa", "target_source": "youtube"} for keyword in ACADEMIC_FA_KEYWORDS]

_COMPUTER_COURSES: list[str] = [
    "ساختمان داده",
    "طراحی الگوریتم",
    "مدار منطقی",
    "معماری کامپیوتر",
    "مبانی کامپیوتر و برنامه‌سازی",
    "نظریه زبان‌ها و ماشین‌ها",
    "هوش مصنوعی",
    "سیستم‌عامل",
    "ریاضیات گسسته",
    "آمار و احتمالات مهندسی",
    "جبر خطی",
    "زبان عمومی",
]

_MBA_COURSES: list[str] = [
    "زبان انگلیسی",
    "استعداد تحصیلی (جیمت)",
    "ریاضی عمومی",
]

_AI_COURSES: list[str] = [
    "ایجنت‌های هوش مصنوعی",
    "هوش مصنوعی در مارکتینگ",
]

COURSE_SEEDS: list[CourseSeed] = [
    *[
        {
            "department": "Computer Department",
            "title": title,
            "course_type": "lesson",
            "category_slug": "academic",
            "related_keywords": (["Artificial Intelligence", "Machine Learning"] if title == "هوش مصنوعی" else []),
        }
        for title in _COMPUTER_COURSES
    ],
    *[
        {
            "department": "MBA Department",
            "title": title,
            "course_type": "lesson",
            "category_slug": "academic",
            "related_keywords": [],
        }
        for title in _MBA_COURSES
    ],
    *[
        {
            "department": "AI Department",
            "title": title,
            "course_type": "lesson",
            "category_slug": "ai",
            "related_keywords": (
                ["AI Agent", "Agentic AI", "AI for Marketing"]
                if title == "هوش مصنوعی در مارکتینگ"
                else ["AI Agent", "Agentic AI", "AI Skills"]
            ),
        }
        for title in _AI_COURSES
    ],
]
