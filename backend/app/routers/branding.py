from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from .. import schemas
from ..cooperative_branding import current_brand
from ..database import get_db

router = APIRouter(prefix="/api/branding", tags=["branding"])


@router.get("", response_model=schemas.BrandingOut)
def get_branding(db: Session = Depends(get_db)):
    """Unauthenticated by design: the login and password-reset screens must
    wear the cooperative's identity before any user is known. Only the
    public branding slice is exposed -- never module flags, fees or other
    settings, and this read never creates a settings row."""
    brand = current_brand(db)
    return schemas.BrandingOut(
        cooperative_name=brand.name,
        cooperative_short_name=brand.short_name,
        cooperative_monogram=brand.monogram,
        logo_url=brand.logo_url,
        portal_subtitle=brand.portal_subtitle,
        portal_identifier_label=brand.portal_identifier_label,
        portal_announcement_enabled=brand.portal_announcement_enabled,
        portal_announcement_title=brand.portal_announcement_title,
        portal_announcement_body=brand.portal_announcement_body,
        support_contact=brand.support_contact,
        portal_primary_color=brand.portal_primary_color,
        portal_primary_hover_color=brand.portal_primary_hover_color,
        portal_soft_bg_color=brand.portal_soft_bg_color,
        portal_soft_border_color=brand.portal_soft_border_color,
    )
