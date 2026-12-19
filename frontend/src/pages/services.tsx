import { askText } from "../ui/ask";
import { useEffect, useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApiError, fileUrl, get, post } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Chip, Empty, ErrorBox, fmt, Icon, Loading, TopBar, useLoad, useToast } from "../ui/ui";

export const inr = (n: number) => "₹" + n.toLocaleString("en-IN");
const msg = (e: unknown) => (e instanceof ApiError ? (e.status === 0 ? "You are offline." : e.message) : String(e));
const has = (roles: string[] | undefined, ...r: string[]) => !!roles?.some((x) => r.includes(x));

function useAction() {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  async function run<T>(fn: () => Promise<T>, ok?: string): Promise<T | undefined> {
    setBusy(true);
    try {
      const r = await fn();
      if (ok) toast(ok);
      return r;
    } catch (e) {
      toast(msg(e), true);
    } finally {
      setBusy(false);
    }
  }
  return { busy, run };
}

async function openPdf(path: string) {
  window.open(await fileUrl(path), "_blank");
}

// ---------------------------------------------------------------- hub

type Tile = { to: string; icon: string; title: string; sub: string; tint: string; show?: boolean };

export function More() {
  const { me } = useAuth();
  const r = me?.roles;
  const staff = me?.kind === "staff";
  const student: Tile[] = [
    { to: "/certificates", icon: "file", title: "Certificates", sub: "Bonafide, TC, letters", tint: "peach" },
    { to: "/finance", icon: "rupee", title: "Money requests", sub: "Refunds, concessions, disputes", tint: "lav" },
    { to: "/notices", icon: "mega", title: "Notices", sub: "From the college", tint: "rose" },
    { to: "/forum", icon: "forum", title: "Student forum", sub: "Raise and vote on issues", tint: "sky" },
    { to: "/transport", icon: "bus", title: "Transport", sub: "Routes and delays", tint: "mint" },
    { to: "/visitors", icon: "users", title: "Visitors", sub: "Register a guest", tint: "lav" },
    { to: "/safety", icon: "sos", title: "Safety and help", sub: "SOS, contacts, report privately", tint: "rose" },
    { to: "/attendance", icon: "check", title: "My attendance", sub: "Subject-wise, with warnings", tint: "mint" },
    { to: "/marks", icon: "file", title: "My marks", sub: "Internal and semester", tint: "peach" },
    { to: "/clubs", icon: "users", title: "Clubs", sub: "Openings, auditions, events", tint: "lav" },
    { to: "/timetable", icon: "clock", title: "Timetable", sub: "Classes and teacher messages", tint: "sky" },
    { to: "/assignments", icon: "pen", title: "Assignments", sub: "Submit and see marks", tint: "peach" },
    { to: "/leave", icon: "file", title: "Leave", sub: "Medical, personal, duty", tint: "mint" },
    { to: "/exams", icon: "file", title: "Exams and results", sub: "Register, hall ticket, results", tint: "rose" },
    { to: "/calendar", icon: "clock", title: "Calendar", sub: "Next 30 days in one list", tint: "lav" },
    { to: "/mess", icon: "list", title: "Mess", sub: "Menu, feedback, rebate", tint: "peach" },
    { to: "/library", icon: "file", title: "Library", sub: "Search, renew, fines", tint: "sky" },
    { to: "/lost-found", icon: "scan", title: "Lost and found", sub: "Post or claim", tint: "mint" },
    { to: "/discipline", icon: "shield", title: "Discipline and local guardian", sub: "My record, appeals, emergency contact", tint: "rose" },
    { to: "/reading", icon: "file", title: "Reading room seat", sub: "Book a seat in the library", tint: "mint" },
    { to: "/directory", icon: "users", title: "Who to ask", sub: "Staff, posts and emails", tint: "sky" },
    { to: "/placements", icon: "users", title: "Placements", sub: "Drives and internships", tint: "rose" },
    { to: "/report", icon: "shield", title: "Report privately", sub: "Only the grievance officer reads it", tint: "sky" },
    { to: "/privacy", icon: "shield", title: "Privacy", sub: "Your consents and data", tint: "sky" },
  ];
  const staffTiles: Tile[] = [
    { to: "/staff/teach", icon: "check", title: "My classes", sub: "Attendance and marks", tint: "mint", show: has(r, "faculty", "hod", "admin", "super_admin") },
    { to: "/staff/leave", icon: "file", title: "Leave requests", sub: "Approve or decline", tint: "mint", show: has(r, "proctor", "hod", "admin", "super_admin") },
    { to: "/staff/exams", icon: "file", title: "Exams", sub: "Schedules, hall tickets, door check", tint: "rose", show: has(r, "hod", "admin", "super_admin", "faculty") },
    { to: "/staff/mess", icon: "list", title: "Mess", sub: "Menu, feedback, rebates", tint: "peach", show: has(r, "mess_manager", "admin", "super_admin") },
    { to: "/staff/library", icon: "file", title: "Library desk", sub: "Issue, return, fines", tint: "sky", show: has(r, "librarian", "admin", "super_admin") },
    { to: "/staff/placements", icon: "users", title: "Placements", sub: "Post drives, see applicants", tint: "lav", show: has(r, "hod", "principal", "vice_principal", "admin", "super_admin") },
    { to: "/lost-found", icon: "scan", title: "Lost and found", sub: "Items handed in", tint: "mint" },
    { to: "/staff/discipline", icon: "shield", title: "Discipline", sub: "Record actions, decide appeals", tint: "rose", show: has(r, "warden", "proctor", "principal", "vice_principal", "grievance", "admin", "super_admin") },
    { to: "/staff/reading", icon: "file", title: "Reading rooms", sub: "Rooms and seats", tint: "mint", show: has(r, "librarian", "admin", "super_admin") },
    { to: "/directory", icon: "users", title: "Who to ask", sub: "Staff, posts and emails", tint: "sky" },
    { to: "/staff/today", icon: "list", title: "My day", sub: "Classes, duties and lab slots today", tint: "sky" },
    { to: "/staff/lend", icon: "users", title: "Lend my duties", sub: "Hand a role to a colleague while you are away", tint: "mint", show: has(r, "hod", "proctor", "warden", "clerk", "accounts", "librarian", "mess_manager", "exam_cell", "placement", "estates", "stores", "hr_officer", "research", "alumni", "activities", "vice_principal") },
    { to: "/staff/setup", icon: "file", title: "Subjects and teachers", sub: "Who teaches what", tint: "peach", show: has(r, "hod", "admin", "super_admin") },
    { to: "/staff/clubs", icon: "users", title: "Clubs and leaders", sub: "Create clubs, appoint leaders", tint: "lav", show: has(r, "admin", "super_admin") },
    { to: "/staff/roles", icon: "shield", title: "Roles and access", sub: "Who may do what", tint: "rose", show: has(r, "admin", "super_admin") },
    { to: "/staff/counter", icon: "rupee", title: "Accounts counter", sub: "Payments, queue, scholarships", tint: "lav", show: has(r, "accounts", "admin", "super_admin", "principal") },
    { to: "/staff/finance", icon: "rupee", title: "Money requests", sub: "Refunds and concessions", tint: "peach", show: has(r, "accounts", "admin", "super_admin", "principal") },
    { to: "/staff/signing", icon: "pen", title: "Sign certificates", sub: "Letters waiting for signature", tint: "rose", show: has(r, "principal", "vice_principal", "super_admin") },
    { to: "/staff/grievances", icon: "shield", title: "Private reports", sub: "Confidential cases", tint: "sky", show: has(r, "grievance", "super_admin") },
    { to: "/staff/safety", icon: "sos", title: "Safety alerts", sub: "SOS, roll call, visitors", tint: "rose", show: has(r, "warden", "guard", "admin", "super_admin", "proctor") },
    { to: "/staff/forum", icon: "forum", title: "Forum moderation", sub: "Reports and replies", tint: "sky", show: has(r, "admin", "super_admin", "warden", "hod", "principal") },
    { to: "/staff/transport", icon: "bus", title: "Transport", sub: "Routes and delay notices", tint: "mint", show: has(r, "admin", "super_admin") },
    { to: "/staff/data", icon: "shield", title: "Data and retention", sub: "Requests, access log", tint: "lav", show: has(r, "admin", "super_admin") },
    { to: "/notices", icon: "mega", title: "Notices", sub: "Read notices", tint: "rose" },
    { to: "/safety", icon: "sos", title: "Help numbers", sub: "Emergency contacts", tint: "sky" },
  ];
  const tiles = [
    { to: "/sections", icon: "grid", title: "Sections", sub: "Every college office in one place", tint: "lav" },
    { to: "/id-card", icon: "user", title: "My ID card", sub: "Digital card with QR", tint: "sky" },
    ...(staff ? [{ to: "/staff/id-check", icon: "scan", title: "Check an ID card", sub: "Scan or paste a card code", tint: "mint" }] : []),
    ...(staff ? [] : [{ to: "/my-day", icon: "clock", title: "My day", sub: "Classes, deadlines, what needs you", tint: "mint" }, { to: "/parent-links", icon: "users", title: "Share with a parent", sub: "A read-only link you control", tint: "sky" }]),
    ...(staff ? [] : [{ to: "/wallet", icon: "file", title: "My documents", sub: "Receipts, tickets, certificates", tint: "peach" }]),
    ...(staff ? staffTiles : student),
  ].filter((t) => t.show !== false);
  return (
    <div className="screen">
      <TopBar title="More" />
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
    </div>
  );
}

