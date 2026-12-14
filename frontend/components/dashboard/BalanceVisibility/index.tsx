"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { formatMoney } from "@/components/deductions/labels";

import DashboardIcon from "../icons";
import styles from "../dashboard.module.css";

export type BalanceCategory = "savings" | "loans" | "deductions";

export type VisibilityState = Record<BalanceCategory, boolean>;

export const BALANCE_MASK = "••••••";

// Session-only: sessionStorage dies with the tab, and only the three
// booleans are ever stored -- never an amount.
const STORAGE_KEY = "mact_balance_visibility";

const DEFAULTS: VisibilityState = { savings: true, loans: true, deductions: true };

function readStored(): VisibilityState {
  if (typeof window === "undefined") return DEFAULTS;
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return DEFAULTS;
    const parsed = JSON.parse(raw) as Partial<Record<BalanceCategory, unknown>>;
    return {
      savings: parsed.savings !== false,
      loans: parsed.loans !== false,
      deductions: parsed.deductions !== false,
    };
  } catch {
    return DEFAULTS;
  }
}

function writeStored(state: VisibilityState) {
  try {
    window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(state));
  } catch {
    // A blocked or full session store must never break the dashboard; the
    // visibility simply stays in memory for this mount.
  }
}

interface BalanceVisibilityContextValue {
  visible: VisibilityState;
  toggle: (category: BalanceCategory) => void;
}

// Outside a provider (print views, isolated story-like mounts) everything
// renders visible, matching the pre-workstream behaviour.
const FALLBACK: BalanceVisibilityContextValue = {
  visible: DEFAULTS,
  toggle: () => {},
};

const BalanceVisibilityContext = createContext<BalanceVisibilityContextValue>(FALLBACK);

export function BalanceVisibilityProvider({ children }: { children: ReactNode }) {
  const [visible, setVisible] = useState<VisibilityState>(readStored);

  useEffect(() => {
    writeStored(visible);
  }, [visible]);

  const toggle = useCallback((category: BalanceCategory) => {
    setVisible((current) => ({ ...current, [category]: !current[category] }));
  }, []);

  const value = useMemo(() => ({ visible, toggle }), [visible, toggle]);

  return (
    <BalanceVisibilityContext.Provider value={value}>{children}</BalanceVisibilityContext.Provider>
  );
}

export function useBalanceVisibility() {
  return useContext(BalanceVisibilityContext);
}

/** Raw already-formatted text behind the mask, for non-₦ figures. */
export function maskedText(visible: boolean, text: string) {
  return visible ? text : BALANCE_MASK;
}

/** The one way a balance amount reaches the DOM: hidden renders the mask,
 *  so no digit of a hidden amount exists anywhere, including titles. */
export function moneyText(visible: boolean, amount: string | number) {
  return maskedText(visible, `₦${formatMoney(amount)}`);
}

/** Per-figure eye: toggles its category for every surface at once (one
 *  balance is never visible on one card and masked on another), but lives in
 *  the card it controls. */
export function VisibilityEye({
  category,
  label,
  corner,
}: {
  category: BalanceCategory;
  label: string;
  // Absolute top-right for cards and panels; inline for flex rows.
  corner?: boolean;
}) {
  const { visible, toggle } = useBalanceVisibility();
  const shown = visible[category];

  return (
    <button
      type="button"
      className={`${styles.balanceEye} ${corner ? styles.balanceEyeCorner : ""}`}
      aria-pressed={shown}
      aria-label={`${shown ? "Hide" : "Show"} ${label} balance`}
      onClick={() => toggle(category)}
    >
      <DashboardIcon name={shown ? "eye" : "eyeOff"} size={16} />
    </button>
  );
}
