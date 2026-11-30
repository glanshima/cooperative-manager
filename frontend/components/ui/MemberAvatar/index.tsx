"use client";

import { useEffect, useState } from "react";

import { fetchMemberPhotoUrl } from "@/lib/api/members";

import styles from "./MemberAvatar.module.css";

// The monogram is the first LETTER (code point, not UTF-16 unit) of the
// family name, so non-Latin scripts and surrogate pairs render correctly.
// Members predating the structured name columns only have the printed
// "Last, First" form; splitStoredName-equivalent logic stays out of here --
// the comma form's head IS the family name.
export function avatarMonogram(lastName?: string | null, name?: string | null): string {
  const source = (lastName?.trim() || name?.trim() || "").replace(/,$/, "");
  const first = Array.from(source)[0];
  return first ? first.toLocaleUpperCase() : "?";
}

export default function MemberAvatar({
  memberId,
  hasPhoto,
  lastName,
  name,
  size = 38,
  alt,
}: {
  memberId?: string | null;
  // The record's has_photo flag, when known: false skips the byte fetch
  // entirely (a photoless directory row should not 404 on every mount).
  hasPhoto?: boolean;
  lastName?: string | null;
  name?: string | null;
  size?: number;
  // Omit for decorative use next to the member's written name; supply one
  // when the avatar is the member's only identification.
  alt?: string;
}) {
  const [photoUrl, setPhotoUrl] = useState<string | null>(null);
  const [photoFailed, setPhotoFailed] = useState(false);
  const monogram = avatarMonogram(lastName, name);

  // The API serves photo bytes only with the bearer header, so an
  // <img src> cannot authenticate: fetch the bytes into an object URL.
  useEffect(() => {
    if (!memberId || hasPhoto === false) {
      // The flag flipped to "no photo" (e.g. after a removal): drop the
      // stale object URL so the monogram returns immediately.
      setPhotoUrl(null);
      setPhotoFailed(false);
      return;
    }
    let revoked: string | null = null;
    let active = true;
    setPhotoFailed(false);
    fetchMemberPhotoUrl(memberId).then((url) => {
      if (!url) return;
      if (!active) {
        URL.revokeObjectURL(url);
        return;
      }
      revoked = url;
      setPhotoUrl(url);
    });
    return () => {
      active = false;
      if (revoked) URL.revokeObjectURL(revoked);
    };
  }, [memberId, hasPhoto]);

  if (photoUrl && !photoFailed) {
    return (
      <img
        src={photoUrl}
        alt={alt ?? ""}
        role={alt === undefined ? "presentation" : undefined}
        aria-hidden={alt === undefined ? true : undefined}
        onError={() => setPhotoFailed(true)}
        className={styles.photo}
        style={{ width: size, height: size }}
      />
    );
  }

  return (
    <span
      aria-hidden="true"
      className={styles.monogram}
      style={{ width: size, height: size, fontSize: Math.round(size * 0.36) }}
    >
      {monogram}
    </span>
  );
}
