import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { fileUrl, get, post } from "../lib/api";
import { Chip, Empty, ErrorBox, fmt, Loading, TopBar, useLoad } from "../ui/ui";
import { plusDays, useDo } from "../ui/act";

const Err = ({ d }: { d: { error: unknown; refresh: () => void; loading: boolean; data: unknown } }) => (
  <>
    {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
    {d.loading && !d.data && <Loading />}
  </>
);
const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

// ---------------------------------------------------------------- class tools: timetable, notices, assignments

type Asg = { id: number; title: string; due_at: string; max_marks: number; submitted: number; graded: number; roll: number };

export function ClassTools() {
  const { id } = useParams();
  const { busy, run } = useDo();
  const asg = useLoad(() => get<Asg[]>(`/api/academics/teachings/${id}/assignments`), [id]);
  const [slots, setSlots] = useState<Set<string>>(new Set());
  const [n, setN] = useState({ kind: "notice", title: "", body: "", on_date: "" });
  const [a, setA] = useState({ title: "", description: "", due_at: `${plusDays(7)}T17:00`, max_marks: 10, allow_late: false });
  const key = (d: number, p: number) => `${d}-${p}`;
  return (
    <div className="screen">
      <TopBar title="Class tools" back={`/staff/teach/${id}`} />
      <div className="card stack">
        <h3>Timetable slots</h3>
        <p className="caption">Tick the periods this class is held. Clashes for the section or for you are refused.</p>
        <div style={{ overflowX: "auto" }}>
          <table className="table">
            <thead><tr><th />{DAYS.map((d) => <th key={d}>{d}</th>)}</tr></thead>
            <tbody>
              {Array.from({ length: 8 }, (_, p) => p + 1).map((p) => (
                <tr key={p}>
                  <th>P{p}</th>
                  {DAYS.map((_, d) => (
                    <td key={d}>
                      <input type="checkbox" aria-label={`${DAYS[d]} period ${p}`} checked={slots.has(key(d, p))} onChange={() => { const s = new Set(slots); if (s.has(key(d, p))) s.delete(key(d, p)); else s.add(key(d, p)); setSlots(s); }} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <button className="btn btn--primary" disabled={busy} onClick={() => run(() => post(`/api/academics/teachings/${id}/timetable`, { slots: [...slots].map((s) => ({ weekday: Number(s.split("-")[0]), period: Number(s.split("-")[1]) })) }), "Timetable saved.")}>Save timetable</button>
      </div>

      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post(`/api/academics/teachings/${id}/notices`, { ...n, on_date: n.on_date || null }), "Sent to the class.")) setN({ ...n, title: "", body: "" }); }}>
        <h3>Tell the class</h3>
        <select className="input" value={n.kind} onChange={(e) => setN({ ...n, kind: e.target.value })}>
          <option value="notice">Notice</option>
          <option value="cancelled">Class cancelled</option>
          <option value="rescheduled">Class moved</option>
          <option value="material">Study material</option>
        </select>
        <input className="input" required minLength={4} placeholder="Title" value={n.title} onChange={(e) => setN({ ...n, title: e.target.value })} />
        <textarea className="input" rows={3} placeholder="Details (optional)" value={n.body} onChange={(e) => setN({ ...n, body: e.target.value })} />
        {(n.kind === "cancelled" || n.kind === "rescheduled") && (
          <label className="stack"><span className="caption">Which day's class?</span><input className="input" type="date" required value={n.on_date} onChange={(e) => setN({ ...n, on_date: e.target.value })} /></label>
        )}
        <button className="btn btn--primary" disabled={busy}>Send</button>
      </form>

      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post(`/api/academics/teachings/${id}/assignments`, { ...a, due_at: new Date(a.due_at).toISOString() }), "Assignment set.")) { setA({ ...a, title: "", description: "" }); asg.refresh(); } }}>
        <h3>Set an assignment</h3>
        <input className="input" required minLength={4} placeholder="Title" value={a.title} onChange={(e) => setA({ ...a, title: e.target.value })} />
        <textarea className="input" rows={3} placeholder="What to do" value={a.description} onChange={(e) => setA({ ...a, description: e.target.value })} />
        <div className="row">
          <input className="input" type="datetime-local" value={a.due_at} onChange={(e) => setA({ ...a, due_at: e.target.value })} />
          <input className="input" type="number" min={1} max={200} value={a.max_marks} onChange={(e) => setA({ ...a, max_marks: Number(e.target.value) })} aria-label="Maximum marks" />
        </div>
        <label className="row"><input type="checkbox" checked={a.allow_late} onChange={(e) => setA({ ...a, allow_late: e.target.checked })} /> Accept late submissions (marked late)</label>
        <button className="btn btn--primary" disabled={busy}>Set</button>
      </form>
      <Err d={asg} />
      {asg.data?.map((x) => (
        <Link key={x.id} to={`/staff/assignment/${x.id}`} className="card row row--between">
          <span><strong>{x.title}</strong><span className="caption" style={{ display: "block" }}>Due {fmt(x.due_at)} · {x.submitted} of {x.roll} submitted · {x.graded} marked</span></span>
          <span className="caption">Open</span>
        </Link>
      ))}
    </div>
  );
}

