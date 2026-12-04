"""In-app notification service.

The service resolves recipients from roles and category scope, then writes one
row per user. Emission is deliberately best-effort: notifications are an
observability convenience, never a precondition for a business transition.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.intelligence import User, UserCategory
from app.models.notifications import Notification

logger = logging.getLogger(__name__)

ADMIN_ROLE = "admin"


class NotificationService:
    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------- recipients

    def _recipient_ids(self, roles: Sequence[str], category_id: uuid.UUID | None) -> list[uuid.UUID]:
        stmt = (
            select(User.id)
            .outerjoin(UserCategory, UserCategory.user_id == User.id)
            .where(User.is_active.is_(True))
        )
        role_values = set(roles) | {ADMIN_ROLE}
        if category_id is not None:
            stmt = stmt.where(
                or_(
                    User.role == ADMIN_ROLE,
                    (User.role.in_(role_values) & (UserCategory.category_id == category_id)),
                )
            )
        else:
            stmt = stmt.where(User.role.in_(role_values))
        return [row[0] for row in self.db.execute(stmt.distinct()).all()]

    # ---------------------------------------------------------------- writing

    def notify_users(
        self,
        user_ids: Iterable[uuid.UUID],
        *,
        kind: str,
        title: str,
        body: str | None = None,
        link: str | None = None,
        category_id: uuid.UUID | None = None,
        cycle_id: uuid.UUID | None = None,
        dedupe_key: str | None = None,
        commit: bool = True,
    ) -> list[Notification]:
        unique_ids = list(dict.fromkeys(user_ids))
        if not unique_ids:
            return []
        existing: set[uuid.UUID] = set()
        if dedupe_key:
            existing = set(
                self.db.scalars(
                    select(Notification.user_id).where(
                        Notification.user_id.in_(unique_ids),
                        Notification.dedupe_key == dedupe_key,
                    )
                ).all()
            )
        created: list[Notification] = []
        for user_id in unique_ids:
            if user_id in existing:
                continue
            row = Notification(
                user_id=user_id,
                category_id=category_id,
                cycle_id=cycle_id,
                kind=kind[:48],
                title=title[:255],
                body=body,
                link=link,
                dedupe_key=dedupe_key,
            )
            self.db.add(row)
            created.append(row)
        if not created:
            return []
        try:
            if commit:
                self.db.commit()
            else:
                self.db.flush()
        except IntegrityError:
            # A concurrent emitter inserted the same dedupe key first; the
            # event is already represented, so this is a no-op.
            self.db.rollback()
            return []
        return created

    def notify_roles(
        self,
        roles: Sequence[str],
        *,
        kind: str,
        title: str,
        body: str | None = None,
        link: str | None = None,
        category_id: uuid.UUID | None = None,
        cycle_id: uuid.UUID | None = None,
        dedupe_key: str | None = None,
        commit: bool = True,
    ) -> list[Notification]:
        """Notify every active user with one of ``roles`` (admins included).

        When ``category_id`` is set, non-admin recipients must be explicitly
        scoped to that category. This keeps workspace separation intact in the
        notification feed as well as in the API.
        """

        return self.notify_users(
            self._recipient_ids(roles, category_id),
            kind=kind,
            title=title,
            body=body,
            link=link,
            category_id=category_id,
            cycle_id=cycle_id,
            dedupe_key=dedupe_key,
            commit=commit,
        )

    # ----------------------------------------------------------------- reads

    def list(
        self,
        user_id: uuid.UUID,
        *,
        unread_only: bool = False,
        limit: int = 30,
        offset: int = 0,
    ) -> tuple[list[Notification], int]:
        filters = [Notification.user_id == user_id]
        if unread_only:
            filters.append(Notification.read_at.is_(None))
        total = int(self.db.scalar(select(func.count()).select_from(Notification).where(*filters)) or 0)
        rows = list(
            self.db.scalars(
                select(Notification)
                .where(*filters)
                .order_by(Notification.created_at.desc())
                .limit(limit)
                .offset(offset)
            )
        )
        return rows, total

    def unread_count(self, user_id: uuid.UUID) -> int:
        return int(
            self.db.scalar(
                select(func.count())
                .select_from(Notification)
                .where(Notification.user_id == user_id, Notification.read_at.is_(None))
            )
            or 0
        )

    def mark_read(self, user_id: uuid.UUID, notification_id: uuid.UUID) -> Notification | None:
        row = self.db.scalar(
            select(Notification).where(
                Notification.id == notification_id,
                Notification.user_id == user_id,
            )
        )
        if row is None:
            return None
        if row.read_at is None:
            row.read_at = datetime.now(UTC)
            self.db.commit()
        return row

    def mark_all_read(self, user_id: uuid.UUID) -> int:
        now = datetime.now(UTC)
        rows = list(
            self.db.scalars(
                select(Notification).where(
                    Notification.user_id == user_id,
                    Notification.read_at.is_(None),
                )
            )
        )
        for row in rows:
            row.read_at = now
        if rows:
            self.db.commit()
        return len(rows)


def emit_safely(callable_, *args, **kwargs) -> None:
    """Run a notification emitter without ever failing the caller.

    The business transaction is committed before notifications are emitted, so
    an emitter error only loses a convenience row — the transition stands.
    """

    try:
        callable_(*args, **kwargs)
    except Exception:  # pragma: no cover - defensive path
        logger.exception("notification_emit_failed")


__all__ = ["NotificationService", "emit_safely"]
