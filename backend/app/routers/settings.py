import base64
import logging
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from .. import audit_service, blob_storage, cooperative_settings, models, schemas, validation
from ..database import get_db
from ..deps import (
    get_current_user,
    require_admin,
    require_permission,
    user_has_permission,
)

logger = logging.getLogger("mact.settings")

router = APIRouter(prefix="/api/settings", tags=["settings"])

LOGO_EXTENSIONS = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}

# Owned by branding.manage rather than admin.settings_manage: editing the
# cooperative's identity is a branding decision, not routine configuration.
BRANDING_FIELDS = {
    "cooperative_name",
    "cooperative_short_name",
    "cooperative_monogram",
    "portal_subtitle",
    "portal_identifier_label",
    "portal_announcement_enabled",
    "portal_announcement_title",
    "portal_announcement_body",
    "support_contact",
    "portal_primary_color",
    "portal_primary_hover_color",
    "portal_soft_bg_color",
    "portal_soft_border_color",
}


def _relative_luminance(color: str) -> float:
    channels = [int(color[index : index + 2], 16) / 255 for index in (1, 3, 5)]
    linear = [
        channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
        for channel in channels
    ]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast_ratio(first: str, second: str) -> float:
    lighter, darker = sorted(
        (_relative_luminance(first), _relative_luminance(second)), reverse=True
    )
    return (lighter + 0.05) / (darker + 0.05)


def _get_or_create_settings(db: Session) -> models.Settings:
    """Single-row table -- create the default row on first access if it
    doesn't exist yet, rather than requiring a separate seed step."""
    return cooperative_settings.get_or_create(db)


@router.get("", response_model=schemas.SettingsOut)
def get_settings(
    current_user: models.User = Depends(get_current_user), db: Session = Depends(get_db)
):
    """Any authenticated user can read settings -- members need to see
    the loan form fee before applying, for instance."""
    return _get_or_create_settings(db)


