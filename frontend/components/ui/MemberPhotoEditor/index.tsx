"use client";

import { useEffect, useRef, useState } from "react";
import type { ChangeEvent } from "react";

import StatusMessage from "@/components/ui/StatusMessage";
import MemberAvatar from "@/components/ui/MemberAvatar";
import {
  deleteMemberPhoto,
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
  compact = false,
  showPreview = true,
  onUpdated,
}: {
  member: Pick<Member, "id" | "name" | "has_photo"> &
    Partial<Pick<Member, "last_name" | "self_photo_upload_used">>;
  scope: "self" | "admin";
  size?: number;
  compact?: boolean;
  showPreview?: boolean;
  onUpdated?: (updated: Member) => void;
}) {
  const [pendingFile, setPendingFile] = useState<File | null>(null);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmRemove, setConfirmRemove] = useState(false);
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
      const updated = await deleteMemberPhoto(member.id);
      clearPicker();
      setConfirmRemove(false);
      onUpdated?.(updated);
      setFeedback({ tone: "success", text: "Profile photo removed. The monogram is shown instead." });
    } catch (e: any) {
      setFeedback({ tone: "error", text: e.message });
    } finally {
      setBusy(false);
    }
  }

  const selfUploadLocked =
    scope === "self" && (Boolean(member.has_photo) || Boolean(member.self_photo_upload_used));

  if (selfUploadLocked) {
    return (
      <div className={`${styles.editor} ${compact ? styles.compact : ""}`}>
        {showPreview && (
          <div className={styles.row}>
            <MemberAvatar
              memberId={member.id}
              hasPhoto={member.has_photo}
              lastName={member.last_name}
              name={member.name}
              size={size}
              alt={`${member.name}'s profile photo`}
            />
            <strong>{member.has_photo ? "Profile photo on file" : "Photo upload used"}</strong>
          </div>
        )}
        <p className={styles.oneTimeNote} role="note">
          {member.self_photo_upload_used
            ? "Your one-time photo upload has been used. Only a cooperative administrator can change or remove this photo."
            : "A profile photo is already on file. Contact a cooperative administrator if it needs to be changed."}
        </p>
      </div>
    );
  }

  return (
    <div className={styles.editor}>
      {showPreview ? (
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
              {ALLOWED_LABEL}, up to 5 MB. Large images are resized automatically; camera metadata is stripped.
            </span>
          </div>
        </div>
      ) : (
        <p className={styles.hint}>
          {ALLOWED_LABEL}, up to 5 MB. Large images are resized automatically; camera metadata is stripped.
        </p>
      )}
      {scope === "self" && (
        <p className={styles.oneTimeNote}>
          You can upload your profile photo once. Choose carefully; after upload, only a cooperative
          administrator can change or remove it.
        </p>
      )}
      <div className={styles.actions}>
        <input
          ref={fileInputRef}
          type="file"
          accept={ALLOWED_TYPES.join(",")}
          onChange={handleFileChange}
          aria-label="Choose a profile photo"
          aria-hidden="true"
          className={styles.fileInput}
          tabIndex={-1}
        />
        <button type="button" className="btn btn-secondary" onClick={() => fileInputRef.current?.click()} disabled={busy}>
          Choose file…
        </button>
        <span className={styles.filename} aria-live="polite">
          {pendingFile?.name ?? "No file chosen"}
        </span>
        <button type="button" className="btn btn-primary" onClick={handleSave} disabled={!pendingFile || busy}>
          {busy ? "Saving…" : member.has_photo ? "Replace photo" : "Upload photo"}
        </button>
        {member.has_photo && (
          <button type="button" className="btn btn-secondary" onClick={() => setConfirmRemove(true)} disabled={busy}>
            Remove photo
          </button>
        )}
      </div>
      {confirmRemove && (
        <div className={styles.confirmation} role="alert">
          <p>Remove this member’s profile photo? Their initials will appear in its place.</p>
          <div className={styles.confirmationActions}>
            <button type="button" className="btn btn-secondary" disabled={busy} onClick={() => setConfirmRemove(false)}>
              Keep photo
            </button>
            <button type="button" className={`btn ${styles.dangerButton}`} disabled={busy} onClick={handleRemove}>
              {busy ? "Removing…" : "Confirm removal"}
            </button>
          </div>
        </div>
      )}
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
