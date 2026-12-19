import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { get, post } from "../lib/api";
import { Chip, Empty, ErrorBox, fmt, Loading, TopBar, useLoad } from "../ui/ui";
import { plusDays, todayIso, useDo } from "../ui/act";

const Err = ({ d }: { d: { error: unknown; refresh: () => void; loading: boolean; data: unknown } }) => (
  <>
    {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
    {d.loading && !d.data && <Loading />}
  </>
);

// ---------------------------------------------------------------- timetable and class notices

type Week = { days: { date: string; weekday: string; classes: { period: number; subject: string; code: string; faculty: string; room: string | null; cancelled: boolean; moved: boolean; note: string | null; substitute?: boolean; covering_for?: string | null }[] }[] };
type CNotice = { id: number; subject: string; kind: string; title: string; body: string; on_date: string | null; at: string };

export function Timetable() {
  const w = useLoad(() => get<Week>("/api/timetable"), []);
  const n = useLoad(() => get<CNotice[]>("/api/class-notices"), []);
  return (
    <div className="screen">
      <TopBar title="Timetable" back="/more" />
      <Err d={w} />
      {w.data?.days.map((d) => (
        <div key={d.date} className="card stack">
          <div className="row row--between"><strong>{d.weekday}</strong><span className="caption">{d.date}</span></div>
          {d.classes.length === 0 && <p className="caption">No classes.</p>}
          {d.classes.map((c) => (
            <div key={c.period} className="row row--between" style={c.cancelled ? { opacity: 0.6 } : undefined}>
              <span>
                <strong>P{c.period} · {c.subject}</strong>
                <span className="caption" style={{ display: "block" }}>{c.faculty}{c.room ? ` · ${c.room}` : ""}{c.note ? ` · ${c.note}` : ""}</span>
              </span>
              {c.cancelled ? <Chip status="cancelled" /> : c.moved ? <Chip status="moved" /> : c.substitute ? <Chip status={c.covering_for ? `cover for ${c.covering_for}` : "cover"} /> : null}
            </div>
          ))}
        </div>
      ))}
      <h3>From your teachers</h3>
      {n.data?.length === 0 && <Empty text="No messages from teachers." />}
      {n.data?.map((x) => (
        <div key={x.id} className="card stack">
          <div className="row row--between"><strong>{x.title}</strong><Chip status={x.kind} /></div>
          <p className="caption">{x.subject}{x.on_date ? ` · for ${x.on_date}` : ""}</p>
          {x.body && <p style={{ whiteSpace: "pre-wrap" }}>{x.body}</p>}
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- assignments (student)

type Asg = { id: number; subject: string; title: string; description: string; due_at: string; max_marks: number; overdue: boolean; can_submit: boolean; mine?: { answer: string; link: string | null; late: boolean; marks: number | null; feedback: string | null } };

export function Assignments() {
  const d = useLoad(() => get<Asg[]>("/api/assignments"), []);
  const { busy, run } = useDo();
  const [open, setOpen] = useState<number | null>(null);
  const [ans, setAns] = useState("");
  const [link, setLink] = useState("");
  return (
    <div className="screen">
      <TopBar title="Assignments" back="/more" />
      <Err d={d} />
      {d.data?.length === 0 && <Empty text="No assignments." />}
      {d.data?.map((a) => (
        <div key={a.id} className="card stack">
          <div className="row row--between"><strong>{a.title}</strong><span className="caption">{a.max_marks} marks</span></div>
          <p className="caption">{a.subject} · due {fmt(a.due_at)}{a.overdue ? " (passed)" : ""}</p>
          {a.description && <p style={{ whiteSpace: "pre-wrap" }}>{a.description}</p>}
          {a.mine && <p>Submitted{a.mine.late ? " late" : ""}. {a.mine.marks !== null ? <strong>Marks: {a.mine.marks} / {a.max_marks}{a.mine.feedback ? ` · ${a.mine.feedback}` : ""}</strong> : "Waiting to be marked."}</p>}
          {a.can_submit && a.mine?.marks == null && (open === a.id ? (
            <form className="stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post(`/api/assignments/${a.id}/submit`, { answer: ans, link: link || null }), "Submitted.")) { setOpen(null); d.refresh(); } }}>
              <textarea className="input" rows={4} placeholder="Your answer" value={ans} onChange={(e) => setAns(e.target.value)} />
              <input className="input" placeholder="Or a link to your work (https://...)" value={link} onChange={(e) => setLink(e.target.value)} />
              <button className="btn btn--primary" disabled={busy}>Submit</button>
            </form>
          ) : <button className="btn btn--sm" onClick={() => { setOpen(a.id); setAns(a.mine?.answer ?? ""); setLink(a.mine?.link ?? ""); }}>{a.mine ? "Edit my submission" : "Submit"}</button>)}
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- leave

type Leave = { reference: string; title: string; from_day: string; to_day: string; days: number; reason: string; status: string; student: string; registration_no: string; actions: string[]; version: number };

export function LeavePage() {
  const d = useLoad(() => get<{ items: Leave[] }>("/api/leave"), []);
  const { busy, run } = useDo();
  const [f, setF] = useState({ type: "medical", from_day: todayIso(), to_day: todayIso(), reason: "", medical_note: "" });
  return (
    <div className="screen">
      <TopBar title="Leave" back="/more" />
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/leave", { ...f, medical_note: f.medical_note || null }), "Sent to your proctor.")) { setF({ ...f, reason: "" }); d.refresh(); } }}>
        <h3>Ask for leave from classes</h3>
        <p className="caption">Approved leave shows as L in your attendance, including days already marked absent. Leaving the hostel needs a gate pass too.</p>
        <select className="input" value={f.type} onChange={(e) => setF({ ...f, type: e.target.value })}>
          <option value="medical">Medical</option><option value="personal">Personal</option><option value="duty">Duty (event, sports)</option>
        </select>
        <div className="row">
          <label className="stack"><span className="caption">From</span><input className="input" type="date" value={f.from_day} onChange={(e) => setF({ ...f, from_day: e.target.value, to_day: e.target.value > f.to_day ? e.target.value : f.to_day })} /></label>
          <label className="stack"><span className="caption">To</span><input className="input" type="date" min={f.from_day} value={f.to_day} onChange={(e) => setF({ ...f, to_day: e.target.value })} /></label>
        </div>
        <input className="input" required minLength={5} placeholder="Why?" value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} />
        {f.type === "medical" && <input className="input" placeholder="Doctor or clinic (needed over 3 days)" value={f.medical_note} onChange={(e) => setF({ ...f, medical_note: e.target.value })} />}
        <button className="btn btn--primary" disabled={busy}>Send</button>
      </form>
      <Err d={d} />
      {d.data?.items.map((l) => (
        <div key={l.reference} className="card stack">
          <div className="row row--between"><strong>{l.title}</strong><Chip status={l.status} /></div>
          <p className="caption">{l.from_day} to {l.to_day} ({l.days} day{l.days > 1 ? "s" : ""}) · {l.reference}</p>
          <p>{l.reason}</p>
          {l.actions.includes("withdraw") && <button className="btn btn--sm" disabled={busy} onClick={async () => { await run(() => post(`/api/leave/${l.reference}/actions`, { action: "withdraw" }), "Withdrawn."); d.refresh(); }}>Withdraw</button>}
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- exams, hall ticket, results

type Exam = { id: number; name: string; kind: string; semester: number; reg_closes: string | null; can_register: boolean; status: string; reason: string | null; papers: { subject: string; code: string; day: string; start: string; minutes: number; venue: string | null }[] };

export function Exams() {
  const d = useLoad(() => get<Exam[]>("/api/exams"), []);
  const { busy, run } = useDo();
  return (
    <div className="screen">
      <TopBar title="Exams" back="/more" />
      <Err d={d} />
      {d.data?.length === 0 && <Empty text="No exams open for you." />}
      {d.data?.map((e) => (
        <div key={e.id} className="card stack">
          <div className="row row--between"><strong>{e.name}</strong><Chip status={e.status} /></div>
          <p className="caption">Semester {e.semester}{e.reg_closes ? ` · register by ${e.reg_closes}` : ""}</p>
          {e.papers.map((p) => <div key={p.code} className="row row--between"><span>{p.subject}</span><span className="caption">{p.day} {p.start} · {p.minutes} min{p.venue ? ` · ${p.venue}` : ""}</span></div>)}
          {e.status === "withheld" && <p className="tint tint--rose card">Held back: {e.reason}. Meet your HoD to ask for permission.</p>}
          {e.can_register && <button className="btn btn--primary" disabled={busy} onClick={async () => { const r = await run(() => post<{ status: string }>(`/api/exams/${e.id}/register`), "Checked."); if (r) d.refresh(); }}>{e.status === "withheld" ? "Check again" : "Register"}</button>}
          {e.status === "registered" && <Link className="btn btn--primary" to={`/exams/${e.id}/ticket`}>Hall ticket</Link>}
        </div>
      ))}
      <Link className="card row row--between" to="/results"><strong>Results</strong><span className="caption">Open</span></Link>
    </div>
  );
}

type Ticket = { exam: string; student: string; registration_no: string; branch: string; papers: (Exam["papers"][number] & { room?: string | null; seat?: number | null })[]; code: string; instructions: string[] };

export function HallTicket() {
  const { id } = useParams();
  const d = useLoad(() => get<Ticket>(`/api/exams/${id}/hall-ticket`), [id]);
  return (
    <div className="screen">
      <TopBar title="Hall ticket" back="/exams" />
      <Err d={d} />
      {d.data && (
        <div className="card stack" id="ticket">
          <h2>{d.data.exam}</h2>
          <p><strong>{d.data.student}</strong><br />{d.data.registration_no} · {d.data.branch}</p>
          {d.data.papers.map((p) => <div key={p.code} className="row row--between"><span>{p.subject}</span><span>{p.day} · {p.start} · {p.room ? `${p.room}, seat ${p.seat}` : (p.venue ?? "")}</span></div>)}
          <p className="caption">Show this code at the hall: <strong style={{ wordBreak: "break-all" }}>{d.data.code}</strong></p>
          <ul>{d.data.instructions.map((i) => <li key={i} className="caption">{i}</li>)}</ul>
          <button className="btn" onClick={() => window.print()}>Print</button>
        </div>
      )}
    </div>
  );
}

type Results = { semesters: { semester: number; sgpa: number | null; backlogs: string[]; subjects: { code: string; subject: string; marks: number; out_of: number; percent: number; grade: string }[] }[]; note: string };

export function ResultsPage() {
  const d = useLoad(() => get<Results>("/api/me/results"), []);
  return (
    <div className="screen">
      <TopBar title="Results" back="/exams" />
      <Err d={d} />
      {d.data?.semesters.length === 0 && <Empty text="No results published yet." />}
      {d.data?.semesters.map((s) => (
        <div key={s.semester} className="card stack">
          <div className="row row--between"><strong>Semester {s.semester}</strong><strong>SGPA {s.sgpa ?? "-"}</strong></div>
          {s.subjects.map((x) => <div key={x.code} className="row row--between"><span>{x.subject}<span className="caption" style={{ display: "block" }}>{x.marks} / {x.out_of} ({x.percent}%)</span></span><strong>{x.grade}</strong></div>)}
          {s.backlogs.length > 0 && <p>Backlogs: {s.backlogs.join(", ")}</p>}
        </div>
      ))}
      {d.data && <p className="caption">{d.data.note}</p>}
    </div>
  );
}

// ---------------------------------------------------------------- mess

type Menu = { mess: string; mess_id: number; today: number; can_edit: boolean; days: ({ weekday: number; name: string } & Record<string, string | number>)[] };
type Rebate = { id: number; from_day: string; to_day: string; days: number; amount: number; reason: string; status: string; note: string | null; student: string; registration_no: string };
const MEALS = ["breakfast", "lunch", "snacks", "dinner"];

export function Mess() {
  const m = useLoad(() => get<Menu>("/api/mess"), []);
  const rb = useLoad(() => get<Rebate[]>("/api/mess/rebates"), []);
  const { busy, run } = useDo();
  const [fb, setFb] = useState({ meal: "lunch", rating: 3, comment: "" });
  const [r, setR] = useState({ from_day: plusDays(-4), to_day: plusDays(-1), reason: "" });
  return (
    <div className="screen">
      <TopBar title="Mess" back="/more" />
      {m.error && /hostel/i.test(String((m.error as Error).message)) ? <Empty text="The mess is for hostel residents. Day scholars can ask the Hostel section about a meal plan." /> : <Err d={m} />}
      {m.data && (
        <>
          <div className="card stack">
            <h3>{m.data.mess}: today</h3>
            {MEALS.map((meal) => <div key={meal} className="row row--between"><strong style={{ textTransform: "capitalize" }}>{meal}</strong><span>{String(m.data!.days[m.data!.today][meal]) || "-"}</span></div>)}
          </div>
          <details className="card">
            <summary>Whole week</summary>
            {m.data.days.map((d) => <p key={d.weekday} className="caption"><strong>{d.name}</strong>: {MEALS.map((x) => d[x]).filter(Boolean).join(" | ")}</p>)}
          </details>
          <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/mess/feedback", { day: todayIso(), meal: fb.meal, rating: fb.rating, comment: fb.comment || null }), "Thank you. Feedback is anonymous.")) setFb({ ...fb, comment: "" }); }}>
            <h3>How was today's meal?</h3>
            <select className="input" value={fb.meal} onChange={(e) => setFb({ ...fb, meal: e.target.value })}>{MEALS.map((x) => <option key={x}>{x}</option>)}</select>
            <div className="seg" role="group" aria-label="Rating">{[1, 2, 3, 4, 5].map((n) => <button type="button" key={n} aria-pressed={fb.rating === n} onClick={() => setFb({ ...fb, rating: n })}>{n}</button>)}</div>
            <input className="input" placeholder="Anything to add? (optional)" value={fb.comment} onChange={(e) => setFb({ ...fb, comment: e.target.value })} />
            <button className="btn btn--primary" disabled={busy}>Send</button>
          </form>
          <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/mess/rebates", r), "Request sent.")) { rb.refresh(); setR({ ...r, reason: "" }); } }}>
            <h3>Away for 3 days or more?</h3>
            <p className="caption">Ask for a mess rebate of Rs 100 for each full day, within a week of returning.</p>
            <div className="row"><input className="input" type="date" value={r.from_day} onChange={(e) => setR({ ...r, from_day: e.target.value })} /><input className="input" type="date" value={r.to_day} onChange={(e) => setR({ ...r, to_day: e.target.value })} /></div>
            <input className="input" required minLength={5} placeholder="Where were you?" value={r.reason} onChange={(e) => setR({ ...r, reason: e.target.value })} />
            <button className="btn btn--primary" disabled={busy}>Ask for rebate</button>
          </form>
          {rb.data?.map((x) => (
            <div key={x.id} className="card row row--between">
              <span>{x.from_day} to {x.to_day}<span className="caption" style={{ display: "block" }}>Rs {x.amount}{x.note ? ` · ${x.note}` : ""}</span></span>
              <span className="row"><Chip status={x.status} />{x.status === "requested" && <button className="btn btn--sm" onClick={async () => { await run(() => post(`/api/mess/rebates/${x.id}/withdraw`)); rb.refresh(); }}>Withdraw</button>}</span>
            </div>
          ))}
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- library

type Book = { id: number; title: string; author: string; shelf: string | null; copies: number; available: number; held?: boolean };
type MyLib = { loans: { id: number; title: string; due_on: string; returned_on: string | null; overdue: boolean; fine: number; fine_paid: boolean; can_renew: boolean }[]; holds: { book_id: number; title: string }[]; fines_due: number; limits: { loans: number; days: number; fine_per_day: number } };

export function Library() {
  const mine = useLoad(() => get<MyLib>("/api/library/mine"), []);
  const [q, setQ] = useState("");
  const books = useLoad(() => get<Book[]>(`/api/library/books?q=${encodeURIComponent(q)}`), [q]);
  const { busy, run } = useDo();
  return (
    <div className="screen">
      <TopBar title="Library" back="/more" />
      <Err d={mine} />
      {mine.data && (
        <div className="card stack">
          <div className="row row--between"><h3>My books</h3>{mine.data.fines_due > 0 && <strong>Fines: Rs {mine.data.fines_due}</strong>}</div>
          <p className="caption">Up to {mine.data.limits.loans} books for {mine.data.limits.days} days. Fine Rs {mine.data.limits.fine_per_day} a day after the due date.</p>
          {mine.data.loans.filter((l) => !l.returned_on || (l.fine && !l.fine_paid)).length === 0 && <p className="caption">Nothing borrowed.</p>}
          {mine.data.loans.filter((l) => !l.returned_on || (l.fine && !l.fine_paid)).map((l) => (
            <div key={l.id} className="row row--between">
              <span>{l.title}<span className="caption" style={{ display: "block" }}>{l.returned_on ? `Returned, fine Rs ${l.fine} unpaid` : `Due ${l.due_on}${l.overdue ? ` · overdue, fine Rs ${l.fine}` : ""}`}</span></span>
              {l.can_renew && <button className="btn btn--sm" disabled={busy} onClick={async () => { await run(() => post(`/api/library/loans/${l.id}/renew`), "Renewed for 14 days."); mine.refresh(); }}>Renew</button>}
            </div>
          ))}
          {mine.data.holds.length > 0 && <p className="caption">Waiting for: {mine.data.holds.map((h) => h.title).join(", ")}</p>}
        </div>
      )}
      <input className="input" type="search" placeholder="Search by title, author or ISBN" value={q} onChange={(e) => setQ(e.target.value)} />
      {books.data?.map((b) => (
        <div key={b.id} className="card row row--between">
          <span><strong>{b.title}</strong><span className="caption" style={{ display: "block" }}>{b.author}{b.shelf ? ` · shelf ${b.shelf}` : ""}</span></span>
          <span className="row">
            <span className="caption">{b.available} of {b.copies}</span>
            {b.available === 0 && <button className="btn btn--sm" disabled={busy} onClick={async () => { await run(() => post(`/api/library/books/${b.id}/hold`, { on: !b.held }), b.held ? "Removed." : "You will be told when it is back."); books.refresh(); mine.refresh(); }}>{b.held ? "Cancel hold" : "Reserve"}</button>}
          </span>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- lost and found (everyone)

type LF = { id: number; kind: string; title: string; description: string; place: string | null; day: string; status: string; holding: string | null; mine: boolean; can_close: boolean; claimed_by_me: boolean; claim?: { name: string; registration_no: string; note: string }; posted_by: string | null };

export function LostFound() {
  const [kind, setKind] = useState("");
  const d = useLoad(() => get<LF[]>(`/api/lost-found?kind=${kind}`), [kind]);
  const { busy, run } = useDo();
  const [f, setF] = useState({ kind: "lost", title: "", description: "", place: "", holding: "" });
  const [claim, setClaim] = useState<{ id: number; note: string } | null>(null);
  return (
    <div className="screen">
      <TopBar title="Lost and found" back="/more" />
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/lost-found", { ...f, day: todayIso(), place: f.place || null, holding: f.holding || null }), "Posted.")) { setF({ ...f, title: "", description: "" }); d.refresh(); } }}>
        <h3>Lost or found something?</h3>
        <div className="seg" role="group" aria-label="Kind">{["lost", "found"].map((k) => <button type="button" key={k} aria-pressed={f.kind === k} onClick={() => setF({ ...f, kind: k })}>{k === "lost" ? "I lost" : "I found"}</button>)}</div>
        <input className="input" required minLength={3} placeholder="What is it?" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
        <input className="input" placeholder="Where?" value={f.place} onChange={(e) => setF({ ...f, place: e.target.value })} />
        <input className="input" placeholder="Describe it (colour, marks)" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />
        {f.kind === "found" && <input className="input" placeholder="Where is it now? (with me, with the guard...)" value={f.holding} onChange={(e) => setF({ ...f, holding: e.target.value })} />}
        <button className="btn btn--primary" disabled={busy}>Post</button>
      </form>
      <div className="seg" role="group" aria-label="Filter">{[["", "All"], ["lost", "Lost"], ["found", "Found"]].map(([k, l]) => <button type="button" key={k} aria-pressed={kind === k} onClick={() => setKind(k)}>{l}</button>)}</div>
      <Err d={d} />
      {d.data?.length === 0 && <Empty text="Nothing posted." />}
      {d.data?.map((x) => (
        <div key={x.id} className="card stack">
          <div className="row row--between"><strong>{x.title}</strong><span className="row"><Chip status={x.kind} /><Chip status={x.status} /></span></div>
          <p className="caption">{x.day}{x.place ? ` · ${x.place}` : ""}{x.holding ? ` · ${x.holding}` : ""}</p>
          {x.description && <p>{x.description}</p>}
          {x.claim && <p className="tint tint--mint card">Claimed by {x.claim.name} ({x.claim.registration_no}): {x.claim.note}</p>}
          {x.kind === "found" && x.status === "open" && !x.mine && (claim?.id === x.id ? (
            <form className="stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post(`/api/lost-found/${x.id}/claim`, { note: claim.note }), "Sent to whoever has it.")) { setClaim(null); d.refresh(); } }}>
              <input className="input" required minLength={5} placeholder="Something only the owner would know" value={claim.note} onChange={(e) => setClaim({ id: x.id, note: e.target.value })} />
              <button className="btn btn--primary" disabled={busy}>Claim</button>
            </form>
          ) : <button className="btn btn--sm" onClick={() => setClaim({ id: x.id, note: "" })}>This is mine</button>)}
          {x.claimed_by_me && <p className="caption">Your claim is with the person holding it.</p>}
          {x.can_close && x.status !== "closed" && (
            <div className="row">
              <button className="btn btn--sm" onClick={async () => { await run(() => post(`/api/lost-found/${x.id}/resolve`, { handed_over: true }), "Closed."); d.refresh(); }}>{x.claim ? "Handed over" : "Close"}</button>
              {x.claim && <button className="btn btn--sm" onClick={async () => { await run(() => post(`/api/lost-found/${x.id}/resolve`, { handed_over: false }), "Reopened."); d.refresh(); }}>Wrong person</button>}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- placements (student)

type Opp = { id: number; kind: string; company: string; title: string; description: string; branches: string[]; min_year: number; deadline: string | null; apply_url: string | null; closed: boolean; applicants: number; mine?: { status: string; note: string } | null };

export function Placements() {
  const d = useLoad(() => get<Opp[]>("/api/opportunities"), []);
  const { busy, run } = useDo();
  const [open, setOpen] = useState<number | null>(null);
  const [note, setNote] = useState("");
  return (
    <div className="screen">
      <TopBar title="Placements and internships" back="/more" />
      <Err d={d} />
      {d.data?.length === 0 && <Empty text="Nothing open for your branch right now." />}
      {d.data?.map((o) => (
        <div key={o.id} className="card stack">
          <div className="row row--between"><strong>{o.company}</strong><Chip status={o.kind} /></div>
          <h3>{o.title}</h3>
          <p className="caption">{o.branches.length ? o.branches.join(", ") : "All branches"} · year {o.min_year}+{o.deadline ? ` · apply by ${fmt(o.deadline)}` : ""}</p>
          {o.description && <p style={{ whiteSpace: "pre-wrap" }}>{o.description}</p>}
          {o.mine && o.mine.status !== "withdrawn" && <p>Your application: <strong>{o.mine.status}</strong> · <Link to={`/placements/${o.id}/rounds`}>see the rounds</Link></p>}
          {!o.closed && (open === o.id ? (
            <form className="stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post(`/api/opportunities/${o.id}/apply`, { note }), "Applied.")) { setOpen(null); d.refresh(); } }}>
              <textarea className="input" rows={3} placeholder="CGPA, skills, a line about you" value={note} onChange={(e) => setNote(e.target.value)} />
              <button className="btn btn--primary" disabled={busy}>Send application</button>
            </form>
          ) : <button className="btn btn--sm" onClick={() => { setOpen(o.id); setNote(o.mine?.note ?? ""); }}>{o.mine && o.mine.status !== "withdrawn" ? "Edit application" : "Apply"}</button>)}
          {o.apply_url && <a className="btn btn--sm" href={o.apply_url} target="_blank" rel="noreferrer noopener">Company page</a>}
          {o.closed && <p className="caption">Closed.</p>}
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- calendar

type Ev = { day: string; kind: string; title: string; time: string | null; to: string | null };

export function CalendarPage() {
  const d = useLoad(() => get<Ev[]>("/api/calendar"), []);
  const byDay = new Map<string, Ev[]>();
  d.data?.forEach((e) => byDay.set(e.day, [...(byDay.get(e.day) ?? []), e]));
  return (
    <div className="screen">
      <TopBar title="Next 30 days" back="/more" />
      <Err d={d} />
      {d.data?.length === 0 && <Empty text="Nothing coming up." />}
      {[...byDay.entries()].map(([day, evs]) => (
        <div key={day} className="card stack">
          <strong>{day}</strong>
          {evs.map((e, i) => (
            <div key={i} className="row row--between">
              <span>{e.title}</span>
              <span className="row"><span className="caption">{e.time ?? ""}</span><Chip status={e.kind} />{e.to && <Link className="btn btn--sm" to={e.to}>Open</Link>}</span>
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}
