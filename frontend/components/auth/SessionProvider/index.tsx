"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";

import {
  AUTH_EXPIRED_EVENT,
  AUTH_TOKEN_CHANGED_EVENT,
  ApiError,
  TOKEN_KEY,
  clearToken,
  getToken,
  type AuthExpiredDetail,
} from "@/lib/api/client";
import {
  continueSession as continueSessionRequest,
  getMe,
  getSessionStatus,
  logout as apiLogout,
  type CurrentUser,
  type SessionStatus,
} from "@/lib/api/auth";
import {
  SESSION_STATUS_CHANGED_EVENT,
  SESSION_STATUS_KEY,
  clearStoredSessionStatus,
  readStoredSessionStatus,
  storeSessionStatus,
} from "@/lib/session";

import SessionWarningModal from "./SessionWarningModal";

interface SessionContextValue {
  user: CurrentUser | null;
  session: SessionStatus | null;
  loading: boolean;
  error: string | null;
  logout: () => void;
  continueSession: () => Promise<void>;
  continuing: boolean;
  continueError: string | null;
  dismissContinueError: () => void;
  remainingSeconds: number;
}

const SessionContext = createContext<SessionContextValue | null>(null);

export function useSession() {
  const value = useContext(SessionContext);
  if (!value) throw new Error("useSession must be used within SessionProvider");
  return value;
}

