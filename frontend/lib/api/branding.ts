import { apiFetch } from "./client";

/** The public slice of settings a signed-out screen may render. */
export interface Branding {
  cooperative_name: string;
  cooperative_short_name: string;
  cooperative_monogram: string;
  logo_url: string | null;
  portal_subtitle?: string;
  portal_identifier_label?: string;
  portal_announcement_enabled?: boolean;
  portal_announcement_title?: string;
  portal_announcement_body?: string;
  support_contact?: string;
  portal_primary_color?: string;
  portal_primary_hover_color?: string;
  portal_soft_bg_color?: string;
  portal_soft_border_color?: string;
}

export async function getBranding(): Promise<Branding> {
  return apiFetch<Branding>("/api/branding");
}
