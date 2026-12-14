"use client";

import { useEffect, useState } from "react";

import { isChristmasBrandingActive } from "@/lib/seasonalBranding";

interface SeasonalKMarkProps {
  alt?: string;
  className?: string;
  /** Allows a future uploaded Koperra mark to take precedence over the bundled mark. */
  uploadedLogoUrl?: string | null;
  regularSrc?: string;
}

const CHRISTMAS_MARK = "/branding/koperra-christmas-k.png";
const REGULAR_MARK = "/brand/koperra-symbol.svg";

export default function SeasonalKMark({
  alt = "",
  className,
  uploadedLogoUrl,
  regularSrc = REGULAR_MARK,
}: SeasonalKMarkProps) {
  const [christmasActive, setChristmasActive] = useState(false);

  useEffect(() => {
    const updateSeason = () => setChristmasActive(isChristmasBrandingActive());
    updateSeason();
    const interval = window.setInterval(updateSeason, 60_000);
    return () => window.clearInterval(interval);
  }, []);

  const src = uploadedLogoUrl || (christmasActive ? CHRISTMAS_MARK : regularSrc);

  return (
    <img
      src={src}
      alt={alt}
      className={className}
      style={{ objectFit: "contain" }}
    />
  );
}
