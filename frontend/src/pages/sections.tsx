import { askText } from "../ui/ask";
import { useEffect, useState, type FormEvent } from "react";
import { QRCodeSVG } from "qrcode.react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { fileUrl, get, post } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Chip, Empty, ErrorBox, fmt, Icon, Loading, TopBar, useLoad } from "../ui/ui";
import { plusDays, todayIso, useDo } from "../ui/act";

export const inr = (n: number) => "₹" + n.toLocaleString("en-IN");

const Err = ({ d }: { d: { error: unknown; refresh: () => void; loading: boolean; data: unknown } }) => (
  <>
    {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
    {d.loading && !d.data && <Loading />}
  </>
);

/** Pay a charge at Accounts. The bank page sends the student back to the section that asked. */
export function usePayCharge() {
  const nav = useNavigate();
  const { busy, run } = useDo();
  async function pay(chargeId: number) {
    const r = await run(() => post<{ pay_url: string }>(`/api/charges/${chargeId}/pay`));
    if (!r) return;
    if (r.pay_url.startsWith("/")) nav(r.pay_url);
    else window.location.href = r.pay_url;
  }
  return { busy, pay };
}

// ---------------------------------------------------------------- the hub

type Feature = { title: string; sub: string; to: string };
type Field = { name: string; label: string; type: string; required: boolean; options: string[] };
type SType = { key: string; label: string; blurb: string; fee: string | null; amount?: number; fields?: Field[] };
type Sec = { key: string; name: string; blurb: string; icon: string; features: Feature[]; types: SType[]; works_here?: boolean };
type Hub = { sections: Sec[]; open?: Record<string, number>; owing?: { count: number; amount: number } };

export function SectionsHub() {
  const d = useLoad(() => get<Hub>("/api/sections"), []);
  const staff = !!d.data?.open;
  const nav = useNavigate();
  return (
    <div className="screen">
      <TopBar title="Sections" back="/more" />
      <p className="caption">Every part of the college has its own section. Payments always go through Accounts.</p>
      <form onSubmit={(e) => { e.preventDefault(); const q = new FormData(e.currentTarget).get("q"); if (q) nav(`/search?q=${encodeURIComponent(String(q))}`); }} className="row">
        <input className="input" name="q" placeholder="Search books, clubs, forms, people…" aria-label="Search" />
        <button className="btn btn--primary">Search</button>
      </form>
      <Err d={d} />
      {d.data?.owing && d.data.owing.count > 0 && (
        <Link className="card row row--between" to="/accounts/charges">
          <span><strong>{inr(d.data.owing.amount)} to pay</strong><span className="caption" style={{ display: "block" }}>{d.data.owing.count} thing{d.data.owing.count > 1 ? "s" : ""} waiting at Accounts</span></span>
          <Icon name="rupee" />
        </Link>
      )}
      <div className="tiles">
        {d.data?.sections.map((s, i) => (
          <Link key={s.key} className={`tile tint tint--${["lav", "sky", "peach", "mint", "rose"][i % 5]}`} to={`/section/${s.key}`}>
            <span className="tile__icon"><Icon name={s.icon} size={20} /></span>
            <span>
              <strong>{s.name}</strong>
              <span className="caption">{s.blurb}</span>
              {staff && s.works_here && !!d.data?.open?.[s.key] && <span className="caption"><strong>{d.data.open[s.key]} waiting</strong></span>}
            </span>
          </Link>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- one section

function NoticeForm({ sectionKey, onDone }: { sectionKey: string; onDone: () => void }) {
  const { busy, run } = useDo();
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ title: "", body: "" });
  if (!open) return <button className="btn btn--sm" onClick={() => setOpen(true)}>Post a notice to students</button>;
  return (
    <form className="card stack" onSubmit={async (e) => { e.preventDefault(); const r = await run(() => post(`/api/sections/${sectionKey}/notices`, f), "Posted"); if (r) { setF({ title: "", body: "" }); setOpen(false); onDone(); } }}>
      <input className="input" placeholder="Title" maxLength={120} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} required />
      <textarea className="input" rows={3} placeholder="What should students know?" maxLength={2000} value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} required />
      <div className="row"><button className="btn btn--primary" disabled={busy}>Post</button><button type="button" className="btn btn--ghost" onClick={() => setOpen(false)}>Cancel</button></div>
    </form>
  );
}

type Req = {
  id: number; reference: string; label: string; status: string; note: string | null; section: string;
  answers: { label: string; value: string }[]; history: { at: string; by: string; event: string; note: string | null }[];
  charge: { id: number; amount: number; status: string } | null; registration_no?: string; student?: string;
};
type Note = { id: number; title: string; body: string; at: string };
type SecPage = Sec & { types: SType[]; requests?: Req[]; queue?: Req[]; notices?: Note[] };

function RequestForm({ t, onDone }: { t: SType; onDone: () => void }) {
  const { busy, run } = useDo();
  // a half-filled form is kept on this device, so a dropped connection loses nothing
  const draftKey = `campus.draft.${t.key}`;
  const [v, setV] = useState<Record<string, string>>(() => {
    try { return JSON.parse(localStorage.getItem(draftKey) ?? "{}"); } catch { return {}; }
  });
  useEffect(() => {
    if (Object.values(v).some((x) => x)) localStorage.setItem(draftKey, JSON.stringify(v));
  }, [v, draftKey]);
  async function send(e: FormEvent) {
    e.preventDefault();
    const r = await run(() => post<Req>(`/api/service/${t.key}`, { answers: v }), "Sent");
    if (r) { localStorage.removeItem(draftKey); onDone(); }
  }
  return (
    <form className="card stack" onSubmit={send}>
      <strong>{t.label}</strong>
      {t.amount ? <p className="caption">Fee {inr(t.amount)}, paid at Accounts after you send it.</p> : <p className="caption">{t.blurb}</p>}
      {t.fields?.map((f) => (
        <label key={f.name} className="stack" style={{ gap: 4 }}>
          <span className="caption">{f.label}{f.required ? "" : " (optional)"}</span>
          {f.type === "choice" ? (
            <select className="input" value={v[f.name] ?? ""} onChange={(e) => setV({ ...v, [f.name]: e.target.value })}>
              <option value="">Choose…</option>
              {f.options.map((o) => <option key={o}>{o}</option>)}
            </select>
          ) : f.type === "longtext" ? (
            <textarea className="input" rows={3} maxLength={1000} value={v[f.name] ?? ""} onChange={(e) => setV({ ...v, [f.name]: e.target.value })} />
          ) : (
            <input className="input" type={f.type === "number" ? "number" : f.type === "date" ? "date" : "text"} min={f.type === "number" ? 0 : undefined} maxLength={200} value={v[f.name] ?? ""} onChange={(e) => setV({ ...v, [f.name]: e.target.value })} />
          )}
        </label>
      ))}
      <button className="btn btn--cta" disabled={busy}>Send</button>
      {Object.values(v).some((x) => x) && (
        <button type="button" className="btn btn--ghost btn--sm" onClick={() => { localStorage.removeItem(draftKey); setV({}); }}>Clear what I typed</button>
      )}
    </form>
  );
}

function MyRequest({ r, reload }: { r: Req; reload: () => void }) {
  const { busy, run } = useDo();
  const { pay, busy: paying } = usePayCharge();
  const [text, setText] = useState("");
  return (
    <div className="card stack">
      <div className="row row--between"><strong>{r.label}</strong><Chip status={r.status} /></div>
      <p className="caption">{r.reference}</p>
      {r.answers.map((a) => <p key={a.label} className="caption">{a.label}: {a.value}</p>)}
      {r.note && <p><strong>Message:</strong> {r.note}</p>}
      {r.status === "awaiting_payment" && r.charge && (
        <button className="btn btn--cta" disabled={paying} onClick={() => pay(r.charge!.id)}>Pay {inr(r.charge.amount)} at Accounts</button>
      )}
      {r.status === "needs_info" && (
        <div className="row">
          <input className="input" placeholder="Your reply" value={text} onChange={(e) => setText(e.target.value)} />
          <button className="btn btn--primary btn--sm" disabled={busy} onClick={async () => { await run(() => post(`/api/service/${r.id}/reply`, { text }), "Sent"); setText(""); reload(); }}>Reply</button>
        </div>
      )}
      {["awaiting_payment", "submitted", "needs_info"].includes(r.status) && (
        <button className="btn btn--ghost btn--sm" disabled={busy} onClick={async () => { await run(() => post(`/api/service/${r.id}/cancel`), "Cancelled"); reload(); }}>Cancel request</button>
      )}
      {["rejected", "cancelled"].includes(r.status) && (
        <button className="btn btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/service/${r.id}/reapply`), "Sent again")) reload(); }}>Send again with the same answers</button>
      )}
    </div>
  );
}

function Queue({ sectionKey, items, reload }: { sectionKey: string; items: Req[]; reload: () => void }) {
  const { busy, run } = useDo();
  const [ids, setIds] = useState<number[]>([]);
  const [bulkNote, setBulkNote] = useState("");
  const toggle = (id: number) => setIds((x) => (x.includes(id) ? x.filter((i) => i !== id) : [...x, id]));
  async function bulk(action: string) {
    const note = bulkNote.trim();
    if (action === "reject" && !note) { alert("Write why these are declined in the message box first."); return; }
    const res = await run(() => post<{ done: number[]; failed: { id: number; why: string }[] }>(`/api/sections/${sectionKey}/bulk`, { ids, action, note: note || undefined }), "Done");
    if (res) { setIds([]); setBulkNote(""); reload(); }
  }
  async function csv() {
    const url = await fileUrl(`/api/sections/${sectionKey}/queue.csv`);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${sectionKey}-requests.csv`;
    a.click();
  }
  return (
    <>
      <div className="row row--between">
        <h3>Waiting for this section</h3>
        <button className="btn btn--ghost btn--sm" onClick={csv}>Download all (CSV)</button>
      </div>
      {items.length === 0 && <Empty text="Nothing waiting." />}
      {ids.length > 0 && (
        <div className="card row">
          <span>{ids.length} selected</span>
          <input className="input" aria-label="Message for the students" placeholder="Message (needed to decline)" value={bulkNote} onChange={(e) => setBulkNote(e.target.value)} />
          <button className="btn btn--sm" disabled={busy} onClick={() => bulk("start")}>Start all</button>
          <button className="btn btn--primary btn--sm" disabled={busy} onClick={() => bulk("complete")}>Complete all</button>
          <button className="btn btn--danger btn--sm" disabled={busy} onClick={() => bulk("reject")}>Decline all</button>
        </div>
      )}
      {items.map((r) => <StaffRequest key={r.id} r={r} reload={reload} picked={ids.includes(r.id)} pick={() => toggle(r.id)} />)}
    </>
  );
}

function StaffRequest({ r, reload, picked, pick }: { r: Req; reload: () => void; picked?: boolean; pick?: () => void }) {
  const { busy, run } = useDo();
  async function act(action: string, needsNote: boolean) {
    const note = needsNote ? await askText(action === "ask_info" ? "What do you need from the student?" : action === "reject" ? "Why is it declined?" : "Message for the student (optional)") : null;
    if (needsNote && action !== "complete" && !note) return;
    await run(() => post(`/api/service/${r.id}/act`, { action, note: note || undefined }), "Done");
    reload();
  }
  return (
    <div className="card stack">
      <div className="row row--between">
        <label className="row"><input type="checkbox" aria-label={`Select ${r.reference}`} checked={!!picked} onChange={pick} /><strong>{r.label}</strong></label>
        <Chip status={r.status} />
      </div>
      <p className="caption">{r.student} · {r.registration_no} · {r.reference}</p>
      {r.answers.map((a) => <p key={a.label} className="caption">{a.label}: {a.value}</p>)}
      {r.history.slice(-2).map((h, i) => <p key={i} className="caption">{h.event}{h.note ? `: ${h.note}` : ""}</p>)}
      <div className="row">
        {r.status === "submitted" && <button className="btn btn--sm" disabled={busy} onClick={() => act("start", false)}>Start</button>}
        <button className="btn btn--sm" disabled={busy} onClick={() => act("ask_info", true)}>Ask student</button>
        <button className="btn btn--primary btn--sm" disabled={busy} onClick={() => act("complete", true)}>Complete</button>
        <button className="btn btn--danger btn--sm" disabled={busy} onClick={() => act("reject", true)}>Decline</button>
      </div>
    </div>
  );
}

export function SectionPage() {
  const { key = "" } = useParams();
  const d = useLoad(() => get<SecPage>(`/api/sections/${key}`), [key]);
  const [open, setOpen] = useState<string | null>(null);
  const s = d.data;
  return (
    <div className="screen">
      <TopBar title={s?.name ?? "Section"} back="/sections" />
      <Err d={d} />
      {s && (
        <>
          <p className="caption">{s.blurb}</p>
          {s.features.length > 0 && (
            <div className="stack">
              {s.features.map((f) => (
                <Link key={f.to} className="card row row--between" to={f.to}>
                  <span><strong>{f.title}</strong><span className="caption" style={{ display: "block" }}>{f.sub}</span></span>
                  <span aria-hidden>›</span>
                </Link>
              ))}
            </div>
          )}

          {s.queue && (
            <Queue sectionKey={s.key} items={s.queue} reload={d.refresh} />
          )}

          {s.notices && s.notices.length > 0 && (
            <>
              <h3>From this section</h3>
              {s.notices.map((n) => (
                <div key={n.id} className="card stack"><strong>{n.title}</strong><p style={{ whiteSpace: "pre-wrap" }}>{n.body}</p><p className="caption">{fmt(n.at)}</p></div>
              ))}
            </>
          )}
          {s.works_here && <NoticeForm sectionKey={s.key} onDone={d.refresh} />}

          {s.types.length > 0 && (
            <>
              <h3>Ask this section</h3>
              {open ? (
                <>
                  <RequestForm t={s.types.find((t) => t.key === open)!} onDone={() => { setOpen(null); d.refresh(); }} />
                  <button className="btn btn--ghost" onClick={() => setOpen(null)}>Back</button>
                </>
              ) : (
                s.types.map((t) => (
                  <button key={t.key} className="card row row--between" style={{ textAlign: "left" }} onClick={() => setOpen(t.key)}>
                    <span><strong>{t.label}</strong><span className="caption" style={{ display: "block" }}>{t.blurb}</span></span>
                    <span className="caption">{t.amount ? inr(t.amount) : "Free"}</span>
                  </button>
                ))
              )}
            </>
          )}
          {s.requests && s.requests.length > 0 && (
            <>
              <h3>Your requests</h3>
              {s.requests.map((r) => <MyRequest key={r.id} r={r} reload={d.refresh} />)}
            </>
          )}
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- things to pay (Accounts)

type Charge = { id: number; section: string; description: string; amount: number; status: string; lines: { label: string; amount: number }[]; return_path: string; paid_at: string | null };

export function ChargesPage() {
  const d = useLoad(() => get<{ items: Charge[] }>("/api/charges"), []);
  const { pay, busy } = usePayCharge();
  const open = d.data?.items.filter((c) => c.status === "awaiting") ?? [];
  const rest = d.data?.items.filter((c) => c.status !== "awaiting") ?? [];
  return (
    <div className="screen">
      <TopBar title="Things to pay" back="/section/accounts" />
      <p className="caption">Other sections ask for money here. Pay once and you are sent back to the section.</p>
      <Err d={d} />
      {d.data && open.length === 0 && <Empty text="Nothing waiting for payment." />}
      {open.map((c) => (
        <div key={c.id} className="card stack">
          <div className="row row--between"><strong>{c.description}</strong><strong>{inr(c.amount)}</strong></div>
          <p className="caption">{c.section.replace("_", " ")}</p>
          {c.lines.map((l, i) => <div key={i} className="row row--between caption"><span>{l.label}</span><span>{inr(l.amount)}</span></div>)}
          <button className="btn btn--cta" disabled={busy} onClick={() => pay(c.id)}>Pay {inr(c.amount)}</button>
          <p className="caption">Prefer to pay in person? Show this at the Accounts counter.</p>
        </div>
      ))}
      {rest.length > 0 && <h3>Earlier</h3>}
      {rest.map((c) => (
        <div key={c.id} className="card row row--between">
          <span>{c.description}<span className="caption" style={{ display: "block" }}>{c.paid_at ? fmt(c.paid_at) : ""}</span></span>
          <span className="row" style={{ gap: 8 }}><Chip status={c.status} />{inr(c.amount)}</span>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- Examination: backs and rechecks (student)

type Window = { id: number; kind: string; title: string; opens_on: string; closes_on: string; exam_starts_on: string | null; max_subjects: number; status: string; taking: boolean };
type Backlog = { code: string; name: string; semester: number; attempts: number };
type Reg = { id: number; window: string; status: string; total: number; exam_starts_on: string | null; charge_id: number | null; charge_status: string | null; items: { code: string; name: string; fee: number; attempt: number; result: string | null }[] };
type Rck = { id: number; code: string; name: string; kind: string; fee: number; status: string; charge_id: number | null; old_marks: number | null; new_marks: number | null; outcome: string | null; note: string | null; copy_ready: boolean };
type ExamSec = { backlogs: Backlog[]; back_windows: Window[]; recheck_windows: Window[]; registrations: Reg[]; rechecks: Rck[]; rates: { back_exam: number; recheck: number; recheck_copy: number } };

export function ExamBacks() {
  const d = useLoad(() => get<ExamSec>("/api/exam-section"), []);
  const { busy, run } = useDo();
  const { pay, busy: paying } = usePayCharge();
  const [picked, setPicked] = useState<string[]>([]);
  const w = d.data?.back_windows[0];
  const toggle = (c: string) => setPicked((p) => (p.includes(c) ? p.filter((x) => x !== c) : [...p, c]));
  const fee = d.data?.rates.back_exam ?? 0;
  const registered = new Set(d.data?.registrations.filter((r) => r.status === "confirmed").flatMap((r) => r.items.filter((i) => !i.result).map((i) => i.code)));
  async function register() {
    if (!w) return;
    const r = await run(() => post<{ charge_id: number }>("/api/exam-section/backs", { window_id: w.id, codes: picked }));
    if (r) {
      setPicked([]);
      d.refresh();
    }
  }
  return (
    <div className="screen">
      <TopBar title="Back papers" back="/section/exams" />
      <Err d={d} />
      {d.data && (
        <>
          <div className="card stack">
            <strong>Your pending subjects</strong>
            {d.data.backlogs.length === 0 && <p className="caption">You have no backlog. Nothing to register.</p>}
            {d.data.backlogs.map((b) => (
              <label key={b.code} className="row row--between">
                <span><strong>{b.code}</strong> · {b.name}<span className="caption" style={{ display: "block" }}>Semester {b.semester}{registered.has(b.code) ? " · registered" : ""}</span></span>
                {w && !registered.has(b.code) && <input type="checkbox" checked={picked.includes(b.code)} onChange={() => toggle(b.code)} aria-label={`Register ${b.code}`} />}
              </label>
            ))}
          </div>
          {d.data.backlogs.length > 0 && !w && <Empty text="No back-paper window is open right now. The Examination section will announce one." />}
          {w && d.data.backlogs.length > 0 && (
            <div className="card stack">
              <strong>{w.title}</strong>
              <p className="caption">Open until {w.closes_on}{w.exam_starts_on ? ` · exams from ${w.exam_starts_on}` : ""}. {inr(fee)} per subject.</p>
              <button className="btn btn--cta" disabled={busy || picked.length === 0} onClick={register}>
                Register {picked.length || ""} subject{picked.length === 1 ? "" : "s"} · {inr(fee * picked.length)}
              </button>
            </div>
          )}
          {d.data.registrations.length > 0 && <h3>Your registrations</h3>}
          {d.data.registrations.filter((r) => r.status !== "cancelled").map((r) => (
            <div key={r.id} className="card stack">
              <div className="row row--between"><strong>{r.window}</strong><Chip status={r.status} /></div>
              {r.items.map((i) => (
                <div key={i.code} className="row row--between"><span>{i.code} · {i.name}</span><span className="caption">{inr(i.fee)}{i.result ? ` · ${i.result}` : ""}</span></div>
              ))}
              {r.status === "awaiting_payment" && r.charge_id && (
                <>
                  <button className="btn btn--cta" disabled={paying} onClick={() => pay(r.charge_id!)}>Pay {inr(r.total)} at Accounts</button>
                  <button className="btn btn--ghost btn--sm" disabled={busy} onClick={async () => { await run(() => post(`/api/exam-section/backs/${r.id}/cancel`), "Cancelled"); d.refresh(); }}>Cancel</button>
                </>
              )}
              {r.status === "confirmed" && <p className="caption">Confirmed{r.exam_starts_on ? `. Exams start ${r.exam_starts_on}` : ""}. Your hall ticket appears under Exams.</p>}
            </div>
          ))}
        </>
      )}
    </div>
  );
}

type RSub = { code: string; name: string; semester: number; marks: number; out_of: number; grade: string };

export function ExamRecheck() {
  const d = useLoad(() => get<ExamSec>("/api/exam-section"), []);
  const subs = useLoad(() => get<{ items: RSub[] }>("/api/exam-section/recheck-subjects"), []);
  const { busy, run } = useDo();
  const { pay, busy: paying } = usePayCharge();
  const [pick, setPick] = useState<Record<string, "recheck" | "copy">>({});
  const w = d.data?.recheck_windows[0];
  const rates = d.data?.rates;
  const total = Object.values(pick).reduce((a, k) => a + (k === "copy" ? rates?.recheck_copy ?? 0 : rates?.recheck ?? 0), 0);
  async function send() {
    if (!w) return;
    const items = Object.entries(pick).map(([code, k]) => ({ code, copy: k === "copy" }));
    const r = await run(() => post("/api/exam-section/rechecks", { window_id: w.id, items }));
    if (r) {
      setPick({});
      d.refresh();
    }
  }
  const taken = new Set(d.data?.rechecks.filter((r) => r.status !== "cancelled").map((r) => r.code));
  const open = d.data?.rechecks.filter((r) => r.status === "awaiting_payment") ?? [];
  const cid = open[0]?.charge_id;
  return (
    <div className="screen">
      <TopBar title="Recheck" back="/section/exams" />
      <Err d={d} />
      {rates && (
        <p className="caption">Recheck {inr(rates.recheck)} a subject. Recheck with a photocopy of your answer script {inr(rates.recheck_copy)} a subject.</p>
      )}
      {d.data && !w && <Empty text="No recheck window is open right now. It opens after results are announced." />}
      {w && subs.data && (
        <div className="card stack">
          <strong>{w.title}</strong>
          <p className="caption">Open until {w.closes_on}</p>
          {subs.data.items.length === 0 && <p className="caption">No published results yet.</p>}
          {subs.data.items.map((s) => (
            <div key={s.code} className="row row--between" style={taken.has(s.code) ? { opacity: 0.5 } : undefined}>
              <span><strong>{s.code}</strong> · {s.name}<span className="caption" style={{ display: "block" }}>{s.marks}/{s.out_of} · grade {s.grade}</span></span>
              <select className="input" style={{ maxWidth: 150 }} disabled={taken.has(s.code)} value={pick[s.code] ?? ""} onChange={(e) => {
                const v = e.target.value as "" | "recheck" | "copy";
                setPick((p) => { const n = { ...p }; if (v) n[s.code] = v; else delete n[s.code]; return n; });
              }} aria-label={`Recheck ${s.code}`}>
                <option value="">No</option>
                <option value="recheck">Recheck</option>
                <option value="copy">Recheck + copy</option>
              </select>
            </div>
          ))}
          <button className="btn btn--cta" disabled={busy || Object.keys(pick).length === 0} onClick={send}>Request · {inr(total)}</button>
        </div>
      )}
      {open.length > 0 && cid && (
        <div className="card stack">
          <strong>Waiting for payment</strong>
          {open.map((r) => <div key={r.id} className="row row--between"><span>{r.code} · {r.name} ({r.kind === "recheck_copy" ? "with copy" : "recheck"})</span><span>{inr(r.fee)}</span></div>)}
          <button className="btn btn--cta" disabled={paying} onClick={() => pay(cid)}>Pay {inr(open.reduce((a, r) => a + r.fee, 0))} at Accounts</button>
          <button className="btn btn--ghost btn--sm" disabled={busy} onClick={async () => { await run(() => post(`/api/exam-section/rechecks/${cid}/cancel`), "Cancelled"); d.refresh(); }}>Cancel and choose again</button>
        </div>
      )}
      {d.data?.rechecks.filter((r) => r.status !== "awaiting_payment" && r.status !== "cancelled").length ? <h3>Your rechecks</h3> : null}
      {d.data?.rechecks.filter((r) => r.status !== "awaiting_payment" && r.status !== "cancelled").map((r) => (
        <div key={r.id} className="card stack">
          <div className="row row--between"><strong>{r.code} · {r.name}</strong><Chip status={r.status === "paid" ? "under review" : r.status} /></div>
          {r.status === "done" && <p>Marks {r.old_marks} → {r.new_marks} ({r.outcome}){r.note ? ` · ${r.note}` : ""}</p>}
          {r.kind === "recheck_copy" && <p className="caption">{r.copy_ready ? "Your photocopy is ready. Collect it from the Examination section." : "Photocopy being prepared."}</p>}
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- Examination: the section's desk (staff)

type Sub = { code: string; name: string; confirmed: number; unpaid: number; students: { registration_no: string; name: string; status: string; reg_id: number; result: string | null; attempt: number }[] };

export function ExamCell() {
  const w = useLoad(() => get<{ items: Window[] }>("/api/exam-cell/windows"), []);
  const [sel, setSel] = useState<number | null>(null);
  const sum = useLoad(() => (sel ? get<{ subjects: Sub[] }>(`/api/exam-cell/backs/${sel}`) : Promise.resolve(null)), [sel]);
  const { busy, run } = useDo();
  const [f, setF] = useState({ kind: "back", title: "", academic_year: "2026-27", opens_on: todayIso(), closes_on: plusDays(14), exam_starts_on: plusDays(45) });
  const [bl, setBl] = useState({ registration_no: "", code: "", name: "", semester: "1" });
  async function open(e: FormEvent) {
    e.preventDefault();
    await run(() => post("/api/exam-cell/windows", { ...f, exam_starts_on: f.exam_starts_on || null }), "Window opened");
    w.refresh();
  }
  async function addBacklog(e: FormEvent) {
    e.preventDefault();
    await run(() => post("/api/exam-cell/backlogs", { ...bl, semester: Number(bl.semester) }), "Recorded");
    setBl({ ...bl, code: "", name: "" });
  }
  async function result(reg: number, code: string, passed: boolean) {
    await run(() => post(`/api/exam-cell/backs/registrations/${reg}/result`, { code, passed }), "Recorded");
    sum.refresh();
  }
  return (
    <div className="screen">
      <TopBar title="Examination desk" back="/section/exams" />
      <div className="row">
        <Link className="btn btn--sm" to="/staff/exam-cell/rechecks">Rechecks</Link>
        <Link className="btn btn--sm" to="/staff/exams">Exam schedules</Link>
        <Link className="btn btn--sm" to="/staff/rates">Fees</Link>
      </div>
      <form className="card stack" onSubmit={open}>
        <strong>Open a window</strong>
        <div className="row">
          <select className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}><option value="back">Back papers</option><option value="recheck">Recheck</option></select>
          <input className="input" placeholder="Title, e.g. Back exams Dec 2026" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} required />
        </div>
        <div className="row">
          <label className="caption">Opens<input className="input" type="date" value={f.opens_on} onChange={(e) => setF({ ...f, opens_on: e.target.value })} /></label>
          <label className="caption">Closes<input className="input" type="date" value={f.closes_on} onChange={(e) => setF({ ...f, closes_on: e.target.value })} /></label>
          <label className="caption">Exams start<input className="input" type="date" value={f.exam_starts_on} onChange={(e) => setF({ ...f, exam_starts_on: e.target.value })} /></label>
        </div>
        <button className="btn btn--cta" disabled={busy}>Open</button>
      </form>

      <h3>Windows</h3>
      <Err d={w} />
      {w.data?.items.map((x) => (
        <div key={x.id} className="card row row--between">
          <span><strong>{x.title}</strong><span className="caption" style={{ display: "block" }}>{x.kind} · {x.opens_on} to {x.closes_on}</span></span>
          <span className="row" style={{ gap: 6 }}>
            <Chip status={x.taking ? "open" : x.status} />
            {x.kind === "back" && <button className="btn btn--sm" onClick={() => setSel(x.id)}>Subjects</button>}
            {x.status === "open" && <button className="btn btn--ghost btn--sm" disabled={busy} onClick={async () => { await run(() => post(`/api/exam-cell/windows/${x.id}/close`), "Closed"); w.refresh(); }}>Close</button>}
          </span>
        </div>
      ))}

      {sel && sum.data && (
        <>
          <div className="row row--between"><h3>Registrations by subject</h3><a className="btn btn--sm" href={`/api/exam-cell/backs/${sel}/csv`} onClick={async (e) => { e.preventDefault(); const t = localStorage.getItem("campus.token"); const r = await fetch(`/api/exam-cell/backs/${sel}/csv`, { headers: { Authorization: `Bearer ${t}` } }); const b = await r.blob(); const u = URL.createObjectURL(b); const a = document.createElement("a"); a.href = u; a.download = `backs-${sel}.csv`; a.click(); }}>CSV</a></div>
          {sum.data.subjects.length === 0 && <Empty text="No registrations yet." />}
          {sum.data.subjects.map((s) => (
            <div key={s.code} className="card stack">
              <div className="row row--between"><strong>{s.code} · {s.name}</strong><span className="caption">{s.confirmed} confirmed · {s.unpaid} unpaid</span></div>
              {s.students.map((st) => (
                <div key={st.registration_no} className="row row--between">
                  <span>{st.name}<span className="caption" style={{ display: "block" }}>{st.registration_no} · attempt {st.attempt} · {st.status.replace("_", " ")}</span></span>
                  {st.status === "confirmed" && (st.result ? <Chip status={st.result} /> : (
                    <span className="row" style={{ gap: 6 }}>
                      <button className="btn btn--sm" disabled={busy} onClick={() => result(st.reg_id, s.code, true)}>Pass</button>
                      <button className="btn btn--ghost btn--sm" disabled={busy} onClick={() => result(st.reg_id, s.code, false)}>Fail</button>
                    </span>
                  ))}
                </div>
              ))}
            </div>
          ))}
        </>
      )}

      <form className="card stack" onSubmit={addBacklog}>
        <strong>Record a backlog from the official result</strong>
        <div className="row">
          <input className="input" inputMode="numeric" maxLength={10} placeholder="Registration no." value={bl.registration_no} onChange={(e) => setBl({ ...bl, registration_no: e.target.value })} required />
          <input className="input" placeholder="Subject code" value={bl.code} onChange={(e) => setBl({ ...bl, code: e.target.value })} required />
        </div>
        <div className="row">
          <input className="input" placeholder="Subject name" value={bl.name} onChange={(e) => setBl({ ...bl, name: e.target.value })} required />
          <input className="input" type="number" min={1} max={8} style={{ maxWidth: 90 }} value={bl.semester} onChange={(e) => setBl({ ...bl, semester: e.target.value })} aria-label="Semester" />
        </div>
        <button className="btn" disabled={busy}>Record</button>
      </form>
    </div>
  );
}

type CellRck = Rck & { registration_no: string; student: string; semester: number };

export function ExamCellRechecks() {
  const [status, setStatus] = useState("paid");
  const d = useLoad(() => get<{ items: CellRck[] }>(`/api/exam-cell/rechecks?status=${status}`), [status]);
  const { busy, run } = useDo();
  async function mark(r: CellRck) {
    const v = await askText(`Marks after recheck for ${r.code} (was ${r.old_marks})`);
    if (v === null || v === "") return;
    const note = await askText("Note (optional)") || undefined;
    await run(() => post(`/api/exam-cell/rechecks/${r.id}/result`, { new_marks: Number(v), note }), "Recorded");
    d.refresh();
  }
  return (
    <div className="screen">
      <TopBar title="Recheck requests" back="/staff/exam-cell" />
      <div className="row">
        {["paid", "done", "awaiting_payment", "all"].map((s) => (
          <button key={s} className={`btn btn--sm ${status === s ? "btn--primary" : ""}`} onClick={() => setStatus(s)}>{s === "paid" ? "To do" : s.replace("_", " ")}</button>
        ))}
      </div>
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="Nothing here." />}
      {d.data?.items.map((r) => (
        <div key={r.id} className="card stack">
          <div className="row row--between"><strong>{r.code} · {r.name}</strong><Chip status={r.status} /></div>
          <p className="caption">{r.student} · {r.registration_no} · {r.kind === "recheck_copy" ? "recheck + photocopy" : "recheck"} · was {r.old_marks}</p>
          {r.status === "done" && <p>Now {r.new_marks} ({r.outcome})</p>}
          <div className="row">
            {r.status === "paid" && <button className="btn btn--primary btn--sm" disabled={busy} onClick={() => mark(r)}>Enter marks</button>}
            {r.kind === "recheck_copy" && ["paid", "done"].includes(r.status) && !r.copy_ready && <button className="btn btn--sm" disabled={busy} onClick={async () => { await run(() => post(`/api/exam-cell/rechecks/${r.id}/copy-ready`), "Student told"); d.refresh(); }}>Photocopy ready</button>}
          </div>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- charges and rates (Accounts)

type Rate = { id: number | null; code: string; name: string; section: string; amount: number; branch_id: number | null; admission_year: number | null; default: boolean };

export function RatesPage() {
  const d = useLoad(() => get<{ items: Rate[] }>("/api/rates"), []);
  const { busy, run } = useDo();
  const [year, setYear] = useState("");
  async function change(r: Rate) {
    const v = await askText(`New amount for ${r.name} (₹)`, String(r.amount));
    if (v === null || v === "") return;
    await run(() => post("/api/rates", { code: r.code, amount: Number(v), admission_year: year ? Number(year) : null }), "Saved");
    d.refresh();
  }
  return (
    <div className="screen">
      <TopBar title="Charges and rates" back="/section/accounts" />
      <p className="caption">What each section charges. Leave the year empty to change the amount for everyone, or enter an admission year to set it for that batch only.</p>
      <input className="input" inputMode="numeric" placeholder="Admission year (optional), e.g. 2023" value={year} onChange={(e) => setYear(e.target.value)} />
      <Err d={d} />
      {d.data?.items.map((r, i) => (
        <div key={`${r.code}-${i}`} className="card row row--between">
          <span><strong>{r.name}</strong><span className="caption" style={{ display: "block" }}>{r.code} · {r.section.replace("_", " ")}{r.admission_year ? ` · batch ${r.admission_year}` : ""}{r.default ? " · default" : ""}</span></span>
          <span className="row" style={{ gap: 8 }}><strong>{inr(r.amount)}</strong><button className="btn btn--sm" disabled={busy} onClick={() => change(r)}>Change</button></span>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- Admin-Tech

type Sys = { environment: string; schema_version: string | null; counts: Record<string, number>; notifications_pending: number | null; payment_gateway: string };

export function SystemPage() {
  const d = useLoad(() => get<Sys>("/api/system"), []);
  const { busy, run } = useDo();
  const [chain, setChain] = useState<string>("");
  async function verify() {
    const r = await run(() => post<{ ok: boolean; checked: number; reason: string | null }>("/api/system/verify-audit"));
    if (r) setChain(r.ok ? `Audit chain intact (${r.checked} entries).` : `Audit chain BROKEN: ${r.reason}`);
  }
  return (
    <div className="screen">
      <TopBar title="System" back="/section/admin_tech" />
      <Err d={d} />
      {d.data && (
        <>
          <div className="card stack">
            <div className="row row--between"><span>Environment</span><strong>{d.data.environment}</strong></div>
            <div className="row row--between"><span>Database version</span><strong>{d.data.schema_version ?? "n/a"}</strong></div>
            <div className="row row--between"><span>Payments</span><strong>{d.data.payment_gateway}</strong></div>
            <div className="row row--between"><span>Messages waiting to send</span><strong>{d.data.notifications_pending ?? "n/a"}</strong></div>
          </div>
          <div className="card stack">
            {Object.entries(d.data.counts).map(([k, v]) => <div key={k} className="row row--between"><span>{k.replace("_", " ")}</span><strong>{v.toLocaleString("en-IN")}</strong></div>)}
          </div>
          <div className="card stack">
            <button className="btn btn--primary" disabled={busy} onClick={verify}>Check the audit chain</button>
            {chain && <p>{chain}</p>}
          </div>
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- ID card, wallet, search

type Card = { kind: string; name: string; key: string; photo_url: string | null; line1: string; line2: string; blood_group: string | null; status: string; code: string };

export function IdCard() {
  const d = useLoad(() => get<Card>("/api/me/id-card"), []);
  const c = d.data;
  return (
    <div className="screen">
      <TopBar title="My ID card" back="/more" />
      <Err d={d} />
      {c && (
        <div className="card stack" style={{ alignItems: "center", textAlign: "center" }}>
          <span className="initial" style={{ width: 72, height: 72, fontSize: 28 }}>{c.name.slice(0, 1)}</span>
          <h2>{c.name}</h2>
          <p>{c.key}</p>
          <p className="caption">{c.line1}{c.line2 ? ` · ${c.line2}` : ""}{c.blood_group ? ` · ${c.blood_group}` : ""}</p>
          <div className="qrframe"><div className="qrframe__code"><QRCodeSVG value={c.code} size={200} level="M" /></div></div>
          <p className="caption">Show this at the gate, library, mess or any section. It holds only your number and a signature, and works with the phone offline.</p>
          {c.status !== "active" && <Chip status={c.status} />}
        </div>
      )}
    </div>
  );
}

type WItem = { title: string; sub: string; when?: string | null; open: string; pdf: boolean };

export function Wallet() {
  const d = useLoad(() => get<{ receipts: WItem[]; tickets: WItem[]; certificates: WItem[] }>("/api/me/wallet"), []);
  const nav = useNavigate();
  async function open(i: WItem) {
    if (!i.pdf) return nav(i.open);
    const t = localStorage.getItem("campus.token");
    const r = await fetch(i.open, { headers: { Authorization: `Bearer ${t}` } });
    window.open(URL.createObjectURL(await r.blob()), "_blank");
  }
  const group = (title: string, items?: WItem[]) =>
    items && items.length > 0 ? (
      <>
        <h3>{title}</h3>
        {items.map((i, n) => (
          <button key={n} className="card row row--between" style={{ textAlign: "left" }} onClick={() => open(i)}>
            <span><strong>{i.title}</strong><span className="caption" style={{ display: "block" }}>{i.sub}{i.when ? ` · ${fmt(i.when)}` : ""}</span></span>
            <span aria-hidden>›</span>
          </button>
        ))}
      </>
    ) : null;
  return (
    <div className="screen">
      <TopBar title="My documents" back="/more" />
      <Err d={d} />
      {d.data && !d.data.receipts.length && !d.data.tickets.length && !d.data.certificates.length && <Empty text="Receipts, hall tickets and certificates will collect here." />}
      {group("Certificates", d.data?.certificates)}
      {group("Hall tickets", d.data?.tickets)}
      {group("Receipts", d.data?.receipts)}
    </div>
  );
}

type Group = { title: string; items: { title: string; sub: string; to: string | null }[] };

export function SearchPage() {
  const [sp] = useSearchParams();
  const q = sp.get("q") ?? "";
  const d = useLoad(() => get<{ groups: Group[] }>(`/api/search?q=${encodeURIComponent(q)}`), [q]);
  const nav = useNavigate();
  const { me } = useAuth();
  return (
    <div className="screen">
      <TopBar title="Search" back="/sections" />
      <form className="row" onSubmit={(e) => { e.preventDefault(); const v = new FormData(e.currentTarget).get("q"); nav(`/search?q=${encodeURIComponent(String(v ?? ""))}`); }}>
        <input className="input" name="q" defaultValue={q} placeholder="Search…" aria-label="Search" autoFocus />
        <button className="btn btn--primary">Go</button>
      </form>
      <Err d={d} />
      {d.data && d.data.groups.length === 0 && <Empty text={q.length < 2 ? "Type at least two letters." : `Nothing found for “${q}”.`} />}
      {d.data?.groups.map((g) => (
        <div key={g.title} className="stack">
          <h3>{g.title}</h3>
          {g.items.map((i, n) => {
            const inner = <span><strong>{i.title}</strong><span className="caption" style={{ display: "block" }}>{i.sub}</span></span>;
            return i.to ? <Link key={n} className="card row row--between" to={i.to}>{inner}<span aria-hidden>›</span></Link> : <div key={n} className="card">{inner}</div>;
          })}
        </div>
      ))}
      {me?.kind === "student" && <p className="caption">Looking for a person? Staff names are searchable; student records are private.</p>}
    </div>
  );
}

type Who = { valid: boolean; reason?: string; kind?: string; name?: string; key?: string; line1?: string; flag?: string | null };

export function IdCheck() {
  const [code, setCode] = useState("");
  const [res, setRes] = useState<Who | null>(null);
  const { busy, run } = useDo();
  async function check(e: FormEvent) {
    e.preventDefault();
    const r = await run(() => get<Who>(`/api/id/verify/${encodeURIComponent(code.trim())}`));
    if (r) setRes(r);
  }
  return (
    <div className="screen">
      <TopBar title="Check an ID card" back="/more" />
      <form className="card stack" onSubmit={check}>
        <input className="input" placeholder="Paste or type the card code (ID1…)" value={code} onChange={(e) => setCode(e.target.value)} autoFocus />
        <button className="btn btn--primary" disabled={busy || !code.trim()}>Check</button>
      </form>
      {res && (
        <div className="card stack">
          <div className="row row--between"><strong>{res.name ?? "Not recognised"}</strong><Chip status={res.valid ? "valid" : "rejected"} /></div>
          {res.key && <p className="caption">{res.key} · {res.line1}</p>}
          {res.flag && <p className="error">Status: {res.flag}. Do not give access.</p>}
          {res.reason && <p className="error">{res.reason}</p>}
        </div>
      )}
    </div>
  );
}
