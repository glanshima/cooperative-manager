"""The cooperative's identity, resolved from its settings row.

One source of fallbacks for every consumer that needs the cooperative's
name outside a database session's lifetime: the public /api/branding
route and the transactional email templates.
"""

from dataclasses import dataclass

from sqlalchemy.orm import Session

from . import models


@dataclass(frozen=True)
class CooperativeBrand:
    name: str
    short_name: str
    monogram: str
    logo_url: str | None = None
    portal_subtitle: str = "Member & Administrative Management Portal"
    portal_identifier_label: str = "PSN"
    portal_announcement_enabled: bool = True
    portal_announcement_title: str = "Member Notice • Remittance Schedule"
    portal_announcement_body: str = (
        "Monthly savings deductions are reconciled on the 25th of each month. "
        "Contact the secretariat if your PSN or bank details require updating."
    )
    support_contact: str = "secretariat@mactcoop.org"
    portal_primary_color: str = "#0033a1"
    portal_primary_hover_color: str = "#00257a"
    portal_soft_bg_color: str = "#eef4ff"
    portal_soft_border_color: str = "#c7d9ff"


DEFAULT_BRAND = CooperativeBrand(
    name=models.DEFAULT_COOPERATIVE_NAME,
    short_name=models.DEFAULT_COOPERATIVE_SHORT_NAME,
    monogram=models.DEFAULT_COOPERATIVE_MONOGRAM,
)


def brand_from_settings(settings: models.Settings | None) -> CooperativeBrand:
    if settings is None:
        return DEFAULT_BRAND
    return CooperativeBrand(
        name=settings.cooperative_name or DEFAULT_BRAND.name,
        short_name=settings.cooperative_short_name or DEFAULT_BRAND.short_name,
        monogram=settings.cooperative_monogram or DEFAULT_BRAND.monogram,
        logo_url=settings.logo_url,
        portal_subtitle=settings.portal_subtitle,
        portal_identifier_label=settings.portal_identifier_label,
        portal_announcement_enabled=settings.portal_announcement_enabled,
        portal_announcement_title=settings.portal_announcement_title,
        portal_announcement_body=settings.portal_announcement_body,
        support_contact=settings.support_contact,
        portal_primary_color=settings.portal_primary_color,
        portal_primary_hover_color=settings.portal_primary_hover_color,
        portal_soft_bg_color=settings.portal_soft_bg_color,
        portal_soft_border_color=settings.portal_soft_border_color,
    )


def current_brand(db: Session) -> CooperativeBrand:
    return brand_from_settings(db.query(models.Settings).first())
