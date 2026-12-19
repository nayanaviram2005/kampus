import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, get, post } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useAccess } from "../lib/access";
import { useLite } from "../lib/lite";
import { useT } from "../lib/i18n";
import { TwoFactorCard } from "./ops";
import { Empty, ErrorBox, fmt, Loading, Ring, TopBar, useLoad, useToast } from "../ui/ui";

type Due = { head: string; year: string; due: number; paid: number; balance: number; due_date: string; overdue: boolean };

const inr = (n: number) => "₹" + n.toLocaleString("en-IN");

export function Profile() {
  const { t, lang, setLang } = useT();
  const { me, summary, signOut } = useAuth();
  const toast = useToast();
  const [lite, setLite] = useLite();
  const [look, setLook] = useAccess();
  const dues = useLoad(
    () => (me?.kind === "student" ? get<{ items: Due[]; outstanding: number }>("/api/dues") : Promise.resolve(null)),
    [me?.key],
  );
  const [pw, setPw] = useState("");
  const [busy, setBusy] = useState(false);

  async function changePassword(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    try {
      await post("/api/auth/password", { new_password: pw });
      toast("✓");
      await signOut();
    } catch (x) {
      toast(x instanceof Error ? x.message : String(x), true);
    } finally {
      setBusy(false);
    }
  }

  const d = dues.data;
  const total = d ? d.items.reduce((a, i) => a + i.due, 0) : 0;
  const paid = d ? d.items.reduce((a, i) => a + i.paid, 0) : 0;

  return (
    <div className="screen">
      <TopBar title={t("profile")} />
      <div className="card stack">
        <div className="row">
          <span className="initial">{(summary?.name ?? me?.key ?? "?").slice(0, 1).toUpperCase()}</span>
          <div>
            <strong>{summary?.name}</strong>
            <p className="caption">{me?.key}</p>
          </div>
        </div>
        <dl className="kv">
          {summary?.branch && (
            <>
              <dt>Branch</dt>
              <dd>{summary.branch}</dd>
            </>
          )}
          {summary?.residence && (
            <>
              <dt>Residence</dt>
              <dd>{summary.residence.replace("_", " ")}</dd>
            </>
          )}
          {summary?.designation && (
            <>
              <dt>Designation</dt>
              <dd>{summary.designation}</dd>
            </>
          )}
          {me?.kind === "staff" && (
            <>
              <dt>{t("roles")}</dt>
              <dd>{me.roles.join(", ")}</dd>
            </>
          )}
        </dl>
      </div>

      {me?.kind === "student" && (
        <div className="card stack">
          <div className="row row--between">
            <h2>{t("dues")}</h2>
            <Link className="btn btn--cta btn--sm" to="/section/accounts">Pay at Accounts</Link>
          </div>
          {dues.loading && !d && <Loading />}
          {dues.error ? <ErrorBox error={dues.error} retry={dues.refresh} /> : null}
          {d && d.items.length === 0 && <Empty text={t("dues_none")} />}
          {d && d.items.length > 0 && (
            <>
              <div className="row" style={{ gap: 18 }}>
                <Ring pct={total ? (paid / total) * 100 : 100} label={t("paid")} />
                <div>
                  <p className="caption">{t("outstanding")}</p>
                  <strong style={{ fontSize: 22 }}>{inr(d.outstanding)}</strong>
                </div>
              </div>
              <div className="list">
                {d.items.map((i) => (
                  <div key={i.head + i.year} className="stack" style={{ gap: 6 }}>
                    <div className="row row--between">
                      <strong>{i.head}</strong>
                      {i.balance === 0 ? <span className="chip chip--ok">{t("paid")}</span> : i.overdue ? <span className="chip chip--bad">{t("overdue")}</span> : <span className="chip">{fmt(i.due_date)}</span>}
                    </div>
                    <div className="track" aria-label={`${inr(i.paid)} of ${inr(i.due)}`}>
                      <i style={{ width: `${i.due ? (i.paid / i.due) * 100 : 100}%` }} />
                    </div>
                    <p className="caption">
                      {inr(i.paid)} / {inr(i.due)}
                    </p>
                  </div>
                ))}
              </div>
            </>
          )}
        </div>
      )}

      <div className="card stack">
        <label className="switch">
          <input type="checkbox" checked={lite} onChange={(e) => setLite(e.target.checked)} />
          <span>
            <strong>{t("lite")}</strong>
            <span className="caption" style={{ display: "block" }}>{t("lite_help")}</span>
          </span>
        </label>
        {([["large", "Larger text and buttons"], ["contrast", "Stronger outlines"], ["still", "No animation"]] as const).map(([k, label]) => (
          <label key={k} className="switch">
            <input type="checkbox" checked={look[k]} onChange={(e) => setLook({ [k]: e.target.checked })} />
            <span><strong>{label}</strong></span>
          </label>
        ))}
        <label className="switch">
          <input type="checkbox" checked={lang === "or"} onChange={(e) => setLang(e.target.checked ? "or" : "en")} />
          <span>
            <strong>ଓଡ଼ିଆ</strong>
            <span className="caption" style={{ display: "block" }}>English / ଓଡ଼ିଆ</span>
          </span>
        </label>
      </div>

      {me?.kind === "staff" && <TwoFactorCard />}

      <form className="card stack" onSubmit={changePassword}>
        <h2>{t("password_change")}</h2>
        <label className="field">
          <span>{t("new_password")}</span>
          <input className="input" type="password" autoComplete="new-password" minLength={8} required value={pw} onChange={(e) => setPw(e.target.value)} />
        </label>
        <button className="btn btn--primary" disabled={busy}>{t("save")}</button>
      </form>

      <button className="btn" onClick={signOut}>{t("signout")}</button>
    </div>
  );
}

