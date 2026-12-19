import { askText } from "../ui/ask";
import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ApiError, get, post } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Chip, Empty, ErrorBox, fmt, Loading, TopBar, useLoad, useToast } from "../ui/ui";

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

type Sos = { id: number; kind: string; note: string | null; place: string | null; status: string; at: string; acknowledged_at: string | null; resolution_note: string | null; student?: string; registration_no?: string; mobile?: string };
type Help = { emergency: { name: string; number: string; note: string }[]; mine: { name: string; role: string; number: string }[] };

const KINDS: [string, string][] = [
  ["medical", "Medical"],
  ["safety", "I am not safe"],
  ["harassment", "Harassment"],
  ["mental_health", "I need to talk to someone"],
  ["other", "Other"],
];

export function Safety() {
  const { me } = useAuth();
  const student = me?.kind === "student";
  const help = useLoad(() => get<Help>("/api/help"), []);
  const mine = useLoad(() => (student ? get<{ items: Sos[] }>("/api/sos") : Promise.resolve({ items: [] as Sos[] })), []);
  const { busy, run } = useDo();
  const [kind, setKind] = useState("medical");
  const [note, setNote] = useState("");
  const [place, setPlace] = useState("");
  const [confirm, setConfirm] = useState(false);
  const active = mine.data?.items.find((s) => s.status !== "resolved");

  useEffect(() => {
    if (!active) return;
    const t = setInterval(mine.refresh, 10000);
    return () => clearInterval(t);
  });

  async function send() {
    const loc = await new Promise<{ lat?: number; lng?: number }>((res) => {
      if (!navigator.geolocation) return res({});
      navigator.geolocation.getCurrentPosition((p) => res({ lat: p.coords.latitude, lng: p.coords.longitude }), () => res({}), { timeout: 4000 });
    });
    await run(() => post("/api/sos", { kind, note: note || null, place: place || null, ...loc }), "Alert sent. Help is being told.");
    setConfirm(false);
    mine.refresh();
  }
  return (
    <div className="screen">
      <TopBar title="Safety and help" back="/more" />
      {student && !active && (
        <div className="card stack tint tint--rose">
          <h2>Need help now?</h2>
          <div className="seg" role="group" aria-label="What is wrong">
            {KINDS.map(([k, l]) => <button type="button" key={k} aria-pressed={kind === k} onClick={() => setKind(k)}>{l}</button>)}
          </div>
          <input className="input" placeholder="Where are you? (optional)" maxLength={160} value={place} onChange={(e) => setPlace(e.target.value)} />
          <input className="input" placeholder="Anything we should know? (optional)" maxLength={300} value={note} onChange={(e) => setNote(e.target.value)} />
          {!confirm ? (
            <button className="btn btn--danger btn--block" onClick={() => setConfirm(true)}>Send an SOS</button>
          ) : (
            <div className="row">
              <button className="btn btn--danger" disabled={busy} onClick={send}>Yes, alert the wardens and security</button>
              <button className="btn" onClick={() => setConfirm(false)}>Cancel</button>
            </div>
          )}
          <p className="caption">This tells your warden, the security guards and the administration, with your location if your phone allows it. In danger, also call 112.</p>
        </div>
      )}
      {active && (
        <div className="card stack tint tint--mint">
          <div className="row row--between"><strong>Your alert</strong><Chip status={active.status} /></div>
          <p>{active.status === "open" ? "Sent. Waiting for someone to answer. Call 112 if it is urgent." : "Someone has seen your alert and is coming."}</p>
        </div>
      )}
      {help.error ? <ErrorBox error={help.error} retry={help.refresh} /> : null}
      {help.loading && !help.data && <Loading />}
      {help.data && (
        <div className="card stack">
          <h3>Who to call</h3>
          {[...help.data.mine.map((m) => ({ name: `${m.name} · ${m.role}`, number: m.number, note: "" })), ...help.data.emergency].map((h) => (
            <div key={h.name} className="row row--between">
              <span>{h.name}<span className="caption" style={{ display: "block" }}>{h.note}</span></span>
              <a className="btn btn--sm" href={`tel:${h.number.replace(/[^\d+]/g, "")}`}>{h.number}</a>
            </div>
          ))}
        </div>
      )}
      <div className="card row row--between">
        <div><strong>Harassment, ragging or something about a person?</strong><p className="caption">Only the grievance officer and Principal can read it.</p></div>
        <Link className="btn btn--sm" to="/report">Report privately</Link>
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- visitors (student)

type Visitor = { id: number; name: string; relation: string | null; phone: string | null; purpose: string | null; expected: boolean; host: string; host_registration_no: string; in_at: string | null; out_at: string | null };

export function Visitors() {
  const d = useLoad(() => get<{ items: Visitor[] }>("/api/visitors"), []);
  const { busy, run } = useDo();
  const [name, setName] = useState("");
  const [relation, setRelation] = useState("");
  const [phone, setPhone] = useState("");
  async function add(e: FormEvent) {
    e.preventDefault();
    if (await run(() => post("/api/visitors", { name, relation: relation || null, phone: phone || null }), "Registered. Tell them to carry an ID.")) {
      setName("");
      setRelation("");
      setPhone("");
      d.refresh();
    }
  }
  return (
    <div className="screen">
      <TopBar title="Visitors" back="/more" />
      <form className="card stack" onSubmit={add}>
        <h3>Expecting someone?</h3>
        <input className="input" required placeholder="Visitor's name" value={name} onChange={(e) => setName(e.target.value)} />
        <div className="row">
          <input className="input" placeholder="Relation" value={relation} onChange={(e) => setRelation(e.target.value)} />
          <input className="input" inputMode="tel" placeholder="Phone" value={phone} onChange={(e) => setPhone(e.target.value)} />
        </div>
        <button className="btn btn--primary" disabled={busy}>Tell the gate</button>
      </form>
      {d.data?.items.length === 0 && <Empty text="No visitors yet" />}
      <div className="list">
        {d.data?.items.map((v) => (
          <div key={v.id} className="item">
            <span className="meta"><strong>{v.name}</strong><span className="caption">{v.relation ?? ""} {v.expected ? "· you registered" : "· walked in"}</span></span>
            <span className="caption">{v.out_at ? `left ${fmt(v.out_at)}` : v.in_at ? `at the gate ${fmt(v.in_at)}` : "expected"}</span>
          </div>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- privacy (student)

type Privacy = { notice_version: string; purposes: { purpose: string; text: string; granted: boolean; required: boolean }[]; viewed: { at: string; who: string; role: string; what: string }[] };

export function PrivacyPage() {
  const d = useLoad(() => get<Privacy>("/api/privacy"), []);
  const { busy, run } = useDo();
  async function toggle(p: string, granted: boolean) {
    await run(() => post("/api/privacy/consent", { purpose: p, granted }), "Saved");
    d.refresh();
  }
  async function download() {
    const x = await run(() => get<unknown>("/api/privacy/export"));
    if (!x) return;
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([JSON.stringify(x, null, 2)], { type: "application/json" }));
    a.download = "my-campus-data.json";
    a.click();
  }
  async function ask(what: "corrected" | "erased") {
    const note = await askText(what === "erased" ? "What should be erased? (receipts and certificates must be kept by law)" : "What is wrong?") || "";
    const r = await run(() => post<{ reference: string; message: string }>("/api/privacy/request", { what, note }));
    if (r) alert(`${r.reference}\n${r.message}`);
  }
  return (
    <div className="screen">
      <TopBar title="Privacy" back="/more" />
      {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
      {d.data && (
        <>
          <div className="card stack">
            <h3>What you agree to</h3>
            {d.data.purposes.map((p) => (
              <label key={p.purpose} className="row row--between">
                <span>{p.text}</span>
                <input type="checkbox" checked={p.granted} disabled={busy || p.required} onChange={(e) => toggle(p.purpose, e.target.checked)} />
              </label>
            ))}
            <p className="caption">Safety messages (SOS, a late return) are always sent. Notice version {d.data.notice_version}.</p>
          </div>
          <div className="card stack">
            <h3>Your data</h3>
            <div className="row" style={{ flexWrap: "wrap" }}>
              <button className="btn btn--primary btn--sm" onClick={download}>Download a copy</button>
              <button className="btn btn--sm" onClick={() => ask("corrected")}>Something is wrong</button>
              <button className="btn btn--sm" onClick={() => ask("erased")}>Ask to erase</button>
            </div>
          </div>
          <div className="card stack">
            <h3>Who has opened your record</h3>
            {d.data.viewed.length === 0 && <p className="caption">Nobody yet.</p>}
            {d.data.viewed.map((v, i) => (
              <p key={i} className="caption">{fmt(v.at)} · {v.who} ({v.role}) · {v.what}</p>
            ))}
          </div>
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- staff

export function StaffSafety() {
  const { me } = useAuth();
  const sos = useLoad(() => get<{ items: Sos[] }>("/api/sos"), []);
  const vis = useLoad(() => get<{ items: Visitor[] }>("/api/visitors").catch(() => ({ items: [] as Visitor[] })), []);
  const roll = useLoad(() => get<{ hostels: number[] }>("/api/rollcall"), []);
  const { busy, run } = useDo();
  const [hid, setHid] = useState<number | null>(null);
  const sheet = useLoad(() => (hid ? get<{ hostel: string; students: { registration_no: string; name: string; room: string }[]; done: { absent: number; unexplained: number } | null }>(`/api/rollcall/${hid}`) : Promise.resolve(null)), [hid]);
  const [absent, setAbsent] = useState<Set<string>>(new Set());
  const [result, setResult] = useState<string>("");
  const [walk, setWalk] = useState({ host: "", name: "", last4: "" });

  useEffect(() => {
    const t = setInterval(sos.refresh, 10000);
    return () => clearInterval(t);
  });
  useEffect(() => {
    if (hid === null && roll.data?.hostels.length) setHid(roll.data.hostels[0]);
  }, [roll.data, hid]);

  async function act(id: number, action: string) {
    const note = action === "resolve" ? await askText("What was done?") || "" : undefined;
    if (action === "resolve" && !note) return;
    await run(() => post(`/api/sos/${id}/actions`, { action, note }));
    sos.refresh();
  }
  async function submitRoll() {
    const r = await run(() => post<{ absent: number; unexplained: { name: string }[] }>("/api/rollcall", { hostel_id: hid, absent: [...absent] }));
    if (r) setResult(`${r.absent} absent. ${r.unexplained.length ? "No pass for: " + r.unexplained.map((u) => u.name).join(", ") : "All explained."}`);
    sheet.refresh();
  }
  async function gate(id: number, action: string) {
    await run(() => post("/api/visitors/gate", { action, visitor_id: id }));
    vis.refresh();
  }
  async function walkIn(e: FormEvent) {
    e.preventDefault();
    if (await run(() => post("/api/visitors/gate", { action: "walkin", host_registration_no: walk.host, name: walk.name, id_last4: walk.last4 || null }), "Logged. The student has been told.")) {
      setWalk({ host: "", name: "", last4: "" });
      vis.refresh();
    }
  }
  const canGate = me?.roles.some((r) => ["guard", "admin", "super_admin"].includes(r));
  return (
    <div className="screen screen--cols">
      <TopBar title="Safety" />
      <div className="card stack">
        <h3>SOS alerts</h3>
        {sos.error ? <ErrorBox error={sos.error} retry={sos.refresh} /> : null}
        {sos.data?.items.length === 0 && <Empty text="No alerts" />}
        {sos.data?.items.map((s) => (
          <div key={s.id} className="stack" style={{ gap: 4 }}>
            <div className="row row--between">
              <strong>{s.student} · {s.kind.replace("_", " ")}</strong>
              <Chip status={s.status} />
            </div>
            <p className="caption">{fmt(s.at)} · {s.place ?? "no place given"} {s.mobile ? `· ${s.mobile}` : ""}</p>
            {s.note && <p>{s.note}</p>}
            {s.status === "open" && <button className="btn btn--danger btn--sm" onClick={() => act(s.id, "acknowledge")}>I am going</button>}
            {s.status !== "resolved" && <button className="btn btn--sm" onClick={() => act(s.id, "resolve")}>Resolved</button>}
          </div>
        ))}
      </div>

      {roll.data && roll.data.hostels.length > 0 && sheet.data && (
        <div className="card stack">
          <h3>Roll call · {sheet.data.hostel}</h3>
          {sheet.data.done && <p className="notice">Already taken today: {sheet.data.done.absent} absent, {sheet.data.done.unexplained} without a pass. Submitting again replaces it.</p>}
          <p className="caption">Tick the students who are missing.</p>
          <div className="list" style={{ maxHeight: 280, overflow: "auto" }}>
            {sheet.data.students.map((s) => (
              <label key={s.registration_no} className="item">
                <input type="checkbox" checked={absent.has(s.registration_no)} onChange={() => setAbsent((p) => { const n = new Set(p); if (n.has(s.registration_no)) n.delete(s.registration_no); else n.add(s.registration_no); return n; })} />
                <span className="meta"><strong>{s.name}</strong><span className="caption">Room {s.room} · {s.registration_no}</span></span>
              </label>
            ))}
          </div>
          <button className="btn btn--cta" disabled={busy} onClick={submitRoll}>Submit roll call ({absent.size} absent)</button>
          {result && <p className="notice">{result}</p>}
        </div>
      )}

      {canGate && (
        <div className="card stack">
          <h3>Visitors at the gate</h3>
          {vis.data?.items.filter((v) => !v.out_at).map((v) => (
            <div key={v.id} className="row row--between">
              <span>{v.name}<span className="caption" style={{ display: "block" }}>for {v.host} · {v.in_at ? "inside" : "expected"}</span></span>
              <button className="btn btn--sm" onClick={() => gate(v.id, v.in_at ? "out" : "in")}>{v.in_at ? "Log out" : "Log in"}</button>
            </div>
          ))}
          <form className="stack" onSubmit={walkIn}>
            <h3>Walk-in</h3>
            <input className="input" required inputMode="numeric" maxLength={10} placeholder="Student registration number" value={walk.host} onChange={(e) => setWalk({ ...walk, host: e.target.value })} />
            <input className="input" required placeholder="Visitor's name" value={walk.name} onChange={(e) => setWalk({ ...walk, name: e.target.value })} />
            <input className="input" maxLength={4} placeholder="Last 4 of ID (never the full number)" value={walk.last4} onChange={(e) => setWalk({ ...walk, last4: e.target.value })} />
            <button className="btn btn--primary" disabled={busy}>Log in</button>
          </form>
        </div>
      )}
    </div>
  );
}

type Row = { at: string; staff: string; student: string; what: string };
export function StaffData() {
  const [reg, setReg] = useState("");
  const [q, setQ] = useState("");
  const d = useLoad(() => get<{ items: Row[] }>(`/api/access-log?registration_no=${q}`), [q]);
  return (
    <div className="screen">
      <TopBar title="Data and access" />
      <form className="card row" onSubmit={(e) => { e.preventDefault(); setQ(reg.trim()); }}>
        <input className="input" inputMode="numeric" maxLength={10} placeholder="Filter by student" value={reg} onChange={(e) => setReg(e.target.value)} />
        <button className="btn btn--primary">Filter</button>
      </form>
      {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
      {d.data?.items.length === 0 && <Empty text="No access recorded" />}
      <div className="list">
        {d.data?.items.map((r, i) => (
          <div key={i} className="item"><span className="meta"><strong>{r.staff}</strong><span className="caption">opened {r.student}: {r.what}</span></span><span className="caption">{fmt(r.at)}</span></div>
        ))}
      </div>
      <p className="caption">Old messages, visitor logs and idempotency keys are removed by the nightly retention job. Receipts, certificates and the audit chain are kept.</p>
    </div>
  );
}
