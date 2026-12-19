import { useState, type ChangeEvent } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, get, post } from "../lib/api";
import { Chip, Empty, ErrorBox, Loading, TopBar, useLoad, useToast } from "../ui/ui";

const msg = (e: unknown) => (e instanceof ApiError ? (e.status === 0 ? "You are offline." : e.message) : String(e));
function useDo() {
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
const readFile = (e: ChangeEvent<HTMLInputElement>) =>
  new Promise<string>((res) => {
    const f = e.target.files?.[0];
    if (!f) return res("");
    const r = new FileReader();
    r.onload = () => res(String(r.result));
    r.readAsText(f);
    e.target.value = "";
  });
import { todayIso as today } from "../ui/act";

// ---------------------------------------------------------------- student: attendance and marks

type Att = { minimum: number; overall: number; subjects: { subject_id: number; subject: string; code: string; attended: number; held: number; percent: number; short: boolean; classes_to_recover: number; absent_on: { day: string; period: number }[] }[] };

export function MyAttendance() {
  const d = useLoad(() => get<Att>("/api/me/attendance"), []);
  return (
    <div className="screen">
      <TopBar title="My attendance" back="/more" />
      {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
      {d.loading && !d.data && <Loading />}
      {d.data && (
        <>
          <div className="card row row--between">
            <div><strong>Overall</strong><p className="caption">Minimum needed: {d.data.minimum}%</p></div>
            <strong style={{ fontSize: "1.6rem" }}>{d.data.overall}%</strong>
          </div>
          {d.data.subjects.length === 0 && <Empty text="No classes yet." />}
          {d.data.subjects.map((s) => (
            <div key={s.code} className={`card stack ${s.short ? "tint tint--rose" : ""}`}>
              <div className="row row--between"><strong>{s.subject}</strong><strong>{s.percent}%</strong></div>
              <Link className="caption" to={`/subjects/${s.subject_id}/syllabus`}>Syllabus and outcomes</Link>
              <p className="caption">{s.attended} of {s.held} classes attended</p>
              {s.short && <p>Below {d.data!.minimum}%. Attend the next <strong>{s.classes_to_recover}</strong> classes in a row to get back to the minimum, or you may not be allowed in the exam.</p>}
              {s.absent_on.length > 0 && (
                <details>
                  <summary className="caption">Days marked absent</summary>
                  <p className="caption">{s.absent_on.map((a) => `${a.day} (period ${a.period})`).join(", ")}</p>
                </details>
              )}
            </div>
          ))}
        </>
      )}
    </div>
  );
}

type MyMarks = { subjects: { subject_id: number; subject: string; code: string; credits: number; components: { name: string; kind: string; max: number; marks: number | null; absent: boolean }[]; internal_total: number; internal_max: number }[] };

export function MyMarksPage() {
  const d = useLoad(() => get<MyMarks>("/api/me/marks"), []);
  return (
    <div className="screen">
      <TopBar title="My marks" back="/more" />
      {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
      {d.loading && !d.data && <Loading />}
      {d.data && d.data.subjects.length === 0 && <Empty text="No marks published yet." />}
      {d.data?.subjects.map((s) => (
        <div key={s.code} className="card stack">
          <div className="row row--between"><strong>{s.subject}</strong><span className="caption">{s.code} · {s.credits} credits · <Link to={`/subjects/${s.subject_id}/syllabus`}>syllabus</Link></span></div>
          {s.components.length === 0 && <p className="caption">Nothing published yet.</p>}
          {s.components.map((c) => (
            <div key={c.name} className="row row--between">
              <span>{c.name} <span className="caption">({c.kind})</span></span>
              <strong>{c.absent ? "Absent" : `${c.marks} / ${c.max}`}</strong>
            </div>
          ))}
          {s.internal_max > 0 && <p className="caption">Internal total: {s.internal_total} / {s.internal_max}</p>}
        </div>
      ))}
    </div>
  );
}

// ---------------------------------------------------------------- staff: classes taught

type Teaching = { id: number; subject: string; code: string; semester: number; section: string; faculty: string; faculty_code: string };

export function Teach() {
  const d = useLoad(() => get<Teaching[]>("/api/academics/teachings"), []);
  return (
    <div className="screen">
      <TopBar title="My classes" back="/more" />
      {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
      {d.loading && !d.data && <Loading />}
      {d.data && d.data.length === 0 && <Empty text="No classes are assigned to you yet." />}
      {d.data?.map((t) => (
        <Link key={t.id} to={`/staff/teach/${t.id}`} className="card row row--between">
          <span><strong>{t.subject}</strong><span className="caption" style={{ display: "block" }}>{t.code} · section {t.section} · {t.faculty}</span></span>
          <span className="caption">Open</span>
        </Link>
      ))}
    </div>
  );
}

type Sheet = { id: number; subject: string; section: string; minimum: number; students: { registration_no: string; name: string; attended: number; held: number; percent: number; short: boolean }[] };
type LogRow = { id: number; day: string; period: number; topic: string | null; logged_by: string; absent: number; total: number };
type Comp = { id: number; name: string; kind: string; max: number; status: string };

export function TeachClass() {
  const { id } = useParams();
  const sheet = useLoad(() => get<Sheet>(`/api/academics/teachings/${id}/sheet`), [id]);
  const log = useLoad(() => get<LogRow[]>(`/api/academics/teachings/${id}/log`), [id]);
  const comps = useLoad(() => get<Comp[]>(`/api/academics/teachings/${id}/components`), [id]);
  const { busy, run } = useDo();
  const [day, setDay] = useState(today());
  const [period, setPeriod] = useState(1);
  const [topic, setTopic] = useState("");
  const [absent, setAbsent] = useState<Set<string>>(new Set());
  const [leave, setLeave] = useState<Set<string>>(new Set());
  const [cname, setCname] = useState("");
  const [ckind, setCkind] = useState("internal");
  const [cmax, setCmax] = useState(20);

  const flip = (set: Set<string>, set2: (s: Set<string>) => void, reg: string) => {
    const n = new Set(set);
    n.has(reg) ? n.delete(reg) : n.add(reg);
    set2(n);
  };
  async function save() {
    const r = await run(() => post<{ present: number; absent: number; edited: boolean }>(`/api/academics/teachings/${id}/attendance`, { day, period, topic: topic || null, absent: [...absent], leave: [...leave] }),
      "Attendance saved.");
    if (r) {
      setAbsent(new Set());
      setLeave(new Set());
      sheet.refresh();
      log.refresh();
    }
  }
  async function upload(e: ChangeEvent<HTMLInputElement>) {
    const csv = await readFile(e);
    if (csv && (await run(() => post(`/api/academics/teachings/${id}/attendance/csv`, { day, period, csv }), "Attendance uploaded."))) {
      sheet.refresh();
      log.refresh();
    }
  }
  async function addComp() {
    if (await run(() => post(`/api/academics/teachings/${id}/components`, { name: cname, kind: ckind, max_marks: cmax }), "Added.")) {
      setCname("");
      comps.refresh();
    }
  }
  return (
    <div className="screen">
      <TopBar title={sheet.data ? sheet.data.subject : "Class"} back="/staff/teach" />
      {sheet.error ? <ErrorBox error={sheet.error} retry={sheet.refresh} /> : null}
      {sheet.loading && !sheet.data && <Loading />}
      {sheet.data && (
        <>
          <div className="card stack">
            <h3>Take attendance · section {sheet.data.section}</h3>
            <div className="row">
              <input className="input" type="date" max={today()} value={day} onChange={(e) => setDay(e.target.value)} />
              <select className="input" value={period} onChange={(e) => setPeriod(Number(e.target.value))}>
                {Array.from({ length: 8 }, (_, i) => i + 1).map((p) => <option key={p} value={p}>Period {p}</option>)}
              </select>
            </div>
            <input className="input" placeholder="Topic taught (optional)" maxLength={160} value={topic} onChange={(e) => setTopic(e.target.value)} />
            <p className="caption">Everyone is present unless you mark them. Tap A for absent, L for approved leave.</p>
            {sheet.data.students.map((s) => (
              <div key={s.registration_no} className="row row--between">
                <span>{s.name}<span className="caption" style={{ display: "block" }}>{s.registration_no} · {s.percent}%{s.short ? " · SHORT" : ""}</span></span>
                <span className="seg" role="group" aria-label={`Attendance of ${s.name}`}>
                  <button type="button" aria-pressed={absent.has(s.registration_no)} onClick={() => { flip(absent, setAbsent, s.registration_no); leave.delete(s.registration_no); }}>A</button>
                  <button type="button" aria-pressed={leave.has(s.registration_no)} onClick={() => { flip(leave, setLeave, s.registration_no); absent.delete(s.registration_no); }}>L</button>
                </span>
              </div>
            ))}
            <div className="row">
              <button className="btn btn--primary" disabled={busy} onClick={save}>Save ({absent.size} absent)</button>
              <label className="btn">
                Upload CSV
                <input type="file" accept=".csv,text/csv" hidden onChange={upload} />
              </label>
            </div>
            <p className="caption">CSV columns: registration_no, status (P, A or L), one row per student. Uploading for a class already taken corrects it.</p>
          </div>
          <div className="card stack">
            <h3>Classes held</h3>
            {log.data?.length === 0 && <p className="caption">None yet.</p>}
            {log.data?.map((l) => (
              <div key={l.id} className="row row--between">
                <span>{l.day} · period {l.period}<span className="caption" style={{ display: "block" }}>{l.topic || "No topic"} · logged by {l.logged_by}</span></span>
                <span className="caption">{l.absent} absent of {l.total}</span>
              </div>
            ))}
          </div>
          <div className="card stack">
            <Link className="btn" to={`/staff/teach/${id}/tools`}>Timetable, class messages, assignments</Link>
            <h3>Marks</h3>
            {comps.data?.map((c) => (
              <Link key={c.id} to={`/staff/marks/${c.id}`} className="row row--between">
                <span>{c.name} <span className="caption">({c.kind}, out of {c.max})</span></span>
                <Chip status={c.status} />
              </Link>
            ))}
            <div className="row">
              <input className="input" placeholder="New: Internal 2, Mid-sem..." value={cname} onChange={(e) => setCname(e.target.value)} />
              <select className="input" value={ckind} onChange={(e) => setCkind(e.target.value)}><option value="internal">Internal</option><option value="semester">Semester</option></select>
              <input className="input" type="number" min={1} max={200} value={cmax} onChange={(e) => setCmax(Number(e.target.value))} aria-label="Maximum marks" />
              <button className="btn" disabled={busy || cname.length < 2} onClick={addComp}>Add</button>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

type CompSheet = { id: number; name: string; kind: string; max: number; status: string; teaching: Teaching; students: { registration_no: string; name: string; entered: boolean; marks: number | null }[]; stats: { count: number; avg: number | null; min: number | null; max: number | null } };

export function EnterMarks() {
  const { id } = useParams();
  const d = useLoad(() => get<CompSheet>(`/api/academics/components/${id}`), [id]);
  const { busy, run } = useDo();
  const [vals, setVals] = useState<Record<string, string>>({});
  const [reason, setReason] = useState("");
  const published = d.data?.status === "published";
  const shown = (r: CompSheet["students"][number]) => vals[r.registration_no] ?? (r.entered ? (r.marks === null ? "AB" : String(r.marks)) : "");
  async function save() {
    const entries: Record<string, number | null> = {};
    for (const [k, v] of Object.entries(vals)) {
      const t = v.trim().toUpperCase();
      if (t === "") continue;
      entries[k] = t === "AB" ? null : Number(t);
    }
    if (await run(() => post(`/api/academics/components/${id}/marks`, { entries, reason: reason || null }), "Saved.")) {
      setVals({});
      d.refresh();
    }
  }
  async function csv(e: ChangeEvent<HTMLInputElement>) {
    const text = await readFile(e);
    if (text && (await run(() => post(`/api/academics/components/${id}/marks/csv`, { csv: text, reason: reason || null }), "Uploaded."))) d.refresh();
  }
  return (
    <div className="screen">
      <TopBar title={d.data ? `${d.data.name} · ${d.data.teaching.subject}` : "Marks"} back={d.data ? `/staff/teach/${d.data.teaching.id}` : "/staff/teach"} />
      {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
      {d.loading && !d.data && <Loading />}
      {d.data && (
        <div className="card stack">
          <div className="row row--between"><strong>Out of {d.data.max}</strong><Chip status={d.data.status} /></div>
          {d.data.stats.count > 0 && <p className="caption">Entered: {d.data.stats.count} · average {d.data.stats.avg} · lowest {d.data.stats.min} · highest {d.data.stats.max}</p>}
          {d.data.students.map((s) => (
            <div key={s.registration_no} className="row row--between">
              <span>{s.name}<span className="caption" style={{ display: "block" }}>{s.registration_no}</span></span>
              <input className="input" style={{ width: "5rem" }} inputMode="decimal" placeholder="AB or marks" aria-label={`Marks for ${s.name}`} value={shown(s)} onChange={(e) => setVals({ ...vals, [s.registration_no]: e.target.value })} />
            </div>
          ))}
          {published && <input className="input" placeholder="Reason for the correction (required)" value={reason} onChange={(e) => setReason(e.target.value)} />}
          <div className="row">
            <button className="btn btn--primary" disabled={busy || Object.keys(vals).length === 0} onClick={save}>{published ? "Save correction" : "Save"}</button>
            <label className="btn">Upload CSV<input type="file" accept=".csv,text/csv" hidden onChange={csv} /></label>
            {!published && <button className="btn" disabled={busy} onClick={async () => { if (await run(() => post(`/api/academics/components/${id}/publish`), "Published. Students have been told.")) d.refresh(); }}>Publish</button>}
          </div>
          <p className="caption">Type AB for absent. CSV columns: registration_no, marks. Publishing needs a mark or AB for everyone, and tells each student.</p>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- HoD set-up

type Setup = { branches: { id: number; name: string }[]; sections: { id: number; branch_id: number; label: string }[]; subjects: { id: number; code: string; name: string; branch_id: number; semester: number }[]; faculty: { code: string; name: string }[] };

export function AcademicSetup() {
  const d = useLoad(() => get<Setup>("/api/academics/setup"), []);
  const { busy, run } = useDo();
  const [f, setF] = useState({ code: "", name: "", branch_id: 0, semester: 1 });
  const [a, setA] = useState({ subject_id: 0, section_id: 0, faculty_code: "" });
  return (
    <div className="screen">
      <TopBar title="Subjects and teachers" back="/more" />
      {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
      {d.loading && !d.data && <Loading />}
      {d.data && (
        <>
          <div className="card stack">
            <h3>Add a subject</h3>
            <div className="row">
              <input className="input" placeholder="Code" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} />
              <input className="input" placeholder="Name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
            </div>
            <div className="row">
              <select className="input" value={f.branch_id} onChange={(e) => setF({ ...f, branch_id: Number(e.target.value) })}>
                <option value={0}>Branch</option>
                {d.data.branches.map((b) => <option key={b.id} value={b.id}>{b.name}</option>)}
              </select>
              <input className="input" type="number" min={1} max={8} value={f.semester} onChange={(e) => setF({ ...f, semester: Number(e.target.value) })} aria-label="Semester" />
              <button className="btn btn--primary" disabled={busy || !f.branch_id} onClick={async () => { if (await run(() => post("/api/academics/subjects", f), "Added.")) d.refresh(); }}>Add</button>
            </div>
          </div>
          <div className="card stack">
            <h3>Give a section a teacher for a subject</h3>
            <select className="input" value={a.subject_id} onChange={(e) => setA({ ...a, subject_id: Number(e.target.value) })}>
              <option value={0}>Subject</option>
              {d.data.subjects.map((s) => <option key={s.id} value={s.id}>{s.code} · {s.name} (sem {s.semester})</option>)}
            </select>
            <select className="input" value={a.section_id} onChange={(e) => setA({ ...a, section_id: Number(e.target.value) })}>
              <option value={0}>Section</option>
              {d.data.sections.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
            </select>
            <select className="input" value={a.faculty_code} onChange={(e) => setA({ ...a, faculty_code: e.target.value })}>
              <option value="">Faculty</option>
              {d.data.faculty.map((p) => <option key={p.code} value={p.code}>{p.name} ({p.code})</option>)}
            </select>
            <button className="btn btn--primary" disabled={busy || !a.subject_id || !a.section_id || !a.faculty_code} onClick={() => run(() => post("/api/academics/teachings", a), "Assigned.")}>Assign</button>
          </div>
        </>
      )}
    </div>
  );
}