type Subs = { title: string; max_marks: number; students: { registration_no: string; name: string; submitted: boolean; late: boolean; answer: string | null; link: string | null; marks: number | null; feedback: string | null }[] };

export function GradeAssignment() {
  const { id } = useParams();
  const d = useLoad(() => get<Subs>(`/api/assignments/${id}/submissions`), [id]);
  const { busy, run } = useDo();
  const [m, setM] = useState<Record<string, string>>({});
  const [fb, setFb] = useState<Record<string, string>>({});
  return (
    <div className="screen">
      <TopBar title={d.data?.title ?? "Submissions"} back="/staff/teach" />
      <Err d={d} />
      {d.data?.students.map((s) => (
        <div key={s.registration_no} className="card stack">
          <div className="row row--between">
            <span><strong>{s.name}</strong><span className="caption" style={{ display: "block" }}>{s.registration_no}</span></span>
            {s.submitted ? <Chip status={s.late ? "late" : "submitted"} /> : <span className="caption">Not submitted</span>}
          </div>
          {s.submitted && (
            <>
              {s.answer && <p style={{ whiteSpace: "pre-wrap" }}>{s.answer}</p>}
              {s.link && <a href={s.link} target="_blank" rel="noreferrer noopener">{s.link}</a>}
              <div className="row">
                <input className="input" style={{ width: "5rem" }} inputMode="decimal" placeholder={`/ ${d.data!.max_marks}`} value={m[s.registration_no] ?? (s.marks ?? "")} onChange={(e) => setM({ ...m, [s.registration_no]: e.target.value })} aria-label={`Marks for ${s.name}`} />
                <input className="input" placeholder="Feedback" value={fb[s.registration_no] ?? s.feedback ?? ""} onChange={(e) => setFb({ ...fb, [s.registration_no]: e.target.value })} />
                <button className="btn btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/assignments/${id}/grade`, { registration_no: s.registration_no, marks: Number(m[s.registration_no] ?? s.marks), feedback: fb[s.registration_no] ?? s.feedback ?? null }), "Marked.")) d.refresh(); }}>Save</button>
              </div>
            </>
          )}
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- leave decisions

type Leave = { reference: string; title: string; from_day: string; to_day: string; days: number; reason: string; medical_note: string | null; status: string; student: string; registration_no: string; actions: string[]; version: number };

export function LeaveDecisions() {
  const d = useLoad(() => get<{ items: Leave[] }>("/api/leave?status=submitted"), []);
  const { busy, run } = useDo();
  const [note, setNote] = useState<Record<string, string>>({});
  return (
    <div className="screen">
      <TopBar title="Leave requests" back="/more" />
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="Nothing waiting." />}
      {d.data?.items.map((l) => (
        <div key={l.reference} className="card stack">
          <div className="row row--between"><strong>{l.student}</strong><span className="caption">{l.title}</span></div>
          <p className="caption">{l.registration_no} · {l.from_day} to {l.to_day} ({l.days} day{l.days > 1 ? "s" : ""})</p>
          <p>{l.reason}{l.medical_note ? ` (${l.medical_note})` : ""}</p>
          <input className="input" placeholder="Reason, if declining" value={note[l.reference] ?? ""} onChange={(e) => setNote({ ...note, [l.reference]: e.target.value })} />
          <div className="row">
            <button className="btn btn--primary" disabled={busy} onClick={async () => { await run(() => post(`/api/leave/${l.reference}/actions`, { action: "approve", expected_version: l.version }), "Approved. Attendance updated."); d.refresh(); }}>Approve</button>
            <button className="btn" disabled={busy} onClick={async () => { await run(() => post(`/api/leave/${l.reference}/actions`, { action: "reject", note: note[l.reference], expected_version: l.version }), "Declined."); d.refresh(); }}>Decline</button>
          </div>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- exams (HoD / admin)

type ExamRow = { id: number; name: string; kind: string; semester: number; status: string; branch: string; reg_closes: string | null };
type Setup = { branches: { id: number; name: string }[]; subjects: { id: number; code: string; name: string; branch_id: number; semester: number }[] };

export function ExamAdmin() {
  const d = useLoad(() => get<ExamRow[]>("/api/exam-admin"), []);
  const setup = useLoad(() => get<Setup>("/api/academics/setup"), []);
  const { busy, run } = useDo();
  const [f, setF] = useState({ name: "", kind: "internal", branch_id: 0, semester: 1, reg_closes: "" });
  const [code, setCode] = useState("");
  const [verdict, setVerdict] = useState<{ valid: boolean; name: string | null; exam: string | null; registration_no: string } | null>(null);
  return (
    <div className="screen">
      <TopBar title="Exams" back="/more" />
      <div className="card stack">
        <h3>Check a hall ticket</h3>
        <div className="row">
          <input className="input" placeholder="Code on the ticket" value={code} onChange={(e) => setCode(e.target.value)} />
          <button className="btn" disabled={!code} onClick={async () => { const r = await run(() => get<NonNullable<typeof verdict>>(`/api/exams/verify/${encodeURIComponent(code.trim())}`)); if (r) setVerdict(r); }}>Check</button>
        </div>
        {verdict && <p className={`card tint tint--${verdict.valid ? "mint" : "rose"}`}>{verdict.valid ? "Valid" : "Not valid"}: {verdict.name} ({verdict.registration_no}) · {verdict.exam}</p>}
      </div>
      {setup.data && (
        <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/exam-admin", { ...f, reg_closes: f.reg_closes || null }), "Created. Add the papers next.")) { setF({ ...f, name: "" }); d.refresh(); } }}>
          <h3>New exam</h3>
          <input className="input" required minLength={3} placeholder="Name, e.g. Mid-semester examination" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          <div className="row">
            <select className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}><option value="internal">Internal</option><option value="semester">Semester</option></select>
            <input className="input" type="number" min={1} max={8} value={f.semester} onChange={(e) => setF({ ...f, semester: Number(e.target.value) })} aria-label="Semester" />
          </div>
          <select className="input" required value={f.branch_id} onChange={(e) => setF({ ...f, branch_id: Number(e.target.value) })}>
            <option value={0}>Branch</option>
            {setup.data.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
          </select>
          <label className="stack"><span className="caption">Registration closes (optional)</span><input className="input" type="date" value={f.reg_closes} onChange={(e) => setF({ ...f, reg_closes: e.target.value })} /></label>
          <button className="btn btn--primary" disabled={busy || !f.branch_id}>Create</button>
        </form>
      )}
      <Err d={d} />
      {d.data?.map((e) => (
        <Link key={e.id} to={`/staff/exams/${e.id}`} className="card row row--between">
          <span><strong>{e.name}</strong><span className="caption" style={{ display: "block" }}>{e.branch} · semester {e.semester} · {e.kind}</span></span>
          <Chip status={e.status} />
        </Link>
      ))}
    </div>
  );
}

type ExamDetailT = { exam: { id: number; name: string; status: string }; eligible: number; papers: { subject: string; code: string; day: string; start: string; venue: string | null }[]; items: { registration_no: string; name: string; status: string; reason: string | null }[] };

export function ExamDetail() {
  const { id } = useParams();
  const d = useLoad(() => get<ExamDetailT>(`/api/exam-admin/${id}`), [id]);
  const list = useLoad(() => get<ExamRow[]>("/api/exam-admin"), []);
  const setup = useLoad(() => get<Setup>("/api/academics/setup"), []);
  const { busy, run } = useDo();
  const [p, setP] = useState({ subject_id: 0, day: plusDays(30), start: "10:00", minutes: 180, venue: "" });
  const [why, setWhy] = useState<Record<string, string>>({});
  const meta = list.data?.find((x) => x.id === Number(id));
  const subs = setup.data?.subjects.filter((s) => s.semester === meta?.semester) ?? [];
  return (
    <div className="screen">
      <TopBar title={d.data?.exam.name ?? "Exam"} back="/staff/exams" />
      <Err d={d} />
      {d.data && (
        <>
          <div className="card row row--between">
            <span>{d.data.eligible} students eligible · <Chip status={d.data.exam.status} /></span>
            <span className="row">
              {d.data.exam.status !== "open" && <button className="btn btn--primary btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/exam-admin/${id}/status`, { status: "open" }), "Open. Students have been told.")) d.refresh(); }}>Open registration</button>}
              {d.data.exam.status === "open" && <button className="btn btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/exam-admin/${id}/status`, { status: "closed" }), "Closed.")) d.refresh(); }}>Close</button>}
            </span>
          </div>
          <div className="card stack">
            <h3>Papers</h3>
            {d.data.papers.map((x) => <div key={x.code} className="row row--between"><span>{x.subject}</span><span className="caption">{x.day} {x.start}{x.venue ? ` · ${x.venue}` : ""}</span></div>)}
            <select className="input" value={p.subject_id} onChange={(e) => setP({ ...p, subject_id: Number(e.target.value) })}>
              <option value={0}>Subject</option>
              {subs.map((s) => <option key={s.id} value={s.id}>{s.code} · {s.name}</option>)}
            </select>
            <div className="row">
              <input className="input" type="date" value={p.day} onChange={(e) => setP({ ...p, day: e.target.value })} />
              <input className="input" value={p.start} onChange={(e) => setP({ ...p, start: e.target.value })} aria-label="Start time" />
              <input className="input" type="number" value={p.minutes} onChange={(e) => setP({ ...p, minutes: Number(e.target.value) })} aria-label="Minutes" />
            </div>
            <input className="input" placeholder="Venue" value={p.venue} onChange={(e) => setP({ ...p, venue: e.target.value })} />
            <button className="btn btn--primary" disabled={busy || !p.subject_id} onClick={async () => { if (await run(() => post(`/api/exam-admin/${id}/papers`, { ...p, venue: p.venue || null }), "Paper added.")) d.refresh(); }}>Add paper</button>
          </div>
          <div className="card stack">
            <h3>Registrations</h3>
            {d.data.items.length === 0 && <p className="caption">None yet.</p>}
            {d.data.items.map((r) => (
              <div key={r.registration_no} className="stack">
                <div className="row row--between"><span>{r.name}<span className="caption" style={{ display: "block" }}>{r.registration_no}</span></span><Chip status={r.status} /></div>
                {r.status === "withheld" && (
                  <div className="row">
                    <span className="caption">{r.reason}</span>
                    <input className="input" placeholder="Reason for allowing" value={why[r.registration_no] ?? ""} onChange={(e) => setWhy({ ...why, [r.registration_no]: e.target.value })} />
                    <button className="btn btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/exam-admin/${id}/override`, { registration_no: r.registration_no, note: why[r.registration_no] }), "Allowed.")) d.refresh(); }}>Allow</button>
                  </div>
                )}
              </div>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- mess manager

type MenuT = { mess: string; mess_id: number; days: ({ weekday: number; name: string } & Record<string, string | number>)[] };
type Fb = { meals: { meal: string; average: number; count: number }[]; comments: { day: string; meal: string; rating: number; comment: string }[] };
type Rebate = { id: number; from_day: string; to_day: string; days: number; amount: number; reason: string; status: string; student: string; registration_no: string };
const MEALS = ["breakfast", "lunch", "snacks", "dinner"];

export function MessManage() {
  const menu = useLoad(() => get<MenuT>("/api/mess"), []);
  const fb = useLoad(() => get<Fb>("/api/mess/feedback"), []);
  const rb = useLoad(() => get<Rebate[]>("/api/mess/rebates"), []);
  const { busy, run } = useDo();
  const [edit, setEdit] = useState<Record<string, string>>({});
  const [why, setWhy] = useState<Record<number, string>>({});
  const waiting = rb.data?.filter((x) => x.status === "requested") ?? [];
  return (
    <div className="screen">
      <TopBar title="Mess" back="/more" />
      <Err d={menu} />
      {menu.data && (
        <div className="card stack">
          <h3>{menu.data.mess}: weekly menu</h3>
          {menu.data.days.map((d) => (
            <div key={d.weekday} className="stack">
              <strong>{d.name}</strong>
              {MEALS.map((m) => <input key={m} className="input" placeholder={m} aria-label={`${d.name} ${m}`} value={edit[`${d.weekday}-${m}`] ?? String(d[m] ?? "")} onChange={(e) => setEdit({ ...edit, [`${d.weekday}-${m}`]: e.target.value })} />)}
            </div>
          ))}
          <button className="btn btn--primary" disabled={busy || Object.keys(edit).length === 0} onClick={async () => { if (await run(() => post(`/api/mess/${menu.data!.mess_id}/menu`, { entries: Object.entries(edit).map(([k, items]) => ({ weekday: Number(k.split("-")[0]), meal: k.split("-")[1], items })) }), "Menu saved.")) { setEdit({}); menu.refresh(); } }}>Save menu</button>
        </div>
      )}
      {fb.data && (
        <div className="card stack">
          <h3>Feedback, last 14 days (anonymous)</h3>
          {fb.data.meals.length === 0 && <p className="caption">None yet.</p>}
          {fb.data.meals.map((m) => <div key={m.meal} className="row row--between"><span style={{ textTransform: "capitalize" }}>{m.meal}</span><strong>{m.average} / 5 <span className="caption">({m.count})</span></strong></div>)}
          {fb.data.comments.map((c, i) => <p key={i} className="caption">{c.day} {c.meal} ({c.rating}): {c.comment}</p>)}
        </div>
      )}
      <h3>Rebate requests</h3>
      {waiting.length === 0 && <Empty text="No requests waiting." />}
      {waiting.map((x) => (
        <div key={x.id} className="card stack">
          <div className="row row--between"><strong>{x.student}</strong><span>Rs {x.amount}</span></div>
          <p className="caption">{x.registration_no} · {x.from_day} to {x.to_day} ({x.days} days) · {x.reason}</p>
          <input className="input" placeholder="Reason, if declining" value={why[x.id] ?? ""} onChange={(e) => setWhy({ ...why, [x.id]: e.target.value })} />
          <div className="row">
            <button className="btn btn--primary" disabled={busy} onClick={async () => { await run(() => post(`/api/mess/rebates/${x.id}/decide`, { approve: true }), "Approved."); rb.refresh(); }}>Approve</button>
            <button className="btn" disabled={busy} onClick={async () => { await run(() => post(`/api/mess/rebates/${x.id}/decide`, { approve: false, note: why[x.id] }), "Declined."); rb.refresh(); }}>Decline</button>
          </div>
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- library desk

type Desk = { student: string; registration_no: string; fines_due: number; loans: { id: number; title: string; due_on: string; returned_on: string | null; overdue: boolean; fine: number; fine_paid: boolean }[] };
type Book = { id: number; title: string; author: string; available: number; copies: number };

export function LibraryDesk() {
  const { busy, run } = useDo();
  const [reg, setReg] = useState("");
  const [desk, setDesk] = useState<Desk | null>(null);
  const [q, setQ] = useState("");
  const books = useLoad(() => get<Book[]>(`/api/library/books?q=${encodeURIComponent(q)}`), [q]);
  const [nb, setNb] = useState({ title: "", author: "", copies: 1, shelf: "" });
  async function lookup(r = reg) {
    const x = await run(() => get<Desk>(`/api/library/desk/${r.trim()}`));
    if (x) setDesk(x);
  }
  return (
    <div className="screen">
      <TopBar title="Library desk" back="/more" />
      <form className="card stack" onSubmit={(e) => { e.preventDefault(); lookup(); }}>
        <h3>Student</h3>
        <div className="row"><input className="input" inputMode="numeric" placeholder="Registration number" value={reg} onChange={(e) => setReg(e.target.value)} /><button className="btn btn--primary">Open</button></div>
      </form>
      {desk && (
        <div className="card stack">
          <div className="row row--between"><strong>{desk.student}</strong>{desk.fines_due > 0 && <strong>Fines Rs {desk.fines_due}</strong>}</div>
          {desk.loans.map((l) => (
            <div key={l.id} className="row row--between">
              <span>{l.title}<span className="caption" style={{ display: "block" }}>{l.returned_on ? `Returned${l.fine ? `, fine Rs ${l.fine}${l.fine_paid ? " paid" : ""}` : ""}` : `Due ${l.due_on}${l.overdue ? ` · overdue Rs ${l.fine}` : ""}`}</span></span>
              <span className="row">
                {!l.returned_on && <button className="btn btn--sm" disabled={busy} onClick={async () => { await run(() => post(`/api/library/loans/${l.id}/return`), "Returned."); lookup(desk.registration_no); }}>Return</button>}
                {l.returned_on && l.fine > 0 && !l.fine_paid && <button className="btn btn--sm" disabled={busy} onClick={async () => { await run(() => post(`/api/library/loans/${l.id}/fine-paid`), "Fine recorded."); lookup(desk.registration_no); }}>Fine paid</button>}
              </span>
            </div>
          ))}
        </div>
      )}
      <input className="input" type="search" placeholder="Find a book to issue" value={q} onChange={(e) => setQ(e.target.value)} />
      {books.data?.map((b) => (
        <div key={b.id} className="card row row--between">
          <span><strong>{b.title}</strong><span className="caption" style={{ display: "block" }}>{b.author} · {b.available} of {b.copies} free</span></span>
          <button className="btn btn--sm" disabled={busy || !desk || b.available === 0} onClick={async () => { await run(() => post("/api/library/issue", { registration_no: desk!.registration_no, book_id: b.id }), "Issued for 14 days."); books.refresh(); lookup(desk!.registration_no); }}>{desk ? "Issue" : "Open a student first"}</button>
        </div>
      ))}
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/library/books", { ...nb, shelf: nb.shelf || null }), "Added.")) { setNb({ title: "", author: "", copies: 1, shelf: "" }); books.refresh(); } }}>
        <h3>Add a book</h3>
        <input className="input" required placeholder="Title" value={nb.title} onChange={(e) => setNb({ ...nb, title: e.target.value })} />
        <input className="input" required placeholder="Author" value={nb.author} onChange={(e) => setNb({ ...nb, author: e.target.value })} />
        <div className="row">
          <input className="input" type="number" min={1} value={nb.copies} onChange={(e) => setNb({ ...nb, copies: Number(e.target.value) })} aria-label="Copies" />
          <input className="input" placeholder="Shelf" value={nb.shelf} onChange={(e) => setNb({ ...nb, shelf: e.target.value })} />
        </div>
        <button className="btn btn--primary" disabled={busy}>Add</button>
      </form>
    </div>
  );
}

// ---------------------------------------------------------------- placements (staff)

type Opp = { id: number; kind: string; company: string; title: string; deadline: string | null; closed: boolean; applicants: number; branches: string[] };

export function PlacementsAdmin() {
  const d = useLoad(() => get<Opp[]>("/api/opportunities"), []);
  const { busy, run } = useDo();
  const [f, setF] = useState({ kind: "placement", company: "", title: "", description: "", branch_codes: "", min_year: 1, deadline: "", apply_url: "" });
  return (
    <div className="screen">
      <TopBar title="Placements" back="/more" />
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/opportunities", { ...f, branch_codes: f.branch_codes.split(",").map((s) => s.trim()).filter(Boolean), deadline: f.deadline ? new Date(f.deadline).toISOString() : null, apply_url: f.apply_url || null }), "Posted. Eligible students have been told.")) { setF({ ...f, company: "", title: "", description: "" }); d.refresh(); } }}>
        <h3>Post an opportunity</h3>
        <select className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
          <option value="placement">Placement drive</option>
          <option value="internship">Internship</option>
          <option value="workshop">Workshop</option>
        </select>
        <input className="input" required placeholder="Company or organiser" value={f.company} onChange={(e) => setF({ ...f, company: e.target.value })} />
        <input className="input" required minLength={4} placeholder="Title" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
        <textarea className="input" rows={3} placeholder="Details, eligibility, package or stipend" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />
        <input className="input" placeholder="Branch codes, comma separated (empty = all)" value={f.branch_codes} onChange={(e) => setF({ ...f, branch_codes: e.target.value })} />
        <div className="row">
          <input className="input" type="number" min={1} max={4} value={f.min_year} onChange={(e) => setF({ ...f, min_year: Number(e.target.value) })} aria-label="Minimum year" />
          <input className="input" type="datetime-local" value={f.deadline} onChange={(e) => setF({ ...f, deadline: e.target.value })} />
        </div>
        <input className="input" placeholder="Company link (https://...)" value={f.apply_url} onChange={(e) => setF({ ...f, apply_url: e.target.value })} />
        <button className="btn btn--primary" disabled={busy}>Post</button>
      </form>
      <Err d={d} />
      {d.data?.map((o) => (
        <div key={o.id} className="card row row--between">
          <span><strong>{o.company}: {o.title}</strong><span className="caption" style={{ display: "block" }}>{o.applicants} applied{o.closed ? " · closed" : ""}</span></span>
          <span className="row">
            <Link className="btn btn--sm" to={`/staff/placements/${o.id}`}>Applicants</Link>
            <Link className="btn btn--sm" to={`/staff/placements/${o.id}/rounds`}>Rounds</Link>
            {!o.closed && <button className="btn btn--sm" onClick={async () => { await run(() => post(`/api/opportunities/${o.id}/close`), "Closed."); d.refresh(); }}>Close</button>}
          </span>
        </div>
      ))}
    </div>
  );
}

type Applicants = { opportunity: { id: number; title: string; company: string }; items: { registration_no: string; name: string; branch: string; year: number; mobile: string; note: string; status: string; skills?: string[]; resume_link?: string | null; github?: string | null; linkedin?: string | null }[] };

export function PlacementApplicants() {
  const { id } = useParams();
  const d = useLoad(() => get<Applicants>(`/api/opportunities/${id}/applicants`), [id]);
  const { busy, run } = useDo();
  async function csv() {
    const url = await fileUrl(`/api/opportunities/${id}/applicants.csv`);
    const a = document.createElement("a");
    a.href = url;
    a.download = `applicants-${id}.csv`;
    a.click();
  }
  return (
    <div className="screen">
      <TopBar title={d.data ? `${d.data.opportunity.company}: applicants` : "Applicants"} back="/staff/placements" />
      <Err d={d} />
      {d.data && <div className="row row--between"><span className="caption">{d.data.items.length} applicants</span><button className="btn btn--sm" onClick={csv}>Download CSV</button></div>}
      {d.data?.items.map((s) => (
        <div key={s.registration_no} className="card stack">
          <div className="row row--between"><strong>{s.name}</strong><Chip status={s.status} /></div>
          <p className="caption">{s.registration_no} · {s.branch} · year {s.year} · {s.mobile}</p>
          {s.note && <p>{s.note}</p>}
          {!!s.skills?.length && <p className="caption">Skills: {s.skills.join(", ")}</p>}
          <p className="caption">{[["Resume", s.resume_link], ["GitHub", s.github], ["LinkedIn", s.linkedin]].filter(([, u]) => u).map(([n, u]) => <a key={n as string} href={u as string} target="_blank" rel="noreferrer" style={{ marginRight: 12 }}>{n}</a>)}</p>
          <div className="row">
            {["shortlisted", "selected", "rejected"].map((st) => (
              <button key={st} className="btn btn--sm" disabled={busy || s.status === st} onClick={async () => { await run(() => post(`/api/opportunities/${id}/decide`, { registration_no: s.registration_no, status: st }), `Marked ${st}.`); d.refresh(); }}>{st[0].toUpperCase() + st.slice(1)}</button>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
