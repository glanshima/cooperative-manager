"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/lib/api/client";

type ConsentView = { status: "pending" | "accepted" | "expired"; admin_name: string; contact_name: string; contact_type: "next_of_kin" | "guarantor"; expires_at?: string | null };

export default function AdminContactConsentPage() {
  const [token, setToken] = useState("");
  const [view, setView] = useState<ConsentView | null>(null);
  const [error, setError] = useState("");
  const [accepted, setAccepted] = useState(false);
  useEffect(() => {
    const queryToken = new URLSearchParams(window.location.search).get("token") || "";
    setToken(queryToken);
    if (!queryToken) { setError("This consent link is missing its token."); return; }
    apiFetch<ConsentView>(`/api/admin/users/contact-consent?token=${encodeURIComponent(queryToken)}`)
      .then(setView).catch((e: Error) => setError(e.message));
  }, []);
  async function consent() {
    setError("");
    try {
      await apiFetch("/api/admin/users/contact-consent", { method: "POST", body: { token } });
      setAccepted(true);
      setView((current) => current ? { ...current, status: "accepted" } : current);
    } catch (e) { setError((e as Error).message); }
  }
  return <main style={{ maxWidth: 560, margin: "64px auto", padding: 24, fontFamily: "system-ui, sans-serif" }}>
    <h1>Contact consent</h1>
    {error && <p role="alert" style={{ color: "#a00" }}>{error}</p>}
    {view && <>
      <p>{view.admin_name} has listed you as their {view.contact_type === "next_of_kin" ? "next of kin" : "guarantor"} for their cooperative administrator registration.</p>
      <p>By selecting consent, you confirm that you agree to be listed in this capacity and that the cooperative may use the contact details provided for this purpose.</p>
      {view.status === "pending" && !accepted && <button type="button" onClick={consent}>I consent</button>}
      {view.status === "accepted" && <p role="status">Consent has been recorded. Thank you.</p>}
      {view.status === "expired" && <p role="status">This consent request has expired. Contact the cooperative office for a new request.</p>}
    </>}
  </main>;
}