// ---------------------------------------------------------------- student: fees

type Due = { id: number; head: string; year: string; due: number; paid: number; balance: number; due_date: string; overdue: boolean };
type Receipt = { receipt_no: string; amount: number; mode: string; head: string; paid_at: string; status: string };
type Sch = { id: number; scheme: string; year: string; status: string; expected: number | null; credited: number | null; note: string | null; history: { at: string; status: string; note?: string }[] };
type Token = { id: number; purpose: string; number: number; status: string; ahead: number; wait_minutes: number };
type FeesData = { items: Due[]; outstanding: number; receipts: Receipt[]; scholarships: Sch[]; tokens: Token[] };

const PURPOSES: [string, string][] = [
  ["fees", "Fees"],
  ["scholarship", "Scholarship"],
  ["certificates", "Certificates"],
  ["other", "Other"],
];

export function Fees() {
  const d = useLoad(() => get<FeesData>("/api/fees"), []);
  const nav = useNavigate();
  const { busy, run } = useAction();
  const [open, setOpen] = useState<number | null>(null);
  const [amount, setAmount] = useState("");

  // the line moves while you wait, so keep the token fresh
  useEffect(() => {
    const t = setInterval(() => d.data?.tokens.length && d.refresh(), 20000);
    return () => clearInterval(t);
  });

  async function pay(due: Due) {
    const r = await run(() => post<{ pay_url: string }>("/api/fees/pay", { due_id: due.id, amount: Number(amount) }));
    if (!r) return;
    if (r.pay_url.startsWith("/")) nav(r.pay_url);
    else window.location.href = r.pay_url;
  }
  async function token(purpose: string) {
    await run(() => post("/api/queue/tokens", { purpose }), "Token taken");
    d.refresh();
  }
  async function cancel(id: number) {
    await run(() => post(`/api/queue/tokens/${id}/cancel`));
    d.refresh();
  }

  const x = d.data;
  return (
    <div className="screen screen--cols">
      <TopBar title="Fees" />
      {d.loading && !x && <Loading />}
      {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
      {x && (
        <>
          <div className="tint tint--lav stack">
            <p className="caption">You owe</p>
            <h1>{inr(x.outstanding)}</h1>
            {x.outstanding === 0 && <p className="caption">Nothing is due. Keep your receipts.</p>}
          </div>

          <div className="card stack">
            <h3>Fees</h3>
            {x.items.length === 0 && <Empty text="No fees recorded" />}
            {x.items.map((i) => (
              <div key={i.id} className="stack" style={{ gap: 6 }}>
                <div className="row row--between">
                  <strong>{i.head}</strong>
                  {i.balance === 0 ? <span className="chip chip--ok">Paid</span> : i.overdue ? <span className="chip chip--bad">Overdue</span> : <span className="chip">Due {fmt(i.due_date)}</span>}
                </div>
                <div className="track"><i style={{ width: `${i.due ? (i.paid / i.due) * 100 : 100}%` }} /></div>
                <div className="row row--between">
                  <span className="caption">{inr(i.paid)} of {inr(i.due)}</span>
                  {i.balance > 0 && open !== i.id && (
                    <button className="btn btn--primary btn--sm" onClick={() => { setOpen(i.id); setAmount(String(i.balance)); }}>Pay</button>
                  )}
                </div>
                {open === i.id && (
                  <div className="row">
                    <input className="input" type="number" min={1} max={i.balance} value={amount} onChange={(e) => setAmount(e.target.value)} aria-label="Amount to pay" />
                    <button className="btn btn--cta btn--sm" disabled={busy} onClick={() => pay(i)}>Pay {amount && inr(Number(amount))}</button>
                  </div>
                )}
              </div>
            ))}
            <p className="caption">Prefer to pay in person? Take a token below. The college never asks for your OTP or PIN.</p>
          </div>

          <div className="card stack">
            <h3>Counter queue</h3>
            {x.tokens.length === 0 && <p className="caption">Get a token from home and come when it is nearly your turn.</p>}
            {x.tokens.map((t) => (
              <div key={t.id} className="row row--between">
                <div>
                  <strong>Token {t.number}</strong> <span className="caption">· {t.purpose}</span>
                  <p className="caption">
                    {t.status === "waiting" && `${t.ahead} ahead · about ${t.wait_minutes} min`}
                    {t.status === "called" && "Your turn. Please go to the counter."}
                    {t.status === "served" && "Done"}
                    {t.status === "no_show" && "Missed. Take a new token."}
                    {t.status === "cancelled" && "Cancelled"}
                  </p>
                </div>
                {["waiting", "called"].includes(t.status) && <button className="btn btn--sm" onClick={() => cancel(t.id)}>Cancel</button>}
              </div>
            ))}
            <div className="row" style={{ flexWrap: "wrap" }}>
              {PURPOSES.map(([k, label]) => (
                <button key={k} className="btn btn--sm" disabled={busy} onClick={() => token(k)}>+ {label}</button>
              ))}
            </div>
          </div>

          <div className="card stack">
            <h3>Receipts</h3>
            {x.receipts.length === 0 && <Empty text="No payments yet" />}
            <div className="list">
              {x.receipts.map((r) => (
                <button key={r.receipt_no} className="item" onClick={() => openPdf(`/api/receipts/${r.receipt_no}/pdf`)}>
                  <span className="avatar"><Icon name="file" /></span>
                  <span className="meta">
                    <strong>{inr(r.amount)} · {r.head}</strong>
                    <span className="caption">{r.receipt_no} · {fmt(r.paid_at)} · {r.mode}</span>
                  </span>
                  {r.status === "reversed" ? <span className="chip chip--bad">Reversed</span> : <span className="chip">PDF</span>}
                </button>
              ))}
            </div>
          </div>

          <div className="card stack">
            <h3>Scholarships</h3>
            {x.scholarships.length === 0 && <Empty text="No scholarship is being tracked for you" />}
            {x.scholarships.map((s) => (
              <div key={s.id} className="stack" style={{ gap: 6 }}>
                <div className="row row--between">
                  <strong>{s.scheme}</strong>
                  <Chip status={s.status} />
                </div>
                <p className="caption">
                  {s.year}
                  {s.expected ? ` · expected ${inr(s.expected)}` : ""}
                  {s.credited ? ` · credited ${inr(s.credited)}` : ""}
                </p>
                {s.note && <p className="notice">{s.note}</p>}
                <ul className="timeline">
                  {[...s.history].reverse().map((h, i) => (
                    <li key={i}>
                      <div>{h.status.replace(/_/g, " ")}</div>
                      <div className="caption">{fmt(h.at)}</div>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>

          <div className="card row row--between">
            <div>
              <strong>Refund, concession or a payment problem?</strong>
              <p className="caption">Tracked like any other request.</p>
            </div>
            <Link className="btn btn--primary btn--sm" to="/finance/new">Ask</Link>
          </div>
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- the stand-in bank page (development)

export function Gateway() {
  const { id = "" } = useParams();
  const st = useLoad(() => get<{ status: string; amount: number; receipt_no?: string; description?: string; return_path?: string; section?: string }>(`/api/fees/intents/${id}`), [id]);
  const { busy, run } = useAction();
  async function finish(outcome: "paid" | "failed") {
    await run(() => post(`/api/dev/pay/${id}`, { outcome }));
    st.refresh();
  }
  const x = st.data;
  return (
    <div className="auth">
      <h1>Demo bank</h1>
      <p className="caption">This page stands in for the bank in development. In production the student is sent to the real payment page.</p>
      {st.error ? <ErrorBox error={st.error} retry={st.refresh} /> : null}
      {x && (
        <div className="card stack stack--lg">
          <p className="caption">Amount</p>
          <h1>{inr(x.amount)}</h1>
          {x.description && <p>{x.description}</p>}
          {x.status === "pending" && (
            <div className="row">
              <button className="btn btn--cta" disabled={busy} onClick={() => finish("paid")}>Pay now</button>
              <button className="btn" disabled={busy} onClick={() => finish("failed")}>Cancel</button>
            </div>
          )}
          {x.status === "paid" && <p>Payment received. Receipt {x.receipt_no}.</p>}
          {x.status === "failed" && <p className="error">The payment did not go through.</p>}
          {x.status !== "pending" && (
            <Link className="btn btn--primary" to={x.status === "paid" && x.return_path ? x.return_path : "/fees"}>
              {x.status === "paid" && x.return_path ? `Back to ${(x.section ?? "").replace("_", " ")}` : "Back to fees"}
            </Link>
          )}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- student: money requests

const FIN_TYPES: [string, string, boolean, boolean][] = [
  // key, label, needs amount, needs a fee chosen
  ["refund_caution", "Caution deposit refund", false, false],
  ["refund_mess", "Mess advance refund", true, false],
  ["concession", "Fee concession", true, true],
  ["fine_waiver", "Late-fine waiver", true, true],
  ["instalment", "Pay in instalments", true, false],
  ["payment_dispute", "I paid but it shows due", false, false],
];

export function NewFinance() {
  const nav = useNavigate();
  const fees = useLoad(() => get<FeesData>("/api/fees"), []);
  const { busy, run } = useAction();
  const [type, setType] = useState("payment_dispute");
  const [amount, setAmount] = useState("");
  const [due, setDue] = useState("");
  const [reason, setReason] = useState("");
  const [txn, setTxn] = useState("");
  const [key] = useState(() => crypto.randomUUID());
  const def = FIN_TYPES.find((t) => t[0] === type)!;
  async function submit(e: FormEvent) {
    e.preventDefault();
    const r = await run(() =>
      post<{ reference: string }>("/api/finance", {
        type, reason, amount: def[2] ? Number(amount) : null, due_id: due ? Number(due) : null, txn_ref: txn || null,
      }, key),
    );
    if (r) nav(`/finance/${r.reference}`, { replace: true });
  }
  return (
    <div className="screen">
      <TopBar title="Money request" back="/fees" />
      <form className="stack stack--lg" onSubmit={submit}>
        <label className="field">
          <span>What do you need?</span>
          <select className="input" value={type} onChange={(e) => setType(e.target.value)}>
            {FIN_TYPES.map((t) => <option key={t[0]} value={t[0]}>{t[1]}</option>)}
          </select>
        </label>
        {(def[3] || type === "payment_dispute") && (
          <label className="field">
            <span>Which fee?</span>
            <select className="input" required={def[3]} value={due} onChange={(e) => setDue(e.target.value)}>
              <option value="">Choose…</option>
              {fees.data?.items.map((i) => <option key={i.id} value={i.id}>{i.head} · {i.year} · balance {inr(i.balance)}</option>)}
            </select>
          </label>
        )}
        {def[2] && (
          <label className="field">
            <span>Amount (₹)</span>
            <input className="input" type="number" min={1} required value={amount} onChange={(e) => setAmount(e.target.value)} />
          </label>
        )}
        {type === "payment_dispute" && (
          <label className="field">
            <span>Transaction or UPI reference</span>
            <input className="input" maxLength={60} value={txn} onChange={(e) => setTxn(e.target.value)} />
          </label>
        )}
        <label className="field">
          <span>Why?</span>
          <textarea className="input" required minLength={5} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
        </label>
        <button className="btn btn--cta btn--block" disabled={busy}>Submit</button>
      </form>
    </div>
  );
}

// ---------------------------------------------------------------- staff: the accounts counter

type CounterStudent = { registration_no: string; name: string; residence: string; items: Due[]; outstanding: number; receipts: Receipt[]; scholarships: Sch[] };
type Board = { now_serving: { id: number; number: number; name: string }[]; waiting: { id: number; number: number; name: string }[]; waiting_count: number; avg_minutes: number };
type Book = { day: string; count: number; total: number; by_mode: Record<string, number>; reversed: number; receipts: (Receipt & { by: string })[] };

const MODES = ["cash", "upi", "dd", "challan", "card"];
const SCH_STATES = ["applied", "documents_pending", "verified", "sent_to_authority", "credited", "rejected"];

function PayForm({ student, due, onDone }: { student: string; due: Due; onDone: () => void }) {
  const { busy, run } = useAction();
  const [amount, setAmount] = useState(String(due.balance));
  const [mode, setMode] = useState("cash");
  const [txn, setTxn] = useState("");
  const [by, setBy] = useState("");
  const [key] = useState(() => crypto.randomUUID());
  async function submit(e: FormEvent) {
    e.preventDefault();
    const r = await run(
      () => post<{ receipt_no: string }>("/api/counter/payments", { registration_no: student, due_id: due.id, amount: Number(amount), mode, txn_ref: txn || null, paid_by: by || null }, key),
      "Receipt issued",
    );
    if (r) onDone();
  }
  return (
    <form className="stack" onSubmit={submit}>
      <div className="row" style={{ flexWrap: "wrap" }}>
        <input className="input" style={{ maxWidth: 120 }} type="number" min={1} max={due.balance} required value={amount} onChange={(e) => setAmount(e.target.value)} aria-label="Amount" />
        <select className="input" style={{ maxWidth: 120 }} value={mode} onChange={(e) => setMode(e.target.value)} aria-label="Mode">
          {MODES.map((m) => <option key={m}>{m}</option>)}
        </select>
        {mode !== "cash" && <input className="input" style={{ maxWidth: 170 }} placeholder="Txn / DD / challan no." required value={txn} onChange={(e) => setTxn(e.target.value)} />}
        <input className="input" style={{ maxWidth: 160 }} placeholder="Paid by (if not student)" value={by} onChange={(e) => setBy(e.target.value)} />
        <button className="btn btn--primary btn--sm" disabled={busy}>Take payment</button>
      </div>
    </form>
  );
}

function QueuePanel() {
  const [purpose, setPurpose] = useState("fees");
  const b = useLoad(() => get<Board>(`/api/queue/board?purpose=${purpose}`), [purpose]);
  const { busy, run } = useAction();
  useEffect(() => {
    const t = setInterval(b.refresh, 15000);
    return () => clearInterval(t);
  });
  async function next() {
    const r = await run(() => post<{ called: { number: number } | null }>("/api/queue/next", { purpose }));
    if (r && !r.called) alert("Nobody is waiting.");
    b.refresh();
  }
  async function finish(id: number, outcome: string) {
    await run(() => post(`/api/queue/tokens/${id}/finish`, { outcome }));
    b.refresh();
  }
  const x = b.data;
  return (
    <div className="card stack">
      <div className="row row--between">
        <h3>Queue</h3>
        <select className="input" style={{ maxWidth: 150 }} value={purpose} onChange={(e) => setPurpose(e.target.value)}>
          {PURPOSES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
        </select>
      </div>
      {b.error ? <ErrorBox error={b.error} retry={b.refresh} /> : null}
      {x && (
        <>
          <div className="row row--between">
            <div>
              <p className="caption">Now serving</p>
              <h1>{x.now_serving.length ? x.now_serving[0].number : "-"}</h1>
              <p className="caption">{x.now_serving[0]?.name ?? ""}</p>
            </div>
            <div style={{ textAlign: "right" }}>
              <p className="caption">{x.waiting_count} waiting · about {x.avg_minutes} min each</p>
              <button className="btn btn--cta" disabled={busy} onClick={next}>Call next</button>
            </div>
          </div>
          {x.now_serving.map((n) => (
            <div key={n.id} className="row">
              <button className="btn btn--sm" onClick={() => finish(n.id, "served")}>Served</button>
              <button className="btn btn--sm btn--danger" onClick={() => finish(n.id, "no_show")}>No show</button>
            </div>
          ))}
          <div className="list">
            {x.waiting.map((w) => (
              <div key={w.id} className="row row--between"><strong>{w.number}</strong><span className="caption">{w.name}</span></div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

function DayBook() {
  const d = useLoad(() => get<Book>("/api/counter/daybook"), []);
  const x = d.data;
  return (
    <div className="card stack">
      <h3>Day book</h3>
      {x && (
        <>
          <div className="row row--between">
            <strong>{inr(x.total)}</strong>
            <span className="caption">{x.count} receipts{x.reversed ? ` · ${x.reversed} reversed` : ""}</span>
          </div>
          <p className="caption">{Object.entries(x.by_mode).map(([k, v]) => `${k} ${inr(v)}`).join(" · ") || "No payments today"}</p>
          <div className="list">
            {x.receipts.map((r) => (
              <div key={r.receipt_no} className="row row--between">
                <span className="caption">{r.receipt_no} · {r.by}</span>
                <span>{r.status === "reversed" ? "reversed " : ""}{inr(r.amount)}</span>
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

export function Counter() {
  const { me } = useAuth();
  const toast = useToast();
  const { busy, run } = useAction();
  const [reg, setReg] = useState("");
  const [found, setFound] = useState<CounterStudent | null>(null);
  const [scheme, setScheme] = useState("");
  const [chg, setChg] = useState<{ id: number; description: string; amount: number; section: string }[]>([]);
  const [chgMode, setChgMode] = useState("cash");
  const [chgRef, setChgRef] = useState("");
  const admin = has(me?.roles, "admin", "super_admin", "principal");

  async function loadCharges(no: string) {
    setChg((await get<{ items: typeof chg }>(`/api/counter/charges/${no}`)).items);
  }
  async function payCharge(id: number) {
    if (!found) return;
    await run(() => post("/api/counter/charges/pay", { registration_no: found.registration_no, charge_id: id, mode: chgMode, txn_ref: chgRef || undefined }), "Receipt made");
    setChgRef("");
    reload();
  }
  async function look(e?: FormEvent) {
    e?.preventDefault();
    const r = await run(() => get<CounterStudent>(`/api/counter/student/${reg.trim()}`));
    if (r) {
      setFound(r);
      loadCharges(r.registration_no);
    }
  }
  async function reload() {
    if (found) {
      setFound(await get<CounterStudent>(`/api/counter/student/${found.registration_no}`));
      loadCharges(found.registration_no);
    }
  }
  async function reverse(no: string) {
    const note = await askText("Why is this receipt being reversed?");
    if (!note) return;
    await run(() => post(`/api/counter/payments/${no}/reverse`, { note }), "Reversed");
    reload();
  }
  async function addScheme() {
    if (!found || !scheme.trim()) return;
    await run(() => post("/api/counter/scholarships", { registration_no: found.registration_no, scheme, year: "2026-27" }), "Added");
    setScheme("");
    reload();
  }
  async function setStatus(s: Sch, status: string) {
    const note = ["documents_pending", "rejected", "sent_to_authority"].includes(status) ? await askText("Note for the student (what is missing, or reference)") || undefined : undefined;
    const credited = status === "credited" ? Number(await askText("Amount credited (₹)")) : undefined;
    await run(() => post(`/api/scholarships/${s.id}/status`, { status, note, credited }));
    reload();
  }

  return (
    <div className="screen screen--cols">
      <TopBar title="Accounts counter" />
      <form className="card row" onSubmit={look}>
        <input className="input" inputMode="numeric" maxLength={10} placeholder="Student registration number" value={reg} onChange={(e) => setReg(e.target.value)} />
        <button className="btn btn--primary" disabled={busy}>Find</button>
      </form>

      {found && (
        <div className="card stack">
          <div className="row row--between">
            <div>
              <strong>{found.name}</strong>
              <p className="caption">{found.registration_no} · {found.residence.replace("_", " ")}</p>
            </div>
            <div style={{ textAlign: "right" }}>
              <p className="caption">Outstanding</p>
              <strong>{inr(found.outstanding)}</strong>
            </div>
          </div>
          {found.items.map((i) => (
            <div key={i.id} className="stack" style={{ gap: 6 }}>
              <div className="row row--between">
                <span>{i.head} <span className="caption">· {i.year}</span></span>
                <span className="caption">{inr(i.paid)} / {inr(i.due)}</span>
              </div>
              {i.balance > 0 && <PayForm student={found.registration_no} due={i} onDone={() => { reload(); toast("Done"); }} />}
            </div>
          ))}
          {chg.length > 0 && (
            <>
              <h3>From other sections</h3>
              <div className="row">
                <select className="input" value={chgMode} onChange={(e) => setChgMode(e.target.value)} aria-label="Mode">
                  {["cash", "upi", "card", "dd", "challan"].map((m) => <option key={m}>{m}</option>)}
                </select>
                {chgMode !== "cash" && <input className="input" placeholder="Transaction or DD number" value={chgRef} onChange={(e) => setChgRef(e.target.value)} />}
              </div>
              {chg.map((c) => (
                <div key={c.id} className="row row--between">
                  <span>{c.description} <span className="caption">· {c.section.replace("_", " ")}</span></span>
                  <button className="btn btn--cta btn--sm" disabled={busy} onClick={() => payCharge(c.id)}>Take {inr(c.amount)}</button>
                </div>
              ))}
            </>
          )}
          <h3>Recent receipts</h3>
          {found.receipts.map((r) => (
            <div key={r.receipt_no} className="row row--between">
              <button className="btn btn--ghost btn--sm" onClick={() => openPdf(`/api/receipts/${r.receipt_no}/pdf`)}>{r.receipt_no}</button>
              <span>{r.status === "reversed" ? "reversed " : ""}{inr(r.amount)} · {r.mode}</span>
              {admin && r.status === "recorded" && <button className="btn btn--danger btn--sm" onClick={() => reverse(r.receipt_no)}>Reverse</button>}
            </div>
          ))}
          <h3>Scholarships</h3>
          {found.scholarships.map((s) => (
            <div key={s.id} className="row row--between">
              <span>{s.scheme}</span>
              <select className="input" style={{ maxWidth: 190 }} value={s.status} onChange={(e) => setStatus(s, e.target.value)}>
                {SCH_STATES.map((k) => <option key={k} value={k}>{k.replace(/_/g, " ")}</option>)}
              </select>
            </div>
          ))}
          <div className="row">
            <input className="input" placeholder="Track a scheme (e.g. Post-matric)" value={scheme} onChange={(e) => setScheme(e.target.value)} />
            <button className="btn btn--sm" onClick={addScheme}>Add</button>
          </div>
        </div>
      )}
      <QueuePanel />
      <DayBook />
    </div>
  );
}

// ---------------------------------------------------------------- principal: letters to sign

type ToSign = { reference: string; title: string; purpose: string; student: string; registration_no: string; branch: string; created_at: string };

export function Signing() {
  const d = useLoad(() => get<{ items: ToSign[] }>("/api/certificates/to-sign"), []);
  const { busy, run } = useAction();
  const [pick, setPick] = useState<Set<string>>(new Set());
  const toast = useToast();
  const items = d.data?.items ?? [];
  const toggle = (r: string) =>
    setPick((p) => {
      const n = new Set(p);
      if (n.has(r)) n.delete(r);
      else n.add(r);
      return n;
    });
  async function sign(refs: string[]) {
    const r = await run(() => post<{ signed: string[]; failed: { reference: string; reason: string }[] }>("/api/certificates/sign-batch", { references: refs }));
    if (!r) return;
    toast(`${r.signed.length} signed${r.failed.length ? `, ${r.failed.length} could not be signed: ${r.failed[0].reason}` : ""}`, r.failed.length > 0);
    setPick(new Set());
    d.refresh();
  }
  return (
    <div className="screen">
      <TopBar title="Letters to sign" />
      {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
      {d.loading && !d.data && <Loading />}
      {d.data && items.length === 0 && <Empty text="Nothing is waiting for your signature" />}
      <div className="list">
        {items.map((i) => (
          <label key={i.reference} className="item">
            <input type="checkbox" checked={pick.has(i.reference)} onChange={() => toggle(i.reference)} aria-label={`Select ${i.reference}`} />
            <span className="meta">
              <strong>{i.title}</strong>
              <span className="caption">{i.student} · {i.registration_no} · {i.branch}</span>
              <span className="caption">For: {i.purpose}</span>
            </span>
            <Link to={`/certificates/${i.reference}`} className="chip">{i.reference}</Link>
          </label>
        ))}
      </div>
      {items.length > 0 && (
        <div className="row">
          <button className="btn" onClick={() => setPick(new Set(items.map((i) => i.reference)))}>Select all</button>
          <button className="btn btn--cta" disabled={busy || pick.size === 0} onClick={() => sign([...pick])}>Sign {pick.size || ""} selected</button>
        </div>
      )}
      <p className="caption">Each letter is checked on its own. One for a student who still owes money is held back and the rest are signed.</p>
    </div>
  );
}

// ---------------------------------------------------------------- transport

type Route = { id: number; name: string; stops: string[]; morning: string | null; evening: string | null; notes: string | null; riders: number };
type Routes = { routes: Route[]; mine: { route_id: number; stop: string | null } | null };

export function Transport() {
  const d = useLoad(() => get<Routes>("/api/transport"), []);
  const { busy, run } = useAction();
  async function ride(r: Route, stop: string) {
    await run(() => post("/api/transport/ride", { route_id: r.id, stop: stop || null }), "Saved");
    d.refresh();
  }
  async function leave() {
    await run(() => post("/api/transport/leave", {}), "Removed");
    d.refresh();
  }
  return (
    <div className="screen">
      <TopBar title="Transport" />
      {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
      {d.loading && !d.data && <Loading />}
      {d.data?.routes.length === 0 && <Empty text="No bus routes yet" />}
      {d.data?.routes.map((r) => {
        const mine = d.data!.mine?.route_id === r.id;
        return (
          <div key={r.id} className={`card stack${mine ? " tint tint--mint" : ""}`}>
            <div className="row row--between">
              <strong>{r.name}</strong>
              {mine && <span className="chip chip--ok">Your bus</span>}
            </div>
            <p className="caption">Morning {r.morning ?? "-"} · Evening {r.evening ?? "-"}</p>
            <p className="caption">{r.stops.join(" → ")}</p>
            <div className="row" style={{ flexWrap: "wrap" }}>
              {r.stops.slice(0, -1).map((st) => (
                <button key={st} className="btn btn--sm" disabled={busy} aria-pressed={mine && d.data!.mine?.stop === st} onClick={() => ride(r, st)}>
                  Board at {st}
                </button>
              ))}
              {mine && <button className="btn btn--sm btn--danger" onClick={leave}>Not on this bus</button>}
            </div>
          </div>
        );
      })}
      <p className="caption">Riders get a message when their bus is late. Report a missed or broken bus under Complaints, category Bus / transport.</p>
    </div>
  );
}

export function StaffTransport() {
  const d = useLoad(() => get<Routes>("/api/transport"), []);
  const { busy, run } = useAction();
  const [name, setName] = useState("");
  const [stops, setStops] = useState("");
  const [am, setAm] = useState("07:30");
  const [pm, setPm] = useState("16:45");
  async function add(e: FormEvent) {
    e.preventDefault();
    await run(() => post("/api/transport/routes", { name, stops: stops.split(",").map((x) => x.trim()), morning: am, evening: pm }), "Route saved");
    setName("");
    setStops("");
    d.refresh();
  }
  async function delay(r: Route) {
    const m = Number(await askText(`How many minutes late is ${r.name}?`));
    if (!m) return;
    const note = await askText("What happened? (shown to riders)") || "running late";
    const x = await run(() => post<{ told: number }>(`/api/transport/routes/${r.id}/delay`, { minutes: m, note }));
    if (x) alert(`${x.told} messages queued`);
  }
  return (
    <div className="screen">
      <TopBar title="Transport" />
      {d.data?.routes.map((r) => (
        <div key={r.id} className="card row row--between">
          <div>
            <strong>{r.name}</strong>
            <p className="caption">{r.riders} riders · {r.stops.length} stops</p>
          </div>
          <button className="btn btn--sm" onClick={() => delay(r)}>Announce delay</button>
        </div>
      ))}
      <form className="card stack" onSubmit={add}>
        <h3>Add a route</h3>
        <input className="input" required placeholder="Route name" value={name} onChange={(e) => setName(e.target.value)} />
        <input className="input" required placeholder="Stops, comma separated" value={stops} onChange={(e) => setStops(e.target.value)} />
        <div className="row">
          <input className="input" type="time" value={am} onChange={(e) => setAm(e.target.value)} aria-label="Morning departure" />
          <input className="input" type="time" value={pm} onChange={(e) => setPm(e.target.value)} aria-label="Evening departure" />
        </div>
        <button className="btn btn--primary" disabled={busy}>Save route</button>
      </form>
    </div>
  );
}
