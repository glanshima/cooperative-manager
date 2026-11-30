import uuid
from datetime import datetime

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from . import models
from .auth import decode_access_token
from .database import get_db
from .permissions_catalogue import PERMISSION_CODES

# tokenUrl is just for the OpenAPI docs UI; the actual login endpoint is
# POST /api/auth/login as defined in routers/auth.py
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


PASSWORD_SETUP_PATHS = {
    "/api/auth/me",
    "/api/auth/logout",
    "/api/auth/change-password",
}


def _credentials_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )


def _authenticate_request(
    request: Request,
    token: str,
    db: Session,
) -> models.User:
    payload = decode_access_token(token)
    if not payload:
        raise _credentials_error()

    user_id = payload.get("sub")
    jti = payload.get("jti")
    if not user_id:
        raise _credentials_error()

    user = db.query(models.User).filter(models.User.id == uuid.UUID(user_id)).first()
    if not user:
        raise _credentials_error()
    if user.role == models.UserRole.MEMBER and not jti:
        raise _credentials_error()

    if jti:
        session = db.query(models.AuthSession).filter(models.AuthSession.jti == jti).first()
        if session is not None and session.revoked_at is not None:
            raise _credentials_error()

    path = request.url.path.rstrip("/")
    if user.account_status == models.AccountStatus.PENDING:
        if path not in PASSWORD_SETUP_PATHS:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You must finish setting up your login before continuing.",
            )
    elif not user.is_active or user.account_status != models.AccountStatus.ACTIVE:
        raise _credentials_error()

    if user.must_change_password and path not in PASSWORD_SETUP_PATHS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must change your password before continuing.",
        )

    request.state.current_user = user
    return user