export default function SessionProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<CurrentUser | null>(null);
  const [session, setSession] = useState<SessionStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [continuing, setContinuing] = useState(false);
  const [continueError, setContinueError] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now());
  const [dismissedDeadline, setDismissedDeadline] = useState<string | null>(null);
  const [authRetryVersion, setAuthRetryVersion] = useState(0);

  const requestVersion = useRef(0);
  const serverOffset = useRef(0);
  const sessionRef = useRef<SessionStatus | null>(null);
  const activityContinueInFlight = useRef(false);

  const resetLocalState = useCallback(() => {
    sessionRef.current = null;
    serverOffset.current = 0;
    setUser(null);
    setSession(null);
    setContinueError(null);
    setContinuing(false);
    setDismissedDeadline(null);
    setAuthRetryVersion(0);
    setNow(Date.now());
  }, []);

  const endSession = useCallback(() => {
    requestVersion.current += 1;
    clearToken();
    clearStoredSessionStatus();
    resetLocalState();
    setLoading(false);
    setError(null);
  }, [resetLocalState]);

  const applyStatus = useCallback((next: SessionStatus) => {
    const current = sessionRef.current;
    if (current && current.expires_at === next.expires_at) {
      const currentActivity = current.last_activity_at
        ? Date.parse(current.last_activity_at)
        : null;
      const nextActivity = next.last_activity_at ? Date.parse(next.last_activity_at) : null;
      if (currentActivity !== null && nextActivity !== null && nextActivity < currentActivity) {
        return false;
      }
    }

    const currentServerTime = Date.now() + serverOffset.current;
    const incomingServerTime = Date.parse(next.server_time);
    if (
      !current ||
      current.expires_at !== next.expires_at ||
      incomingServerTime > currentServerTime
    ) {
      serverOffset.current = incomingServerTime - Date.now();
    }
    sessionRef.current = next;
    setSession(next);
    setNow(Date.now() + serverOffset.current);
    setContinueError(null);
    return true;
  }, []);

  const loadAuth = useCallback(async () => {
    const version = ++requestVersion.current;
    const token = getToken();
    setContinueError(null);

    if (!token) {
      resetLocalState();
      setLoading(false);
      setError(null);
      return;
    }

    setLoading(true);
    setError(null);
    setUser(null);
    sessionRef.current = null;
    setSession(null);

    try {
      const [me, status] = await Promise.all([getMe(), getSessionStatus()]);
      if (version !== requestVersion.current || getToken() !== token) return;
      setUser(me);
      if (applyStatus(status)) storeSessionStatus(status);
    } catch (caught) {
      if (version !== requestVersion.current || getToken() !== token) return;
      if (caught instanceof ApiError && caught.status === 401) {
        endSession();
        return;
      }
      setError(caught instanceof Error ? caught.message : "Could not load your session.");
      setAuthRetryVersion((version) => version + 1);
    } finally {
      if (version === requestVersion.current) setLoading(false);
    }
  }, [applyStatus, endSession, resetLocalState]);

  useEffect(() => {
    function handleTokenChanged() {
      void loadAuth();
    }

    function handleExpired(event: Event) {
      const sourceToken = (event as CustomEvent<AuthExpiredDetail>).detail?.token;
      if (sourceToken && sourceToken !== getToken()) return;
      endSession();
    }

    function handleStatusChanged(event: Event) {
      const detail = (event as CustomEvent<SessionStatus | null>).detail;
      const next = detail ?? readStoredSessionStatus();
      if (next) {
        applyStatus(next);
      } else if (!getToken()) {
        resetLocalState();
      }
    }

    function handleStorage(event: StorageEvent) {
      if (event.key === TOKEN_KEY || event.key === null) {
        if (event.newValue) {
          void loadAuth();
        } else {
          endSession();
        }
        return;
      }
      if (event.key === SESSION_STATUS_KEY) {
        const next = readStoredSessionStatus();
        if (!getToken()) {
          resetLocalState();
        } else if (!sessionRef.current || (next && sessionRef.current.expires_at !== next.expires_at)) {
          // Another absolute session changed the cached deadlines. The
          // token event is authoritative, but reload defensively in case
          // the tabs observed storage out of order.
          void loadAuth();
        } else if (next) {
          applyStatus(next);
        }
      }
    }

    window.addEventListener(AUTH_TOKEN_CHANGED_EVENT, handleTokenChanged);
    window.addEventListener(AUTH_EXPIRED_EVENT, handleExpired);
    window.addEventListener(SESSION_STATUS_CHANGED_EVENT, handleStatusChanged);
    window.addEventListener("storage", handleStorage);
    void loadAuth();

    return () => {
      window.removeEventListener(AUTH_TOKEN_CHANGED_EVENT, handleTokenChanged);
      window.removeEventListener(AUTH_EXPIRED_EVENT, handleExpired);
      window.removeEventListener(SESSION_STATUS_CHANGED_EVENT, handleStatusChanged);
      window.removeEventListener("storage", handleStorage);
    };
  }, [applyStatus, endSession, loadAuth, resetLocalState]);

  useEffect(() => {
    if (!error || !getToken()) return;
    const retry = window.setTimeout(() => void loadAuth(), 5_000);
    return () => window.clearTimeout(retry);
  }, [authRetryVersion, error, loadAuth]);

  useEffect(() => {
    if (!session) return;
    const tick = () => setNow(Date.now() + serverOffset.current);
    tick();
    const timer = window.setInterval(tick, 1000);
    return () => window.clearInterval(timer);
  }, [session]);

  const idleExpiresAt = session ? Date.parse(session.idle_expires_at) : null;
  const warningAt = session ? Date.parse(session.warning_at) : null;

  useEffect(() => {
    if (idleExpiresAt !== null && now >= idleExpiresAt) endSession();
  }, [endSession, idleExpiresAt, now]);

  const continueSession = useCallback(async () => {
    if (!sessionRef.current?.can_continue || continuing) return;
    const version = requestVersion.current;
    const token = getToken();
    if (!token) return;
    setContinuing(true);
    setContinueError(null);
    try {
      const status = await continueSessionRequest();
      if (
        version !== requestVersion.current ||
        !token ||
        getToken() !== token ||
        sessionRef.current?.expires_at !== status.expires_at
      ) {
        return;
      }
      if (applyStatus(status)) storeSessionStatus(status);
    } catch (caught) {
      if (
        version === requestVersion.current &&
        token === getToken() &&
        caught instanceof ApiError &&
        caught.status === 401
      ) {
        endSession();
      } else if (
        version === requestVersion.current &&
        token === getToken()
      ) {
        setContinueError(
          caught instanceof Error ? caught.message : "Your session could not be continued."
        );
      }
    } finally {
      if (version === requestVersion.current && token === getToken()) {
        setContinuing(false);
      }
    }
  }, [applyStatus, continuing, endSession]);

  const logout = useCallback(() => {
    apiLogout();
    endSession();
  }, [endSession]);

  const remainingSeconds =
    idleExpiresAt === null ? 0 : Math.max(0, Math.ceil((idleExpiresAt - now) / 1000));
  const warningOpen = Boolean(
    session &&
      warningAt !== null &&
      idleExpiresAt !== null &&
      now >= warningAt &&
      now < idleExpiresAt &&
      dismissedDeadline !== session.idle_expires_at
  );

  useEffect(() => {
    if (!warningOpen || !session?.can_continue) return;
    const continueFromActivity = (event: Event) => {
      const target = event.target;
      if (
        target instanceof Element &&
        target.closest('[data-testid="session-expiry-warning"]')
      ) {
        return;
      }
      if (activityContinueInFlight.current) return;
      activityContinueInFlight.current = true;
      void continueSession().finally(() => {
        activityContinueInFlight.current = false;
      });
    };
    // Returning to the tab alone is not activity. A real pointer or keyboard
    // action after the warning renews the idle window, subject to the server's
    // immutable absolute expiry. Activity before the warning remains passive.
    document.addEventListener("pointerdown", continueFromActivity, true);
    document.addEventListener("keydown", continueFromActivity, true);
    return () => {
      document.removeEventListener("pointerdown", continueFromActivity, true);
      document.removeEventListener("keydown", continueFromActivity, true);
    };
  }, [continueSession, session?.can_continue, warningOpen]);

  const value = useMemo<SessionContextValue>(
    () => ({
      user,
      session,
      loading,
      error,
      logout,
      continueSession,
      continuing,
      continueError,
      dismissContinueError: () => setContinueError(null),
      remainingSeconds,
    }),
    [
      user,
      session,
      loading,
      error,
      logout,
      continueSession,
      continuing,
      continueError,
      remainingSeconds,
    ]
  );

  return (
    <SessionContext.Provider value={value}>
      {children}
      {warningOpen && session ? (
        <SessionWarningModal
          status={session}
          remainingSeconds={remainingSeconds}
          continuing={continuing}
          error={continueError}
          onContinue={() => void continueSession()}
          onDismiss={() => setDismissedDeadline(session.idle_expires_at)}
          onDismissError={() => setContinueError(null)}
        />
      ) : null}
    </SessionContext.Provider>
  );
}
