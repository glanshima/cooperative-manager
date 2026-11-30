"use client";

import { Suspense } from "react";

import AuthShell from "@/components/branding/AuthShell";
import PageSkeleton from "@/components/ui/PageSkeleton";

import ChangePasswordContent from "./components/ChangePasswordContent";

export default function ChangePasswordPage() {
  return (
    <Suspense
      fallback={
        <AuthShell>
          <PageSkeleton />
        </AuthShell>
      }
    >
      <ChangePasswordContent />
    </Suspense>
  );
}
