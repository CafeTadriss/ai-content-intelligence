"""Idempotent seeding of initial categories, keywords, courses, prompts and users."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models.catalog import Category, Course, Keyword
from app.models.intelligence import User
from app.models.sources import CategoryDiscoverySetting
from app.repositories.catalog import CategoryRepository, CourseRepository, KeywordRepository
from app.repositories.sources import DiscoverySettingRepository
from app.seed.data import (
    ACADEMIC_KEYWORD_SEEDS,
    AI_KEYWORD_SEEDS,
    CATEGORY_SEEDS,
    COURSE_SEEDS,
    DISCOVERY_DEFAULTS,
    DISCOVERY_SOURCE_DEFAULTS,
)

logger = logging.getLogger(__name__)


@dataclass
class SeedStats:
    categories_created: int = 0
    keywords_created: int = 0
    courses_created: int = 0
    discovery_settings_created: int = 0
    prompt_templates_created: int = 0
    prompt_templates_updated: int = 0
    details: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict[str, object]:
        return {
            "categories_created": self.categories_created,
            "keywords_created": self.keywords_created,
            "courses_created": self.courses_created,
            "discovery_settings_created": self.discovery_settings_created,
            "prompt_templates_created": self.prompt_templates_created,
            "prompt_templates_updated": self.prompt_templates_updated,
            "details": self.details,
        }


def seed_catalog(db: Session) -> SeedStats:
    stats = SeedStats()
    categories = CategoryRepository(db)
    keywords = KeywordRepository(db)
    courses = CourseRepository(db)

    category_by_slug: dict[str, Category] = {}
    for category_seed in CATEGORY_SEEDS:
        category = categories.get_by_slug(category_seed["slug"])
        if category is None:
            category = Category(
                name=category_seed["name"],
                slug=category_seed["slug"],
                description=category_seed["description"],
                content_profile=category_seed["content_profile"],
                is_active=True,
            )
            categories.add(category)
            stats.categories_created += 1
        category_by_slug[category.slug] = category

    db.flush()

    discovery_settings = DiscoverySettingRepository(db)
    for category in category_by_slug.values():
        if discovery_settings.get_by_category(category.id) is None:
            discovery_settings.add(
                CategoryDiscoverySetting(
                    category_id=category.id,
                    enabled=True,
                    languages=list(DISCOVERY_DEFAULTS["languages"]),  # type: ignore[arg-type]
                    sources={key: dict(value) for key, value in DISCOVERY_SOURCE_DEFAULTS.items()},
                    domains=[],
                    schedule_frequency=str(DISCOVERY_DEFAULTS["schedule_frequency"]),
                    schedule_interval_hours=int(DISCOVERY_DEFAULTS["schedule_interval_hours"]),  # type: ignore[arg-type]
                    max_results=int(DISCOVERY_DEFAULTS["max_results"]),  # type: ignore[arg-type]
                    lookback_days=int(DISCOVERY_DEFAULTS["lookback_days"]),  # type: ignore[arg-type]
                )
            )
            stats.discovery_settings_created += 1

    keyword_sets = (
        ("ai", AI_KEYWORD_SEEDS),
        ("academic", ACADEMIC_KEYWORD_SEEDS),
    )
    for category_slug, keyword_seeds in keyword_sets:
        category = category_by_slug[category_slug]
        for keyword_seed in keyword_seeds:
            existing = keywords.find(
                category_id=category.id,
                keyword=keyword_seed["keyword"],
                language=keyword_seed["language"],
                target_source=keyword_seed["target_source"],
            )
            if existing is None:
                keywords.add(
                    Keyword(
                        category_id=category.id,
                        keyword=keyword_seed["keyword"],
                        language=keyword_seed["language"],
                        target_source=keyword_seed["target_source"],
                        is_active=True,
                    )
                )
                stats.keywords_created += 1

    for course_seed in COURSE_SEEDS:
        existing_course = courses.find(
            department=course_seed["department"],
            title=course_seed["title"],
            course_type=course_seed["course_type"],
        )
        if existing_course is None:
            category = category_by_slug.get(course_seed["category_slug"] or "")
            courses.add(
                Course(
                    department=course_seed["department"],
                    title=course_seed["title"],
                    course_type=course_seed["course_type"],
                    category_id=category.id if category else None,
                    related_keywords=course_seed["related_keywords"],
                    is_active=True,
                    url=None,  # Never invent course URLs.
                )
            )
            stats.courses_created += 1

    db.commit()

    stats.details = {
        "categories_total": int(db.scalar(select(func.count()).select_from(Category)) or 0),
        "keywords_total": int(db.scalar(select(func.count()).select_from(Keyword)) or 0),
        "courses_total": int(db.scalar(select(func.count()).select_from(Course)) or 0),
    }
    return stats


def seed_default_admin(db: Session) -> dict[str, object]:
    """Create the documented bootstrap super-admin account (idempotent).

    The product mandate requires an initial super-admin that can sign in
    immediately, so this account is created with ``username=admin`` /
    ``password=admin`` unless overridden by:

    * ``AUTH_DEFAULT_ADMIN_USERNAME`` (default ``admin``)
    * ``AUTH_DEFAULT_ADMIN_PASSWORD`` (default ``admin``)

    It is created only when no account with that username exists; existing
    accounts are never modified. The password policy is intentionally bypassed
    for this single documented bootstrap credential (the env override can point
    to a strong secret). Operators should change it after first deployment —
    the super admin can reset any credential from the user-management screen.
    """
    import os

    from app.core.config import get_settings
    from app.models.enums import UserRole
    from app.services.auth import AuthService, hash_password, normalize_username

    settings = get_settings()
    username = normalize_username(
        os.environ.get("AUTH_DEFAULT_ADMIN_USERNAME") or settings.auth_default_admin_username
    )
    password = os.environ.get("AUTH_DEFAULT_ADMIN_PASSWORD") or settings.auth_default_admin_password.get_secret_value()
    if not username:
        return {"seed_default_admin": "skipped"}

    service = AuthService(db)
    existing = service.get_by_username(username)
    if existing is not None:
        return {"seed_default_admin": "exists", "username": existing.username}

    user = User(
        username=username,
        email=None,
        password_hash=hash_password(password),
        full_name="مدیر ارشد سیستم",
        role=UserRole.ADMIN.value,
        is_active=True,
        must_change_password=False,
    )
    db.add(user)
    db.flush()
    service.audit.add(
        event_type="user_registered",
        entity_type="user",
        entity_id=user.id,
        actor="seed",
        details={"username": username, "role": UserRole.ADMIN.value, "bootstrap": True},
    )
    db.commit()
    return {"seed_default_admin": "created", "username": username}


def seed_initial_users(db: Session) -> dict[str, object]:
    """Seed the optional initial accounts from the environment.

    Requires ``AUTH_SEED_INITIAL_USERS=true`` and the matching env pairs. Each
    pair accepts ``*_USERNAME`` (preferred) or ``*_EMAIL`` (derived username):

    * ``AUTH_BOOTSTRAP_ADMIN_USERNAME`` / ``AUTH_BOOTSTRAP_ADMIN_PASSWORD``
      → super admin (role ``admin``, unrestricted).
    * ``AUTH_SEED_AI_MANAGER_USERNAME`` / ``AUTH_SEED_AI_MANAGER_PASSWORD``
      → editor scoped to the ``ai`` category.
    * ``AUTH_SEED_ACADEMIC_MANAGER_USERNAME`` / ``AUTH_SEED_ACADEMIC_MANAGER_PASSWORD``
      → editor scoped to the ``academic`` category.

    Idempotent: existing usernames are never modified. Missing pairs are skipped
    with a log line; nothing is invented.
    """
    import os

    from app.models.enums import UserRole
    from app.services.auth import AuthService

    enabled = os.environ.get("AUTH_SEED_INITIAL_USERS", "").strip().lower() in {"1", "true", "yes"}
    if not enabled:
        return {"seed_initial_users": "skipped"}

    def _pair(prefix: str) -> tuple[str, str] | None:
        identity = (os.environ.get(f"{prefix}_USERNAME") or "").strip()
        email = (os.environ.get(f"{prefix}_EMAIL") or "").strip()
        identity = identity or email
        password_var = f"{prefix}_PASSWORD"
        password = os.environ.get(password_var) or ""
        if not identity or not password:
            logger.info("initial_user_seed_missing_env", extra={"extra_fields": {"prefix": prefix}})
            return None
        return identity, password

    created: list[str] = []
    skipped: list[str] = []
    service = AuthService(db)

    category_by_slug = {slug: db.scalar(select(Category).where(Category.slug == slug)) for slug in ("ai", "academic")}

    accounts: list[tuple[str, str, str, list[uuid.UUID], str]] = []
    admin = _pair("AUTH_BOOTSTRAP_ADMIN")
    if admin is not None:
        accounts.append((*admin, UserRole.ADMIN.value, [], "مدیر ارشد سیستم"))
    ai_manager = _pair("AUTH_SEED_AI_MANAGER")
    if ai_manager is not None and category_by_slug.get("ai") is not None:
        accounts.append((*ai_manager, UserRole.EDITOR.value, [category_by_slug["ai"].id], "مسئول دسته هوش مصنوعی"))
    academic_manager = _pair("AUTH_SEED_ACADEMIC_MANAGER")
    if academic_manager is not None and category_by_slug.get("academic") is not None:
        accounts.append(
            (
                *academic_manager,
                UserRole.EDITOR.value,
                [category_by_slug["academic"].id],
                "مسئول دسته آکادمیک",
            )
        )

    for identity, password, role, category_ids, full_name in accounts:
        username = identity.split("@", 1)[0] if "@" in identity else identity
        if service.get_by_username(username) is not None:
            skipped.append(username)
            continue
        service.register(
            username=username,
            email=identity if "@" in identity else None,
            password=password,
            role=role,
            full_name=full_name,
            actor="seed",
            category_ids=category_ids,
            must_change_password=False,
        )
        created.append(username)

    return {"seed_initial_users": "ok", "created": created, "skipped_existing": skipped}


def seed_all(db: Session) -> SeedStats:
    stats = seed_catalog(db)

    # Prompt registry mirrors the versioned prompt files. Imported lazily so the
    # catalog can be seeded even before the writer package is present.
    try:
        from app.seed.prompts import seed_prompt_templates
    except ImportError:  # pragma: no cover - defensive during partial deployments
        logger.warning("prompt_seed_module_unavailable")
    else:
        prompt_stats = seed_prompt_templates(db)
        stats.prompt_templates_created = prompt_stats.created
        stats.prompt_templates_updated = prompt_stats.updated
        stats.details["prompt_templates_total"] = prompt_stats.total

    users_stats = seed_initial_users(db)
    stats.details.update({key: str(value) for key, value in users_stats.items()})

    default_admin = seed_default_admin(db)
    stats.details.update({key: str(value) for key, value in default_admin.items()})

    return stats


def run_seed() -> SeedStats:
    with SessionLocal() as db:
        return seed_all(db)


__all__ = ["SeedStats", "run_seed", "seed_all", "seed_catalog", "seed_default_admin", "seed_initial_users"]
