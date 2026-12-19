import { useState, type FormEvent } from "react";
import { Link, Navigate, useNavigate, useParams } from "react-router-dom";
import { api, ApiError, get, post } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useT } from "../lib/i18n";
import { Chip, Empty, ErrorBox, fmt, Icon, Loading, Ring, TopBar, useLoad, useToast, Week } from "../ui/ui";

export function Login() {
  const { me, signIn } = useAuth();
  const { t, lang, setLang } = useT();
  const nav = useNavigate();
  const [id, setId] = useState("");
  const [pw, setPw] = useState("");
  const [code, setCode] = useState("");
  const [needCode, setNeedCode] = useState(false);
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  if (me) return <Navigate to={me.kind === "staff" ? "/staff" : "/"} replace />;

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr("");
    try {
      const m = await signIn(id, pw, code || undefined);
      nav(m.kind === "staff" ? "/staff" : "/", { replace: true });
    } catch (x) {
      if (x instanceof ApiError && x.status === 401 && x.message.includes("two-factor")) {
        setNeedCode(true);
        setErr("Enter the 6-digit code from your authenticator app.");
        return;
      }
      setErr(x instanceof ApiError ? (x.status === 401 ? t("wrong") : x.status === 0 ? t("offline") : x.message) : String(x));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth">
      <div className="brand">
        <span className="brand__mark">
          <Icon name="home" size={28} />
        </span>
        <div>
          <h1>{t("app")}</h1>
          <p className="caption">BPUT · TAT</p>
        </div>
      </div>
      <form className="card stack stack--lg" onSubmit={submit}>
        <label className="field">
          <span>{t("id")}</span>
          <input className="input" autoComplete="username" inputMode="text" required value={id} onChange={(e) => setId(e.target.value)} />
        </label>
        <label className="field">
          <span>{t("password")}</span>
          <input className="input" type="password" autoComplete="current-password" required value={pw} onChange={(e) => setPw(e.target.value)} />
        </label>
        {needCode && (
          <label className="field">
            <span>Authenticator code (or a recovery code)</span>
            <input className="input" autoComplete="one-time-code" maxLength={12} required value={code} onChange={(e) => setCode(e.target.value)} />
          </label>
        )}
        {err && <p className="error" role="alert">{err}</p>}
        <button className="btn btn--cta btn--block" disabled={busy}>{t("signin")}</button>
      </form>
      <Link className="btn btn--ghost" to="/activate">
        First time? Set up your account
      </Link>
      <Link className="btn btn--ghost" to="/ask">
        Not a student yet? Ask us a question
      </Link>
      <Link className="btn btn--ghost" to="/apply">
        Apply for admission
      </Link>
      <button className="btn btn--ghost" onClick={() => setLang(lang === "en" ? "or" : "en")}>
        {t("language")}
      </button>
    </div>
  );
}