@router.put("", response_model=schemas.SettingsOut)
def update_settings(
    payload: schemas.SettingsUpdate,
    request: Request,
    current_user: models.User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    """Split by field: branding fields need branding.manage, everything
    else needs admin.settings_manage. Requiring both up front would force
    every branding editor to hold settings authority too, and checking
    only the payload's fields keeps a branding.manage holder from
    slipping a module toggle through the same request."""
    changes = payload.model_dump(exclude_unset=True)
    if set(changes) - BRANDING_FIELDS and not user_has_permission(
        db, current_user, "admin.settings_manage"
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have the 'admin.settings_manage' permission for this action.",
        )
    if BRANDING_FIELDS & changes.keys() and not user_has_permission(
        db, current_user, "branding.manage"
    ):
        raise HTTPException(
            status_code=403,
            detail="You do not have the 'branding.manage' permission for this action.",
        )

    settings = _get_or_create_settings(db)

    merged_announcement_enabled = changes.get(
        "portal_announcement_enabled", settings.portal_announcement_enabled
    )
    merged_announcement_title = changes.get(
        "portal_announcement_title", settings.portal_announcement_title
    )
    merged_announcement_body = changes.get(
        "portal_announcement_body", settings.portal_announcement_body
    )
    if merged_announcement_enabled and (
        not merged_announcement_title.strip() or not merged_announcement_body.strip()
    ):
        raise HTTPException(
            status_code=400,
            detail="Add an announcement title and message before displaying the notice.",
        )

    merged_portal_primary = changes.get("portal_primary_color", settings.portal_primary_color)
    merged_portal_hover = changes.get(
        "portal_primary_hover_color", settings.portal_primary_hover_color
    )
    merged_portal_soft = changes.get("portal_soft_bg_color", settings.portal_soft_bg_color)
    if _contrast_ratio(merged_portal_primary, "#ffffff") < 4.5:
        raise HTTPException(
            status_code=400,
            detail="The portal primary color must have at least 4.5:1 contrast with white.",
        )
    if _contrast_ratio(merged_portal_hover, "#ffffff") < 4.5:
        raise HTTPException(
            status_code=400,
            detail="The portal hover color must have at least 4.5:1 contrast with white.",
        )
    if _contrast_ratio(merged_portal_soft, "#42566e") < 4.5:
        raise HTTPException(
            status_code=400,
            detail="The portal soft background color must have at least 4.5:1 contrast with notice text.",
        )

    # The spread length only means something for spread_first_months, and is
    # required there. Checked against the MERGED state, because setting the
    # mode and the months in one request is the normal way to switch modes.
    merged_mode = changes.get("loan_interest_mode", settings.loan_interest_mode)
    merged_months = changes.get("loan_interest_spread_months", settings.loan_interest_spread_months)
    if merged_mode == models.InterestDeductionMode.SPREAD_FIRST_MONTHS:
        if not merged_months:
            raise HTTPException(
                status_code=400,
                detail="A spread period is required when interest is collected over the first months.",
            )
    elif merged_months is not None:
        raise HTTPException(
            status_code=400,
            detail="A spread period only applies when interest is collected over the first months.",
        )

    # Checked against the merged state for the same reason as the spread:
    # switching policy and its figure in one request is the normal path.
    merged_minimum = changes.get(
        "minimum_monthly_contribution", settings.minimum_monthly_contribution
    )
    merged_default = changes.get(
        "default_monthly_contribution", settings.default_monthly_contribution
    )
    if merged_default and merged_minimum and merged_default < merged_minimum:
        raise HTTPException(
            status_code=400,
            detail="The default monthly savings cannot be below the minimum.",
        )

    merged_grace_mode = changes.get("loan_default_grace_mode", settings.loan_default_grace_mode)
    merged_grace_days = changes.get("loan_default_grace_days", settings.loan_default_grace_days)
    if merged_grace_mode == models.LoanDefaultGraceMode.NEXT_PAYROLL and merged_grace_days:
        raise HTTPException(
            status_code=400,
            detail=(
                "A grace period in days only applies when the grace is counted in days. "
                "Clear it before switching to 'next payroll'."
            ),
        )

    # Dividend policy is checked as a merged whole for the same reason:
    # the split, the pool mode and its figure are normally set together.
    split = (
        Decimal(changes.get("dividend_reserve_pct", settings.dividend_reserve_pct))
        + Decimal(changes.get("dividend_honorarium_pct", settings.dividend_honorarium_pct))
        + Decimal(changes.get("dividend_payout_pct", settings.dividend_payout_pct))
    )
    if abs(split - Decimal("100")) > Decimal("0.01"):
        raise HTTPException(
            status_code=400,
            detail="Reserve, honorarium and dividend payout percentages must add up to 100.",
        )

    merged_basis = changes.get("dividend_basis", settings.dividend_basis)
    if merged_basis == models.DividendBasis.SHARE_CAPITAL:
        raise HTTPException(
            status_code=400,
            detail="Share capital has no member ledger yet, so it cannot be the dividend basis.",
        )

    merged_pool_mode = changes.get("dividend_pool_mode", settings.dividend_pool_mode)
    if merged_pool_mode == models.DividendPoolMode.SAVINGS_PERCENT:
        rate = changes.get("dividend_declared_rate_pct", settings.dividend_declared_rate_pct)
        if rate is None:
            raise HTTPException(
                status_code=400,
                detail="A declared rate is required when the pool is a percentage of savings.",
            )
    if merged_pool_mode == models.DividendPoolMode.FIXED_AMOUNT:
        amount = changes.get("dividend_fixed_pool_amount", settings.dividend_fixed_pool_amount)
        if amount is None:
            raise HTTPException(
                status_code=400,
                detail="A fixed amount is required when the pool is a set figure.",
            )

    previous = {field: getattr(settings, field) for field in changes}
    for field, value in changes.items():
        setattr(settings, field, value)
    db.commit()
    db.refresh(settings)

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="settings.updated",
        action="update",
        entity_type="settings",
        entity_id=str(settings.id) if hasattr(settings, "id") else "settings",
        previous_values=previous,
        new_values=changes,
        request=request,
    )
    return settings


