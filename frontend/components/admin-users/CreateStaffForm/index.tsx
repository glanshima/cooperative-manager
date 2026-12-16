import { useState } from "react";
import PasswordInput from "@/components/ui/PasswordInput";
import type { AdminUsersPageModel } from "../hooks/useAdminUsersPage";
import MemberPicker from "../MemberPicker";
import { describeMember } from "../utils";

export default function CreateStaffForm({ create, membersEnabled }: { create: AdminUsersPageModel["create"]; membersEnabled: boolean }) {
  const [step, setStep] = useState(0);
  const { member, contact } = create;
  const steps = create.isMember ? ["Account", "Member profile"] : ["Account", "Admin profile", "Next of kin / guarantor"];
  function next(event: React.MouseEvent<HTMLButtonElement>) {
    const form = event.currentTarget.form;
    if (form?.reportValidity()) setStep((n) => Math.min(n + 1, steps.length - 1));
  }
  function back() { setStep((n) => Math.max(0, n - 1)); }
  return <section style={{ marginTop: 24 }}>
    <h2>Create staff account</h2>
    <p style={{ color: "#555", fontSize: 14 }}>Step {step + 1} of {steps.length}: {steps[step]}. New accounts start with no permissions; assign a Role after creation.</p>
    <form onSubmit={(e) => { if (step < steps.length - 1) { e.preventDefault(); return; } create.submit(e); }} className="toolbar" style={{ alignItems: "flex-end" }}>
      {step === 0 && <>
        <label>Username<input autoComplete="username" value={create.username} onChange={(e) => create.setUsername(e.target.value)} required style={{ display: "block", padding: 8 }} /></label>
        <PasswordInput label="Temporary password" autoComplete="new-password" value={create.password} onChange={(e) => create.setPassword(e.target.value)} required />
        <label style={{ display: "flex", gap: 8, alignItems: "center" }}><input type="checkbox" checked={create.isMember} onChange={(e) => create.setIsMember(e.target.checked)} /> Administrator is a cooperative member</label>
      </>}
      {step === 1 && create.isMember && <div style={{ minWidth: "100%" }}>
        <strong>Link the administrator to their cooperative member record (required)</strong>
        {!membersEnabled ? <p>Enable the Members module to select the required member record.</p> : member.selected ? <p>Selected: <strong>{describeMember(member.selected)}</strong> <button type="button" onClick={member.clear}>Clear</button></p> : <MemberPicker query={member.query} results={member.results} onQueryChange={member.setQuery} onSearch={member.search} onSelect={member.select} />}
        {!member.selected && <span role="alert" style={{ color: "#a33" }}>Select a member before moving on.</span>}
      </div>}
      {step === 1 && !create.isMember && <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(220px,1fr))", gap: 12, minWidth: "100%" }}>
        {([["last_name", "Last name"], ["first_name", "First name"], ["other_names", "Other names"]] as const).map(([key, label]) => <label key={key}>{label}<input required={key !== "other_names"} value={create.profile[key]} onChange={(e) => create.setProfile(key, e.target.value)} /></label>)}
        {([["email", "Email", "email"], ["phone", "Phone", "tel"], ["address", "Address", "text"]] as const).map(([key, label, type]) => <label key={key}>{label}<input required type={type} value={create.profile[key]} onChange={(e) => create.setProfile(key, e.target.value)} /></label>)}
        <label>Photograph<input type="file" accept="image/png,image/jpeg,image/webp" required onChange={(e) => e.target.files?.[0] && create.setPhoto(e.target.files[0])} /></label>
      </div>}
      {step === 2 && <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit,minmax(220px,1fr))", gap: 12, minWidth: "100%" }}>
        <label>Contact type<select value={contact.type} onChange={(e) => contact.set("type", e.target.value)}><option value="next_of_kin">Next of kin</option><option value="guarantor">Guarantor</option></select></label>
        <label style={{ display: "flex", gap: 8, alignItems: "center" }}><input type="checkbox" checked={contact.isMember} onChange={(e) => contact.set("isMember", e.target.checked)} /> Contact is a cooperative member</label>
        {contact.isMember ? <div style={{ gridColumn: "1/-1" }}>
          {contact.member.selected ? <p>Selected: <strong>{describeMember(contact.member.selected)}</strong> <button type="button" onClick={contact.member.clear}>Clear</button></p> : <MemberPicker query={contact.member.query} results={contact.member.results} onQueryChange={contact.member.setQuery} onSearch={contact.member.search} onSelect={contact.member.select} />}
          {!contact.member.selected && <span role="alert" style={{ color: "#a33" }}>Select the linked cooperative member record.</span>}
        </div> : <>
          {([["name", "Full name", "text"], ["email", "Email", "email"], ["phone", "Phone", "tel"], ["address", "Address", "text"]] as const).map(([key, label, type]) => <label key={key}>{label}<input required={key !== "address"} type={type} value={contact[key]} onChange={(e) => contact.set(key, e.target.value)} /></label>)}
          <p style={{ gridColumn: "1/-1" }}>An email consent request will be sent. This administrator's permissions stay blocked until the contact consents.</p>
        </>}
      </div>}
      <div style={{ display: "flex", gap: 8, width: "100%", marginTop: 12 }}>
        {step > 0 && <button type="button" onClick={back}>Back</button>}
        {step < steps.length - 1 ? <button type="button" onClick={next} disabled={create.isMember && step === 1 && !member.selected || !create.isMember && step === 1 && !create.photoReady}>Continue</button> : <button type="submit" disabled={!create.isMember && contact.isMember && !contact.member.selected}>Create account</button>}
      </div>
    </form>
  </section>;
}
