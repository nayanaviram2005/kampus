import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { ApiError } from "../lib/api";
import { useT } from "../lib/i18n";

const P: Record<string, string> = {
  home: "M3 11l9-8 9 8v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z",
  gate: "M4 4h16v16H4zM9 9h6v6H9z",
  wrench: "M14.7 6.3a4 4 0 0 0-5 5L3 18l3 3 6.7-6.7a4 4 0 0 0 5-5l-2.5 2.5-2.2-.5-.5-2.2z",
  file: "M6 2h9l5 5v15H6zM14 2v6h6M9 13h8M9 17h8",
  bell: "M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 21h4",
  mega: "M3 11v3l12 5V6zM15 8a5 5 0 0 1 0 8M5 14l1 6h3l-1-5",
  scan: "M4 8V4h4M16 4h4v4M20 16v4h-4M8 20H4v-4M4 12h16",
  list: "M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01",
  grid: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
  out: "M9 4H4v16h5M16 8l4 4-4 4M20 12H9",
  plus: "M12 5v14M5 12h14",
  back: "M15 5l-7 7 7 7",
  check: "M5 12l5 5 9-10",
  clock: "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 8v4l3 2",
  rupee: "M7 5h10M7 9h10M7 5c6 0 6 8 0 8H6l8 7",
  forum: "M4 5h16v11H9l-5 4zM8 9h8M8 12h5",
  sos: "M12 3l9 16H3zM12 10v4M12 17h.01",
  bus: "M5 5h14a1 1 0 0 1 1 1v10H4V6a1 1 0 0 1 1-1zM4 11h16M7 19v-3M17 19v-3M8 14h.01M16 14h.01",
  shield: "M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6zM9 12l2 2 4-4",
  user: "M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4 21a8 8 0 0 1 16 0",
  dots: "M5 12h.01M12 12h.01M19 12h.01",
  pen: "M4 20l4-1 11-11-3-3L5 16zM14 6l3 3",
  users: "M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2 20a7 7 0 0 1 14 0M16 5a3.5 3.5 0 0 1 0 6M18 20a7 7 0 0 0-3-5.7",
  lang: "M4 5h9M8 3v2M6 9c1 3 4 6 7 7M12 5c-1 4-4 8-8 10M14 20l4-9 4 9M15.5 17h5",
};

export function Icon({ name, size = 24 }: { name: keyof typeof P | string; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={P[name] ?? P.file} />
    </svg>
  );
}

export function Chip({ status }: { status: string }) {
  const { t } = useT();
  const tone =
    ["closed", "returned", "issued", "approved", "resolved", "settled", "answered", "credited"].includes(status)
      ? "ok"
      : ["rejected", "revoked", "expired", "withdrawn"].includes(status)
        ? "bad"
        : ["out", "needs_info", "awaiting_guardian", "awaiting_warden", "awaiting_signature", "awaiting_principal", "escalated"].includes(status)
          ? "warn"
          : "info";
  return <span className={`chip chip--${tone}`}>{t(status)}</span>;
}

export function Empty({ text }: { text?: string }) {
  const { t } = useT();
  return (
    <div className="empty muted">
      <svg viewBox="0 0 80 80" aria-hidden="true">
        <circle cx="40" cy="40" r="32" fill="var(--lav)" />
        <path d="M26 42l9 9 19-21" stroke="var(--violet)" strokeWidth="5" fill="none" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <span>{text ?? t("nothing")}</span>
    </div>
  );
}

export function Loading() {
  return (
    <div className="stack" aria-busy="true">
      <div className="skeleton" />
      <div className="skeleton" />
    </div>
  );
}

export function ErrorBox({ error, retry }: { error: unknown; retry?: () => void }) {
  const { t } = useT();
  const msg = error instanceof ApiError && error.status === 0 ? t("offline") : error instanceof Error ? error.message : String(error);
  return (
    <div className="banner banner--bad" role="alert">
      {msg}{" "}
      {retry && (
        <button className="btn btn--sm" onClick={retry}>
          {t("retry")}
        </button>
      )}
    </div>
  );
}

/** Load something on mount; refresh() reloads. */
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const run = useCallback(() => {
    setLoading(true);
    fn()
      .then((d) => {
        setData(d);
        setError(null);
      })
      .catch(setError)
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(run, [run]);
  return { data, error, loading, refresh: run };
}

// ---- toast ----
type ToastFn = (msg: string, bad?: boolean) => void;
const ToastCtx = createContext<ToastFn>(() => {});
export const useToast = () => useContext(ToastCtx);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toast, setToast] = useState<{ msg: string; bad: boolean } | null>(null);
  const timer = useRef<number>();
  const show: ToastFn = (msg, bad = false) => {
    setToast({ msg, bad });
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setToast(null), 3500);
  };
  return (
    <ToastCtx.Provider value={show}>
      {children}
      {toast && (
        <div className={`toast${toast.bad ? " toast--bad" : ""}`} role="status">
          {toast.msg}
        </div>
      )}
    </ToastCtx.Provider>
  );
}

export function TopBar({ title, back }: { title: string; back?: string }) {
  const { t } = useT();
  return (
    <div className="topbar">
      {back && (
        <Link to={back} className="iconbtn" aria-label={t("back")}>
          <Icon name="back" />
        </Link>
      )}
      <h1>{title}</h1>
    </div>
  );
}

export function Ring({ pct, label, sub }: { pct: number; label: string; sub?: string }) {
  const r = 52;
  const c = 2 * Math.PI * r;
  const off = c * (1 - Math.max(0, Math.min(100, pct)) / 100);
  return (
    <div className="ring">
      <svg viewBox="0 0 132 132" role="img" aria-label={`${label} ${Math.round(pct)}%`}>
        <circle cx="66" cy="66" r={r} fill="none" stroke="var(--violet-soft)" strokeWidth="12" />
        <circle
          cx="66"
          cy="66"
          r={r}
          fill="none"
          stroke="var(--coral)"
          strokeWidth="12"
          strokeLinecap="round"
          strokeDasharray={c}
          strokeDashoffset={off}
        />
      </svg>
      <div className="ring__centre">
        <div>
          <strong>{Math.round(pct)}%</strong>
          <div className="caption">{sub ?? label}</div>
        </div>
      </div>
    </div>
  );
}

export const fmt = (iso?: string | null) =>
  iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "";

export function Week() {
  const { lang } = useT();
  const today = new Date();
  const days = Array.from({ length: 7 }, (_, i) => {
    const d = new Date(today);
    d.setDate(today.getDate() - 3 + i);
    return d;
  });
  const loc = lang === "or" ? "or-IN" : "en-IN";
  return (
    <div className="week" aria-hidden="true">
      {days.map((d, i) => (
        <span key={i} className={i === 3 ? "today" : ""}>
          {d.toLocaleDateString(loc, { weekday: "short" }).slice(0, 3)}
          <b>{d.getDate()}</b>
        </span>
      ))}
    </div>
  );
}