@router.post("/logo", response_model=schemas.SettingsOut)
def upload_logo(
    payload: schemas.LogoUploadIn,
    request: Request,
    current_user: models.User = Depends(require_permission("branding.manage")),
    db: Session = Depends(get_db),
):
    """Replace the cooperative logo. The declared content type is checked
    against the actual bytes, because the stored URL is served publicly and
    the extension in it follows the sniffed type, not the request."""
    settings = _get_or_create_settings(db)
    data = base64.b64decode(payload.image_base64, validate=True)

    detected = validation.detect_image_content_type(data)
    if detected is None or detected != payload.content_type:
        raise HTTPException(
            status_code=400,
            detail="Logo must be a PNG, JPEG or WebP image whose content matches its declared type.",
        )
    if len(data) > validation.MAX_LOGO_BYTES:
        raise HTTPException(status_code=400, detail="Logo file is too large (maximum 1 MB).")

    pathname = f"branding/cooperative-logo-{uuid.uuid4().hex[:12]}.{LOGO_EXTENSIONS[detected]}"
    try:
        blob = blob_storage.upload_blob(pathname=pathname, data=data, content_type=detected)
    except blob_storage.BlobNotConfigured:
        raise HTTPException(
            status_code=503,
            detail="Logo storage is not configured for this deployment. Set BLOB_READ_WRITE_TOKEN on the API.",
        )
    except blob_storage.BlobOperationFailed as exc:
        logger.error("Logo upload failed: %s", exc)
        raise HTTPException(status_code=502, detail="Could not store the logo. Please try again.")

    previous_url = settings.logo_url
    settings.logo_url = blob["url"]
    db.commit()
    db.refresh(settings)

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="settings.logo_uploaded",
        action="upload",
        entity_type="settings",
        entity_id=str(settings.id),
        previous_values={"logo_url": previous_url},
        new_values={"logo_url": settings.logo_url},
        request=request,
    )

    # The replacement is already live; a failed cleanup only leaks an orphan
    # blob, which must not turn a successful upload into an error.
    if previous_url:
        try:
            blob_storage.delete_blob(previous_url)
        except blob_storage.BlobOperationFailed as exc:
            logger.warning("Could not delete replaced logo blob %s: %s", previous_url, exc)

    return settings


@router.delete("/logo", response_model=schemas.SettingsOut)
def remove_logo(
    request: Request,
    current_user: models.User = Depends(require_permission("branding.manage")),
    db: Session = Depends(get_db),
):
    settings = _get_or_create_settings(db)
    if not settings.logo_url:
        return settings

    # Unlike a replacement, deleting the only copy is the whole point of the
    # request, so a storage failure keeps the record pointing at a logo that
    # still exists instead of silently reporting success.
    try:
        blob_storage.delete_blob(settings.logo_url)
    except blob_storage.BlobNotConfigured:
        raise HTTPException(
            status_code=503,
            detail="Logo storage is not configured for this deployment. Set BLOB_READ_WRITE_TOKEN on the API.",
        )
    except blob_storage.BlobOperationFailed as exc:
        logger.error("Logo delete failed: %s", exc)
        raise HTTPException(status_code=502, detail="Could not remove the logo. Please try again.")

    previous_url = settings.logo_url
    settings.logo_url = None
    db.commit()
    db.refresh(settings)

    audit_service.log_event(
        db,
        actor=current_user,
        event_type="settings.logo_removed",
        action="delete",
        entity_type="settings",
        entity_id=str(settings.id),
        previous_values={"logo_url": previous_url},
        new_values={"logo_url": None},
        request=request,
    )
    return settings
