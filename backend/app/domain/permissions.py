"""Central permission catalogue and role→permission mapping.

The project has always enforced access in the backend (``api/deps.py`` role
guards plus category scoping). This module adds a *named permission* layer on
top so the frontend can render role-appropriate navigation and so new roles can
be introduced by editing one table instead of hunting for string literals.

Design notes
------------
* Permissions are plain strings (``"publishing.manage"``) grouped in an enum for
  discoverability. They are intentionally *not* persisted: the source of truth
  is this module, which keeps authorization deterministic and easy to test.
* The enforcement points remain the FastAPI dependencies. The frontend receives
  the resolved permission list from ``GET /auth/me`` and uses it only for
  progressive disclosure — never as the security boundary.
* Adding a role = add an entry to ``ROLE_PERMISSIONS``. Adding a capability =
  add a ``Permission`` member, grant it to roles, and guard the route with
  ``require_permission``.
"""

from __future__ import annotations

from enum import Enum


class Permission(str, Enum):
    # Navigation / read surfaces
    DASHBOARD_VIEW = "dashboard.view"
    CONTENT_VIEW = "content.view"
    PUBLISHING_VIEW = "publishing.view"
    SETTINGS_VIEW = "settings.view"

    # Editorial operations (category-scoped for editors)
    CONTENT_MANAGE = "content.manage"
    CONTENT_APPROVE = "content.approve"

    # Administrative operations
    PUBLISHING_MANAGE = "publishing.manage"
    CATEGORIES_MANAGE = "categories.manage"
    USERS_MANAGE = "users.manage"
    SETTINGS_MANAGE = "settings.manage"
    SYSTEM_VIEW = "system.view"
    AUDIT_VIEW = "audit.view"


# The single source of truth for the role matrix described in the product
# mandate. ``admin`` is intentionally exhaustive; other roles only receive what
# their workflow needs.
ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    "admin": frozenset(Permission),
    "editor": frozenset(
        {
            Permission.DASHBOARD_VIEW,
            Permission.CONTENT_VIEW,
            Permission.CONTENT_MANAGE,
            Permission.CONTENT_APPROVE,
            Permission.PUBLISHING_VIEW,
            Permission.SETTINGS_VIEW,
        }
    ),
    "reviewer": frozenset(
        {
            Permission.DASHBOARD_VIEW,
            Permission.CONTENT_VIEW,
            Permission.CONTENT_APPROVE,
            Permission.PUBLISHING_VIEW,
            Permission.SETTINGS_VIEW,
        }
    ),
    "viewer": frozenset(
        {
            Permission.DASHBOARD_VIEW,
            Permission.CONTENT_VIEW,
            Permission.PUBLISHING_VIEW,
        }
    ),
}


def permissions_for(role: str | None) -> list[str]:
    """Return the sorted permission strings granted to ``role``."""
    granted = ROLE_PERMISSIONS.get(role or "", frozenset())
    return sorted(permission.value for permission in granted)


def has_permission(role: str | None, permission: Permission | str) -> bool:
    """True when ``role`` is granted ``permission``.

    ``admin`` is always allowed even if the table above is edited by mistake;
    this mirrors ``require_roles`` where admin bypasses every role guard.
    """
    if role == "admin":
        return True
    value = permission.value if isinstance(permission, Permission) else permission
    return any(item.value == value for item in ROLE_PERMISSIONS.get(role or "", frozenset()))


__all__ = ["ROLE_PERMISSIONS", "Permission", "has_permission", "permissions_for"]