export function Activate() {
  const nav = useNavigate();
  const toast = useToast();
  const [f, setF] = useState({ registration_no: "", date_of_birth: "", mobile_last4: "", password: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof f) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr("");
    try {
      await api("POST", "/api/auth/activate", f, { auth: false });
      toast("Account ready. Sign in with your new password.");
      nav("/login", { replace: true });
    } catch (x) {
      setErr(x instanceof ApiError ? (x.status === 0 ? "You are offline" : x.message) : String(x));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="auth">
      <h1>Set up your account</h1>
      <p className="caption">Students only. Staff receive their first password from the office.</p>
      <form className="card stack stack--lg" onSubmit={submit}>
        <label className="field">
          <span>Registration number</span>
          <input className="input" inputMode="numeric" maxLength={10} required value={f.registration_no} onChange={set("registration_no")} />
        </label>
        <label className="field">
          <span>Date of birth</span>
          <input className="input" type="date" required value={f.date_of_birth} onChange={set("date_of_birth")} />
        </label>
        <label className="field">
          <span>Last 4 digits of your registered mobile</span>
          <input className="input" inputMode="numeric" maxLength={4} minLength={4} required value={f.mobile_last4} onChange={set("mobile_last4")} />
        </label>
        <label className="field">
          <span>Choose a password (8+ characters)</span>
          <input className="input" type="password" autoComplete="new-password" minLength={8} required value={f.password} onChange={set("password")} />
        </label>
        {err && <p className="error" role="alert">{err}</p>}
        <button className="btn btn--cta btn--block" disabled={busy}>Create account</button>
      </form>
      <Link className="btn btn--ghost" to="/login">Back to sign in</Link>
    </div>
  );
}

export function ChangePassword() {
  const { t } = useT();
  const { signOut } = useAuth();
  const [pw, setPw] = useState("");
  const [err, setErr] = useState("");
  async function submit(e: FormEvent) {
    e.preventDefault();
    try {
      await post("/api/auth/password", { new_password: pw });
      await signOut();
    } catch (x) {
      setErr(x instanceof Error ? x.message : String(x));
    }
  }
  return (
    <div className="auth">
      <form className="card stack stack--lg" onSubmit={submit}>
        <p>{t("must_change")}</p>
        <label className="field">
          <span>{t("new_password")}</span>
          <input className="input" type="password" autoComplete="new-password" required minLength={8} value={pw} onChange={(e) => setPw(e.target.value)} />
        </label>
        {err && <p className="error" role="alert">{err}</p>}
        <button className="btn btn--cta">{t("save")}</button>
      </form>
    </div>
  );
}

type NoticeBrief = { id: number; title: string; priority: string; published_at: string; requires_ack: boolean; read: boolean; acknowledged: boolean };

export function Home() {
  const { t } = useT();
  const notices = useLoad(() => get<{ items: NoticeBrief[] }>("/api/notices?unread=true"), []);
  type Item = { reference: string; status: string; kind: string; title: string; sub: string };
  const mine = useLoad(async () => {
    const one = (u: string, kind: string, f: (r: Record<string, string>) => [string, string]) =>
      get<{ items: Record<string, string>[] }>(u)
        .then((x) =>
          x.items.map((r): Item => {
            const [title, sub] = f(r);
            return { reference: r.reference, status: r.status, kind, title, sub };
          }),
        )
        .catch(() => [] as Item[]);
    const [c, g, r] = await Promise.all([
      one("/api/complaints", "complaints", (x) => [t(x.category), x.place ?? ""]),
      one("/api/gatepasses", "gate", (x) => [`${t(x.type)} · ${x.destination}`, fmt(x.from_at)]),
      one("/api/certificates", "certificates", (x) => [x.title, x.purpose ?? ""]),
    ]);
    return [...c, ...g, ...r];
  }, []);
  const all = mine.data ?? [];
  const finished = ["closed", "returned", "issued", "rejected", "withdrawn", "expired", "revoked"];
  const done = all.filter((x) => finished.includes(x.status)).length;
  const open = all.length - done;
  const pct = all.length ? (done / all.length) * 100 : 100;
  const unread = notices.data?.items.length ?? 0;
  const tiles = [
    { to: "/gate", icon: "gate", tint: "lav", title: t("gate"), sub: t("new_pass") },
    { to: "/complaints", icon: "wrench", tint: "sky", title: t("complaints"), sub: t("new_complaint") },
    { to: "/certificates", icon: "file", tint: "peach", title: t("certificates"), sub: t("new_cert") },
    { to: "/notices", icon: "mega", tint: "rose", title: t("notices"), sub: `${unread} ${t("unread").toLowerCase()}` },
  ];
  return (
    <div className="screen">
      <Week />
      <div className="hero">
        <div className="hero__row">
          <div>
            <p className="caption">{t("open_tasks")}</p>
            <h1>{open}</h1>
            <p className="caption">{done} / {all.length}</p>
          </div>
          <Ring pct={pct} label="done" />
        </div>
        <svg className="hero__art" viewBox="0 0 140 140" aria-hidden="true">
          <circle cx="110" cy="30" r="46" fill="#fff" opacity=".07" />
          <circle cx="30" cy="130" r="40" fill="#fff" opacity=".06" />
        </svg>
      </div>
      <div className="tiles">
        {tiles.map((x) => (
          <Link key={x.to} to={x.to} className={`tile tint tint--${x.tint}`}>
            <span className="tile__icon">
              <Icon name={x.icon} size={20} />
            </span>
            <span>
              <strong>{x.title}</strong>
              <span className="caption">{x.sub}</span>
            </span>
          </Link>
        ))}
      </div>
      <div className="split split--2">
        <div className="stack">
          <h2>{t("recent")}</h2>
          {all.length === 0 && <Empty />}
          <div className="list">
            {all.slice(0, 6).map((x) => (
              <Link key={x.reference} className="item" to={`/${x.kind}/${x.reference}`}>
                <span className="avatar">
                  <Icon name={x.kind === "gate" ? "gate" : x.kind === "complaints" ? "wrench" : "file"} size={20} />
                </span>
                <span className="meta">
                  <strong>{x.title}</strong>
                  <span className="caption">{x.reference} · {x.sub}</span>
                </span>
                <Chip status={x.status} />
              </Link>
            ))}
          </div>
        </div>
        <div className="stack">
          <h2>{t("notices")}</h2>
          {unread === 0 && <Empty />}
          <div className="list">
            {notices.data?.items.slice(0, 4).map((n) => (
              <Link key={n.id} to={`/notices/${n.id}`} className="item item--unread">
                <span className="avatar">
                  <Icon name="mega" size={20} />
                </span>
                <span className="meta">
                  <strong>{n.title}</strong>
                  <span className="caption">{fmt(n.published_at)}</span>
                </span>
                <span />
              </Link>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

// ---------- inbox: notifications and notices ----------

type Notif = { id: number; text: string; at: string; read: boolean; acted: boolean };

export function Inbox() {
  const { t } = useT();
  const toast = useToast();
  const { data, error, loading, refresh } = useLoad(() => get<{ unread: number; items: Notif[] }>("/api/notifications"), []);
  async function open(n: Notif) {
    if (n.read) return;
    try {
      await post(`/api/notifications/${n.id}/read`);
      refresh();
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), true);
    }
  }
  return (
    <div className="screen">
      <TopBar title={t("inbox")} />
      {loading && !data && <Loading />}
      {error ? <ErrorBox error={error} retry={refresh} /> : null}
      {data && data.items.length === 0 && <Empty />}
      <div className="list">
        {data?.items.map((n) => (
          <button key={n.id} className={`item${n.read ? "" : " item--unread"}`} style={{ textAlign: "left", font: "inherit" }} onClick={() => open(n)}>
            <span className="avatar">
              <Icon name="bell" />
            </span>
            <span className="meta">
              <strong style={{ fontWeight: n.read ? 500 : 700 }}>{n.text}</strong>
              <span className="caption">{fmt(n.at)}</span>
            </span>
            <span />
          </button>
        ))}
      </div>
    </div>
  );
}

export function NoticeList() {
  const { t } = useT();
  const { data, error, loading, refresh } = useLoad(() => get<{ items: NoticeBrief[] }>("/api/notices"), []);
  return (
    <div className="screen">
      <TopBar title={t("notices")} />
      {loading && !data && <Loading />}
      {error ? <ErrorBox error={error} retry={refresh} /> : null}
      {data && data.items.length === 0 && <Empty />}
      <div className="list">
        {data?.items.map((n) => (
          <Link key={n.id} to={`/notices/${n.id}`} className={`item${n.read ? "" : " item--unread"}`}>
            <span className="avatar">
              <Icon name="mega" />
            </span>
            <span className="meta">
              <strong>{n.title}</strong>
              <span className="caption">{fmt(n.published_at)}</span>
            </span>
            {n.priority === "urgent" ? <span className="chip chip--bad">!</span> : n.requires_ack && !n.acknowledged ? <span className="chip chip--warn">{t("ack")}</span> : <span />}
          </Link>
        ))}
      </div>
    </div>
  );
}

export function NoticeRead() {
  const { id } = useParams();
  const { t } = useT();
  const toast = useToast();
  const { data, error, loading, refresh } = useLoad(() => get<NoticeBrief & { body: string }>(`/api/notices/${id}`), [id]);
  async function ack() {
    try {
      await post(`/api/notices/${id}/acknowledge`);
      refresh();
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), true);
    }
  }
  return (
    <div className="screen">
      <TopBar title={data?.title ?? t("notices")} back="/notices" />
      {loading && !data && <Loading />}
      {error ? <ErrorBox error={error} retry={refresh} /> : null}
      {data && (
        <>
          <p className="caption">{fmt(data.published_at)}</p>
          <div className="card" style={{ whiteSpace: "pre-wrap" }}>{data.body}</div>
          {data.requires_ack &&
            (data.acknowledged ? (
              <span className="chip chip--ok">{t("acked")}</span>
            ) : (
              <button className="btn btn--cta btn--block" onClick={ack}>{t("ack")}</button>
            ))}
        </>
      )}
    </div>
  );
}

// ---------- public pages (no login) ----------

export function Verify() {
  const { code = "" } = useParams();
  const { t } = useT();
  const { data, error, loading } = useLoad(
    () => api<Record<string, string | boolean>>("GET", `/api/verify/${encodeURIComponent(code)}`, undefined, { auth: false }),
    [code],
  );
  return (
    <div className="auth">
      <h1>{t("verify_title")}</h1>
      {loading && <Loading />}
      {error ? <ErrorBox error={error} /> : null}
      {data && (
        <>
          <div className={`verdict ${data.valid ? "verdict--ok" : "verdict--bad"}`}>{data.valid ? "✓ " + t("verify_ok") : "✕ " + t("verify_bad")}</div>
          {data.valid ? (
            <dl className="kv card">
              <dt>No.</dt><dd>{String(data.certificate_no)}</dd>
              <dt>{t("type")}</dt><dd>{String(data.title)}</dd>
              <dt>Name</dt><dd>{String(data.student)}</dd>
              <dt>Reg.</dt><dd>{String(data.registration_no_masked)}</dd>
              <dt>Issued</dt><dd>{String(data.issued_on)}</dd>
            </dl>
          ) : (
            <p className="muted">{String(data.reason ?? "")}</p>
          )}
        </>
      )}
    </div>
  );
}

export function Guardian() {
  const { token = "" } = useParams();
  const { t } = useT();
  const [done, setDone] = useState<string | null>(null);
  const [err, setErr] = useState("");
  const { data, error, loading } = useLoad(
    () => api<Record<string, string>>("GET", `/api/guardian-consent/${encodeURIComponent(token)}`, undefined, { auth: false }),
    [token],
  );
  async function decide(approve: boolean) {
    try {
      await api("POST", `/api/guardian-consent/${encodeURIComponent(token)}`, { approve }, { auth: false });
      setDone(approve ? "approved" : "declined");
    } catch (x) {
      setErr(x instanceof Error ? x.message : String(x));
    }
  }
  return (
    <div className="auth">
      <h1>{t("guardian_title")}</h1>
      {loading && <Loading />}
      {error ? <ErrorBox error={error} /> : null}
      {data && !done && (
        <div className="card stack">
          <dl className="kv">
            <dt>Student</dt><dd>{data.student}</dd>
            <dt>{t("type")}</dt><dd>{t(data.type)}</dd>
            <dt>{t("destination")}</dt><dd>{data.destination}</dd>
            <dt>{t("reason")}</dt><dd>{data.reason}</dd>
            <dt>When</dt><dd>{data.window}</dd>
          </dl>
          {err && <p className="error" role="alert">{err}</p>}
          <div className="row">
            <button className="btn btn--primary" style={{ flex: 1 }} onClick={() => decide(true)}>{t("approve")}</button>
            <button className="btn btn--danger" style={{ flex: 1 }} onClick={() => decide(false)}>{t("decline")}</button>
          </div>
        </div>
      )}
      {done && <div className="verdict verdict--ok">{t("thanks")}</div>}
    </div>
  );
}

export { Chip };
