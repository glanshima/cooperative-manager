"use client";

import { createContext, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

import { getBranding } from "@/lib/api";
import type { Branding } from "@/lib/api";
import {
  COOPERATIVE_MONOGRAM,
  COOPERATIVE_NAME,
  COOPERATIVE_SHORT_NAME,
} from "@/lib/branding";

// Deployment defaults, used until the branding fetch settles and whenever it
// cannot be reached -- a signed-out screen must still wear the cooperative's
// identity rather than an empty header.
export const DEFAULT_BRANDING: Branding = {
  cooperative_name: COOPERATIVE_NAME,
  cooperative_short_name: COOPERATIVE_SHORT_NAME,
  cooperative_monogram: COOPERATIVE_MONOGRAM,
  logo_url: null,
  portal_subtitle: "Member & Administrative Management Portal",
  portal_identifier_label: "PSN",
  portal_announcement_enabled: true,
  portal_announcement_title: "Member Notice • Remittance Schedule",
  portal_announcement_body:
    "Monthly savings deductions are reconciled on the 25th of each month. Contact the secretariat if your PSN or bank details require updating.",
  support_contact: "secretariat@mactcoop.org",
  portal_primary_color: "#0033a1",
  portal_primary_hover_color: "#00257a",
  portal_soft_bg_color: "#eef4ff",
  portal_soft_border_color: "#c7d9ff",
};

interface BrandingContextValue {
  branding: Branding;
  loaded: boolean;
  setBranding: (patch: Partial<Branding>) => void;
}

const BrandingContext = createContext<BrandingContextValue | null>(null);

export function useBranding(): BrandingContextValue {
  return (
    useContext(BrandingContext) ?? {
      branding: DEFAULT_BRANDING,
      loaded: true,
      // Components rendered on their own (tests, isolated previews) have no
      // provider to update; discarding the patch is the correct no-op.
      setBranding: () => {},
    }
  );
}

export default function BrandingProvider({ children }: { children: ReactNode }) {
  const [branding, setBrandingState] = useState<Branding>(DEFAULT_BRANDING);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    let cancelled = false;
    getBranding()
      .then((data) => {
        if (!cancelled) {
          setBrandingState({ ...DEFAULT_BRANDING, ...data });
          setLoaded(true);
        }
      })
      .catch(() => {
        // Keep the deployment defaults; a branding fetch failure must never
        // block sign-in or the dashboard.
        if (!cancelled) setLoaded(true);
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const value = useMemo<BrandingContextValue>(
    () => ({
      branding,
      loaded,
      setBranding: (patch) => setBrandingState((current) => ({ ...current, ...patch })),
    }),
    [branding, loaded]
  );

  return <BrandingContext.Provider value={value}>{children}</BrandingContext.Provider>;
}
