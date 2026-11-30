"use client";

import { useEffect, useRef, useState } from "react";
import type { ChangeEvent } from "react";

import StatusMessage from "@/components/ui/StatusMessage";
import MemberAvatar from "@/components/ui/MemberAvatar";
import {
  deleteMemberPhoto,
  deleteMyPhoto,
  uploadMemberPhoto,
  uploadMyPhoto,
} from "@/lib/api/members";
import type { Member } from "@/lib/api/members";
import { readImageAsBase64 } from "@/lib/readImageAsBase64";

import styles from "./MemberPhotoEditor.module.css";

// Mirrors the backend's accepted formats and 5 MB input ceiling
// (validation.MAX_PHOTO_BYTES); the server re-checks both.
const ALLOWED_TYPES = ["image/png", "image/jpeg", "image/webp"];
const ALLOWED_LABEL = "PNG, JPEG or WebP";
const MAX_BYTES = 5_000_000;
const FEEDBACK_TIMEOUT_MS = 10_000;

export default function MemberPhotoEditor({
  member,
  scope,
  size = 64,
  onUpdated,
}: {
  member: Pick<Member, "id" | "name" | "has_photo"> &
    Partial<Pick<Member, "last_name">>;
  scope: "self" | "admin";
  size?: number;
  onUpdated?: (updated: Member) => void;
}) {
  const [pendingFile, setPendingFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<{ tone: "error" | "success"; text: string } | null>(
    null
  );
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!feedback) return;
    const timer = setTimeout(() => setFeedback(null), FEEDBACK_TIMEOUT_MS);
    return () => clearTimeout(timer);
  }, [feedback]);

  // Preview the chosen file before it is uploaded; jsdom has no
  // createObjectURL, so tests fall back to the stored photo.
  useEffect(() => {
    if (!pendingFile || typeof URL.createObjectURL !== "function") {
      setPreviewUrl(null);
      return;
    }
    const url = URL.createObjectURL(pendingFile);
    setPreviewUrl(url);
    return () => URL.revokeObjectURL(url);
  }, [pendingFile]);

  function clearPicker() {
    setPendingFile(null);
    if (fileInputRef.current) fileInputRef.current.value = "";
  }

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    setFeedback(null);
    const file = event.target.files?.[0] ?? null;
    if (!file) {
      setPendingFile(null);
      return;
    }
    if (!ALLOWED_TYPES.includes(file.type)) {
      event.target.value = "";
      setPendingFile(null);
      setFeedback({ tone: "error", text: `Choose a ${ALLOWED_LABEL} image.` });
      return;
    }
    if (file.size > MAX_BYTES) {
      event.target.value = "";
      setPendingFile(null);
      setFeedback({ tone: "error", text: "The photo must be 5 MB or smaller." });
      return;
    }
    setPendingFile(file);
  }

  async function handleSave() {
    if (!pendingFile) return;
    setBusy(true);
    setFeedback(null);
    try {
      const base64 = await readImageAsBase64(pendingFile);
      const updated =
        scope === "self"
          ? await uploadMyPhoto(pendingFile.type, base64)
          : await uploadMemberPhoto(member.id, pendingFile.type, base64);
      clearPicker();
      onUpdated?.(updated);
      setFeedback({ tone: "success", text: "Profile photo updated." });
    } catch (e: any) {
      setFeedback({ tone: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  }

  async function handleRemove() {
    setBusy(true);
    setFeedback(null);
    try {
      const updated =
        scope === "self" ? await deleteMyPhoto() : await deleteMemberPhoto(member.id);
      clearPicker();
      onUpdated?.(updated);
      setFeedback({ tone: "success", text: "Profile photo removed. The monogram is shown instead." });
    } catch (e: any) {
      setFeedback({ tone: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={styles.editor}>
      <div className={styles.row}>
        {previewUrl ? (
          <img src={previewUrl} alt="Selected photo preview" className={styles.preview} style={{ width: size, height: size }} />
        ) : (
          <MemberAvatar
            memberId={member.id}
            hasPhoto={member.has_photo}
            lastName={member.last_name}
            name={member.name}
            size={size}
            alt={`${member.name}'s profile photo`}
          />
        )}
        <div className={styles.meta}>
          <strong>{pendingFile ? "New photo preview" : member.has_photo ? "Current photo" : "No profile photo"}</strong>
          <span className={styles.hint}>
            {ALLOWED_LABEL}, up to 5 MB. Large images are resized automatically; details such as
            camera metadata are stripped.
          </span>
        </div>
      </div>
      <div className={styles.actions}>
        <input
          ref={fileInputRef}
          type="file"
          accept={ALLOWED_TYPES.join(",")}
          onChange={handleFileChange}
          aria-label="Choose a profile photo"
        />
        <button type="button" className="btn btn-primary" onClick={handleSave} disabled={!pendingFile || busy}>
          {busy ? "Saving..." : member.has_photo ? "Replace photo" : "Save photo"}
        </button>
        {member.has_photo && (
          <button type="button" className="btn btn-secondary" onClick={handleRemove} disabled={busy}>
            Remove photo
          </button>
        )}
      </div>
      {feedback && (
        <StatusMessage
          tone={feedback.tone}
          onDismiss={() => setFeedback(null)}
          dismissLabel="Dismiss photo message"
        >
          {feedback.text}
        </StatusMessage>
      )}
    </div>
  );
}
