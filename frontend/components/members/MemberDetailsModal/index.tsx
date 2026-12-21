"use client";

import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";

import Modal from "@/components/ui/Modal";
import MemberAvatar from "@/components/ui/MemberAvatar";
import MemberPhotoEditor from "@/components/ui/MemberPhotoEditor";
import { ConflictNotice } from "@/components/ui/ConflictMarker";
import { formatMoney } from "@/components/deductions/labels";
import type { Member } from "@/lib/api";
import MemberSettlementPanel from "../MemberSettlementPanel";
import styles from "./MemberDetailsModal.module.css";

type InlineConfirmation = {
  title: string;
  message: string;
  confirmLabel: string;
};

function shown(value?: string | null): string {
  return value?.trim() ? value : "—";
}

function money(value?: string | null): string {
  return value ? `₦${formatMoney(value)}` : "—";
}

function psnNumber(member: Member): string {
  return member.psn?.replace(/^MCT-/, "") || "—";
}

function memberStatusLabel(member: Member): string {
  return member.status === "financial" ? "Financial" : "Non-financial";
}

function loginStatusLabel(member: Member): string {
  switch (member.login_account_status) {
    case "active":
      return "Active";
    case "pending":
      return "Pending setup";
    case "deactivated":
      return "Inactive";
    case "suspended":
      return "Suspended";
    default:
      return "No login";
  }
}

function CopyButton({ label, value }: { label: string; value?: string | null }) {
  const [copied, setCopied] = useState(false);
  const copyValue = value?.trim() ?? "";
  if (!copyValue) return null;

  async function copy() {
    try {
      await navigator.clipboard.writeText(copyValue);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1400);
    } catch {
      setCopied(false);
    }
  }

  return (
    <button
      type="button"
      className={styles.copyButton}
      aria-label={copied ? `${label} copied` : `Copy ${label.toLowerCase()}`}
      title={copied ? "Copied" : `Copy ${label.toLowerCase()}`}
      onClick={copy}
    >
      {copied ? (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <path d="m4 10 4 4 8-8" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      ) : (
        <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
          <rect x="7" y="7" width="9" height="10" rx="1.5" stroke="currentColor" strokeWidth="1.4" />
          <path d="M12.5 7V4.5A1.5 1.5 0 0 0 11 3H5a1.5 1.5 0 0 0-1.5 1.5v7A1.5 1.5 0 0 0 5 13h2" stroke="currentColor" strokeWidth="1.4" />
        </svg>
      )}
    </button>
  );
}

function DataField({
  label,
  value,
  copy,
  numeric,
  span = 1,
}: {
  label: string;
  value?: string | null;
  copy?: string | null;
  numeric?: boolean;
  span?: 1 | 2 | 3;
}) {
  return (
    <div className={`${styles.field} ${span > 1 ? styles[`span${span}`] : ""}`}>
      <dt>{label}</dt>
      <dd className={numeric ? styles.numeric : undefined}>
        <span>{shown(value)}</span>
        {copy ? <CopyButton label={label} value={copy} /> : null}
      </dd>
    </div>
  );
}

function DataSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className={styles.section} aria-label={title}>
      <h3>{title}</h3>
      <dl className={styles.dataGrid}>{children}</dl>
    </section>
  );
}

