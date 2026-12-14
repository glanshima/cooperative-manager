import { NextResponse } from "next/server";

import { isChristmasBrandingActive } from "@/lib/seasonalBranding";

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const CHRISTMAS_MARK = "/branding/koperra-christmas-k.png";

/** Prefer the cooperative's uploaded icon, then resolve Koperra's seasonal mark. */
export async function getBrandIconResponse(request: Request, regularFallback: string) {
  try {
    const brandingRes = await fetch(`${API_URL}/api/branding`, { cache: "no-store" });
    if (brandingRes.ok) {
      const branding = (await brandingRes.json()) as { logo_url?: string | null };
      if (branding.logo_url) {
        const logoRes = await fetch(branding.logo_url, { cache: "no-store" });
        if (logoRes.ok && logoRes.body) {
          return new NextResponse(logoRes.body, {
            headers: {
              "content-type": logoRes.headers.get("content-type") ?? "image/png",
              "cache-control": "public, max-age=60",
            },
          });
        }
      }
    }
  } catch {
    // The static Koperra mark remains available when the backend is unreachable.
  }

  const fallback = isChristmasBrandingActive() ? CHRISTMAS_MARK : regularFallback;
  return NextResponse.redirect(new URL(fallback, request.url), {
    headers: { "cache-control": "public, max-age=60" },
  });
}
