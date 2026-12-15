import { useEffect, useState } from "react";
import type { FormEvent } from "react";

import { useBranding } from "@/components/branding/BrandingProvider";
import { getSettings, updateSettings, Settings } from "@/lib/api";

export type SettingsSaveScope = "branding" | "configuration";

// The server splits the same PUT by field: branding fields need
// branding.manage, everything else needs admin.settings_manage. Sending
// only the fields of the saved scope keeps a partial-permission account
// from tripping the other side's check.
const SCOPE_FIELDS: Record<SettingsSaveScope, Array<keyof Settings>> = {
  branding: [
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
  ],
  configuration: [
    "loan_restriction_behavior",
    "loan_interest_mode",
    "loan_interest_spread_months",
    "loan_form_fee",
    "minimum_monthly_contribution",
    "default_monthly_contribution",
    "loan_default_charge_pct",
    "loan_default_grace_mode",
    "loan_default_grace_days",
    "members_module_enabled",
    "loans_module_enabled",
    "deductions_module_enabled",
    "cashbook_module_enabled",
    "dividends_module_enabled",
    "fiscal_year_start_month",
    "dividend_basis",
    "dividend_pool_mode",
    "dividend_reserve_pct",
    "dividend_honorarium_pct",
    "dividend_payout_pct",
    "dividend_declared_rate_pct",
    "dividend_fixed_pool_amount",
    "dividend_hybrid_savings_pct",
    "dividend_min_membership_months",
    "dividend_include_exited",
    "dividend_rounding",
    "dividend_withholding_pct",
    "dividend_payment_method",
  ],
};

export function useSettingsPage(authLoading: boolean, logout: () => void) {
  const { setBranding } = useBranding();
  const [settings, setSettings] = useState<Settings | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  async function refresh() {
    setLoading(true);
    setError(null);
    try {
      setSettings(await getSettings());
    } catch (e: any) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (!authLoading) refresh();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [authLoading]);

  function setField<K extends keyof Settings>(key: K, value: Settings[K]) {
    setSettings((current) => (current ? { ...current, [key]: value } : current));
  }

  async function handleSave(e: FormEvent, scope: SettingsSaveScope) {
    e.preventDefault();
    if (!settings) return;
    setError(null);
    setSuccess(null);
    try {
      const payload = Object.fromEntries(
        SCOPE_FIELDS[scope].map((field) => [field, settings[field]])
      ) as Partial<Settings>;
      const saved = await updateSettings(payload);
      setSettings(saved);
      if (scope === "branding") {
        setBranding({
          cooperative_name: saved.cooperative_name,
          cooperative_short_name: saved.cooperative_short_name,
          cooperative_monogram: saved.cooperative_monogram,
          logo_url: saved.logo_url,
          portal_subtitle: saved.portal_subtitle,
          portal_identifier_label: saved.portal_identifier_label,
          portal_announcement_enabled: saved.portal_announcement_enabled,
          portal_announcement_title: saved.portal_announcement_title,
          portal_announcement_body: saved.portal_announcement_body,
          support_contact: saved.support_contact,
          portal_primary_color: saved.portal_primary_color,
          portal_primary_hover_color: saved.portal_primary_hover_color,
          portal_soft_bg_color: saved.portal_soft_bg_color,
          portal_soft_border_color: saved.portal_soft_border_color,
        });
      }
      setSuccess(scope === "branding" ? "Branding saved." : "Settings saved.");
    } catch (e: any) {
      setError(e.message);
    }
  }

  return {
    auth: { logout },
    feedback: { error, success },
    loading,
    settings,
    setField,
    saveBranding: (e: FormEvent) => handleSave(e, "branding"),
    saveConfiguration: (e: FormEvent) => handleSave(e, "configuration"),
  };
}

export type SettingsPageModel = ReturnType<typeof useSettingsPage>;