// ---------- phone simulator (dev): a feature-phone student texting the campus ----------

type Sms = { id: number; to: string; body: string; at: string };
type Sample = { registration_no: string; name: string; mobile: string };
type Line = { key: string; out: boolean; text: string; at: number };

const QUICK = ["HELP", "STATUS", "PASS 2", "COMPLAIN electrical fan not working in my room"];

export function PhoneSim() {
  const { t } = useT();
  const toast = useToast();
  const [mobile, setMobile] = useState("");
  const [text, setText] = useState("");
  const [sent, setSent] = useState<Line[]>([]);
  const [busy, setBusy] = useState(false);
  const people = useLoad(() => api<{ items: Sample[] }>("GET", "/api/dev/students", undefined, { auth: false }), []);
  const inbox = useLoad(
    () => api<{ gateway_up: boolean; items: Sms[] }>("GET", `/api/dev/sms${mobile ? `?mobile=${encodeURIComponent(mobile)}` : ""}`, undefined, { auth: false }),
    [mobile],
  );

  async function gateway(up: boolean) {
    await api("POST", "/api/dev/sms/gateway", { up }, { auth: false });
    inbox.refresh();
  }
  async function tick() {
    try {
      const r = await api<Record<string, number>>("POST", "/api/dev/tick", {}, { auth: false });
      toast(`sent ${r.sent} · retry ${r.retry} · dead ${r.dead}`);
      inbox.refresh();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : String(e), true);
    }
  }
  async function send(msg: string) {
    if (!mobile || !msg.trim()) return;
    setBusy(true);
    setSent((x) => [...x, { key: crypto.randomUUID(), out: true, text: msg, at: Date.now() }]);
    try {
      await api("POST", "/api/sms/inbound", { from_mobile: mobile, text: msg, message_id: crypto.randomUUID() }, { auth: false });
      setText("");
      inbox.refresh();
    } catch (e) {
      toast(e instanceof ApiError ? e.message : String(e), true);
    } finally {
      setBusy(false);
    }
  }

  const thread: Line[] = [
    ...sent,
    ...(inbox.data?.items ?? []).map((m) => ({ key: "m" + m.id, out: false, text: m.body, at: new Date(m.at).getTime() })),
  ].sort((a, b) => a.at - b.at);

  return (
    <div className="auth" style={{ maxWidth: 560 }}>
      <h1>{t("phone_sim")}</h1>
      {inbox.error ? <ErrorBox error={inbox.error} /> : null}
      <div className="card stack">
        <label className="field">
          <span>Student phone</span>
          <select className="input" value={mobile} onChange={(e) => { setMobile(e.target.value); setSent([]); }}>
            <option value="">{t("choose")}</option>
            {people.data?.items.map((p) => (
              <option key={p.mobile} value={p.mobile}>
                {p.name} · {p.mobile}
              </option>
            ))}
          </select>
        </label>
        <label className="switch">
          <input type="checkbox" checked={inbox.data?.gateway_up ?? true} onChange={(e) => gateway(e.target.checked)} />
          <span>
            <strong>{t("gateway")}</strong>
            <span className="caption" style={{ display: "block" }}>
              {inbox.data?.gateway_up === false ? "down: updates wait and retry" : "up"}
            </span>
          </span>
        </label>
        <div className="row">
          <button className="btn btn--primary" onClick={tick}>{t("run_worker")}</button>
          <button className="btn" onClick={inbox.refresh}>{t("retry")}</button>
        </div>
      </div>

      <div className="phone" aria-label="Phone">
        {!mobile && <p className="caption" style={{ color: "#a3a0cc", textAlign: "center" }}>Choose a student phone</p>}
        {mobile && thread.length === 0 && <p className="caption" style={{ color: "#a3a0cc", textAlign: "center" }}>No messages yet. Try HELP.</p>}
        {thread.map((m) => (
          <div key={m.key} className={`sms${m.out ? " sms--out" : ""}`}>
            {m.text}
            <small>{new Date(m.at).toLocaleTimeString(undefined, { timeStyle: "short" })}</small>
          </div>
        ))}
        <div className="row" style={{ flexWrap: "wrap", gap: 6, marginTop: 6 }}>
          {QUICK.map((q) => (
            <button key={q} className="chip" style={{ border: 0, cursor: "pointer" }} disabled={!mobile || busy} onClick={() => send(q)}>
              {q.split(" ").slice(0, 2).join(" ")}
            </button>
          ))}
        </div>
        <form className="row" onSubmit={(e) => { e.preventDefault(); send(text); }}>
          <input className="input" style={{ minHeight: 40 }} placeholder="Type a command" value={text} onChange={(e) => setText(e.target.value)} disabled={!mobile} />
          <button className="btn btn--primary btn--sm" disabled={!mobile || busy}>Send</button>
        </form>
      </div>
    </div>
  );
}