function PrinterIcon() {
  return (
    <svg viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path d="M5 7V3h10v4M5 14H3.5A1.5 1.5 0 0 1 2 12.5v-4A1.5 1.5 0 0 1 3.5 7h13A1.5 1.5 0 0 1 18 8.5v4a1.5 1.5 0 0 1-1.5 1.5H15" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
      <path d="M5 11h10v6H5z" stroke="currentColor" strokeWidth="1.5" strokeLinejoin="round" />
      <path d="M15 9.5h.01" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

export default function MemberDetailsModal({
  member,
  canViewSavings,
  canSettleSavings,
  onClose,
  onEdit,
  onDelete,
  onCreateLogin,
  onResetPassword,
  onDeactivateLogin,
  onReactivateLogin,
  onWithdraw,
  credentialBusy = false,
  canManagePhoto = false,
  onPhotoChanged,
  confirmation,
  confirmationBusy = false,
  confirmationError,
  onConfirmAction,
  onCancelAction,
  toastMessage,
}: {
  member: Member;
  canViewSavings: boolean;
  canSettleSavings: boolean;
  onClose: () => void;
  onEdit: (member: Member) => void;
  onDelete: (id: string) => void;
  onCreateLogin: (member: Member) => void;
  onResetPassword: (member: Member) => void;
  onDeactivateLogin: (member: Member) => void;
  onReactivateLogin: (member: Member) => void;
  onWithdraw: (member: Member) => void;
  credentialBusy?: boolean;
  canManagePhoto?: boolean;
  onPhotoChanged?: () => void;
  confirmation?: InlineConfirmation | null;
  confirmationBusy?: boolean;
  confirmationError?: string | null;
  onConfirmAction?: () => void;
  onCancelAction?: () => void;
  toastMessage?: string | null;
}) {
  const [photoOpen, setPhotoOpen] = useState(false);
  const [zoomed, setZoomed] = useState(false);
  const [printOpen, setPrintOpen] = useState(false);
  const [printedAt, setPrintedAt] = useState("");
  const [visibleToast, setVisibleToast] = useState<string | null>(null);
  const previousToast = useRef(toastMessage);
  const psn = psnNumber(member);
  const linkedKin = member.next_of_kin_member;
  const kinName = linkedKin?.name || member.next_of_kin;
  const kinPhone = linkedKin?.phone || member.next_of_kin_phone;
  const kinEmail = linkedKin?.email || member.next_of_kin_email;
  const kinRelationship = member.next_of_kin_relationship || (linkedKin ? "Cooperative member" : null);
  const actionLocked = Boolean(confirmation);

  useEffect(() => {
    if (previousToast.current === toastMessage) return;
    previousToast.current = toastMessage;
    setVisibleToast(toastMessage || null);
    if (!toastMessage) return;
    const timer = window.setTimeout(() => setVisibleToast(null), 5000);
    return () => window.clearTimeout(timer);
  }, [toastMessage]);

  function openPrintPreview() {
    setPrintedAt(new Date().toLocaleString("en-NG"));
    setPrintOpen(true);
  }

  const headerMeta = (
    <div className={styles.headerMeta}>
      <span className={styles.psnTag}>PSN {psn}</span>
      <div className={styles.badges}>
        <span className={`${styles.badge} ${member.status === "financial" ? styles.financial : styles.nonFinancial}`}>
          Status: {memberStatusLabel(member)}
        </span>
        <span className={`${styles.badge} ${member.login_account_status === "active" ? styles.loginActive : styles.loginOther}`}>
          Login: {loginStatusLabel(member)}
        </span>
        <span className={`${styles.badge} ${styles.neutral}`}>Dept: {shown(member.department)}</span>
        <span className={`${styles.badge} ${styles.neutral}`}>Loan Restricted: {member.loan_restricted ? "Yes" : "No"}</span>
      </div>
      <button type="button" className={`btn btn-secondary ${styles.previewTrigger}`} disabled={actionLocked} onClick={openPrintPreview}>
        Preview printout
      </button>
    </div>
  );

  const headerActions = (
    <div className={styles.portraitTools}>
      <button
        type="button"
        className={styles.portraitButton}
        aria-label={`Inspect photo of ${member.name}`}
        disabled={actionLocked}
        onClick={() => {
          setZoomed(false);
          setPhotoOpen(true);
        }}
      >
        <span className={styles.avatarFrame}>
          <MemberAvatar
            memberId={member.id}
            hasPhoto={member.has_photo}
            lastName={member.last_name}
            name={member.name}
            size={76}
            alt=""
          />
        </span>
        <span className={styles.enlargeOverlay} aria-hidden="true">↗ Enlarge</span>
      </button>
      <button
        type="button"
        className={styles.inspectButton}
        disabled={actionLocked}
        onClick={() => {
          setZoomed(false);
          setPhotoOpen(true);
        }}
      >
        Inspect photo
      </button>
    </div>
  );

  const kinPhoneDisplay = shown(kinPhone);
  const kinEmailDisplay = shown(kinEmail);
  const kinNameDisplay = shown(kinName);

  return (
    <>
      <Modal
        title={member.name}
        headerMeta={headerMeta}
        headerActions={headerActions}
        onClose={onClose}
        busy={confirmationBusy || actionLocked}
        closeLabel="Close member details"
        testId="member-details-backdrop"
        maxWidth={1040}
      >
        {visibleToast && (
          <div className={styles.toast} role="status" aria-live="polite">
            {visibleToast}
          </div>
        )}

        {member.conflicted && <ConflictNotice entity="member" />}

        <div className={styles.sections}>
          <DataSection title="Member & Contact Information">
            <DataField label="PSN" value={psn} numeric />
            <DataField label="Department" value={member.department} />
            <DataField label="Gender" value={member.gender} />
            <DataField label="Phone Number" value={member.phone} copy={member.phone} numeric />
            <DataField label="Email Address" value={member.email} copy={member.email} span={2} />
          </DataSection>

          <DataSection title="Savings & Account Standing">
            <DataField label="Bank" value={member.bank_name} />
            <DataField label="Account Number" value={member.account_number} copy={member.account_number} numeric />
            <DataField label="Monthly Savings" value={money(member.monthly_contribution_amount)} numeric />
            <DataField label="Savings Effective From" value={member.contribution_effective_from} numeric />
            <DataField label="Loan Restricted" value={member.loan_restricted ? "Yes" : "No"} />
            <DataField label="Portal Login Status" value={loginStatusLabel(member)} />
            {member.membership_exit_date && <DataField label="Membership Exit Date" value={member.membership_exit_date} numeric />}
            {member.membership_exit_reason && <DataField label="Exit Reason" value={member.membership_exit_reason} span={2} />}
            {member.loan_restricted && <DataField label="Restriction Reason" value={member.restriction_reason} span={3} />}
          </DataSection>

          <DataSection title="Next of Kin Details">
            <DataField label="Full Name" value={kinNameDisplay} />
            <DataField label="Relationship" value={kinRelationship} />
            <DataField label="Phone Number" value={kinPhoneDisplay} copy={kinPhone} numeric />
            <DataField label="Email Address" value={kinEmailDisplay} copy={kinEmail} span={2} />
            <DataField label="Residential Address" value={member.next_of_kin_address} span={3} />
          </DataSection>
        </div>

        {canManagePhoto && !member.conflicted && !confirmation && (
          <section className={styles.photoCard} aria-labelledby="photo-asset-title">
            <div className={styles.photoCardHeading}>
              <div>
                <h3 id="photo-asset-title">Photo Asset Management</h3>
                <p>Replace or remove the member profile photo.</p>
              </div>
            </div>
              <MemberPhotoEditor
              member={member}
              scope="admin"
              size={48}
              compact
              showPreview={false}
              onUpdated={() => onPhotoChanged?.()}
            />
          </section>
        )}

        <MemberSettlementPanel
          member={member}
          canView={canViewSavings}
          canSettle={canSettleSavings && !member.conflicted && !actionLocked}
        />

        {!member.conflicted && (
          <>
            <footer
              className={styles.actionFooter}
              data-confirming={actionLocked ? "true" : undefined}
            >
              <div className={styles.routineActions} aria-label="Routine record operations">
                <button type="button" className={`btn btn-primary ${styles.editButton}`} disabled={actionLocked} onClick={() => onEdit(member)}>
                  Edit member
                </button>
                {!member.membership_exit_date && (
                  <button type="button" className="btn btn-secondary" disabled={actionLocked} onClick={() => onWithdraw(member)}>
                    Record exit
                  </button>
                )}
                <button type="button" className="btn btn-secondary" disabled={actionLocked} onClick={openPrintPreview}>
                  <PrinterIcon /> Print bio data
                </button>
              </div>
              <div className={styles.accountActions} aria-label="Credentials and high-impact actions">
                {!member.login_account_status && (
                  <button type="button" className="btn btn-secondary" disabled={credentialBusy || actionLocked} onClick={() => onCreateLogin(member)}>
                    {credentialBusy ? "Creating login…" : "Create login"}
                  </button>
                )}
                {(member.login_account_status === "active" || member.login_account_status === "pending") && (
                  <button type="button" className={`btn ${styles.warningButton}`} disabled={credentialBusy || actionLocked} onClick={() => onResetPassword(member)}>
                    Reset login password
                  </button>
                )}
                {member.login_account_status === "active" && (
                  <button type="button" className={`btn ${styles.warningButton}`} disabled={actionLocked} onClick={() => onDeactivateLogin(member)}>
                    Deactivate login
                  </button>
                )}
                {(member.login_account_status === "deactivated" || member.login_account_status === "suspended") && (
                  <button type="button" className={`btn ${styles.warningButton}`} disabled={actionLocked} onClick={() => onReactivateLogin(member)}>
                    Reactivate login
                  </button>
                )}
                <span className={styles.actionDivider} aria-hidden="true" />
                <button type="button" className={`btn ${styles.deleteButton}`} disabled={actionLocked} onClick={() => onDelete(member.id)}>
                  Delete member
                </button>
              </div>
            </footer>

            {confirmation && (
              <section className={styles.confirmation} aria-label="Confirm member action" role="alert">
                <div>
                  <h3>{confirmation.title}</h3>
                  <p>{confirmation.message}</p>
                  {confirmationError && <p className={styles.confirmationError}>{confirmationError}</p>}
                </div>
                <div className={styles.confirmationActions}>
                  <button type="button" className="btn btn-secondary" disabled={confirmationBusy} onClick={onCancelAction}>
                    Cancel
                  </button>
                  <button type="button" className={`btn ${styles.deleteButton}`} disabled={confirmationBusy} onClick={onConfirmAction}>
                    {confirmationBusy ? "Working…" : confirmation.confirmLabel}
                  </button>
                </div>
              </section>
            )}
          </>
        )}
      </Modal>

      {photoOpen && (
        <Modal
          title={`${member.name} · PSN ${psn}`}
          tone="dark"
          layer="top"
          onClose={() => setPhotoOpen(false)}
          closeLabel="Close photo preview"
          maxWidth={700}
          headerActions={
            <button type="button" className={`btn ${styles.zoomButton}`} aria-pressed={zoomed} onClick={() => setZoomed((current) => !current)}>
              {zoomed ? "Zoom 1×" : "Zoom 1.5×"}
            </button>
          }
        >
          <button
            type="button"
            className={`${styles.lightboxImageButton} ${zoomed ? styles.zoomed : ""}`}
            aria-label={zoomed ? "Return photo to normal size" : "Zoom photo to 1.5 times"}
            onClick={() => setZoomed((current) => !current)}
          >
            <MemberAvatar
              memberId={member.id}
              hasPhoto={member.has_photo}
              lastName={member.last_name}
              name={member.name}
              size={400}
              alt={`${member.name}'s profile photo`}
            />
          </button>
          <p className={styles.lightboxHint}>Select the photo or use the zoom control to toggle 1.5× zoom.</p>
        </Modal>
      )}

      {printOpen && (
        <Modal
          title="Official Member Bio Data Sheet"
          layer="top"
          onClose={() => setPrintOpen(false)}
          closeLabel="Close print preview"
          maxWidth={900}
        >
          <div className={`${styles.printToolbar} member-bio-print-no-print`}>
            <button type="button" className="btn btn-primary" onClick={() => window.print()}>
              <PrinterIcon /> Print Now
            </button>
          </div>
          <article className="member-bio-print-sheet">
            <header className={styles.printHeader}>
              <div>
                <p className={styles.printKicker}>OFFICIAL MEMBER BIO DATA</p>
                <h2>{member.name}</h2>
                <p>PSN <span className={styles.numeric}>{psn}</span> · {shown(member.department)} · {memberStatusLabel(member)}</p>
              </div>
              <MemberAvatar
                memberId={member.id}
                hasPhoto={member.has_photo}
                lastName={member.last_name}
                name={member.name}
                size={82}
                alt={`${member.name}'s profile photo`}
              />
            </header>

            <div className={styles.printSections}>
              <PrintSection title="Personal & Contact">
                <PrintField label="PSN" value={psn} numeric />
                <PrintField label="Department" value={member.department} />
                <PrintField label="Gender" value={member.gender} />
                <PrintField label="Phone Number" value={member.phone} numeric />
                <PrintField label="Email Address" value={member.email} />
              </PrintSection>
              <PrintSection title="Savings & Account Standing">
                <PrintField label="Bank" value={member.bank_name} />
                <PrintField label="Account Number" value={member.account_number} numeric />
                <PrintField label="Monthly Savings" value={money(member.monthly_contribution_amount)} numeric />
                <PrintField label="Savings Effective From" value={member.contribution_effective_from} numeric />
                <PrintField label="Loan Restricted" value={member.loan_restricted ? "Yes" : "No"} />
                <PrintField label="Portal Login Status" value={loginStatusLabel(member)} />
              </PrintSection>
              <PrintSection title="Next of Kin">
                <PrintField label="Full Name" value={kinName} />
                <PrintField label="Relationship" value={kinRelationship} />
                <PrintField label="Phone Number" value={kinPhone} numeric />
                <PrintField label="Email Address" value={kinEmail} />
                <PrintField label="Residential Address" value={member.next_of_kin_address} />
              </PrintSection>
            </div>
            <footer className={styles.printFooter}>
              <span>Generated {printedAt}</span>
              <span>Record ID {member.id}</span>
            </footer>
          </article>
        </Modal>
      )}
    </>
  );
}

function PrintSection({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className={styles.printSection}>
      <h3>{title}</h3>
      <dl>{children}</dl>
    </section>
  );
}

function PrintField({ label, value, numeric }: { label: string; value?: string | null; numeric?: boolean }) {
  return (
    <div>
      <dt>{label}</dt>
      <dd className={numeric ? styles.numeric : undefined}>{shown(value)}</dd>
    </div>
  );
}
