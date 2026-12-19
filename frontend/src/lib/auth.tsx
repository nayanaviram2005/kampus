import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, get, getToken, post, setToken, setUnauthorisedHandler } from "./api";
import { flushQueue } from "./queue";
import { useToast } from "../ui/ui";

export type Me = {
  kind: "student" | "staff";
  key: string;
  roles: string[];
  must_change_password: boolean;
  must_enroll_2fa?: boolean;
};

export type Summary = { name: string; language: string; designation?: string; residence?: string; branch?: string };

type Ctx = {
  me: Me | null;
  summary: Summary | null;
  ready: boolean;
  signIn: (identifier: string, password: string, code?: string) => Promise<Me>;
  signOut: () => Promise<void>;
};

const AuthCtx = createContext<Ctx>(null as never);
export const useAuth = () => useContext(AuthCtx);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [ready, setReady] = useState(false);
  const [summary, setSummary] = useState<Summary | null>(null);
  const toast = useToast();

  const drop = useCallback(() => {
    setToken(null);
    setMe(null);
    setSummary(null);
    // saved API copies belong to the person who just left
    if ("caches" in window) caches.delete("campus-api-v1").catch(() => {});
  }, []);

  // Who is signed in (for the greeting), and send anything saved while offline.
  useEffect(() => {
    if (!me) return;
    get<Summary>("/api/me/summary").then(setSummary).catch(() => {});
    const send = () =>
      flushQueue(me.key).then((r) => {
        if (r.sent.length) toast(`✓ ${r.sent.length} sent`);
        r.refused.forEach((x) => toast(`${x.label}: ${x.why}`, true));
      });
    send();
    window.addEventListener("online", send);
    const timer = window.setInterval(send, 30000);
    return () => {
      window.removeEventListener("online", send);
      window.clearInterval(timer);
    };
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [me]);

  useEffect(() => {
    setUnauthorisedHandler(drop);
    if (!getToken()) {
      setReady(true);
      return;
    }
    get<Me>("/api/auth/me")
      .then(setMe)
      .catch(() => {})
      .finally(() => setReady(true));
  }, [drop]);

  const signIn = async (identifier: string, password: string, code?: string) => {
    const r = await api<Me & { token: string }>(
      "POST",
      "/api/auth/login",
      { identifier: identifier.trim(), password, ...(code ? { code } : {}) },
      { auth: false },
    );
    setToken(r.token);
    const next: Me = { kind: r.kind, key: r.key, roles: r.roles, must_change_password: r.must_change_password, must_enroll_2fa: r.must_enroll_2fa };
    setMe(next);
    return next;
  };

  const signOut = async () => {
    try {
      await post("/api/auth/logout");
    } catch {
      /* already gone */
    }
    drop();
  };

  return <AuthCtx.Provider value={{ me, summary, ready, signIn, signOut }}>{children}</AuthCtx.Provider>;
}

export const isStaff = (me: Me | null) => me?.kind === "staff";