def get_current_user(
    request: Request,
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> models.User:
    if not token:
        raise _credentials_error()
    return _authenticate_request(request, token, db)


def get_optional_current_user(
    request: Request,
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> models.User | None:
    if not token:
        return None
    try:
        return _authenticate_request(request, token, db)
    except HTTPException:
        return None


def require_admin(current_user: models.User = Depends(get_current_user)) -> models.User:
    if current_user.role != models.UserRole.ADMIN:
        raise HTTPException(status_code=403, detail="Admin access required")
    return current_user


def require_member(current_user: models.User = Depends(get_current_user)) -> models.User:
    if current_user.role != models.UserRole.MEMBER:
        raise HTTPException(status_code=403, detail="Member access required")
    return current_user


def require_password_already_changed(
    current_user: models.User = Depends(get_current_user),
) -> models.User:
    """
    Use this on any route that shouldn't be reachable until a member has
    completed their forced first-login password reset. The login endpoint
    itself and the change-password endpoint are exempt, obviously.
    """
    if current_user.must_change_password:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You must change your password before continuing.",
        )
    return current_user


def user_has_permission(db: Session, user: models.User, code: str) -> bool:
    if user.role != models.UserRole.ADMIN:
        return False
    if user.is_super_admin:
        return True
    return (
        db.query(models.RolePermission)
        .join(models.Role, models.RolePermission.role_id == models.Role.id)
        .join(models.Permission, models.RolePermission.permission_id == models.Permission.id)
        .join(
            models.UserRoleAssignment,
            models.UserRoleAssignment.role_id == models.Role.id,
        )
        .filter(
            models.UserRoleAssignment.user_id == user.id,
            models.UserRoleAssignment.is_active.is_(True),
            models.Role.is_active.is_(True),
            models.Permission.code == code,
        )
        .first()
        is not None
    )


def user_permission_codes(db: Session, user: models.User) -> list[str]:
    """Every permission code the user effectively holds, for the client to
    filter navigation with. Mirrors user_has_permission exactly: super
    admins hold the whole catalogue, other admins only what their active
    role assignments grant, members hold nothing."""
    if user.role != models.UserRole.ADMIN:
        return []
    if user.is_super_admin:
        # The catalogue, not the permissions table: a deployment whose
        # catalogue gained codes that the seed script has not inserted yet
        # must not make a super admin look narrower than they are.
        return sorted(PERMISSION_CODES)
    rows = (
        db.query(models.Permission.code)
        .join(models.RolePermission, models.RolePermission.permission_id == models.Permission.id)
        .join(models.Role, models.RolePermission.role_id == models.Role.id)
        .join(
            models.UserRoleAssignment,
            models.UserRoleAssignment.role_id == models.Role.id,
        )
        .filter(
            models.UserRoleAssignment.user_id == user.id,
            models.UserRoleAssignment.is_active.is_(True),
            models.Role.is_active.is_(True),
        )
        .distinct()
        .all()
    )
    return sorted(code for (code,) in rows)


def require_any_permission(*codes: str):
    """
    Dependency factory: require_any_permission("a", "b") returns a
    dependency that 403s unless the current user holds at least one of
    the given permission codes (directly, via an active Office/Role
    assignment, or via is_super_admin).

    Added in the Phase 1 remediation pass (Section 3) specifically for
    endpoints that legitimately serve more than one distinct permission
    -- e.g. GET /api/permissions must be readable by someone who holds
    admin.role_manage (they need the catalogue to render the Roles UI's
    permission matrix) OR admin.permission_manage (the narrower
    catalogue-maintenance permission), without requiring both.
    """

    def _dependency(
        current_user: models.User = Depends(require_admin),
        db: Session = Depends(get_db),
    ) -> models.User:
        if not any(user_has_permission(db, current_user, code) for code in codes):
            raise HTTPException(
                status_code=403,
                detail=(
                    "You do not have any of the required permissions "
                    f"({', '.join(codes)}) for this action."
                ),
            )
        return current_user

    return _dependency


def require_permission(code: str):
    """
    Dependency factory: require_permission("loan.approve") returns a
    FastAPI dependency that 403s unless the current user is an admin-type
    account holding that permission (directly, via an active
    Office/Role/Permission assignment, or via is_super_admin).

    This is layered ON TOP OF the existing role == ADMIN gate rather than
    replacing it, per Phase 1 Section 4 (preserve existing functionality,
    extend rather than replace): every pre-existing admin-only endpoint
    keeps working for accounts migrated to is_super_admin=True (see
    migration notes), while newly created admin accounts must be
    explicitly granted the permission through the Office/Role model.
    """

    def _dependency(
        current_user: models.User = Depends(require_admin),
        db: Session = Depends(get_db),
    ) -> models.User:
        if not user_has_permission(db, current_user, code):
            raise HTTPException(
                status_code=403,
                detail=f"You do not have the '{code}' permission for this action.",
            )
        return current_user

    return _dependency


# Business modules controlled by the Settings module toggles. Auth,
# administration, audit and settings routes are deliberately NOT gated so
# a disabled module can always be re-enabled.
MODULE_FLAGS = {
    "members": ("members_module_enabled", "Members"),
    "loans": ("loans_module_enabled", "Loans"),
    "deductions": ("deductions_module_enabled", "Deductions"),
    "cashbook": ("cashbook_module_enabled", "Cashbook"),
    "dividends": ("dividends_module_enabled", "Dividends"),
}


def require_module_enabled(module: str):
    """
    Dependency factory: require_module_enabled("loans") returns a
    dependency that 403s while the Loans module is disabled in Settings,
    and allows the request when the module is enabled (or when no Settings
    row exists yet -- the flags for built modules default to True, the ones
    with no implementation behind them default to False).
    """
    try:
        column, label = MODULE_FLAGS[module]
    except KeyError:
        raise ValueError(f"Unknown module: {module!r}")

    def _dependency(db: Session = Depends(get_db)) -> None:
        settings = db.query(models.Settings).first()
        if settings is not None and not getattr(settings, column):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"The {label} module is disabled by an administrator.",
            )

    return _dependency
