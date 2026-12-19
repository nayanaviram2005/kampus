import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { api, fileUrl, get, post } from "../lib/api";
const put = <T,>(path: string, body?: unknown) => api<T>("PUT", path, body);
import { useAuth } from "../lib/auth";
import { Chip, Empty, ErrorBox, fmt, Loading, TopBar, useLoad } from "../ui/ui";
import { plusDays, todayIso, useDo } from "../ui/act";

type D = { error: unknown; refresh: () => void; loading: boolean; data: unknown };
const Err = ({ d }: { d: D }) => (
  <>
    {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
    {d.loading && !d.data && <Loading />}
  </>
);
const iso = (local: string) => new Date(local).toISOString();
const when = (s: string) => new Date(s).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

// ================================================================= my day

type Day = {
  date: string; name: string; attendance_overall: number;
  classes: { period: number; subject: string; room: string | null; faculty: string; cancelled: boolean; moved: boolean; note: string | null }[];
  due_soon: { title: string; subject: string; due_at: string }[];
  attention: { kind: string; text: string; to: string }[];
  upcoming: { title: string; when: string }[];
};

export function MyDay() {
  const d = useLoad(() => get<Day>("/api/my-day"), []);
  const x = d.data;
  return (
    <div className="screen">
      <TopBar title="My day" back="/sections" />
      <Err d={d} />
      {x && (
        <>
          {x.attention.length > 0 && (
            <div className="stack">
              <h3>Needs you</h3>
              {x.attention.map((a, i) => (
                <Link key={i} className="card row row--between" to={a.to}><span>{a.text}</span><span aria-hidden>›</span></Link>
              ))}
            </div>
          )}
          <h3>Today's classes</h3>
          {x.classes.length === 0 ? <Empty text="No classes today." /> : x.classes.map((c) => (
            <div key={c.period} className="card row row--between">
              <span><strong>P{c.period} · {c.subject}</strong><span className="caption" style={{ display: "block" }}>{c.faculty}{c.room ? ` · ${c.room}` : ""}{c.note ? ` · ${c.note}` : ""}</span></span>
              {c.cancelled && <Chip status="cancelled" />}
              {c.moved && <Chip status="rescheduled" />}
            </div>
          ))}
          {x.due_soon.length > 0 && (
            <>
              <h3>Due in 3 days</h3>
              {x.due_soon.map((a, i) => <Link key={i} to="/assignments" className="card"><strong>{a.title}</strong><span className="caption" style={{ display: "block" }}>{a.subject} · {fmt(a.due_at)}</span></Link>)}
            </>
          )}
          {x.upcoming.length > 0 && (
            <>
              <h3>Coming up</h3>
              {x.upcoming.map((a, i) => <div key={i} className="card"><strong>{a.title}</strong><span className="caption" style={{ display: "block" }}>{when(a.when)}</span></div>)}
            </>
          )}
          <p className="caption">Attendance overall: {x.attendance_overall}%</p>
          <Link className="btn btn--ghost" to="/reminders">Reminder settings</Link>
        </>
      )}
    </div>
  );
}

export function Reminders() {
  const d = useLoad(() => get<{ sms_also: boolean; sms_forced: boolean; device_type: string }>("/api/me/reminders"), []);
  const { busy, run } = useDo();
  async function toggle(v: boolean) {
    if (await run(() => post("/api/me/reminders", { sms_also: v }), "Saved")) d.refresh();
  }
  return (
    <div className="screen">
      <TopBar title="Reminders" back="/my-day" />
      <Err d={d} />
      {d.data && (
        <div className="card stack">
          <p>Important messages always come to the app.</p>
          {d.data.sms_forced ? <p className="caption">You use a basic phone, so we also send every message as an SMS.</p> : (
            <label className="row row--between">
              <span>Also send an SMS copy</span>
              <input type="checkbox" checked={d.data.sms_also} disabled={busy} onChange={(e) => toggle(e.target.checked)} />
            </label>
          )}
        </div>
      )}
    </div>
  );
}

// ================================================================= hostel

type Room = { hostel: string; hostel_id: number; block: string; room: string; bed: string; floor: number; since: string; curfew: string };
type Change = { id: number; reference: string; kind: string; status: string; reason: string; wanted: string | null; swap_with?: string; swap_consent?: boolean; decision_note: string | null; student?: string; registration_no?: string; current?: { block?: string; room?: string; bed?: string }; waiting_on_roommate?: boolean };

export function HostelPage() {
  const d = useLoad(() => get<{ room: Room | null; roommates: { name: string; bed: string }[]; requests: Change[]; incoming: Change[] }>("/api/hostel/me"), []);
  const free = useLoad(() => get<{ items: { bed_id: number; label: string }[] }>("/api/hostel/free-beds").catch(() => ({ items: [] })), []);
  const { busy, run } = useDo();
  const [f, setF] = useState({ kind: "move", bed_id: "", swap_with: "", reason: "" });
  async function send(e: FormEvent) {
    e.preventDefault();
    const body = f.kind === "move" ? { kind: "move", bed_id: Number(f.bed_id), reason: f.reason } : { kind: "swap", swap_with: f.swap_with, reason: f.reason };
    if (await run(() => post("/api/hostel/changes", body), "Request sent to the warden")) { setF({ ...f, reason: "" }); d.refresh(); }
  }
  const act = async (path: string, body?: unknown, ok?: string) => { if (await run(() => post(path, body), ok)) d.refresh(); };
  const x = d.data;
  return (
    <div className="screen">
      <TopBar title="My room" back="/section/hostel" />
      <Err d={d} />
      {x && !x.room && <Empty text="You do not have a hostel room. Day scholars can ask the Hostel section about a vacation stay." />}
      {x?.room && (
        <>
          <div className="card stack">
            <h3>{x.room.hostel}</h3>
            <p>{x.room.block} block · room {x.room.room} · bed {x.room.bed} · floor {x.room.floor}</p>
            <p className="caption">Since {x.room.since} · curfew {x.room.curfew}</p>
            {x.roommates.length > 0 && <p className="caption">Roommates: {x.roommates.map((m) => `${m.name} (${m.bed})`).join(", ")}</p>}
          </div>
          {x.incoming.map((c) => (
            <div key={c.id} className="card stack">
              <strong>Swap request</strong>
              <p>A roommate asks to swap rooms with you: “{c.reason}”.</p>
              <div className="row">
                <button className="btn btn--primary" disabled={busy} onClick={() => act(`/api/hostel/changes/${c.id}/consent`, { accept: true }, "Agreed")}>Agree</button>
                <button className="btn btn--ghost" disabled={busy} onClick={() => act(`/api/hostel/changes/${c.id}/consent`, { accept: false }, "Declined")}>Decline</button>
              </div>
            </div>
          ))}
          <form className="card stack" onSubmit={send}>
            <h3>Ask for a room change</h3>
            <select className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })} aria-label="Kind">
              <option value="move">Move to a free bed</option>
              <option value="swap">Swap with a hostel-mate</option>
            </select>
            {f.kind === "move" && free.data && free.data.items.length === 0 && <p className="caption">No free beds in your hostel right now. You can still ask for a swap.</p>}
            {f.kind === "move" ? (
              <select className="input" value={f.bed_id} onChange={(e) => setF({ ...f, bed_id: e.target.value })} required aria-label="Free bed">
                <option value="">Choose a free bed…</option>
                {free.data?.items.map((b) => <option key={b.bed_id} value={b.bed_id}>{b.label}</option>)}
              </select>
            ) : (
              <input className="input" placeholder="Their registration number" value={f.swap_with} onChange={(e) => setF({ ...f, swap_with: e.target.value })} required />
            )}
            <textarea className="input" rows={2} placeholder="Why?" maxLength={300} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} required />
            <button className="btn btn--primary" disabled={busy}>Send to warden</button>
          </form>
          {x.requests.length > 0 && <h3>Your requests</h3>}
          {x.requests.map((c) => (
            <div key={c.id} className="card stack">
              <div className="row row--between"><strong>{c.kind === "swap" ? `Swap with ${c.swap_with}` : `Move to ${c.wanted}`}</strong><Chip status={c.status} /></div>
              {c.kind === "swap" && c.status === "submitted" && <p className="caption">{c.swap_consent ? "Your hostel-mate agreed." : "Waiting for your hostel-mate to agree."}</p>}
              {c.decision_note && <p className="caption">{c.decision_note}</p>}
              {c.status === "submitted" && <button className="btn btn--ghost" disabled={busy} onClick={() => act(`/api/hostel/changes/${c.id}/cancel`)}>Cancel</button>}
            </div>
          ))}
        </>
      )}
    </div>
  );
}

export function HostelDesk() {
  const d = useLoad(() => get<{ items: Change[]; occupancy: { hostel: string; block: string; beds: number; occupied: number; free: number }[] }>("/api/hostel/queue"), []);
  const { busy, run } = useDo();
  const [note, setNote] = useState<Record<number, string>>({});
  async function decide(id: number, approve: boolean) {
    if (await run(() => post(`/api/hostel/changes/${id}/decide`, { approve, note: note[id] ?? "" }), approve ? "Approved" : "Declined")) d.refresh();
  }
  return (
    <div className="screen">
      <TopBar title="Hostel desk" back="/section/hostel" />
      <Err d={d} />
      {d.data && (
        <>
          <h3>Room changes</h3>
          {d.data.items.length === 0 && <Empty text="No room changes waiting." />}
          {d.data.items.map((c) => (
            <div key={c.id} className="card stack">
              <div className="row row--between"><strong>{c.student}</strong><span className="caption">{c.registration_no}</span></div>
              <p className="caption">Now: {c.current?.block} {c.current?.room}/{c.current?.bed}</p>
              <p>{c.kind === "swap" ? `Swap with ${c.swap_with}` : `Move to ${c.wanted}`}</p>
              <p className="caption">“{c.reason}”</p>
              {c.waiting_on_roommate && <p className="caption">Waiting for the other student to agree.</p>}
              <input className="input" placeholder="Note to the student (optional)" value={note[c.id] ?? ""} onChange={(e) => setNote({ ...note, [c.id]: e.target.value })} />
              <div className="row">
                <button className="btn btn--primary" disabled={busy || c.waiting_on_roommate} onClick={() => decide(c.id, true)}>Approve</button>
                <button className="btn btn--ghost" disabled={busy} onClick={() => decide(c.id, false)}>Decline</button>
              </div>
            </div>
          ))}
          <h3>Occupancy</h3>
          {d.data.occupancy.map((o) => (
            <div key={o.hostel + o.block} className="card row row--between"><span>{o.hostel} · {o.block}</span><span>{o.occupied}/{o.beds} · {o.free} free</span></div>
          ))}
        </>
      )}
    </div>
  );
}

// ================================================================= venues

type Venue = { id: number; name: string; kind: string; capacity: number };
type Booking = { id: number; reference: string; venue: string; purpose: string; attendees: number; starts_at: string; ends_at: string; status: string; decision_note: string | null; by?: string; clash?: boolean };

export function BookPage() {
  const { me } = useAuth();
  const v = useLoad(() => get<{ items: Venue[] }>("/api/venues"), []);
  const mine = useLoad(() => get<{ items: Booking[] }>("/api/bookings"), []);
  const clubs = useLoad(() => get<{ id: number; name: string; is_leader?: boolean }[]>("/api/clubs").catch(() => []), []);
  const { busy, run } = useDo();
  const [f, setF] = useState({ venue_id: "", day: plusDays(1), from: "10:00", to: "12:00", purpose: "", attendees: "20", club_id: "" });
  const [busyDay, setBusyDay] = useState<{ purpose: string; starts_at: string; ends_at: string }[] | null>(null);
  async function look() {
    if (!f.venue_id) return;
    setBusyDay((await get<{ items: { purpose: string; starts_at: string; ends_at: string }[] }>(`/api/venues/${f.venue_id}/schedule?day=${f.day}`)).items);
  }
  async function send(e: FormEvent) {
    e.preventDefault();
    const body = { venue_id: Number(f.venue_id), starts_at: iso(`${f.day}T${f.from}`), ends_at: iso(`${f.day}T${f.to}`), purpose: f.purpose, attendees: Number(f.attendees), club_id: f.club_id ? Number(f.club_id) : null };
    if (await run(() => post("/api/bookings", body), "Sent. Grounds are confirmed at once if free; others wait for the estates office.")) { mine.refresh(); setF({ ...f, purpose: "" }); }
  }
  return (
    <div className="screen">
      <TopBar title="Book a venue" back="/section/estates" />
      <Err d={v} />
      <form className="card stack" onSubmit={send}>
        <select className="input" value={f.venue_id} onChange={(e) => { setF({ ...f, venue_id: e.target.value }); setBusyDay(null); }} required aria-label="Venue">
          <option value="">Choose a venue…</option>
          {v.data?.items.map((x) => <option key={x.id} value={x.id}>{x.name} (up to {x.capacity})</option>)}
        </select>
        <div className="row">
          <input className="input" type="date" value={f.day} min={todayIso()} onChange={(e) => { setF({ ...f, day: e.target.value }); setBusyDay(null); }} aria-label="Day" />
          <input className="input" type="time" value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })} aria-label="From" />
          <input className="input" type="time" value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })} aria-label="To" />
        </div>
        <button type="button" className="btn btn--ghost" onClick={look} disabled={!f.venue_id}>See what is already booked that day</button>
        {busyDay && (busyDay.length === 0 ? <p className="caption">Free all day.</p> : busyDay.map((b, i) => <p key={i} className="caption">Booked {when(b.starts_at)} to {new Date(b.ends_at).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" })}: {b.purpose}</p>))}
        <input className="input" placeholder="What is it for?" value={f.purpose} onChange={(e) => setF({ ...f, purpose: e.target.value })} required maxLength={200} />
        <input className="input" type="number" min={1} value={f.attendees} onChange={(e) => setF({ ...f, attendees: e.target.value })} aria-label="People" />
        {me?.kind === "student" && v.data?.items.find((x) => String(x.id) === f.venue_id)?.kind === "ground" && !f.club_id && (
          <p className="caption">Grounds: you can hold up to 3 practice slots of 2 hours each, confirmed at once if free.</p>
        )}
        {me?.kind === "student" && (
          <select className="input" value={f.club_id} onChange={(e) => setF({ ...f, club_id: e.target.value })} required={v.data?.items.find((x) => String(x.id) === f.venue_id)?.kind !== "ground"} aria-label="Club">
            <option value="">{v.data?.items.find((x) => String(x.id) === f.venue_id)?.kind === "ground" ? "Just me or my friends (no club)" : "For which club? (club leaders only)"}</option>
            {clubs.data?.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
          </select>
        )}
        <button className="btn btn--primary" disabled={busy}>Request booking</button>
      </form>
      <h3>My bookings</h3>
      {mine.data?.items.length === 0 && <Empty text="Nothing booked yet." />}
      {mine.data?.items.map((b) => (
        <div key={b.id} className="card stack">
          <div className="row row--between"><strong>{b.venue}</strong><Chip status={b.status} /></div>
          <p className="caption">{when(b.starts_at)} · {b.purpose} · {b.attendees} people</p>
          {b.decision_note && <p className="caption">{b.decision_note}</p>}
          {["requested", "approved"].includes(b.status) && <button className="btn btn--ghost" disabled={busy} onClick={async () => { if (await run(() => post(`/api/bookings/${b.id}/cancel`))) mine.refresh(); }}>Cancel</button>}
        </div>
      ))}
    </div>
  );
}

export function VenueDesk() {
  const q = useLoad(() => get<{ items: Booking[] }>("/api/bookings/queue"), []);
  const v = useLoad(() => get<{ items: Venue[] }>("/api/venues"), []);
  const { busy, run } = useDo();
  const [nv, setNv] = useState({ name: "", kind: "hall", capacity: "50" });
  const [note, setNote] = useState<Record<number, string>>({});
  async function decide(id: number, approve: boolean) {
    if (await run(() => post(`/api/bookings/${id}/decide`, { approve, note: note[id] ?? "" }), approve ? "Approved" : "Declined")) q.refresh();
  }
  return (
    <div className="screen">
      <TopBar title="Venue desk" back="/section/estates" />
      <Err d={q} />
      <h3>Waiting for a decision</h3>
      {q.data?.items.length === 0 && <Empty text="No booking requests." />}
      {q.data?.items.map((b) => (
        <div key={b.id} className="card stack">
          <div className="row row--between"><strong>{b.venue}</strong>{b.clash && <span className="error">Clashes</span>}</div>
          <p className="caption">{when(b.starts_at)} · {b.purpose} · {b.by} · {b.attendees} people</p>
          <input className="input" placeholder="Note (optional)" value={note[b.id] ?? ""} onChange={(e) => setNote({ ...note, [b.id]: e.target.value })} />
          <div className="row">
            <button className="btn btn--primary" disabled={busy} onClick={() => decide(b.id, true)}>Approve</button>
            <button className="btn btn--ghost" disabled={busy} onClick={() => decide(b.id, false)}>Decline</button>
          </div>
        </div>
      ))}
      <h3>Venues</h3>
      {v.data?.items.map((x) => <div key={x.id} className="card row row--between"><span>{x.name}</span><span className="caption">{x.kind} · {x.capacity}</span></div>)}
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/venues", { name: nv.name, kind: nv.kind, capacity: Number(nv.capacity) }), "Added")) { setNv({ ...nv, name: "" }); v.refresh(); } }}>
        <strong>Add a venue</strong>
        <input className="input" placeholder="Name" value={nv.name} onChange={(e) => setNv({ ...nv, name: e.target.value })} required />
        <div className="row">
          <select className="input" value={nv.kind} onChange={(e) => setNv({ ...nv, kind: e.target.value })} aria-label="Kind">
            {["hall", "lab", "classroom", "ground", "vehicle"].map((k) => <option key={k}>{k}</option>)}
          </select>
          <input className="input" type="number" min={1} value={nv.capacity} onChange={(e) => setNv({ ...nv, capacity: e.target.value })} aria-label="Capacity" />
        </div>
        <button className="btn btn--primary" disabled={busy}>Add</button>
      </form>
    </div>
  );
}

// ================================================================= stores

type Item = { id: number; name: string; unit: string; quantity: number; reorder_level: number; location: string | null; low: boolean };
type Asset = { tag: string; type: string; status: string };

export function StoresDesk() {
  const items = useLoad(() => get<{ items: Item[] }>("/api/stores/items"), []);
  const assets = useLoad(() => get<{ items: Asset[] }>("/api/stores/assets"), []);
  const { busy, run } = useDo();
  const [n, setN] = useState({ name: "", unit: "pcs", quantity: "0", reorder_level: "0", location: "" });
  const [mv, setMv] = useState<Record<number, { change: string; reason: string; for_staff: string }>>({});
  const [hist, setHist] = useState<{ id: number; rows: { change: number; balance: number; reason: string; at: string; by: string; for: string | null }[] } | null>(null);
  async function move(i: Item) {
    const m = mv[i.id];
    if (!m) return;
    if (await run(() => post(`/api/stores/items/${i.id}/move`, { change: Number(m.change), reason: m.reason, for_staff: m.for_staff || null }), "Recorded")) { setMv({ ...mv, [i.id]: { change: "", reason: "", for_staff: "" } }); items.refresh(); }
  }
  async function showHist(id: number) {
    setHist({ id, rows: (await get<{ items: NonNullable<typeof hist>["rows"] }>(`/api/stores/items/${id}/history`)).items });
  }
  async function csv() {
    const r = await fetch("/api/stores/export.csv", { headers: { Authorization: `Bearer ${localStorage.getItem("campus.token")}` } });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await r.blob());
    a.download = "stock.csv";
    a.click();
  }
  return (
    <div className="screen">
      <TopBar title="Stores" back="/section/stores" />
      <Err d={items} />
      <div className="row"><button className="btn btn--ghost" onClick={csv}>Download stock list</button></div>
      {items.data?.items.map((i) => {
        const m = mv[i.id] ?? { change: "", reason: "", for_staff: "" };
        return (
          <div key={i.id} className="card stack">
            <div className="row row--between"><strong>{i.name}</strong><span>{i.quantity} {i.unit}{i.low && <span className="error"> · low</span>}</span></div>
            <p className="caption">{i.location ?? "No location"} · reorder at {i.reorder_level}</p>
            <div className="row">
              <input className="input" type="number" placeholder="+ receive / − issue" value={m.change} onChange={(e) => setMv({ ...mv, [i.id]: { ...m, change: e.target.value } })} />
              <input className="input" placeholder="Reason" value={m.reason} onChange={(e) => setMv({ ...mv, [i.id]: { ...m, reason: e.target.value } })} />
            </div>
            <input className="input" placeholder="Issued to (staff code, optional)" value={m.for_staff} onChange={(e) => setMv({ ...mv, [i.id]: { ...m, for_staff: e.target.value } })} />
            <div className="row">
              <button className="btn btn--primary" disabled={busy || !m.change || !m.reason} onClick={() => move(i)}>Record</button>
              <button className="btn btn--ghost" onClick={() => showHist(i.id)}>History</button>
            </div>
            {hist?.id === i.id && hist.rows.map((r, k) => <p key={k} className="caption">{when(r.at)} · {r.change > 0 ? "+" : ""}{r.change} → {r.balance} · {r.reason}{r.for ? ` · ${r.for}` : ""} ({r.by})</p>)}
          </div>
        );
      })}
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/stores/items", { name: n.name, unit: n.unit, quantity: Number(n.quantity), reorder_level: Number(n.reorder_level), location: n.location || null }), "Added")) { setN({ ...n, name: "" }); items.refresh(); } }}>
        <strong>New item</strong>
        <input className="input" placeholder="Name" value={n.name} onChange={(e) => setN({ ...n, name: e.target.value })} required />
        <div className="row">
          <input className="input" placeholder="Unit" value={n.unit} onChange={(e) => setN({ ...n, unit: e.target.value })} />
          <input className="input" type="number" min={0} placeholder="Opening qty" value={n.quantity} onChange={(e) => setN({ ...n, quantity: e.target.value })} />
          <input className="input" type="number" min={0} placeholder="Reorder at" value={n.reorder_level} onChange={(e) => setN({ ...n, reorder_level: e.target.value })} />
        </div>
        <input className="input" placeholder="Location (optional)" value={n.location} onChange={(e) => setN({ ...n, location: e.target.value })} />
        <button className="btn btn--primary" disabled={busy}>Add item</button>
      </form>
      <h3>Assets</h3>
      {assets.data?.items.slice(0, 40).map((a) => (
        <div key={a.tag} className="card row row--between">
          <span><strong>{a.tag}</strong><span className="caption" style={{ display: "block" }}>{a.type}</span></span>
          <select className="input" style={{ width: "auto" }} value={a.status} onChange={async (e) => { if (await run(() => post(`/api/stores/assets/${a.tag}`, { status: e.target.value }), "Updated")) assets.refresh(); }} aria-label={`Status of ${a.tag}`}>
            {["working", "faulty", "under_repair", "retired"].map((s) => <option key={s} value={s}>{s.replace("_", " ")}</option>)}
          </select>
        </div>
      ))}
    </div>
  );
}

// ================================================================= health and counselling

type Slot = { id: number; starts_at: string; minutes: number };
type Appt = { id: number; kind: string; starts_at: string; status: string; concern: string | null; rest_days: number };

export function HealthPage() {
  const [kind, setKind] = useState("health");
  const slots = useLoad(() => get<{ items: Slot[] }>(`/api/health-centre/slots?kind=${kind}`), [kind]);
  const mine = useLoad(() => get<{ items: Appt[] }>("/api/health-centre/mine"), []);
  const { busy, run } = useDo();
  const [pick, setPick] = useState<number | null>(null);
  const [concern, setConcern] = useState("");
  async function book() {
    if (pick && (await run(() => post(`/api/health-centre/slots/${pick}/book`, { concern }), "Booked"))) { setPick(null); setConcern(""); slots.refresh(); mine.refresh(); }
  }
  return (
    <div className="screen">
      <TopBar title="Appointments" back="/section/health" />
      <div className="row">
        <button className={`btn ${kind === "health" ? "btn--primary" : "btn--ghost"}`} onClick={() => setKind("health")}>Health centre</button>
        <button className={`btn ${kind === "counselling" ? "btn--primary" : "btn--ghost"}`} onClick={() => setKind("counselling")}>Counselling</button>
      </div>
      {kind === "counselling" && <p className="caption">Counselling is private. Only the counsellor sees what you write.</p>}
      <Err d={slots} />
      {slots.data?.items.length === 0 && <Empty text="No free slots this week. Please check again later." />}
      <div className="stack">
        {slots.data?.items.slice(0, 40).map((s) => (
          <button key={s.id} className={`card row row--between ${pick === s.id ? "card--active" : ""}`} onClick={() => setPick(s.id)} aria-pressed={pick === s.id}>
            <span>{when(s.starts_at)}</span><span className="caption">{s.minutes} min</span>
          </button>
        ))}
      </div>
      {pick && (
        <div className="card stack">
          <textarea className="input" rows={2} maxLength={300} placeholder="What is it about? (short)" value={concern} onChange={(e) => setConcern(e.target.value)} />
          <button className="btn btn--primary" disabled={busy} onClick={book}>Book this slot</button>
        </div>
      )}
      <h3>My appointments</h3>
      {mine.data?.items.length === 0 && <Empty text="No appointments yet." />}
      {mine.data?.items.map((a) => (
        <div key={a.id} className="card stack">
          <div className="row row--between"><strong>{a.kind === "health" ? "Health centre" : "Counselling"} · {when(a.starts_at)}</strong><Chip status={a.status} /></div>
          {a.rest_days > 0 && <p>Rest advised for {a.rest_days} day(s). You can mention this in a medical leave request.</p>}
          {a.status === "booked" && <button className="btn btn--ghost" disabled={busy} onClick={async () => { if (await run(() => post(`/api/health-centre/slots/${a.id}/cancel`))) { mine.refresh(); slots.refresh(); } }}>Cancel</button>}
        </div>
      ))}
    </div>
  );
}

type Visit = Appt & { patient: string; patient_key: string; note: string | null };

export function HealthDesk() {
  const [day, setDay] = useState(todayIso());
  const list = useLoad(() => get<{ items: Visit[] }>(`/api/health-centre/today?day=${day}`), [day]);
  const { busy, run } = useDo();
  const [f, setF] = useState({ kind: "health", day: plusDays(1), start_hour: "10", end_hour: "13", minutes: "15" });
  const [rec, setRec] = useState<Record<number, { note: string; rest: string }>>({});
  async function make(e: FormEvent) {
    e.preventDefault();
    const r = await run(() => post<{ created: number }>("/api/health-centre/slots", { kind: f.kind, day: f.day, start_hour: Number(f.start_hour), end_hour: Number(f.end_hour), minutes: Number(f.minutes) }), "Slots created");
    if (r) list.refresh();
  }
  async function record(id: number, outcome: string) {
    const r = rec[id] ?? { note: "", rest: "0" };
    if (await run(() => post(`/api/health-centre/slots/${id}/record`, { outcome, note: r.note, rest_days: Number(r.rest) }), "Saved")) list.refresh();
  }
  return (
    <div className="screen">
      <TopBar title="Health centre desk" back="/section/health" />
      <form className="card stack" onSubmit={make}>
        <strong>Open slots</strong>
        <div className="row">
          <select className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })} aria-label="Kind"><option value="health">Health</option><option value="counselling">Counselling</option></select>
          <input className="input" type="date" value={f.day} min={todayIso()} onChange={(e) => setF({ ...f, day: e.target.value })} aria-label="Day" />
        </div>
        <div className="row">
          <input className="input" type="number" min={6} max={21} value={f.start_hour} onChange={(e) => setF({ ...f, start_hour: e.target.value })} aria-label="From hour" />
          <input className="input" type="number" min={7} max={22} value={f.end_hour} onChange={(e) => setF({ ...f, end_hour: e.target.value })} aria-label="To hour" />
          <select className="input" value={f.minutes} onChange={(e) => setF({ ...f, minutes: e.target.value })} aria-label="Minutes">{[10, 15, 20, 30, 45, 60].map((m) => <option key={m}>{m}</option>)}</select>
        </div>
        <button className="btn btn--primary" disabled={busy}>Create slots</button>
      </form>
      <input className="input" type="date" value={day} onChange={(e) => setDay(e.target.value)} aria-label="Day to view" />
      <Err d={list} />
      {list.data?.items.length === 0 && <Empty text="No appointments that day." />}
      {list.data?.items.map((v) => {
        const r = rec[v.id] ?? { note: v.note ?? "", rest: String(v.rest_days) };
        return (
          <div key={v.id} className="card stack">
            <div className="row row--between"><strong>{when(v.starts_at)} · {v.patient}</strong><Chip status={v.status} /></div>
            <p className="caption">{v.kind} · {v.patient_key}{v.concern ? ` · “${v.concern}”` : ""}</p>
            {v.status === "booked" ? (
              <>
                <textarea className="input" rows={2} placeholder="Private note (only clinicians see this)" value={r.note} onChange={(e) => setRec({ ...rec, [v.id]: { ...r, note: e.target.value } })} />
                {v.kind === "health" && <input className="input" type="number" min={0} max={14} value={r.rest} onChange={(e) => setRec({ ...rec, [v.id]: { ...r, rest: e.target.value } })} aria-label="Rest days" />}
                <div className="row">
                  <button className="btn btn--primary" disabled={busy} onClick={() => record(v.id, "done")}>Seen</button>
                  <button className="btn btn--ghost" disabled={busy} onClick={() => record(v.id, "no_show")}>Did not come</button>
                </div>
              </>
            ) : v.note ? <p className="caption">Note: {v.note}</p> : null}
          </div>
        );
      })}
    </div>
  );
}

// ================================================================= alumni

type Alum = { id: number; name: string; grad_year: number; branch: string; company: string | null; role: string | null; city: string | null; mentor: boolean; topics: string[]; email?: string | null };

export function MentorsPage() {
  const [q, setQ] = useState("");
  const d = useLoad(() => get<{ items: Alum[] }>(`/api/alumni?q=${encodeURIComponent(q)}`), [q]);
  return (
    <div className="screen">
      <TopBar title="Mentors" back="/section/alumni" />
      <input className="input" placeholder="Search by name, company, city…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search" />
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="No mentors found." />}
      {d.data?.items.map((a) => (
        <div key={a.id} className="card stack">
          <strong>{a.name} · {a.branch} {a.grad_year}</strong>
          <p>{[a.role, a.company, a.city].filter(Boolean).join(" · ")}</p>
          {a.topics.length > 0 && <p className="caption">Can help with: {a.topics.join(", ")}</p>}
        </div>
      ))}
      <Link className="btn btn--primary" to="/section/alumni">Ask the alumni cell for an introduction</Link>
    </div>
  );
}

export function AlumniDesk() {
  const d = useLoad(() => get<{ items: Alum[] }>("/api/alumni"), []);
  const { busy, run } = useDo();
  const blank = { full_name: "", grad_year: String(new Date().getFullYear() - 3), branch_code: "", company: "", role: "", city: "", email: "", mentor: false, topics: "" };
  const [f, setF] = useState(blank);
  async function add(e: FormEvent) {
    e.preventDefault();
    const body = { ...f, grad_year: Number(f.grad_year), topics: f.topics.split(",").map((t) => t.trim()).filter(Boolean), company: f.company || null, role: f.role || null, city: f.city || null, email: f.email || null };
    if (await run(() => post("/api/alumni", body), "Added")) { setF(blank); d.refresh(); }
  }
  async function csv() {
    const r = await fetch("/api/alumni/export.csv", { headers: { Authorization: `Bearer ${localStorage.getItem("campus.token")}` } });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await r.blob());
    a.download = "alumni.csv";
    a.click();
  }
  return (
    <div className="screen">
      <TopBar title="Alumni register" back="/section/alumni" />
      <form className="card stack" onSubmit={add}>
        <strong>Add a graduate</strong>
        <input className="input" placeholder="Full name" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} required />
        <div className="row">
          <input className="input" type="number" value={f.grad_year} onChange={(e) => setF({ ...f, grad_year: e.target.value })} aria-label="Year" />
          <input className="input" placeholder="Branch code" value={f.branch_code} onChange={(e) => setF({ ...f, branch_code: e.target.value })} required />
        </div>
        <input className="input" placeholder="Company" value={f.company} onChange={(e) => setF({ ...f, company: e.target.value })} />
        <input className="input" placeholder="Role" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} />
        <input className="input" placeholder="City" value={f.city} onChange={(e) => setF({ ...f, city: e.target.value })} />
        <input className="input" type="email" placeholder="Email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
        <input className="input" placeholder="Topics they can help with, comma separated" value={f.topics} onChange={(e) => setF({ ...f, topics: e.target.value })} />
        <label className="row"><input type="checkbox" checked={f.mentor} onChange={(e) => setF({ ...f, mentor: e.target.checked })} /> <span>Happy to mentor students</span></label>
        <button className="btn btn--primary" disabled={busy}>Add</button>
      </form>
      <div className="row"><button className="btn btn--ghost" onClick={csv}>Download register</button></div>
      <Err d={d} />
      {d.data?.items.map((a) => (
        <div key={a.id} className="card row row--between">
          <span><strong>{a.name}</strong><span className="caption" style={{ display: "block" }}>{a.branch} {a.grad_year} · {[a.company, a.city].filter(Boolean).join(", ")}{a.email ? ` · ${a.email}` : ""}</span></span>
          {a.mentor && <Chip status="valid" />}
        </div>
      ))}
    </div>
  );
}

// ================================================================= course feedback

type Round = { id: number; term: string; closes_on: string; done: boolean; teachings: { teaching_id: number; code: string; subject: string; faculty: string }[] };

export function FeedbackPage() {
  const d = useLoad(() => get<{ items: Round[] }>("/api/feedback/mine"), []);
  const { busy, run } = useDo();
  const [ans, setAns] = useState<Record<string, { rating: number; comment: string }>>({});
  async function send(r: Round) {
    const answers = r.teachings.map((t) => ({ teaching_id: t.teaching_id, rating: ans[`${r.id}-${t.teaching_id}`]?.rating ?? 0, comment: ans[`${r.id}-${t.teaching_id}`]?.comment ?? "" }));
    if (answers.some((a) => !a.rating)) return void run(async () => { throw new Error("Rate every course from 1 to 5."); });
    if (await run(() => post(`/api/feedback/${r.id}/submit`, { answers }), "Thank you. Your answers are anonymous.")) d.refresh();
  }
  return (
    <div className="screen">
      <TopBar title="Course feedback" back="/section/quality" />
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="No feedback round is open for your class." />}
      {d.data?.items.map((r) => (
        <div key={r.id} className="card stack">
          <div className="row row--between"><strong>{r.term}</strong><span className="caption">closes {r.closes_on}</span></div>
          {r.done ? <p>You have answered. Thank you.</p> : (
            <>
              <p className="caption">Anonymous. Teachers see only an average once enough students have answered, never who said what.</p>
              {r.teachings.map((t) => {
                const k = `${r.id}-${t.teaching_id}`;
                const a = ans[k] ?? { rating: 0, comment: "" };
                return (
                  <div key={k} className="stack">
                    <strong>{t.code} · {t.subject}</strong>
                    <span className="caption">{t.faculty}</span>
                    <div className="row" role="radiogroup" aria-label={`Rating for ${t.subject}`}>
                      {[1, 2, 3, 4, 5].map((n) => (
                        <button key={n} type="button" role="radio" aria-checked={a.rating === n} className={`btn ${a.rating === n ? "btn--primary" : "btn--ghost"}`} onClick={() => setAns({ ...ans, [k]: { ...a, rating: n } })}>{n}</button>
                      ))}
                    </div>
                    <input className="input" placeholder="A comment (optional)" maxLength={300} value={a.comment} onChange={(e) => setAns({ ...ans, [k]: { ...a, comment: e.target.value } })} />
                  </div>
                );
              })}
              <button className="btn btn--primary" disabled={busy} onClick={() => send(r)}>Submit anonymously</button>
            </>
          )}
        </div>
      ))}
    </div>
  );
}

type RoundRow = { id: number; term: string; section: string; section_id: number; closes_on: string };
type Result = { term: string; responses: number; minimum: number; items: { teaching_id: number; code: string; subject: string; faculty: string; hidden?: boolean; average?: number; comments?: string[] }[] };

export function FeedbackDesk() {
  const rounds = useLoad(() => get<{ items: RoundRow[] }>("/api/feedback/rounds"), []);
  const { me } = useAuth();
  const { busy, run } = useDo();
  const [res, setRes] = useState<Result | null>(null);
  const [f, setF] = useState({ section_id: "", term: "", closes_on: plusDays(14) });
  const canOpen = me?.kind === "staff";
  return (
    <div className="screen">
      <TopBar title="Course feedback" back="/section/quality" />
      <Err d={rounds} />
      {canOpen && (
        <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/feedback/rounds", { section_id: Number(f.section_id), term: f.term, closes_on: f.closes_on }), "Round opened")) rounds.refresh(); }}>
          <strong>Open a round (heads of department and the principal)</strong>
          <input className="input" type="number" placeholder="Class section id" value={f.section_id} onChange={(e) => setF({ ...f, section_id: e.target.value })} required />
          <input className="input" placeholder="Term, e.g. 2026-odd" value={f.term} onChange={(e) => setF({ ...f, term: e.target.value })} required maxLength={10} />
          <input className="input" type="date" value={f.closes_on} onChange={(e) => setF({ ...f, closes_on: e.target.value })} />
          <button className="btn btn--primary" disabled={busy}>Open</button>
        </form>
      )}
      {rounds.data?.items.length === 0 && <Empty text="No rounds yet." />}
      {rounds.data?.items.map((r) => (
        <button key={r.id} className="card row row--between" onClick={async () => setRes(await run(() => get<Result>(`/api/feedback/rounds/${r.id}/results`)) ?? null)}>
          <span><strong>{r.section}</strong><span className="caption" style={{ display: "block" }}>{r.term} · closes {r.closes_on}</span></span><span aria-hidden>›</span>
        </button>
      ))}
      {res && (
        <div className="card stack">
          <strong>{res.term}: {res.responses} answers</strong>
          {res.items.map((i) => (
            <div key={i.teaching_id} className="stack">
              <div className="row row--between"><span>{i.code} · {i.subject} ({i.faculty})</span><strong>{i.hidden ? "—" : i.average}</strong></div>
              {i.hidden && <p className="caption">Shown once {res.minimum} students have answered.</p>}
              {i.comments?.map((c, k) => <p key={k} className="caption">“{c}”</p>)}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

// ================================================================= parent window

type PLink = { id: number; label: string; expires_at: string; last_seen_at: string | null; active: boolean };

export function ParentLinks() {
  const d = useLoad(() => get<{ items: PLink[] }>("/api/parent-links"), []);
  const { busy, run } = useDo();
  const [f, setF] = useState({ label: "Parent", days: "30" });
  const [fresh, setFresh] = useState<string | null>(null);
  async function make(e: FormEvent) {
    e.preventDefault();
    const r = await run(() => post<{ secret: string }>("/api/parent-links", { label: f.label, days: Number(f.days) }));
    if (r) { setFresh(`${window.location.origin}/parent/${r.secret}`); d.refresh(); }
  }
  return (
    <div className="screen">
      <TopBar title="Share with a parent" back="/more" />
      <p className="caption">A parent can see your name, attendance and fee balance. Nothing else: no marks, health, leave reasons or messages. You can close the link any time.</p>
      <form className="card stack" onSubmit={make}>
        <input className="input" value={f.label} onChange={(e) => setF({ ...f, label: e.target.value })} aria-label="Who is it for" maxLength={60} />
        <select className="input" value={f.days} onChange={(e) => setF({ ...f, days: e.target.value })} aria-label="Days">
          {["7", "30", "90", "180"].map((n) => <option key={n} value={n}>{n} days</option>)}
        </select>
        <button className="btn btn--primary" disabled={busy}>Create a link</button>
      </form>
      {fresh && (
        <div className="card stack">
          <strong>Send this link. It is shown only once.</strong>
          <input className="input" readOnly value={fresh} onFocus={(e) => e.currentTarget.select()} aria-label="Link" />
          <button className="btn btn--ghost" onClick={() => navigator.clipboard?.writeText(fresh)}>Copy</button>
        </div>
      )}
      <Err d={d} />
      {d.data?.items.map((p) => (
        <div key={p.id} className="card row row--between">
          <span><strong>{p.label}</strong><span className="caption" style={{ display: "block" }}>{p.active ? `until ${fmt(p.expires_at)}` : "closed"}{p.last_seen_at ? ` · last opened ${fmt(p.last_seen_at)}` : " · not opened yet"}</span></span>
          {p.active && <button className="btn btn--ghost" disabled={busy} onClick={async () => { if (await run(() => post(`/api/parent-links/${p.id}/revoke`), "Closed")) d.refresh(); }}>Close</button>}
        </div>
      ))}
    </div>
  );
}

export function ParentView() {
  const secret = window.location.pathname.split("/").pop() ?? "";
  const d = useLoad(() => get<{ name: string; branch: string | null; label: string; fees_outstanding: number; expires_at: string; attendance: { overall: number; minimum: number; subjects: { subject: string; percent: number; short: boolean }[] } }>(`/api/parent-view/${encodeURIComponent(secret)}`), []);
  const x = d.data;
  return (
    <div className="screen">
      <TopBar title="Student summary" />
      <Err d={d} />
      {x && (
        <>
          <div className="card stack"><h2>{x.name}</h2><p className="caption">{x.branch}</p><p className="caption">This view closes on {fmt(x.expires_at)} or when the student closes it.</p></div>
          <div className="card stack">
            <div className="row row--between"><strong>Attendance</strong><strong>{x.attendance.overall}%</strong></div>
            {x.attendance.subjects.map((s) => <div key={s.subject} className="row row--between"><span>{s.subject}</span><span className={s.short ? "error" : ""}>{s.percent}%</span></div>)}
            <p className="caption">The minimum is {x.attendance.minimum}%.</p>
          </div>
          <div className="card row row--between"><strong>Fees outstanding</strong><strong>₹{x.fees_outstanding.toLocaleString("en-IN")}</strong></div>
        </>
      )}
    </div>
  );
}

// ================================================================= electives

type Elective = { id: number; code: string; name: string; credits: number; term: string; group: string; seats: number; taken: number; left: number; closes_on: string; open: boolean; mine?: string | null };

export function ElectivesPage() {
  const d = useLoad(() => get<{ items: Elective[] }>("/api/electives"), []);
  const { busy, run } = useDo();
  const act = async (id: number, what: "enrol" | "drop") => { if (await run(() => post(`/api/electives/${id}/${what}`), what === "enrol" ? "You are in" : "Dropped")) d.refresh(); };
  const groups = [...new Set(d.data?.items.map((e) => e.group))];
  return (
    <div className="screen">
      <TopBar title="Electives" back="/section/academics" />
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="No electives are on offer for your branch right now." />}
      {groups.map((g) => (
        <div key={g} className="stack">
          <h3>{g}</h3>
          <p className="caption">Take one from this group.</p>
          {d.data?.items.filter((e) => e.group === g).map((e) => (
            <div key={e.id} className="card stack">
              <div className="row row--between"><strong>{e.code} · {e.name}</strong>{e.mine === "enrolled" && <Chip status="valid" />}</div>
              <p className="caption">{e.credits} credits · {e.left} of {e.seats} seats left · change until {e.closes_on}</p>
              {e.mine === "enrolled" ? (
                <button className="btn btn--ghost" disabled={busy || !e.open} onClick={() => act(e.id, "drop")}>Drop</button>
              ) : (
                <button className="btn btn--primary" disabled={busy || !e.open || e.left === 0} onClick={() => act(e.id, "enrol")}>{e.left === 0 ? "Full" : "Take this"}</button>
              )}
            </div>
          ))}
        </div>
      ))}
    </div>
  );
}

export function ElectivesDesk() {
  const d = useLoad(() => get<{ items: Elective[] }>("/api/electives"), []);
  const { busy, run } = useDo();
  const [f, setF] = useState({ subject_id: "", term: "", group_name: "", seats: "30", closes_on: plusDays(14) });
  async function roster(id: number) {
    const r = await fetch(`/api/electives/${id}/roster.csv`, { headers: { Authorization: `Bearer ${localStorage.getItem("campus.token")}` } });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await r.blob());
    a.download = "elective.csv";
    a.click();
  }
  return (
    <div className="screen">
      <TopBar title="Electives" back="/section/academics" />
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/electives", { ...f, subject_id: Number(f.subject_id), seats: Number(f.seats) }), "Offered")) d.refresh(); }}>
        <strong>Offer an elective</strong>
        <input className="input" type="number" placeholder="Subject id" value={f.subject_id} onChange={(e) => setF({ ...f, subject_id: e.target.value })} required />
        <input className="input" placeholder="Term, e.g. 2026-odd" value={f.term} maxLength={10} onChange={(e) => setF({ ...f, term: e.target.value })} required />
        <input className="input" placeholder="Group, e.g. Professional Elective I" value={f.group_name} onChange={(e) => setF({ ...f, group_name: e.target.value })} required />
        <div className="row">
          <input className="input" type="number" min={1} value={f.seats} onChange={(e) => setF({ ...f, seats: e.target.value })} aria-label="Seats" />
          <input className="input" type="date" value={f.closes_on} onChange={(e) => setF({ ...f, closes_on: e.target.value })} aria-label="Closes" />
        </div>
        <button className="btn btn--primary" disabled={busy}>Offer</button>
      </form>
      <Err d={d} />
      {d.data?.items.map((e) => (
        <div key={e.id} className="card row row--between">
          <span><strong>{e.code} · {e.name}</strong><span className="caption" style={{ display: "block" }}>{e.group} · {e.taken}/{e.seats} taken · {e.term}</span></span>
          <button className="btn btn--ghost" onClick={() => roster(e.id)}>List</button>
        </div>
      ))}
    </div>
  );
}

// ================================================================= seating and invigilation

type Plan = { subject: string; day: string; start: string; rooms: { room: string; students: { seat: number; registration_no: string; name: string; support?: string[] }[]; invigilators: { staff_code: string; name: string }[] }[] };
type ExamRow = { id: number; name: string };
type PaperRow = { paper_id: number; subject: string; code: string; day: string; start: string };

export function SeatingDesk() {
  const exams = useLoad(() => get<ExamRow[]>("/api/exam-admin"), []);
  const [exam, setExam] = useState("");
  const papers = useLoad(() => (exam ? get<{ papers: PaperRow[] }>(`/api/exam-admin/${exam}`) : Promise.resolve({ papers: [] as PaperRow[] })), [exam]);
  const [paper, setPaper] = useState("");
  const [rooms, setRooms] = useState("Room 101:60\nRoom 102:60");
  const [plan, setPlan] = useState<Plan | null>(null);
  const { busy, run } = useDo();
  const load = async (id: string) => { setPaper(id); setPlan(id ? ((await run(() => get<Plan>(`/api/exam-cell/papers/${id}/plan`))) ?? null) : null); };
  async function make() {
    const list = rooms.split("\n").map((l) => l.trim()).filter(Boolean).map((l) => { const [name, cap] = l.split(":"); return { name: name.trim(), capacity: Number(cap) }; });
    const r = await run(() => post<Plan>(`/api/exam-cell/papers/${paper}/seating`, { rooms: list }), "Seating plan made");
    if (r) setPlan(r);
  }
  async function auto() {
    const r = await run(() => post<Plan>(`/api/exam-cell/papers/${paper}/duties/auto`, { per_room: 2 }), "Invigilators assigned");
    if (r) setPlan(r);
  }
  return (
    <div className="screen">
      <TopBar title="Seating and duties" back="/section/exams" />
      <Err d={exams} />
      <select className="input" value={exam} onChange={(e) => { setExam(e.target.value); setPaper(""); setPlan(null); }} aria-label="Exam">
        <option value="">Choose an exam…</option>
        {exams.data?.map((e) => <option key={e.id} value={e.id}>{e.name}</option>)}
      </select>
      {exam && (
        <select className="input" value={paper} onChange={(e) => load(e.target.value)} aria-label="Paper">
          <option value="">Choose a paper…</option>
          {papers.data?.papers.map((p) => <option key={p.paper_id} value={p.paper_id}>{p.code} · {p.day} {p.start}</option>)}
        </select>
      )}
      {paper && (
        <div className="card stack">
          <strong>Rooms (name:capacity, one per line)</strong>
          <textarea className="input" rows={4} value={rooms} onChange={(e) => setRooms(e.target.value)} />
          <div className="row">
            <button className="btn btn--primary" disabled={busy} onClick={make}>Make seating plan</button>
            <button className="btn btn--ghost" disabled={busy || !plan?.rooms.length} onClick={auto}>Assign invigilators</button>
          </div>
        </div>
      )}
      {plan?.rooms.map((r) => (
        <div key={r.room} className="card stack">
          <div className="row row--between"><strong>{r.room}</strong><span className="caption">{r.students.length} students</span></div>
          <p className="caption">Invigilators: {r.invigilators.length ? r.invigilators.map((i) => i.name).join(", ") : "none yet"}</p>
          <p className="caption">Seats {r.students[0]?.seat}–{r.students[r.students.length - 1]?.seat}: {r.students[0]?.registration_no} to {r.students[r.students.length - 1]?.registration_no}</p>
          {r.students.filter((x) => x.support?.length).map((x) => (
            <p key={x.registration_no} className="caption"><strong>Seat {x.seat}</strong> {x.name}: {x.support!.map((n) => n.replace("_", " ")).join(", ")}</p>
          ))}
        </div>
      ))}
    </div>
  );
}

export function DutiesPage() {
  const d = useLoad(() => get<{ items: { subject: string; code: string; day: string; start: string; minutes: number; room: string }[] }>("/api/me/duties"), []);
  return (
    <div className="screen">
      <TopBar title="My invigilation duties" back="/section/exams" />
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="No invigilation duties." />}
      {d.data?.items.map((x, i) => <div key={i} className="card row row--between"><span><strong>{x.day} · {x.start}</strong><span className="caption" style={{ display: "block" }}>{x.code} {x.subject} · {x.minutes} min</span></span><strong>{x.room}</strong></div>)}
    </div>
  );
}

// ================================================================= HR

type Bal = { year: number; staff: string | null; items: { type: string; quota: number | null; taken: number; pending: number; left: number | null }[] };

export function LeaveBalance() {
  const d = useLoad(() => get<Bal>("/api/me/leave-balance"), []);
  return (
    <div className="screen">
      <TopBar title="My leave balance" back="/section/hr" />
      <Err d={d} />
      {d.data && (
        <>
          <p className="caption">For {d.data.year}. Waiting requests count against what is left.</p>
          {d.data.items.map((r) => (
            <div key={r.type} className="card row row--between">
              <span><strong>{r.type}</strong><span className="caption" style={{ display: "block" }}>{r.taken} taken{r.pending ? ` · ${r.pending} waiting` : ""}</span></span>
              <strong>{r.left === null ? "no limit" : `${r.left} left`}</strong>
            </div>
          ))}
          <Link className="btn btn--primary" to="/section/hr">Apply for leave</Link>
        </>
      )}
    </div>
  );
}

export function AwayToday() {
  const [day, setDay] = useState(todayIso());
  const d = useLoad(() => get<{ items: { staff_code: string; name: string; type: string; until: string; substitute?: string }[] }>(`/api/hr/away?day=${day}`), [day]);
  return (
    <div className="screen">
      <TopBar title="Who is away" back="/section/hr" />
      <input className="input" type="date" value={day} onChange={(e) => setDay(e.target.value)} aria-label="Day" />
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="Nobody is on approved leave that day." />}
      {d.data?.items.map((a) => <div key={a.staff_code} className="card row row--between"><span><strong>{a.name}</strong><span className="caption" style={{ display: "block" }}>{a.type} until {a.until}{a.substitute ? ` · cover: ${a.substitute}` : ""}</span></span><span className="caption">{a.staff_code}</span></div>)}
    </div>
  );
}

// ================================================================= research

type Pub = { id: number; kind: string; title: string; venue: string; year: number; link: string | null; status: string; note: string | null; author?: string };

export function ResearchPage() {
  const { me } = useAuth();
  const mine = useLoad(() => get<{ items: Pub[] }>("/api/research/mine"), []);
  const cell = me?.kind === "staff" && me.roles?.some((r: string) => ["research", "principal", "vice_principal", "admin", "super_admin"].includes(r));
  const all = useLoad(() => (cell ? get<{ items: Pub[] }>("/api/research/publications?status=submitted") : Promise.resolve({ items: [] as Pub[] })), [cell]);
  const { busy, run } = useDo();
  const [f, setF] = useState({ kind: "journal", title: "", venue: "", year: String(new Date().getFullYear()), link: "" });
  const [note, setNote] = useState<Record<number, string>>({});
  async function decide(id: number, verify: boolean) {
    if (await run(() => post(`/api/research/publications/${id}/decide`, { verify, note: note[id] ?? "" }), verify ? "Verified" : "Rejected")) { all.refresh(); }
  }
  async function csv() {
    const r = await fetch("/api/research/report.csv", { headers: { Authorization: `Bearer ${localStorage.getItem("campus.token")}` } });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await r.blob());
    a.download = "research.csv";
    a.click();
  }
  return (
    <div className="screen">
      <TopBar title="Publications" back="/section/research" />
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/research/publications", { ...f, year: Number(f.year), link: f.link || null }), "Recorded. The research cell will verify it.")) { setF({ ...f, title: "", venue: "", link: "" }); mine.refresh(); } }}>
        <strong>Record a publication or patent</strong>
        <select className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })} aria-label="Kind">{["journal", "conference", "patent", "book", "other"].map((k) => <option key={k}>{k}</option>)}</select>
        <input className="input" placeholder="Title" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} required maxLength={300} />
        <input className="input" placeholder="Journal, conference or office" value={f.venue} onChange={(e) => setF({ ...f, venue: e.target.value })} required />
        <div className="row">
          <input className="input" type="number" value={f.year} onChange={(e) => setF({ ...f, year: e.target.value })} aria-label="Year" />
          <input className="input" placeholder="Link or DOI (https://…)" value={f.link} onChange={(e) => setF({ ...f, link: e.target.value })} />
        </div>
        <button className="btn btn--primary" disabled={busy}>Save</button>
      </form>
      <h3>My records</h3>
      <Err d={mine} />
      {mine.data?.items.length === 0 && <Empty text="Nothing recorded yet." />}
      {mine.data?.items.map((p) => (
        <div key={p.id} className="card stack"><div className="row row--between"><strong>{p.title}</strong><Chip status={p.status} /></div><p className="caption">{p.kind} · {p.venue} · {p.year}</p>{p.note && <p className="caption">{p.note}</p>}</div>
      ))}
      {cell && (
        <>
          <h3>Waiting for verification</h3>
          <div className="row"><button className="btn btn--ghost" onClick={csv}>Download verified list</button></div>
          {all.data?.items.length === 0 && <Empty text="Nothing to verify." />}
          {all.data?.items.map((p) => (
            <div key={p.id} className="card stack">
              <strong>{p.title}</strong>
              <p className="caption">{p.author} · {p.kind} · {p.venue} · {p.year}{p.link ? " · " : ""}{p.link && <a href={p.link} target="_blank" rel="noreferrer noopener">link</a>}</p>
              <input className="input" placeholder="Note (needed to reject)" value={note[p.id] ?? ""} onChange={(e) => setNote({ ...note, [p.id]: e.target.value })} />
              <div className="row"><button className="btn btn--primary" disabled={busy} onClick={() => decide(p.id, true)}>Verify</button><button className="btn btn--ghost" disabled={busy} onClick={() => decide(p.id, false)}>Reject</button></div>
            </div>
          ))}
        </>
      )}
    </div>
  );
}

// ================================================================= activities

type Prog = { id: number; name: string; kind: string; description: string; seats: number | null; enrolled: number; left: number | null; hours_needed: number | null; mine?: string | null; hours?: number; complete?: boolean };

export function ActivitiesPage() {
  const d = useLoad(() => get<{ items: Prog[] }>("/api/activities"), []);
  const { busy, run } = useDo();
  const act = async (id: number, what: "enrol" | "withdraw") => { if (await run(() => post(`/api/activities/${id}/${what}`), what === "enrol" ? "You are enrolled" : "Withdrawn")) d.refresh(); };
  const [cert, setCert] = useState<number | null>(null);
  const c = useLoad(() => (cert ? get<{ programme: string; student: string; registration_no: string; hours: number; from: string; to: string; issued_on: string; verify_code: string }>(`/api/activities/${cert}/certificate`) : Promise.resolve(null)), [cert]);
  return (
    <div className="screen">
      <TopBar title="NSS, NCC and sports" back="/section/student_affairs" />
      <Err d={d} />
      {cert && c.data && (
        <div className="card stack" id="vol-cert">
          <h2>Certificate of completion</h2>
          <p>This certifies that <strong>{c.data.student}</strong> ({c.data.registration_no}) completed <strong>{c.data.hours} hours</strong> in <strong>{c.data.programme}</strong> between {c.data.from} and {c.data.to}.</p>
          <p className="caption">Issued {c.data.issued_on}. Anyone can check this code at /verify/{c.data.verify_code}</p>
          <div className="row"><button className="btn btn--sm" onClick={() => window.print()}>Print</button><button className="btn btn--sm" onClick={() => setCert(null)}>Close</button></div>
        </div>
      )}
      {d.data?.items.length === 0 && <Empty text="No programmes are open yet." />}
      {d.data?.items.map((p) => (
        <div key={p.id} className="card stack">
          <div className="row row--between"><strong>{p.name}</strong><span className="caption">{p.kind.toUpperCase()}</span></div>
          {p.description && <p>{p.description}</p>}
          <p className="caption">{p.enrolled} enrolled{p.left !== null ? ` · ${p.left} seats left` : ""}{p.hours_needed ? ` · ${p.hours_needed} hours for the certificate` : ""}</p>
          {p.mine === "enrolled" && p.hours_needed ? <progress value={Math.min(p.hours ?? 0, p.hours_needed)} max={p.hours_needed} aria-label="Hours done" /> : null}
          {p.mine === "enrolled" && <p>{p.hours ?? 0} hours done{p.complete ? ". Certificate ready." : ""}</p>}
          {p.mine === "enrolled" && p.complete && <button className="btn btn--cta" onClick={() => setCert(p.id)}>View my certificate</button>}
          {p.mine === "enrolled" ? <button className="btn btn--ghost" disabled={busy} onClick={() => act(p.id, "withdraw")}>Withdraw</button> : <button className="btn btn--primary" disabled={busy || p.left === 0} onClick={() => act(p.id, "enrol")}>{p.left === 0 ? "Full" : "Enrol"}</button>}
        </div>
      ))}
    </div>
  );
}

export function ActivitiesDesk() {
  const d = useLoad(() => get<{ items: Prog[] }>("/api/activities"), []);
  const { busy, run } = useDo();
  const [f, setF] = useState({ name: "", kind: "nss", description: "", seats: "", hours_needed: "" });
  const [open, setOpen] = useState<number | null>(null);
  const roster = useLoad(() => (open ? get<{ items: { registration_no: string; name: string; hours: number; complete: boolean }[] }>(`/api/activities/${open}/roster`) : Promise.resolve({ items: [] })), [open]);
  const [h, setH] = useState({ registration_no: "", day: todayIso(), hours: "2", what: "" });
  return (
    <div className="screen">
      <TopBar title="NSS, NCC and sports" back="/section/student_affairs" />
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/activities", { name: f.name, kind: f.kind, description: f.description, seats: f.seats ? Number(f.seats) : null, hours_needed: f.hours_needed ? Number(f.hours_needed) : null }), "Created")) { setF({ ...f, name: "", description: "" }); d.refresh(); } }}>
        <strong>New programme</strong>
        <input className="input" placeholder="Name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required />
        <select className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })} aria-label="Kind">{["nss", "ncc", "sports", "cultural", "other"].map((k) => <option key={k}>{k}</option>)}</select>
        <textarea className="input" rows={2} placeholder="What it is" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />
        <div className="row"><input className="input" type="number" min={1} placeholder="Seats (blank = no limit)" value={f.seats} onChange={(e) => setF({ ...f, seats: e.target.value })} /><input className="input" type="number" min={1} placeholder="Hours for certificate" value={f.hours_needed} onChange={(e) => setF({ ...f, hours_needed: e.target.value })} /></div>
        <button className="btn btn--primary" disabled={busy}>Create</button>
      </form>
      <Err d={d} />
      {d.data?.items.map((p) => (
        <div key={p.id} className="card stack">
          <div className="row row--between"><strong>{p.name}</strong><button className="btn btn--sm" onClick={() => setOpen(open === p.id ? null : p.id)}>{p.enrolled} enrolled</button></div>
          {open === p.id && (
            <>
              {roster.data?.items.map((r) => <div key={r.registration_no} className="row row--between"><span>{r.name} <span className="caption">{r.registration_no}</span></span><span>{r.hours}h{r.complete ? " ✓" : ""}</span></div>)}
              <form className="stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post(`/api/activities/${p.id}/hours`, { ...h, hours: Number(h.hours) }), "Hours logged")) roster.refresh(); }}>
                <input className="input" placeholder="Registration no." value={h.registration_no} onChange={(e) => setH({ ...h, registration_no: e.target.value })} required />
                <div className="row"><input className="input" type="date" max={todayIso()} value={h.day} onChange={(e) => setH({ ...h, day: e.target.value })} /><input className="input" type="number" min={1} max={12} value={h.hours} onChange={(e) => setH({ ...h, hours: e.target.value })} aria-label="Hours" /></div>
                <input className="input" placeholder="What they did" value={h.what} onChange={(e) => setH({ ...h, what: e.target.value })} required />
                <button className="btn btn--primary" disabled={busy}>Log hours</button>
              </form>
            </>
          )}
        </div>
      ))}
    </div>
  );
}

// ================================================================= placement rounds

type Rnd = { id: number; position: number; name: string; day: string | null; venue: string | null; mine?: string | null; cleared?: number; eliminated?: number };

export function RoundsPage({ staff }: { staff?: boolean }) {
  const id = window.location.pathname.split("/").filter((x) => /^\d+$/.test(x))[0];
  const d = useLoad(() => get<{ items: Rnd[] }>(`/api/opportunities/${id}/rounds`), [id]);
  const { busy, run } = useDo();
  const [n, setN] = useState({ name: "", day: "", venue: "" });
  const [m, setM] = useState<Record<number, { cleared: string; eliminated: string }>>({});
  const list = (s: string) => s.split(/[\s,]+/).map((x) => x.trim()).filter(Boolean);
  return (
    <div className="screen">
      <TopBar title="Rounds" back={staff ? "/staff/placements" : "/placements"} />
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="The rounds have not been announced yet." />}
      {d.data?.items.map((r) => (
        <div key={r.id} className="card stack">
          <div className="row row--between"><strong>{r.position}. {r.name}</strong>{!staff && r.mine && <Chip status={r.mine === "cleared" ? "valid" : "rejected"} />}</div>
          <p className="caption">{[r.day, r.venue].filter(Boolean).join(" · ") || "Date to be announced"}</p>
          {staff && (
            <>
              <p className="caption">{r.cleared} cleared · {r.eliminated} out</p>
              <textarea className="input" rows={2} placeholder="Registration numbers who cleared (space or comma separated)" value={m[r.id]?.cleared ?? ""} onChange={(e) => setM({ ...m, [r.id]: { cleared: e.target.value, eliminated: m[r.id]?.eliminated ?? "" } })} />
              <textarea className="input" rows={2} placeholder="Registration numbers who are out" value={m[r.id]?.eliminated ?? ""} onChange={(e) => setM({ ...m, [r.id]: { cleared: m[r.id]?.cleared ?? "", eliminated: e.target.value } })} />
              <button className="btn btn--primary" disabled={busy} onClick={async () => { if (await run(() => post(`/api/opportunities/${id}/rounds/${r.id}/results`, { cleared: list(m[r.id]?.cleared ?? ""), eliminated: list(m[r.id]?.eliminated ?? "") }), "Recorded")) { setM({ ...m, [r.id]: { cleared: "", eliminated: "" } }); d.refresh(); } }}>Record results</button>
            </>
          )}
        </div>
      ))}
      {staff && (
        <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post(`/api/opportunities/${id}/rounds`, { name: n.name, day: n.day || null, venue: n.venue || null }), "Round added")) { setN({ name: "", day: "", venue: "" }); d.refresh(); } }}>
          <strong>Add a round</strong>
          <input className="input" placeholder="e.g. Aptitude test" value={n.name} onChange={(e) => setN({ ...n, name: e.target.value })} required />
          <div className="row"><input className="input" type="date" value={n.day} onChange={(e) => setN({ ...n, day: e.target.value })} /><input className="input" placeholder="Venue" value={n.venue} onChange={(e) => setN({ ...n, venue: e.target.value })} /></div>
          <button className="btn btn--primary" disabled={busy}>Add</button>
        </form>
      )}
    </div>
  );
}

// ================================================================= appraisal

type Appr = { id: number; year: number; achievements: string; goals: string; status: string; rating: number | null; remark: string | null; verified_publications: number; name?: string; staff_code?: string };

export function AppraisalPage() {
  const year = new Date().getFullYear();
  const d = useLoad(() => get<Appr>(`/api/appraisal/mine?year=${year}`), []);
  const waiting = useLoad(() => get<{ items: Appr[] }>("/api/appraisal/waiting").catch(() => ({ items: [] as Appr[] })), []);
  const { busy, run } = useDo();
  const [f, setF] = useState<{ achievements: string; goals: string } | null>(null);
  const [rv, setRv] = useState<Record<number, { rating: string; remark: string }>>({});
  const cur = f ?? (d.data ? { achievements: d.data.achievements, goals: d.data.goals } : { achievements: "", goals: "" });
  const locked = !!d.data && d.data.status !== "draft";
  const save = async (submit: boolean) => { if (await run(() => put(`/api/appraisal/mine`, { year, ...cur, submit }), submit ? "Submitted" : "Saved")) { setF(null); d.refresh(); } };
  return (
    <div className="screen">
      <TopBar title={`Appraisal ${year}`} back="/section/hr" />
      <Err d={d} />
      {d.data && (
        <div className="card stack">
          <div className="row row--between"><strong>My self-appraisal</strong><Chip status={d.data.status} /></div>
          <p className="caption">{d.data.verified_publications} verified publication(s) this year are counted for you automatically.</p>
          <textarea className="input" rows={5} placeholder="What did you achieve this year?" disabled={locked} value={cur.achievements} onChange={(e) => setF({ ...cur, achievements: e.target.value })} />
          <textarea className="input" rows={3} placeholder="Goals for next year" disabled={locked} value={cur.goals} onChange={(e) => setF({ ...cur, goals: e.target.value })} />
          {!locked && <div className="row"><button className="btn btn--ghost" disabled={busy} onClick={() => save(false)}>Save draft</button><button className="btn btn--primary" disabled={busy} onClick={() => save(true)}>Submit for review</button></div>}
          {d.data.status === "reviewed" && <p>Rating <strong>{d.data.rating}/5</strong>. {d.data.remark}</p>}
        </div>
      )}
      {waiting.data && waiting.data.items.length > 0 && (
        <>
          <h3>To review</h3>
          {waiting.data.items.map((a) => (
            <div key={a.id} className="card stack">
              <strong>{a.name} <span className="caption">{a.staff_code} · {a.year}</span></strong>
              <p style={{ whiteSpace: "pre-wrap" }}>{a.achievements}</p>
              <p className="caption">Goals: {a.goals}</p>
              <p className="caption">{a.verified_publications} verified publication(s)</p>
              <div className="row"><input className="input" type="number" min={1} max={5} placeholder="1 to 5" value={rv[a.id]?.rating ?? ""} onChange={(e) => setRv({ ...rv, [a.id]: { rating: e.target.value, remark: rv[a.id]?.remark ?? "" } })} /><input className="input" placeholder="Remark" value={rv[a.id]?.remark ?? ""} onChange={(e) => setRv({ ...rv, [a.id]: { rating: rv[a.id]?.rating ?? "", remark: e.target.value } })} /></div>
              <button className="btn btn--primary" disabled={busy} onClick={async () => { if (await run(() => post(`/api/appraisal/${a.id}/review`, { rating: Number(rv[a.id]?.rating), remark: rv[a.id]?.remark ?? "" }), "Reviewed")) waiting.refresh(); }}>Save review</button>
            </div>
          ))}
        </>
      )}
    </div>
  );
}

// ================================================================= syllabus

type Syl = { subject: { id: number; code: string; name: string; credits: number; semester: number }; units: { position: number; title: string; topics: string; hours: number }[]; outcomes: { code: string; text: string }[]; can_edit: boolean };

export function SyllabusPage() {
  const id = window.location.pathname.split("/").filter((x) => /^\d+$/.test(x))[0];
  const d = useLoad(() => get<Syl>(`/api/subjects/${id}/syllabus`), [id]);
  const { busy, run } = useDo();
  const [edit, setEdit] = useState<{ units: string; outcomes: string } | null>(null);
  const toText = (s: Syl) => ({ units: s.units.map((u) => `${u.title} | ${u.hours} | ${u.topics}`).join("\n"), outcomes: s.outcomes.map((c) => `${c.code} | ${c.text}`).join("\n") });
  async function save() {
    if (!edit) return;
    const units = edit.units.split("\n").filter((l) => l.trim()).map((l) => { const [title, hours, ...t] = l.split("|"); return { title: title.trim(), hours: Number(hours) || 0, topics: t.join("|").trim() }; });
    const outcomes = edit.outcomes.split("\n").filter((l) => l.trim()).map((l) => { const [code, ...t] = l.split("|"); return { code: code.trim(), text: t.join("|").trim() }; });
    if (await run(() => put(`/api/subjects/${id}/syllabus`, { units, outcomes }), "Saved")) { setEdit(null); d.refresh(); }
  }
  return (
    <div className="screen">
      <TopBar title={d.data ? `${d.data.subject.code} syllabus` : "Syllabus"} back="/more" />
      <Err d={d} />
      {d.data && (
        <>
          <p className="caption">{d.data.subject.name} · semester {d.data.subject.semester} · {d.data.subject.credits} credits</p>
          {d.data.units.length === 0 && !edit && <Empty text="The syllabus has not been added yet." />}
          {d.data.units.map((u) => <div key={u.position} className="card stack"><div className="row row--between"><strong>Unit {u.position}: {u.title}</strong><span className="caption">{u.hours} h</span></div>{u.topics && <p>{u.topics}</p>}</div>)}
          {d.data.outcomes.length > 0 && <div className="card stack"><strong>Course outcomes</strong>{d.data.outcomes.map((c) => <p key={c.code}><strong>{c.code}</strong> {c.text}</p>)}</div>}
          {d.data.can_edit && !edit && <button className="btn btn--primary" onClick={() => setEdit(toText(d.data!))}>Edit syllabus</button>}
          {edit && (
            <div className="card stack">
              <p className="caption">One unit per line: title | hours | topics</p>
              <textarea className="input" rows={6} value={edit.units} onChange={(e) => setEdit({ ...edit, units: e.target.value })} />
              <p className="caption">One outcome per line: CO1 | text</p>
              <textarea className="input" rows={4} value={edit.outcomes} onChange={(e) => setEdit({ ...edit, outcomes: e.target.value })} />
              <div className="row"><button className="btn btn--primary" disabled={busy} onClick={save}>Save</button><button className="btn btn--ghost" onClick={() => setEdit(null)}>Cancel</button></div>
            </div>
          )}
        </>
      )}
    </div>
  );
}

// ================================================================= public enquiries

export function AskPage() {
  const { busy, run } = useDo();
  const [f, setF] = useState({ name: "", contact: "", topic: "admission", message: "" });
  const [ref, setRef] = useState<string | null>(null);
  const [chk, setChk] = useState({ reference: "", contact: "" });
  const [res, setRes] = useState<{ status: string; answer: string | null } | null>(null);
  return (
    <div className="screen">
      <TopBar title="Ask the college" back="/" />
      {ref ? (
        <div className="card stack"><strong>Thank you. Your reference is {ref}.</strong><p className="caption">Keep it with the phone number or email you gave. Use "Check an answer" below to see our reply.</p></div>
      ) : (
        <form className="card stack" onSubmit={async (e) => { e.preventDefault(); const r = await run(() => post<{ reference: string }>("/api/enquiries", f)); if (r) setRef(r.reference); }}>
          <input className="input" placeholder="Your name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required />
          <input className="input" placeholder="Phone number or email" value={f.contact} onChange={(e) => setF({ ...f, contact: e.target.value })} required />
          <select className="input" value={f.topic} onChange={(e) => setF({ ...f, topic: e.target.value })} aria-label="Topic">{["admission", "fees", "courses", "hostel", "visit", "other"].map((t) => <option key={t}>{t}</option>)}</select>
          <textarea className="input" rows={4} placeholder="Your question" value={f.message} onChange={(e) => setF({ ...f, message: e.target.value })} required minLength={10} />
          <button className="btn btn--primary" disabled={busy}>Send</button>
        </form>
      )}
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); const r = await run(() => get<{ status: string; answer: string | null }>(`/api/enquiries/status?reference=${encodeURIComponent(chk.reference)}&contact=${encodeURIComponent(chk.contact)}`)); if (r) setRes(r); }}>
        <strong>Check an answer</strong>
        <input className="input" placeholder="Reference (ENQ-…)" value={chk.reference} onChange={(e) => setChk({ ...chk, reference: e.target.value })} required />
        <input className="input" placeholder="Phone or email you gave" value={chk.contact} onChange={(e) => setChk({ ...chk, contact: e.target.value })} required />
        <button className="btn btn--ghost" disabled={busy}>Check</button>
        {res && <p>{res.status === "answered" ? res.answer : "No answer yet. We will reply soon."}</p>}
      </form>
    </div>
  );
}

export function EnquiryDesk() {
  const d = useLoad(() => get<{ items: { id: number; reference: string; name: string; contact: string; topic: string; message: string }[] }>("/api/enquiries"), []);
  const { busy, run } = useDo();
  const [t, setT] = useState<Record<number, string>>({});
  return (
    <div className="screen">
      <TopBar title="Public enquiries" back="/section/admin_office" />
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="No unanswered questions." />}
      {d.data?.items.map((e) => (
        <div key={e.id} className="card stack">
          <div className="row row--between"><strong>{e.name}</strong><span className="caption">{e.topic} · {e.reference}</span></div>
          <p>{e.message}</p>
          <p className="caption">Reply to: {e.contact}</p>
          <textarea className="input" rows={2} placeholder="Your answer" value={t[e.id] ?? ""} onChange={(x) => setT({ ...t, [e.id]: x.target.value })} />
          <button className="btn btn--primary" disabled={busy} onClick={async () => { if (await run(() => post(`/api/enquiries/${e.id}/answer`, { text: t[e.id] ?? "" }), "Answered")) d.refresh(); }}>Send answer</button>
        </div>
      ))}
    </div>
  );
}

// ================================================================= service book

type BookEntry = { id: number; kind: string; title: string; on: string; note: string | null };
type Book = { staff_code: string; name: string; entries: BookEntry[] };

function BookList({ b }: { b: Book }) {
  return (
    <>
      <p className="caption">{b.name} · {b.staff_code}</p>
      {b.entries.length === 0 && <Empty text="Nothing recorded yet." />}
      {b.entries.map((e) => (
        <div key={e.id} className="card"><div className="row row--between"><strong>{e.title}</strong><span className="caption">{e.on}</span></div><span className="caption">{e.kind}{e.note ? ` · ${e.note}` : ""}</span></div>
      ))}
    </>
  );
}

export function ServiceBook() {
  const d = useLoad(() => get<Book>("/api/me/service-book"), []);
  return (
    <div className="screen">
      <TopBar title="My service book" back="/section/hr" />
      <Err d={d} />
      {d.data && <BookList b={d.data} />}
    </div>
  );
}

export function ServiceBookDesk() {
  const [code, setCode] = useState("");
  const [open, setOpen] = useState("");
  const d = useLoad(() => (open ? get<Book>(`/api/hr/service-book/${open}`) : Promise.resolve(null)), [open]);
  const [f, setF] = useState({ kind: "promotion", title: "", on: todayIso(), note: "" });
  const { busy, run } = useDo();
  async function add(e: FormEvent) {
    e.preventDefault();
    if (await run(() => post(`/api/hr/service-book/${open}`, { ...f, note: f.note || undefined }), "Added")) { setF({ ...f, title: "", note: "" }); d.refresh(); }
  }
  return (
    <div className="screen">
      <TopBar title="Staff service books" back="/section/hr" />
      <form className="row" onSubmit={(e) => { e.preventDefault(); setOpen(code.trim()); }}>
        <input className="input" placeholder="Staff code" value={code} onChange={(e) => setCode(e.target.value)} />
        <button className="btn btn--primary">Open</button>
      </form>
      <Err d={d} />
      {d.data && (
        <>
          <BookList b={d.data} />
          <form className="card stack" onSubmit={add}>
            <h3>Add an entry</h3>
            <select className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
              {["joining", "promotion", "posting", "training", "award", "increment", "other"].map((k) => <option key={k}>{k}</option>)}
            </select>
            <input className="input" placeholder="Title" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
            <input className="input" type="date" max={todayIso()} value={f.on} onChange={(e) => setF({ ...f, on: e.target.value })} />
            <input className="input" placeholder="Note (optional)" value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />
            <button className="btn btn--cta" disabled={busy}>Add to the book</button>
            <p className="caption">Entries cannot be edited or removed once added.</p>
          </form>
        </>
      )}
    </div>
  );
}

// ================================================================= convocation

type Conv = { id: number; title: string; held_on: string; closes: string; venue: string; max_guests: number; registered: number; open: boolean; mine?: { status: string; guests: number; gown_size: string | null } | null };

function ConvCard({ c, reload }: { c: Conv; reload: () => void }) {
  const { busy, run } = useDo();
  const [guests, setGuests] = useState(c.mine?.guests ?? 0);
  const [gown, setGown] = useState(c.mine?.gown_size ?? "");
  const on = c.mine?.status === "registered";
  return (
    <div className="card stack">
      <div className="row row--between"><strong>{c.title}</strong>{on && <Chip status="registered" />}</div>
      <p className="caption">{c.held_on} · {c.venue} · registration {c.open ? `closes ${c.closes}` : "is closed"}</p>
      {c.open && (
        <>
          <label className="row row--between"><span>Guests (up to {c.max_guests})</span>
            <input className="input" type="number" min={0} max={c.max_guests} value={guests} onChange={(e) => setGuests(Number(e.target.value))} style={{ width: 80 }} /></label>
          <select className="input" value={gown} onChange={(e) => setGown(e.target.value)}>
            <option value="">Gown size</option>{["S", "M", "L", "XL"].map((z) => <option key={z}>{z}</option>)}
          </select>
          <button className="btn btn--cta" disabled={busy} onClick={async () => { if (await run(() => post(`/api/convocations/${c.id}/register`, { guests, gown_size: gown || undefined }), "Registered")) reload(); }}>{on ? "Update my registration" : "Register"}</button>
          {on && <button className="btn btn--ghost btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/convocations/${c.id}/withdraw`), "Withdrawn")) reload(); }}>Withdraw</button>}
        </>
      )}
    </div>
  );
}

export function ConvocationPage() {
  const d = useLoad(() => get<{ items: Conv[] }>("/api/convocations"), []);
  return (
    <div className="screen">
      <TopBar title="Convocation" back="/section/alumni" />
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="No ceremony is open yet." />}
      {d.data?.items.map((c) => <ConvCard key={c.id} c={c} reload={d.refresh} />)}
    </div>
  );
}

export function ConvocationDesk() {
  const d = useLoad(() => get<{ items: Conv[] }>("/api/convocations"), []);
  const { busy, run } = useDo();
  const [f, setF] = useState({ title: "", held_on: plusDays(30), closes: plusDays(14), venue: "Main Auditorium", max_guests: 2 });
  async function csv(id: number) {
    const url = await fileUrl(`/api/convocations/${id}/report.csv`);
    const a = document.createElement("a");
    a.href = url;
    a.download = `convocation-${id}.csv`;
    a.click();
  }
  async function create(e: FormEvent) {
    e.preventDefault();
    if (await run(() => post("/api/convocations", f), "Opened")) d.refresh();
  }
  return (
    <div className="screen">
      <TopBar title="Convocation desk" back="/section/alumni" />
      <form className="card stack" onSubmit={create}>
        <h3>Open a ceremony</h3>
        <input className="input" placeholder="Title" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
        <input className="input" placeholder="Venue" value={f.venue} onChange={(e) => setF({ ...f, venue: e.target.value })} />
        <label className="caption">Ceremony date<input className="input" type="date" value={f.held_on} onChange={(e) => setF({ ...f, held_on: e.target.value })} /></label>
        <label className="caption">Registration closes<input className="input" type="date" value={f.closes} onChange={(e) => setF({ ...f, closes: e.target.value })} /></label>
        <label className="caption">Guests allowed<input className="input" type="number" min={0} max={5} value={f.max_guests} onChange={(e) => setF({ ...f, max_guests: Number(e.target.value) })} /></label>
        <button className="btn btn--cta" disabled={busy}>Open registration</button>
      </form>
      <Err d={d} />
      {d.data?.items.map((c) => (
        <div key={c.id} className="card row row--between">
          <span><strong>{c.title}</strong><span className="caption" style={{ display: "block" }}>{c.held_on} · {c.registered} registered</span></span>
          <button className="btn btn--sm" onClick={() => csv(c.id)}>CSV</button>
        </div>
      ))}
    </div>
  );
}

// ================================================================= staff directory

export function Directory() {
  const [q, setQ] = useState("");
  const [dep, setDep] = useState("");
  const d = useLoad(() => get<{ items: { name: string; designation: string; department: string | null; email: string }[]; departments: { code: string; name: string }[] }>(`/api/directory?q=${encodeURIComponent(q)}&department=${dep}`), [q, dep]);
  return (
    <div className="screen">
      <TopBar title="Who to ask" back="/more" />
      <input className="input" placeholder="Search by name, post or department" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search" />
      <select className="input" value={dep} onChange={(e) => setDep(e.target.value)} aria-label="Department">
        <option value="">All departments</option>
        {d.data?.departments.map((x) => <option key={x.code} value={x.code}>{x.name}</option>)}
      </select>
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="Nobody matches." />}
      {d.data?.items.map((s) => (
        <div key={s.email} className="card"><strong>{s.name}</strong><span className="caption" style={{ display: "block" }}>{s.designation}{s.department ? ` · ${s.department}` : ""}</span><a href={`mailto:${s.email}`} className="caption">{s.email}</a></div>
      ))}
    </div>
  );
}

// ================================================================= payslips

type Slip = { id: number; month: string; gross: number; deductions: Record<string, number>; net: number };
const rs = (n: number) => "₹" + n.toLocaleString("en-IN");

export function Payslips() {
  const d = useLoad(() => get<{ items: Slip[] }>("/api/me/payslips"), []);
  return (
    <div className="screen">
      <TopBar title="My payslips" back="/section/hr" />
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="No payslip has been entered yet." />}
      {d.data?.items.map((p) => (
        <div key={p.id} className="card stack">
          <div className="row row--between"><strong>{p.month}</strong><strong>{rs(p.net)} take-home</strong></div>
          <p className="caption">Gross {rs(p.gross)}</p>
          {Object.entries(p.deductions).map(([k, v]) => <p key={k} className="caption">{k}: −{rs(v)}</p>)}
        </div>
      ))}
      <Link className="btn btn--ghost" to="/section/hr">Something wrong? Ask HR</Link>
    </div>
  );
}

export function PayslipDesk() {
  const { busy, run } = useDo();
  const [f, setF] = useState({ code: "", month: todayIso().slice(0, 7), gross: "", pf: "", tax: "", other: "" });
  async function send(e: FormEvent) {
    e.preventDefault();
    const ded: Record<string, number> = {};
    if (f.pf) ded.PF = Number(f.pf);
    if (f.tax) ded.Tax = Number(f.tax);
    if (f.other) ded.Other = Number(f.other);
    if (await run(() => post(`/api/hr/payslips/${f.code.trim()}`, { month: f.month, gross: Number(f.gross), deductions: ded }), "Entered")) setF({ ...f, code: "", gross: "", pf: "", tax: "", other: "" });
  }
  async function csv() {
    const url = await fileUrl(`/api/hr/payslips.csv?month=${f.month}`);
    const a = document.createElement("a");
    a.href = url;
    a.download = `payslips-${f.month}.csv`;
    a.click();
  }
  return (
    <div className="screen">
      <TopBar title="Enter payslips" back="/section/hr" />
      <form className="card stack" onSubmit={send}>
        <input className="input" placeholder="Staff code" value={f.code} onChange={(e) => setF({ ...f, code: e.target.value })} required />
        <input className="input" type="month" max={todayIso().slice(0, 7)} value={f.month} onChange={(e) => setF({ ...f, month: e.target.value })} aria-label="Month" />
        <input className="input" type="number" min={0} placeholder="Gross pay (₹)" value={f.gross} onChange={(e) => setF({ ...f, gross: e.target.value })} required />
        <div className="row">
          <input className="input" type="number" min={0} placeholder="PF" value={f.pf} onChange={(e) => setF({ ...f, pf: e.target.value })} />
          <input className="input" type="number" min={0} placeholder="Tax" value={f.tax} onChange={(e) => setF({ ...f, tax: e.target.value })} />
          <input className="input" type="number" min={0} placeholder="Other" value={f.other} onChange={(e) => setF({ ...f, other: e.target.value })} />
        </div>
        <button className="btn btn--cta" disabled={busy}>Save payslip</button>
        <p className="caption">One per person per month. A mistake is corrected by an admin.</p>
      </form>
      <button className="btn btn--ghost" onClick={csv}>Download {f.month} (CSV)</button>
    </div>
  );
}

// ================================================================= counselling (counsellor only)

type CNote = { id: number; registration_no: string; student: string; note: string; follow_up_on: string | null; done: boolean; at: string | null };

export function CounsellingDesk() {
  const due = useLoad(() => get<{ items: CNote[] }>("/api/counselling/due"), []);
  const [reg, setReg] = useState("");
  const [open, setOpen] = useState("");
  const hist = useLoad(() => (open ? get<{ items: CNote[] }>(`/api/counselling/student/${open}`) : Promise.resolve(null)), [open]);
  const [f, setF] = useState({ note: "", follow_up_on: "" });
  const { busy, run } = useDo();
  async function add(e: FormEvent) {
    e.preventDefault();
    if (await run(() => post("/api/counselling/notes", { registration_no: open, note: f.note, follow_up_on: f.follow_up_on || undefined }), "Saved")) { setF({ note: "", follow_up_on: "" }); hist.refresh(); due.refresh(); }
  }
  return (
    <div className="screen">
      <TopBar title="Counselling" back="/section/welfare" />
      <p className="caption">Only counsellors can read these notes. The student is told a follow-up is set, never what you wrote.</p>
      <h3>Follow-ups due</h3>
      <Err d={due} />
      {due.data?.items.length === 0 && <Empty text="Nobody is due." />}
      {due.data?.items.map((n) => (
        <div key={n.id} className="card stack">
          <div className="row row--between"><strong>{n.student}</strong><span className="caption">{n.follow_up_on}</span></div>
          <p>{n.note}</p>
          <div className="row">
            <button className="btn btn--sm" onClick={() => { setReg(n.registration_no); setOpen(n.registration_no); }}>Open history</button>
            <button className="btn btn--primary btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/counselling/notes/${n.id}/done`), "Done")) due.refresh(); }}>Mark done</button>
          </div>
        </div>
      ))}
      <h3>A student</h3>
      <form className="row" onSubmit={(e) => { e.preventDefault(); setOpen(reg.trim()); }}>
        <input className="input" placeholder="Registration no." value={reg} onChange={(e) => setReg(e.target.value)} />
        <button className="btn btn--primary">Open</button>
      </form>
      <Err d={hist} />
      {hist.data && (
        <>
          <form className="card stack" onSubmit={add}>
            <textarea className="input" rows={3} maxLength={1000} placeholder="Note" value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} required />
            <label className="caption">Follow-up on (optional)<input className="input" type="date" min={todayIso()} value={f.follow_up_on} onChange={(e) => setF({ ...f, follow_up_on: e.target.value })} /></label>
            <button className="btn btn--cta" disabled={busy}>Save note</button>
          </form>
          {hist.data.items.length === 0 && <Empty text="No notes yet." />}
          {hist.data.items.map((n) => <div key={n.id} className="card"><p>{n.note}</p><p className="caption">{n.at ? fmt(n.at) : ""}{n.follow_up_on ? ` · follow-up ${n.follow_up_on}${n.done ? " (done)" : ""}` : ""}</p></div>)}
        </>
      )}
    </div>
  );
}

// ================================================================= projects and theses

type Proj = {
  id: number; title: string; status: string; student: string; registration_no: string; guide: string; guide_code: string;
  marks: number | null; report_link: string | null; note: string | null; abstract?: string;
  log?: { by: string; text: string; at: string | null }[];
};

function ProjectCard({ p, mine, reload }: { p: Proj; mine: boolean; reload: () => void }) {
  const { busy, run } = useDo();
  const full = useLoad(() => get<Proj>(`/api/projects/${p.id}`), [p.id, p.status]);
  const [text, setText] = useState("");
  const [link, setLink] = useState("");
  const [marks, setMarks] = useState("");
  const [note, setNote] = useState("");
  const x = full.data ?? p;
  const act = async (path: string, body?: unknown, msg = "Done") => { if (await run(() => post(`/api/projects/${p.id}/${path}`, body), msg)) { setText(""); setNote(""); full.refresh(); reload(); } };
  return (
    <div className="card stack">
      <div className="row row--between">
        <span><strong>{x.title}</strong><span className="caption" style={{ display: "block" }}>{mine ? `Guide: ${x.guide}` : `${x.student} · ${x.registration_no}`}</span></span>
        <Chip status={x.marks !== null ? `${x.status} ${x.marks}/100` : x.status} />
      </div>
      {x.abstract && <p className="caption">{x.abstract}</p>}
      {x.note && <p className="caption">Guide: {x.note}</p>}
      {x.report_link && <a className="caption" href={x.report_link} target="_blank" rel="noreferrer">Open the report</a>}
      {x.log && x.log.length > 0 && (
        <ul className="stack" style={{ margin: 0, paddingLeft: 18 }}>
          {x.log.map((l, i) => <li key={i} className="caption"><strong>{l.by === "staff" ? "Guide" : "Student"}:</strong> {l.text}</li>)}
        </ul>
      )}
      {["proposed", "approved", "submitted"].includes(x.status) && (
        <div className="row">
          <input className="input" placeholder="Add a progress line or comment" value={text} onChange={(e) => setText(e.target.value)} aria-label="Progress" />
          <button className="btn btn--sm" disabled={busy || text.trim().length < 3} onClick={() => act("log", { text }, "Added")}>Add</button>
        </div>
      )}
      {mine && x.status === "approved" && (
        <div className="row">
          <input className="input" placeholder="Link to your report (https://…)" value={link} onChange={(e) => setLink(e.target.value)} aria-label="Report link" />
          <button className="btn btn--sm btn--cta" disabled={busy} onClick={() => act("submit", { link }, "Submitted")}>Submit</button>
        </div>
      )}
      {mine && ["proposed", "approved"].includes(x.status) && <button className="btn btn--sm" disabled={busy} onClick={() => act("withdraw", undefined, "Withdrawn")}>Withdraw</button>}
      {!mine && x.status === "proposed" && (
        <div className="stack">
          <input className="input" placeholder="Note (needed if you decline)" value={note} onChange={(e) => setNote(e.target.value)} aria-label="Decision note" />
          <div className="row">
            <button className="btn btn--sm btn--cta" disabled={busy} onClick={() => act("decide", { approve: true, note }, "Approved")}>Approve</button>
            <button className="btn btn--sm" disabled={busy} onClick={() => act("decide", { approve: false, note }, "Declined")}>Decline</button>
          </div>
        </div>
      )}
      {!mine && x.status === "submitted" && (
        <div className="row">
          <input className="input" type="number" min={0} max={100} placeholder="Marks out of 100" value={marks} onChange={(e) => setMarks(e.target.value)} aria-label="Marks" />
          <button className="btn btn--sm btn--cta" disabled={busy || marks === ""} onClick={() => act("evaluate", { marks: Number(marks), note }, "Evaluated")}>Give marks</button>
        </div>
      )}
    </div>
  );
}

export function ProjectsPage() {
  const d = useLoad(() => get<{ items: Proj[] }>("/api/projects/mine"), []);
  const { busy, run } = useDo();
  const [f, setF] = useState({ title: "", abstract: "", guide_code: "" });
  const g = useLoad(() => get<{ items: { staff_code: string; name: string; designation: string }[] }>("/api/projects/guides"), []);
  const live = d.data?.items.some((p) => ["proposed", "approved", "submitted"].includes(p.status));
  async function send(e: FormEvent) {
    e.preventDefault();
    if (await run(() => post("/api/projects", f), "Sent to your guide")) { setF({ title: "", abstract: "", guide_code: "" }); d.refresh(); }
  }
  return (
    <div className="screen">
      <TopBar title="My project" back="/section/academics" />
      <Err d={d} />
      {d.data?.items.map((p) => <ProjectCard key={p.id} p={p} mine reload={d.refresh} />)}
      {!live && (
        <form className="card stack" onSubmit={send}>
          <h3>Propose a project</h3>
          <input className="input" placeholder="Title" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
          <textarea className="input" rows={4} placeholder="What will you build or study, and why?" value={f.abstract} onChange={(e) => setF({ ...f, abstract: e.target.value })} />
          <select className="input" value={f.guide_code} onChange={(e) => setF({ ...f, guide_code: e.target.value })} aria-label="Guide" required>
            <option value="">Choose a guide from your department</option>
            {g.data?.items.map((x) => <option key={x.staff_code} value={x.staff_code}>{x.name} ({x.designation})</option>)}
          </select>
          <button className="btn btn--cta" disabled={busy}>Send to guide</button>
        </form>
      )}
    </div>
  );
}

export function ProjectsGuide() {
  const d = useLoad(() => get<{ items: Proj[] }>("/api/projects/guiding"), []);
  return (
    <div className="screen">
      <TopBar title="Projects I guide" back="/section/academics" />
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="No student has asked you to guide a project." />}
      {d.data?.items.map((p) => <ProjectCard key={p.id} p={p} mine={false} reload={d.refresh} />)}
    </div>
  );
}


// ================================================================= accessibility support plans

type SupportPlanRow = { registration_no: string; name: string; needs: string[]; labels: string[]; valid_until: string; active: boolean; private_note?: string | null };

export function SupportPage() {
  const d = useLoad(() => get<{ plan: SupportPlanRow | null }>("/api/support/mine"), []);
  const p = d.data?.plan;
  return (
    <div className="screen">
      <TopBar title="My support plan" back="/section/welfare" />
      <Err d={d} />
      {d.data && !p && <Empty text="You have no support plan. Ask for one with Accessibility support in Grievance and Welfare." />}
      {p && (
        <div className="card stack">
          <strong>{p.active ? "Active" : "Expired"} until {p.valid_until}</strong>
          <ul style={{ margin: 0, paddingLeft: 18 }}>{p.labels.map((l) => <li key={l}>{l}</li>)}</ul>
          <p className="caption">The exam cell and hostel see only this list, never your private notes.</p>
        </div>
      )}
    </div>
  );
}

export function SupportDesk() {
  const d = useLoad(() => get<{ items: SupportPlanRow[]; options: Record<string, string>; can_write: boolean }>("/api/support/plans"), []);
  const { busy, run } = useDo();
  const [reg, setReg] = useState("");
  const [needs, setNeeds] = useState<string[]>([]);
  const [until, setUntil] = useState(plusDays(180));
  const [note, setNote] = useState("");
  const opts = d.data?.options ?? {};
  const canWrite = d.data?.can_write ?? false;
  async function save(e: FormEvent) {
    e.preventDefault();
    if (await run(() => post("/api/support/plans", { registration_no: reg, needs, valid_until: until, private_note: note || null }), "Saved")) { setReg(""); setNeeds([]); setNote(""); d.refresh(); }
  }
  async function end(r: string) {
    if (await run(() => post(`/api/support/plans/${r}/end`), "Ended")) d.refresh();
  }
  return (
    <div className="screen">
      <TopBar title="Support plans" back="/section/welfare" />
      <Err d={d} />
      {canWrite && (
        <form className="card stack" onSubmit={save}>
          <h3>Record support for a student</h3>
          <input className="input" placeholder="Registration number" value={reg} onChange={(e) => setReg(e.target.value)} inputMode="numeric" />
          {Object.entries(opts).map(([k, v]) => (
            <label key={k} className="row"><input type="checkbox" checked={needs.includes(k)} onChange={(e) => setNeeds(e.target.checked ? [...needs, k] : needs.filter((n) => n !== k))} /> {v}</label>
          ))}
          <label className="caption">Review on<input className="input" type="date" value={until} onChange={(e) => setUntil(e.target.value)} /></label>
          <textarea className="input" rows={2} placeholder="Private note (only welfare sees this)" value={note} onChange={(e) => setNote(e.target.value)} />
          <button className="btn btn--cta" disabled={busy || !reg || needs.length === 0}>Save plan</button>
        </form>
      )}
      {d.data?.items.length === 0 && <Empty text="No active plans." />}
      {d.data?.items.map((x) => (
        <div key={x.registration_no} className="card stack">
          <div className="row row--between"><span><strong>{x.name}</strong><span className="caption" style={{ display: "block" }}>{x.registration_no} · until {x.valid_until}</span></span>{canWrite && <button className="btn btn--sm" disabled={busy} onClick={() => end(x.registration_no)}>End</button>}</div>
          <p className="caption">{x.labels.join(", ")}</p>
          {x.private_note && <p className="caption">Note: {x.private_note}</p>}
        </div>
      ))}
    </div>
  );
}

// ================================================================= lab slots

type LabSlotRow = { id: number; lab: string; title: string; teacher: string; starts_at: string; ends_at: string; capacity: number; taken: number; left: number; status: string; signed_up?: boolean };

export function LabsPage() {
  const d = useLoad(() => get<{ items: LabSlotRow[] }>("/api/labs/slots"), []);
  const { busy, run } = useDo();
  async function go(id: number, what: "signup" | "leave") {
    if (await run(() => post(`/api/labs/slots/${id}/${what}`), what === "signup" ? "Seat booked" : "Seat given back")) d.refresh();
  }
  return (
    <div className="screen">
      <TopBar title="Lab slots" back="/section/academics" />
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="No lab slots are open." />}
      {d.data?.items.map((s) => (
        <div key={s.id} className="card row row--between">
          <span><strong>{s.title}</strong><span className="caption" style={{ display: "block" }}>{s.lab} · {when(s.starts_at)} · {s.teacher}</span><span className="caption">{s.left} of {s.capacity} seats left</span></span>
          {s.signed_up
            ? <button className="btn btn--sm" disabled={busy} onClick={() => go(s.id, "leave")}>Give back</button>
            : <button className="btn btn--sm btn--cta" disabled={busy || s.left === 0} onClick={() => go(s.id, "signup")}>{s.left === 0 ? "Full" : "Take a seat"}</button>}
        </div>
      ))}
    </div>
  );
}

type Roster = LabSlotRow & { students: { registration_no: string; name: string; attended: boolean | null }[] };

function LabRoster({ id, reload }: { id: number; reload: () => void }) {
  const r = useLoad(() => get<Roster>(`/api/labs/slots/${id}/roster`), [id]);
  const { busy, run } = useDo();
  const [here, setHere] = useState<string[] | null>(null);
  const cur = here ?? r.data?.students.filter((x) => x.attended).map((x) => x.registration_no) ?? [];
  async function save() {
    if (await run(() => post(`/api/labs/slots/${id}/attendance`, { present: cur }), "Attendance saved")) { setHere(null); r.refresh(); reload(); }
  }
  return (
    <div className="stack">
      <Err d={r} />
      {r.data?.students.length === 0 && <p className="caption">Nobody has signed up yet.</p>}
      {r.data?.students.map((x) => (
        <label key={x.registration_no} className="row"><input type="checkbox" checked={cur.includes(x.registration_no)} onChange={(e) => setHere(e.target.checked ? [...cur, x.registration_no] : cur.filter((n) => n !== x.registration_no))} /> {x.name} <span className="caption">{x.registration_no}</span></label>
      ))}
      {!!r.data?.students.length && <button className="btn btn--sm" disabled={busy} onClick={save}>Save attendance (opens when the slot starts)</button>}
    </div>
  );
}

export function LabsDesk() {
  const d = useLoad(() => get<{ items: LabSlotRow[] }>("/api/labs/slots"), []);
  const { busy, run } = useDo();
  const [open, setOpen] = useState<number | null>(null);
  const [f, setF] = useState({ lab: "", title: "", starts: "", ends: "", capacity: 20 });
  async function create(e: FormEvent) {
    e.preventDefault();
    if (await run(() => post("/api/labs/slots", { lab: f.lab, title: f.title, starts_at: iso(f.starts), ends_at: iso(f.ends), capacity: f.capacity }), "Slot opened")) d.refresh();
  }
  async function cancel(id: number) {
    if (await run(() => post(`/api/labs/slots/${id}/cancel`), "Cancelled; students told")) d.refresh();
  }
  return (
    <div className="screen">
      <TopBar title="Lab slots I run" back="/section/academics" />
      <form className="card stack" onSubmit={create}>
        <h3>Open a slot</h3>
        <input className="input" placeholder="Lab (e.g. Networks Lab)" value={f.lab} onChange={(e) => setF({ ...f, lab: e.target.value })} />
        <input className="input" placeholder="Practical (e.g. Experiment 4)" value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
        <label className="caption">Starts<input className="input" type="datetime-local" value={f.starts} onChange={(e) => setF({ ...f, starts: e.target.value })} /></label>
        <label className="caption">Ends<input className="input" type="datetime-local" value={f.ends} onChange={(e) => setF({ ...f, ends: e.target.value })} /></label>
        <label className="caption">Seats<input className="input" type="number" min={1} max={120} value={f.capacity} onChange={(e) => setF({ ...f, capacity: Number(e.target.value) })} /></label>
        <button className="btn btn--cta" disabled={busy || !f.lab || !f.title || !f.starts || !f.ends}>Open slot</button>
      </form>
      <Err d={d} />
      {d.data?.items.map((s) => (
        <div key={s.id} className="card stack">
          <div className="row row--between">
            <span><strong>{s.title}</strong><span className="caption" style={{ display: "block" }}>{s.lab} · {when(s.starts_at)} · {s.taken}/{s.capacity} seats</span></span>
            <span className="row"><button className="btn btn--sm" onClick={() => setOpen(open === s.id ? null : s.id)}>{open === s.id ? "Hide" : "Roster"}</button><button className="btn btn--sm" disabled={busy} onClick={() => cancel(s.id)}>Cancel</button></span>
          </div>
          {open === s.id && <LabRoster id={s.id} reload={d.refresh} />}
        </div>
      ))}
    </div>
  );
}

// ================================================================= admissions pipeline

export function ApplyPage() {
  const info = useLoad(() => get<{ items: { code: string; name: string }[]; categories: string[] }>("/api/admissions/branches"), []);
  const { busy, run } = useDo();
  const [f, setF] = useState({ name: "", contact: "", branch: "", entrance_rank: "", category: "General" });
  const [ref, setRef] = useState<string | null>(null);
  const [chk, setChk] = useState({ reference: "", contact: "" });
  const [res, setRes] = useState<{ branch: string; status: string; note: string | null } | null>(null);
  const label: Record<string, string> = { applied: "Received", docs_ok: "Documents checked", waitlisted: "On the waiting list", offered: "A seat has been offered", admitted: "Admitted", rejected: "Not selected", withdrawn: "Withdrawn" };
  return (
    <div className="screen">
      <TopBar title="Apply for admission" back="/" />
      <Err d={info} />
      {ref ? (
        <div className="card stack"><strong>Application received. Your reference is {ref}.</strong><p className="caption">Keep it with the contact you gave. Check progress below.</p></div>
      ) : (
        <form className="card stack" onSubmit={async (e) => { e.preventDefault(); const r = await run(() => post<{ reference: string }>("/api/admissions/apply", { ...f, entrance_rank: Number(f.entrance_rank) })); if (r) setRef(r.reference); }}>
          <input className="input" placeholder="Your name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required />
          <input className="input" placeholder="Phone number or email" value={f.contact} onChange={(e) => setF({ ...f, contact: e.target.value })} required />
          <select className="input" value={f.branch} onChange={(e) => setF({ ...f, branch: e.target.value })} aria-label="Branch" required>
            <option value="">Choose a branch</option>
            {info.data?.items.map((b) => <option key={b.code} value={b.code}>{b.name}</option>)}
          </select>
          <input className="input" type="number" min={1} placeholder="Entrance exam rank" value={f.entrance_rank} onChange={(e) => setF({ ...f, entrance_rank: e.target.value })} required />
          <select className="input" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} aria-label="Category">
            {info.data?.categories.map((c) => <option key={c}>{c}</option>)}
          </select>
          <button className="btn btn--cta" disabled={busy}>Apply</button>
        </form>
      )}
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); const r = await run(() => get<{ branch: string; status: string; note: string | null }>(`/api/admissions/status?reference=${encodeURIComponent(chk.reference)}&contact=${encodeURIComponent(chk.contact)}`)); if (r) setRes(r); }}>
        <strong>Check my application</strong>
        <input className="input" placeholder="Reference (APP-…)" value={chk.reference} onChange={(e) => setChk({ ...chk, reference: e.target.value })} required />
        <input className="input" placeholder="Phone or email you gave" value={chk.contact} onChange={(e) => setChk({ ...chk, contact: e.target.value })} required />
        <button className="btn" disabled={busy}>Check</button>
        {res && <p>{res.branch}: <strong>{label[res.status] ?? res.status}</strong>{res.note ? ` · ${res.note}` : ""}</p>}
        {res && !["admitted", "rejected", "withdrawn"].includes(res.status) && (
          <button type="button" className="btn btn--sm" disabled={busy} onClick={async () => { if (await run(() => post("/api/admissions/withdraw", chk), "Withdrawn")) setRes({ ...res, status: "withdrawn" }); }}>Withdraw my application</button>
        )}
      </form>
    </div>
  );
}

type Applicant = { id: number; reference: string; name: string; contact: string; branch: string; rank: number; category: string; status: string; note: string | null; next: string[] };

export function AdmissionsDesk() {
  const [stage, setStage] = useState("");
  const d = useLoad(() => get<{ counts: Record<string, number>; items: Applicant[] }>(`/api/admissions/pipeline${stage ? `?status=${stage}` : ""}`), [stage]);
  const { busy, run } = useDo();
  const [note, setNote] = useState<Record<number, string>>({});
  async function csv() {
    const url = await fileUrl("/api/admissions/report.csv");
    const a = document.createElement("a");
    a.href = url;
    a.download = "admissions.csv";
    a.click();
  }
  async function move(id: number, to: string) {
    if (await run(() => post(`/api/admissions/${id}/move`, { to, note: note[id] ?? "" }), "Moved")) d.refresh();
  }
  return (
    <div className="screen">
      <TopBar title="Admissions pipeline" back="/section/admin_office" />
      <Err d={d} />
      <div className="row" style={{ flexWrap: "wrap" }}>
        <button className={`btn btn--sm${stage === "" ? " btn--cta" : ""}`} onClick={() => setStage("")}>All</button>
        {d.data && Object.entries(d.data.counts).map(([k, n]) => <button key={k} className={`btn btn--sm${stage === k ? " btn--cta" : ""}`} onClick={() => setStage(k)}>{k.replace("_", " ")} {n}</button>)}
        <button className="btn btn--sm" onClick={csv}>CSV</button>
      </div>
      {d.data?.items.length === 0 && <Empty text="No applications at this stage." />}
      {d.data?.items.map((a) => (
        <div key={a.id} className="card stack">
          <div className="row row--between"><span><strong>{a.name}</strong><span className="caption" style={{ display: "block" }}>{a.branch} · rank {a.rank} · {a.category} · {a.contact}</span></span><Chip status={a.status} /></div>
          {a.next.length > 0 && (
            <>
              <input className="input" placeholder="Note (needed to reject)" value={note[a.id] ?? ""} onChange={(e) => setNote({ ...note, [a.id]: e.target.value })} aria-label="Note" />
              <div className="row" style={{ flexWrap: "wrap" }}>{a.next.map((n) => <button key={n} className="btn btn--sm" disabled={busy} onClick={() => move(a.id, n)}>{n.replace("_", " ")}</button>)}</div>
            </>
          )}
        </div>
      ))}
    </div>
  );
}

// ================================================================= security incident register

type Incident = { id: number; reference: string; kind: string; severity: string; place: string; description: string; occurred_at: string; student: string | null; status: string; closing_note: string | null; logged_by: string };

export function IncidentDesk() {
  const [show, setShow] = useState("open");
  const d = useLoad(() => get<{ items: Incident[]; kinds: string[] }>(`/api/incidents?status=${show}`), [show]);
  const { busy, run } = useDo();
  const { me } = useAuth();
  const [f, setF] = useState({ kind: "other", severity: "low", place: "", description: "", registration_no: "" });
  const [note, setNote] = useState<Record<number, string>>({});
  const canClose = (me?.roles ?? []).some((r) => ["warden", "principal", "vice_principal", "admin", "super_admin"].includes(r));
  async function log(e: FormEvent) {
    e.preventDefault();
    if (await run(() => post("/api/incidents", { ...f, registration_no: f.registration_no || null }), "Logged")) { setF({ ...f, place: "", description: "", registration_no: "" }); d.refresh(); }
  }
  return (
    <div className="screen">
      <TopBar title="Incident register" back="/section/security" />
      <form className="card stack" onSubmit={log}>
        <h3>Log an incident</h3>
        <div className="row">
          <select className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })} aria-label="Kind">{(d.data?.kinds ?? ["other"]).map((k) => <option key={k}>{k}</option>)}</select>
          <select className="input" value={f.severity} onChange={(e) => setF({ ...f, severity: e.target.value })} aria-label="Severity">{["low", "medium", "high"].map((k) => <option key={k}>{k}</option>)}</select>
        </div>
        <input className="input" placeholder="Where" value={f.place} onChange={(e) => setF({ ...f, place: e.target.value })} />
        <textarea className="input" rows={3} placeholder="What happened" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />
        <input className="input" placeholder="Student involved (registration number, optional)" value={f.registration_no} onChange={(e) => setF({ ...f, registration_no: e.target.value })} inputMode="numeric" />
        <button className="btn btn--cta" disabled={busy || !f.place || f.description.length < 10}>Log it</button>
        {f.severity === "high" && <p className="caption">The Principal is told straight away.</p>}
      </form>
      <div className="row"><button className={`btn btn--sm${show === "open" ? " btn--cta" : ""}`} onClick={() => setShow("open")}>Open</button><button className={`btn btn--sm${show === "closed" ? " btn--cta" : ""}`} onClick={() => setShow("closed")}>Closed</button></div>
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="Nothing here." />}
      {d.data?.items.map((i) => (
        <div key={i.id} className="card stack">
          <div className="row row--between"><span><strong>{i.kind} · {i.place}</strong><span className="caption" style={{ display: "block" }}>{i.reference} · {when(i.occurred_at)} · by {i.logged_by}</span></span><Chip status={i.severity} /></div>
          <p>{i.description}</p>
          {i.student && <p className="caption">Student: {i.student}</p>}
          {i.closing_note && <p className="caption">Closed: {i.closing_note}</p>}
          {i.status === "open" && canClose && (
            <div className="row"><input className="input" placeholder="What was done" value={note[i.id] ?? ""} onChange={(e) => setNote({ ...note, [i.id]: e.target.value })} aria-label="Closing note" /><button className="btn btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/incidents/${i.id}/close`, { note: note[i.id] ?? "" }), "Closed")) d.refresh(); }}>Close</button></div>
          )}
        </div>
      ))}
    </div>
  );
}

// ================================================================= preventive maintenance

type Upkeep = { id: number; name: string; location: string; every_days: number; next_due: string; last_done: string | null; overdue_days: number };

export function UpkeepDesk() {
  const d = useLoad(() => get<{ items: Upkeep[] }>("/api/maintenance"), []);
  const { me } = useAuth();
  const { busy, run } = useDo();
  const [f, setF] = useState({ name: "", location: "", interval_days: 180 });
  const [note, setNote] = useState<Record<number, string>>({});
  const roles = me?.roles ?? [];
  const canPlan = roles.some((r) => ["estates", "principal", "vice_principal", "admin", "super_admin"].includes(r));
  const canDo = roles.some((r) => ["estates", "technician", "admin", "super_admin"].includes(r));
  async function add(e: FormEvent) {
    e.preventDefault();
    if (await run(() => post("/api/maintenance", f), "Added")) { setF({ ...f, name: "", location: "" }); d.refresh(); }
  }
  return (
    <div className="screen">
      <TopBar title="Upkeep schedule" back="/section/estates" />
      {canPlan && (
        <form className="card stack" onSubmit={add}>
          <h3>Add a recurring job</h3>
          <input className="input" placeholder="Job (e.g. Fire extinguisher check)" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          <input className="input" placeholder="Where (e.g. Block A)" value={f.location} onChange={(e) => setF({ ...f, location: e.target.value })} />
          <label className="caption">Repeats every (days)<input className="input" type="number" min={7} max={730} value={f.interval_days} onChange={(e) => setF({ ...f, interval_days: Number(e.target.value) })} /></label>
          <button className="btn btn--cta" disabled={busy || !f.name || !f.location}>Add</button>
        </form>
      )}
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="No recurring jobs yet." />}
      {d.data?.items.map((t) => (
        <div key={t.id} className="card stack">
          <div className="row row--between"><span><strong>{t.name}</strong><span className="caption" style={{ display: "block" }}>{t.location} · every {t.every_days} days · last done {t.last_done ?? "never"}</span></span><Chip status={t.overdue_days > 0 ? `${t.overdue_days} days late` : `due ${t.next_due}`} /></div>
          {canDo && (
            <div className="row"><input className="input" placeholder="Note (optional)" value={note[t.id] ?? ""} onChange={(e) => setNote({ ...note, [t.id]: e.target.value })} aria-label="Note" /><button className="btn btn--sm btn--cta" disabled={busy} onClick={async () => { if (await run(() => post(`/api/maintenance/${t.id}/done`, { note: note[t.id] ?? null }), "Marked done")) d.refresh(); }}>Done today</button></div>
          )}
        </div>
      ))}
    </div>
  );
}

// ================================================================= placement offers and statistics

type Offer = { id: number; company: string; role: string; ctc: number; lpa: number; status: string; registration_no: string; name: string };
type Stat = { placed: number; offers: number; highest: number; average: number; median: number };

export function OffersPage() {
  const d = useLoad(() => get<{ items: Offer[] }>("/api/offers/mine"), []);
  const { busy, run } = useDo();
  async function answer(id: number, accept: boolean) {
    if (await run(() => post(`/api/offers/${id}/answer`, { accept }), accept ? "Accepted" : "Declined")) d.refresh();
  }
  return (
    <div className="screen">
      <TopBar title="My job offers" back="/section/placement" />
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="No offers recorded for you yet." />}
      {d.data?.items.map((o) => (
        <div key={o.id} className="card stack">
          <div className="row row--between"><span><strong>{o.company}</strong><span className="caption" style={{ display: "block" }}>{o.role} · {o.lpa} lakh a year</span></span><Chip status={o.status} /></div>
          {o.status === "offered" && <div className="row"><button className="btn btn--sm btn--cta" disabled={busy} onClick={() => answer(o.id, true)}>Accept</button><button className="btn btn--sm" disabled={busy} onClick={() => answer(o.id, false)}>Decline</button></div>}
        </div>
      ))}
    </div>
  );
}

export function OffersDesk() {
  const st = useLoad(() => get<{ overall: Stat; branches: Record<string, Stat> }>("/api/offers/stats"), []);
  const opps = useLoad(() => get<{ id: number; company: string; title: string; kind: string }[]>("/api/opportunities"), []);
  const { busy, run } = useDo();
  const [f, setF] = useState({ opportunity_id: "", registration_no: "", role: "", ctc: "" });
  async function csv() {
    const url = await fileUrl("/api/offers/report.csv");
    const a = document.createElement("a");
    a.href = url;
    a.download = "offers.csv";
    a.click();
  }
  async function save(e: FormEvent) {
    e.preventDefault();
    if (await run(() => post("/api/offers", { opportunity_id: Number(f.opportunity_id), registration_no: f.registration_no, role: f.role, ctc: Number(f.ctc) }), "Recorded; the student has been told")) { setF({ ...f, registration_no: "", role: "", ctc: "" }); st.refresh(); }
  }
  const row = (k: string, s: Stat) => <tr key={k}><td>{k}</td><td>{s.placed}</td><td>{s.highest}</td><td>{s.average}</td><td>{s.median}</td></tr>;
  return (
    <div className="screen">
      <TopBar title="Offers and statistics" back="/section/placement" />
      <form className="card stack" onSubmit={save}>
        <h3>Record an offer</h3>
        <select className="input" value={f.opportunity_id} onChange={(e) => setF({ ...f, opportunity_id: e.target.value })} aria-label="Drive" required>
          <option value="">Choose the drive</option>
          {opps.data?.filter((o) => o.kind === "placement").map((o) => <option key={o.id} value={o.id}>{o.company}: {o.title}</option>)}
        </select>
        <input className="input" placeholder="Registration number (must be marked selected)" value={f.registration_no} onChange={(e) => setF({ ...f, registration_no: e.target.value })} inputMode="numeric" required />
        <input className="input" placeholder="Job role" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} required />
        <input className="input" type="number" min={100000} placeholder="Package in rupees a year" value={f.ctc} onChange={(e) => setF({ ...f, ctc: e.target.value })} required />
        <button className="btn btn--cta" disabled={busy}>Record offer</button>
      </form>
      <Err d={st} />
      {st.data && (
        <div className="card stack">
          <div className="row row--between"><h3>Placed students (accepted offers)</h3><button className="btn btn--sm" onClick={csv}>CSV</button></div>
          <table className="table"><thead><tr><th>Branch</th><th>Placed</th><th>Highest (lakh)</th><th>Average</th><th>Median</th></tr></thead>
            <tbody>{row("All", st.data.overall)}{Object.entries(st.data.branches).map(([k, v]) => row(k, v))}</tbody></table>
        </div>
      )}
    </div>
  );
}


// ================================================================= placement profile

export function PlacementProfilePage() {
  const d = useLoad(() => get<{ skills: string[]; summary: string | null; resume_link: string | null; github: string | null; linkedin: string | null }>("/api/placement/profile"), []);
  const { busy, run } = useDo();
  const [f, setF] = useState<{ skills: string; summary: string; resume_link: string; github: string; linkedin: string } | null>(null);
  const cur = f ?? (d.data ? { skills: d.data.skills.join(", "), summary: d.data.summary ?? "", resume_link: d.data.resume_link ?? "", github: d.data.github ?? "", linkedin: d.data.linkedin ?? "" } : null);
  async function save(e: FormEvent) {
    e.preventDefault();
    if (!cur) return;
    const body = { skills: cur.skills.split(",").map((x) => x.trim()).filter(Boolean), summary: cur.summary || null, resume_link: cur.resume_link || null, github: cur.github || null, linkedin: cur.linkedin || null };
    if (await run(() => put("/api/placement/profile", body), "Saved")) { setF(null); d.refresh(); }
  }
  return (
    <div className="screen">
      <TopBar title="My placement profile" back="/section/placement" />
      <Err d={d} />
      {cur && (
        <form className="card stack" onSubmit={save}>
          <p className="caption">Recruiters see this through the placement cell when you apply to a drive. Nobody else can read it.</p>
          <input className="input" placeholder="Skills, separated by commas (up to 12)" value={cur.skills} onChange={(e) => setF({ ...cur, skills: e.target.value })} />
          <textarea className="input" rows={3} placeholder="A short summary about you" value={cur.summary} onChange={(e) => setF({ ...cur, summary: e.target.value })} />
          <input className="input" placeholder="Link to your resume (https://…)" value={cur.resume_link} onChange={(e) => setF({ ...cur, resume_link: e.target.value })} />
          <input className="input" placeholder="GitHub link" value={cur.github} onChange={(e) => setF({ ...cur, github: e.target.value })} />
          <input className="input" placeholder="LinkedIn link" value={cur.linkedin} onChange={(e) => setF({ ...cur, linkedin: e.target.value })} />
          <button className="btn btn--cta" disabled={busy}>Save</button>
        </form>
      )}
    </div>
  );
}

// ================================================================= principal's overview

export function Overview() {
  const d = useLoad(() => get<{ cards: { key: string; label: string; count: number; to: string }[]; all_clear: boolean }>("/api/overview"), []);
  return (
    <div className="screen">
      <TopBar title="College overview" back="/section/principal" />
      <Err d={d} />
      {d.data?.all_clear && <Empty text="Nothing is waiting. Everything is clear." />}
      {d.data?.cards.map((c) => (
        <Link key={c.key} to={c.to} className="card row row--between" style={{ textDecoration: "none", color: "inherit" }}>
          <span>{c.label}</span><strong>{c.count}</strong>
        </Link>
      ))}
    </div>
  );
}

// ================================================================= substitute teachers

type NeedCover = { teaching_id: number; period: number; subject: string; teacher: string; room: string | null; substitute: string | null; substitution_id: number | null };

function CoverRow({ n, day, reload }: { n: NeedCover; day: string; reload: () => void }) {
  const { busy, run } = useDo();
  const free = useLoad(() => (n.substitute ? Promise.resolve({ items: [] as { staff_code: string; name: string }[] }) : get<{ items: { staff_code: string; name: string }[] }>(`/api/cover/free?day=${day}&period=${n.period}`)), [n.period, day, n.substitute]);
  const [pick, setPick] = useState("");
  return (
    <div className="card stack">
      <div className="row row--between"><span><strong>Period {n.period}: {n.subject}</strong><span className="caption" style={{ display: "block" }}>{n.teacher} is away{n.room ? ` · ${n.room}` : ""}</span></span>{n.substitute && <Chip status={`cover: ${n.substitute}`} />}</div>
      {n.substitute ? (
        <button className="btn btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/cover/${n.substitution_id}/remove`), "Cover removed")) reload(); }}>Remove cover</button>
      ) : (
        <div className="row">
          <select className="input" value={pick} onChange={(e) => setPick(e.target.value)} aria-label="Substitute">
            <option value="">Choose a free teacher</option>
            {free.data?.items.map((f) => <option key={f.staff_code} value={f.staff_code}>{f.name}</option>)}
          </select>
          <button className="btn btn--sm btn--cta" disabled={busy || !pick} onClick={async () => { if (await run(() => post("/api/cover", { teaching_id: n.teaching_id, day, period: n.period, substitute_code: pick }), "Cover assigned; they have been told")) reload(); }}>Assign</button>
        </div>
      )}
    </div>
  );
}

export function CoverDesk() {
  const [day, setDay] = useState(todayIso());
  const d = useLoad(() => get<{ items: NeedCover[] }>(`/api/cover/needed?day=${day}`), [day]);
  return (
    <div className="screen">
      <TopBar title="Substitute teachers" back="/section/academics" />
      <label className="caption">Day<input className="input" type="date" value={day} min={todayIso()} onChange={(e) => setDay(e.target.value)} /></label>
      <Err d={d} />
      {d.data?.items.length === 0 && <Empty text="No class needs cover that day." />}
      {d.data?.items.map((n) => <CoverRow key={`${n.teaching_id}-${n.period}`} n={n} day={day} reload={d.refresh} />)}
    </div>
  );
}

// ================================================================= lending a role

type Loan = { id: number; role: string; from: string; to: string; to_code: string; starts_on: string; ends_on: string; revoked: boolean; live: boolean };

export function LendRole() {
  const d = useLoad(() => get<{ lent: Loan[]; received: Loan[]; lendable: { role_id: number; role: string }[] }>("/api/delegations"), []);
  const { busy, run } = useDo();
  const [f, setF] = useState({ role_id: "", to_code: "", starts_on: todayIso(), ends_on: plusDays(7) });
  async function lend(e: FormEvent) {
    e.preventDefault();
    if (await run(() => post("/api/delegations", { role_id: Number(f.role_id), to_code: f.to_code, starts_on: f.starts_on, ends_on: f.ends_on }), "Lent; your colleague has been told")) d.refresh();
  }
  async function revoke(id: number) {
    if (await run(() => post(`/api/delegations/${id}/revoke`), "Ended")) d.refresh();
  }
  const row = (l: Loan, mine: boolean) => (
    <div key={l.id} className="card row row--between">
      <span><strong>{l.role}</strong><span className="caption" style={{ display: "block" }}>{mine ? `to ${l.to}` : `from ${l.from}`} · {l.starts_on} to {l.ends_on}{l.revoked ? " · ended" : l.live ? " · active" : ""}</span></span>
      {!l.revoked && <button className="btn btn--sm" disabled={busy} onClick={() => revoke(l.id)}>{mine ? "End" : "Give back"}</button>}
    </div>
  );
  return (
    <div className="screen">
      <TopBar title="Lend my duties" back="/more" />
      <Err d={d} />
      {d.data && d.data.lendable.length > 0 && (
        <form className="card stack" onSubmit={lend}>
          <h3>Lend a role while you are away</h3>
          <p className="caption">Up to 30 days. Your colleague acts with your role and its reach (your department, hostel...), cannot pass it on, and it ends by itself.</p>
          <select className="input" value={f.role_id} onChange={(e) => setF({ ...f, role_id: e.target.value })} aria-label="Role" required>
            <option value="">Which role</option>
            {d.data.lendable.map((r) => <option key={r.role_id} value={r.role_id}>{r.role}</option>)}
          </select>
          <input className="input" placeholder="Colleague's staff code" value={f.to_code} onChange={(e) => setF({ ...f, to_code: e.target.value })} required />
          <label className="caption">From<input className="input" type="date" min={todayIso()} value={f.starts_on} onChange={(e) => setF({ ...f, starts_on: e.target.value })} /></label>
          <label className="caption">Until<input className="input" type="date" value={f.ends_on} onChange={(e) => setF({ ...f, ends_on: e.target.value })} /></label>
          <button className="btn btn--cta" disabled={busy}>Lend</button>
        </form>
      )}
      {d.data && d.data.lendable.length === 0 && <Empty text="You hold no role that can be lent." />}
      {!!d.data?.lent.length && <><h3>Lent by me</h3>{d.data.lent.map((l) => row(l, true))}</>}
      {!!d.data?.received.length && <><h3>Lent to me</h3>{d.data.received.map((l) => row(l, false))}</>}
    </div>
  );
}

// ================================================================= staff today

export function StaffToday() {
  const d = useLoad(() => get<{ date: string; classes: { subject: string; start: string; room?: string; substitute?: boolean; covering_for?: string }[]; duties: { subject: string; day: string; start: string; room: string }[]; labs: { id: number; lab: string; title: string; starts_at: string }[]; loans_received: { id: number; role: string; from: string; ends_on: string }[] }>("/api/staff-today"), []);
  const x = d.data;
  return (
    <div className="screen">
      <TopBar title="My day" back="/" />
      <Err d={d} />
      {x && (
        <>
          <h3>Classes today</h3>
          {x.classes.length === 0 ? <Empty text="No classes today." /> : x.classes.map((c, i) => (
            <div key={i} className="card"><strong>{c.subject}</strong><span className="caption" style={{ display: "block" }}>{c.start}{c.room ? ` · ${c.room}` : ""}{c.covering_for ? ` · cover for ${c.covering_for}` : ""}</span></div>
          ))}
          {x.duties.length > 0 && <><h3>Exam duties</h3>{x.duties.map((u, i) => <div key={i} className="card">{u.subject} · {u.day} {u.start} · {u.room}</div>)}</>}
          {x.labs.length > 0 && <><h3>Lab slots</h3>{x.labs.map((l) => <div key={l.id} className="card">{l.title} · {l.lab} · {l.starts_at.slice(0, 16).replace("T", " ")}</div>)}</>}
          {x.loans_received.length > 0 && <><h3>Roles lent to you</h3>{x.loans_received.map((l) => <div key={l.id} className="card">{l.role} from {l.from} until {l.ends_on}</div>)}</>}
        </>
      )}
    </div>
  );
}

// ================================================================= reading-room seats

export function ReadingSeats() {
  const { me } = useAuth();
  const staff = me?.kind === "staff";
  const rooms = useLoad(() => get<{ items: { id: number; name: string; seats: number; free: number }[] }>("/api/reading/rooms"), []);
  const mine = useLoad(() => (staff ? Promise.resolve({ items: [] as { id: number; room: string; starts_at: string; ends_at: string }[] }) : get<{ items: { id: number; room: string; starts_at: string; ends_at: string }[] }>("/api/reading/mine")), []);
  const { busy, run } = useDo();
  const [hours, setHours] = useState(2);
  const [f, setF] = useState({ name: "", seats: "40" });
  const refresh = () => { rooms.refresh(); mine.refresh(); };
  return (
    <div className="screen">
      <TopBar title="Reading room seats" back="/more" />
      <Err d={rooms} />
      {!staff && (
        <label className="caption">How long
          <select className="input" value={hours} onChange={(e) => setHours(Number(e.target.value))}>{[1, 2, 3, 4].map((h) => <option key={h} value={h}>{h} hour{h > 1 ? "s" : ""}</option>)}</select>
        </label>
      )}
      {rooms.data?.items.map((r) => (
        <div key={r.id} className="card row row--between">
          <span><strong>{r.name}</strong><span className="caption" style={{ display: "block" }}>{r.free} of {r.seats} seats free now</span></span>
          {!staff && <button className="btn btn--sm" disabled={busy || r.free === 0} onClick={async () => { if (await run(() => post("/api/reading/book", { room_id: r.id, starts_at: new Date().toISOString(), hours }), "Seat booked")) refresh(); }}>Book</button>}
        </div>
      ))}
      {rooms.data?.items.length === 0 && <Empty text="No reading rooms set up yet." />}
      {!!mine.data?.items.length && <><h3>My seats</h3>{mine.data.items.map((b) => (
        <div key={b.id} className="card row row--between"><span>{b.room} · {new Date(b.starts_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })} to {new Date(b.ends_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
          <button className="btn btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/reading/${b.id}/cancel`), "Cancelled")) refresh(); }}>Cancel</button></div>
      ))}</>}
      {staff && (
        <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/reading/rooms", { name: f.name, seats: Number(f.seats) }), "Room added")) { setF({ name: "", seats: "40" }); refresh(); } }}>
          <h3>Add a reading room</h3>
          <input className="input" placeholder="Room name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} required />
          <input className="input" type="number" min={1} max={500} value={f.seats} onChange={(e) => setF({ ...f, seats: e.target.value })} />
          <button className="btn btn--cta" disabled={busy}>Add</button>
        </form>
      )}
    </div>
  );
}

// ================================================================= duplicate students

export function DuplicateStudents() {
  type G = { name?: string; born?: string; mobile?: string; students: { registration_no: string; name: string; mobile: string }[] };
  const d = useLoad(() => get<{ same_name_and_birth_date: G[]; shared_mobile: G[] }>("/api/admin/duplicate-students"), []);
  const block = (title: string, gs: G[] | undefined, key: (g: G) => string) => (
    <>
      <h3>{title}</h3>
      {gs?.length === 0 && <Empty text="None found." />}
      {gs?.map((g, i) => (
        <div key={i} className="card"><strong>{key(g)}</strong>
          {g.students.map((s) => <span key={s.registration_no} className="caption" style={{ display: "block" }}>{s.registration_no} · {s.name} · {s.mobile}</span>)}
        </div>
      ))}
    </>
  );
  return (
    <div className="screen">
      <TopBar title="Duplicate students" back="/section/admin_tech" />
      <p className="caption">Nothing is merged here. Check each group with the student, then correct the record.</p>
      <Err d={d} />
      {block("Same name and birth date", d.data?.same_name_and_birth_date, (g) => `${g.name} · born ${g.born}`)}
      {block("One mobile used by several students", d.data?.shared_mobile, (g) => g.mobile ?? "")}
    </div>
  );
}

// ================================================================= staff two-factor

export function TwoFactorCard() {
  const s = useLoad(() => get<{ enabled: boolean; required: boolean }>("/api/auth/me/2fa"), []);
  const { busy, run } = useDo();
  const [secret, setSecret] = useState<{ secret: string; uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[]>([]);
  const [other, setOther] = useState("");
  const { me } = useAuth();
  if (!s.data) return null;
  const on = s.data.enabled;
  return (
    <div className="card stack">
      <h2>Two-factor sign-in</h2>
      {s.data.required && !on && <p className="error">Your role must turn this on before you can use the app.</p>}
      <p className="caption">{on ? "On: signing in asks for a code from your authenticator app." : "Off. Turn it on to protect this account with a code from an authenticator app."}</p>
      {!on && !secret && (
        <button className="btn" disabled={busy} onClick={async () => { const r = await run(() => post<{ secret: string; uri: string }>("/api/auth/me/2fa/start")); if (r) setSecret(r as { secret: string; uri: string }); }}>Set up</button>
      )}
      {!on && secret && (
        <>
          <p className="caption">Add this key in your authenticator app (Google Authenticator, Authy...), then type the 6-digit code it shows.</p>
          <code style={{ wordBreak: "break-all" }}>{secret.secret}</code>
          <input className="input" inputMode="numeric" maxLength={6} placeholder="6-digit code" value={code} onChange={(e) => setCode(e.target.value)} />
          <button className="btn btn--cta" disabled={busy} onClick={async () => { const r = await run(() => post<{ recovery_codes: string[] }>("/api/auth/me/2fa/confirm", { code }), "Two-factor is on"); if (r) { setCodes((r as { recovery_codes: string[] }).recovery_codes); setSecret(null); setCode(""); s.refresh(); } }}>Turn on</button>
        </>
      )}
      {codes.length > 0 && (
        <div className="card stack">
          <strong>Recovery codes: keep these somewhere safe</strong>
          <span className="caption">Each works once if you lose your phone. They are shown only now.</span>
          <code>{codes.join("   ")}</code>
          <button className="btn btn--sm" onClick={() => setCodes([])}>I have saved them</button>
        </div>
      )}
      {on && (
        <>
          <button className="btn btn--sm" disabled={busy} onClick={async () => { const r = await run(() => post<{ recovery_codes: string[] }>("/api/auth/me/2fa/recovery", { code }), "New recovery codes"); if (r) setCodes((r as { recovery_codes: string[] }).recovery_codes); }}>New recovery codes (needs the current code below)</button>
          <input className="input" inputMode="numeric" maxLength={6} placeholder="Current code to turn off" value={code} onChange={(e) => setCode(e.target.value)} />
          <button className="btn" disabled={busy} onClick={async () => { if (await run(() => post("/api/auth/me/2fa/off", { code }), "Two-factor is off")) { setCode(""); s.refresh(); } }}>Turn off</button>
        </>
      )}
      {me?.roles.some((r) => r === "admin" || r === "super_admin") && (
        <div className="stack">
          <p className="caption">A colleague lost their phone? Clear their two-factor so they can set it up again.</p>
          <input className="input" placeholder="Their staff code" value={other} onChange={(e) => setOther(e.target.value)} />
          <button className="btn btn--sm" disabled={busy || !other} onClick={async () => { if (await run(() => post(`/api/auth/admin/staff/${encodeURIComponent(other)}/2fa-reset`), "Cleared")) setOther(""); }}>Clear their two-factor</button>
        </div>
      )}
    </div>
  );
}

// ================================================================= discipline and local guardian

type Disc = { id: number; registration_no?: string; student?: string; kind: string; reason: string; fine_amount: number; until: string | null; status: string; decision_note: string | null; recorded_by: string | null; on: string; appeal?: string };

export function DisciplinePage() {
  const d = useLoad(() => get<{ items: Disc[] }>("/api/discipline/mine"), []);
  const g = useLoad(() => get<{ guardian: { full_name: string; mobile: string; relation: string; address: string } | null }>("/api/me/local-guardian"), []);
  const { busy, run } = useDo();
  const [why, setWhy] = useState<Record<number, string>>({});
  const [f, setF] = useState({ full_name: "", mobile: "", relation: "", address: "" });
  useEffect(() => { if (g.data?.guardian) setF(g.data.guardian); }, [g.data]);
  return (
    <div className="screen">
      <TopBar title="Discipline and local guardian" back="/more" />
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => put("/api/me/local-guardian", f), "Saved")) g.refresh(); }}>
        <h3>My local guardian</h3>
        <p className="caption">The person in town the college calls in an emergency. Only wardens, proctors, the health centre and principals can read it, and each look is recorded.</p>
        <input className="input" placeholder="Name" value={f.full_name} onChange={(e) => setF({ ...f, full_name: e.target.value })} required />
        <input className="input" placeholder="Mobile" value={f.mobile} onChange={(e) => setF({ ...f, mobile: e.target.value })} required />
        <input className="input" placeholder="Relation" value={f.relation} onChange={(e) => setF({ ...f, relation: e.target.value })} required />
        <textarea className="input" placeholder="Address in town" value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} required />
        <button className="btn btn--cta" disabled={busy}>Save</button>
      </form>
      <Err d={d} />
      <h3>Disciplinary records</h3>
      {d.data?.items.length === 0 && <Empty text="Nothing on your record." />}
      {d.data?.items.map((x) => (
        <div key={x.id} className="card stack">
          <strong>{x.kind}{x.fine_amount ? ` · Rs ${x.fine_amount}` : ""} · {x.status}</strong>
          <span>{x.reason}</span>
          <span className="caption">{x.on} · by {x.recorded_by}{x.until ? ` · until ${x.until}` : ""}{x.decision_note ? ` · ${x.decision_note}` : ""}</span>
          {x.status === "active" && (
            <>
              <textarea className="input" placeholder="Why should this be reconsidered?" value={why[x.id] ?? ""} onChange={(e) => setWhy({ ...why, [x.id]: e.target.value })} />
              <button className="btn btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/discipline/${x.id}/appeal`, { why: why[x.id] ?? "" }), "Appeal sent")) d.refresh(); }}>Appeal</button>
            </>
          )}
        </div>
      ))}
    </div>
  );
}

export function DisciplineDesk() {
  const appeals = useLoad(() => get<{ items: Disc[] }>("/api/discipline/appeals").catch(() => ({ items: [] as Disc[] })), []);
  const { busy, run } = useDo();
  const [f, setF] = useState({ registration_no: "", kind: "warning", reason: "", fine_amount: "0", until: "" });
  const [look, setLook] = useState("");
  const rec = useLoad(() => (look ? get<{ items: Disc[] }>(`/api/discipline/student/${encodeURIComponent(look)}`) : Promise.resolve({ items: [] as Disc[] })), [look]);
  const [note, setNote] = useState<Record<number, string>>({});
  return (
    <div className="screen">
      <TopBar title="Discipline" back="/more" />
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/discipline", { ...f, fine_amount: Number(f.fine_amount), until: f.until || null }), "Recorded; the student has been told")) setF({ ...f, reason: "" }); }}>
        <h3>Record an action</h3>
        <input className="input" placeholder="Registration number" value={f.registration_no} onChange={(e) => setF({ ...f, registration_no: e.target.value })} required />
        <select className="input" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })} aria-label="Kind">{["warning", "fine", "suspension", "other"].map((k) => <option key={k}>{k}</option>)}</select>
        {f.kind === "fine" && <input className="input" type="number" min={1} max={50000} placeholder="Fine (Rs)" value={f.fine_amount} onChange={(e) => setF({ ...f, fine_amount: e.target.value })} />}
        <label className="caption">Until (optional)<input className="input" type="date" value={f.until} onChange={(e) => setF({ ...f, until: e.target.value })} /></label>
        <textarea className="input" placeholder="What happened (at least 10 characters)" value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} required />
        <button className="btn btn--cta" disabled={busy}>Record</button>
      </form>
      {!!appeals.data?.items.length && <h3>Appeals to decide</h3>}
      {appeals.data?.items.map((x) => (
        <div key={x.id} className="card stack">
          <strong>{x.student} · {x.registration_no} · {x.kind}{x.fine_amount ? ` Rs ${x.fine_amount}` : ""}</strong>
          <span>{x.reason}</span><span className="caption">Appeal: {x.appeal}</span>
          <input className="input" placeholder="Decision note" value={note[x.id] ?? ""} onChange={(e) => setNote({ ...note, [x.id]: e.target.value })} />
          <div className="row">
            {["revoke", "uphold"].map((o) => <button key={o} className="btn btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/discipline/${x.id}/decide`, { outcome: o, note: note[x.id] ?? "" }), "Decided")) appeals.refresh(); }}>{o}</button>)}
          </div>
        </div>
      ))}
      <form className="card stack" onSubmit={(e) => { e.preventDefault(); setLook((e.currentTarget.elements.namedItem("reg") as HTMLInputElement).value); }}>
        <h3>Look up a student's record</h3><p className="caption">Each look is recorded.</p>
        <input className="input" name="reg" placeholder="Registration number" required /><button className="btn">Look up</button>
      </form>
      {rec.data?.items.map((x) => <div key={x.id} className="card">{x.kind}{x.fine_amount ? ` Rs ${x.fine_amount}` : ""} · {x.status} · {x.reason}</div>)}
    </div>
  );
}

// ================================================================= vendors, tenders, budgets

type Pos = { department: string; code: string; year: string; budget: number; spent: number; left: number };
type Tnd = { id: number; title: string; department: string; code: string; estimate: number; closes_on: string; status: string; award_note: string | null; quotes: { id: number; vendor: string; amount: number; note: string | null }[] };

export function ProcurementDesk() {
  const b = useLoad(() => get<{ items: Pos[] }>("/api/procurement/budgets"), []);
  const v = useLoad(() => get<{ items: { id: number; name: string; contact: string }[] }>("/api/procurement/vendors"), []);
  const t = useLoad(() => get<{ items: Tnd[] }>("/api/procurement/tenders"), []);
  const o = useLoad(() => get<{ items: { id: number; po_no: string; title: string; vendor: string; amount: number; status: string; paid_on: string | null; invoice_no: string | null; paid_ref: string | null }[] }>("/api/procurement/orders"), []);
  const [note, setNote] = useState<Record<number, string>>({});
  const [inv, setInv] = useState<Record<number, { no: string; amount: string; ref: string }>>({});
  const { busy, run } = useDo();
  const [budget, setBudget] = useState({ department: "", year: "", amount: "" });
  const [vend, setVend] = useState({ name: "", contact: "", gstin: "" });
  const [ten, setTen] = useState({ title: "", department: "", estimate: "", closes_on: plusDays(14) });
  const [q, setQ] = useState<Record<number, { vendor_id: string; amount: string }>>({});
  const [why, setWhy] = useState<Record<number, string>>({});
  const reload = () => { b.refresh(); v.refresh(); t.refresh(); o.refresh(); };
  return (
    <div className="screen">
      <TopBar title="Vendors, tenders and budgets" back="/section/stores" />
      <Err d={b} />
      <h3>Department budgets</h3>
      {b.data?.items.map((p) => <div key={p.code} className="card row row--between"><span><strong>{p.department}</strong><span className="caption" style={{ display: "block" }}>{p.year} · budget Rs {p.budget} · spent Rs {p.spent}</span></span><strong>Rs {p.left} left</strong></div>)}
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/procurement/budgets", { department: budget.department, year: budget.year || b.data?.items[0]?.year, amount: Number(budget.amount) }), "Budget set")) reload(); }}>
        <h3>Set a budget (accounts and principals)</h3>
        <select className="input" value={budget.department} onChange={(e) => setBudget({ ...budget, department: e.target.value })} required aria-label="Department"><option value="">Department</option>{b.data?.items.map((p) => <option key={p.code} value={p.code}>{p.department}</option>)}</select>
        <input className="input" placeholder={`Year, e.g. ${b.data?.items[0]?.year ?? "2026-27"}`} value={budget.year} onChange={(e) => setBudget({ ...budget, year: e.target.value })} />
        <input className="input" type="number" min={0} placeholder="Amount (Rs)" value={budget.amount} onChange={(e) => setBudget({ ...budget, amount: e.target.value })} required />
        <button className="btn" disabled={busy}>Set</button>
      </form>
      <h3>Tenders</h3>
      {t.data?.items.map((x) => (
        <div key={x.id} className="card stack">
          <strong>{x.title} · {x.department} · est. Rs {x.estimate} · {x.status}</strong>
          {x.quotes.map((y) => (
            <div key={y.id} className="row row--between"><span>{y.vendor}: Rs {y.amount}</span>
              {x.status === "open" && <button className="btn btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/procurement/tenders/${x.id}/award`, { quote_id: y.id, note: why[x.id] ?? "" }), "Awarded")) reload(); }}>Award</button>}</div>
          ))}
          {x.status === "open" && (
            <>
              <select className="input" value={q[x.id]?.vendor_id ?? ""} onChange={(e) => setQ({ ...q, [x.id]: { vendor_id: e.target.value, amount: q[x.id]?.amount ?? "" } })} aria-label="Vendor"><option value="">Vendor</option>{v.data?.items.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</select>
              <input className="input" type="number" placeholder="Quoted amount (Rs)" value={q[x.id]?.amount ?? ""} onChange={(e) => setQ({ ...q, [x.id]: { vendor_id: q[x.id]?.vendor_id ?? "", amount: e.target.value } })} />
              <button className="btn btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/procurement/tenders/${x.id}/quotes`, { vendor_id: Number(q[x.id]?.vendor_id), amount: Number(q[x.id]?.amount) }), "Quote added")) reload(); }}>Add quote</button>
              <input className="input" placeholder="Why (needed if you award a dearer quote)" value={why[x.id] ?? ""} onChange={(e) => setWhy({ ...why, [x.id]: e.target.value })} />
              <button className="btn btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/procurement/tenders/${x.id}/cancel`), "Cancelled")) reload(); }}>Cancel tender</button>
            </>
          )}
        </div>
      ))}
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/procurement/tenders", { ...ten, estimate: Number(ten.estimate) }), "Tender opened")) reload(); }}>
        <h3>Open a tender</h3>
        <input className="input" placeholder="What is being bought" value={ten.title} onChange={(e) => setTen({ ...ten, title: e.target.value })} required />
        <select className="input" value={ten.department} onChange={(e) => setTen({ ...ten, department: e.target.value })} required aria-label="Department"><option value="">Department</option>{b.data?.items.map((p) => <option key={p.code} value={p.code}>{p.department}</option>)}</select>
        <input className="input" type="number" min={1} placeholder="Estimate (Rs)" value={ten.estimate} onChange={(e) => setTen({ ...ten, estimate: e.target.value })} required />
        <input className="input" type="date" min={todayIso()} value={ten.closes_on} onChange={(e) => setTen({ ...ten, closes_on: e.target.value })} />
        <button className="btn btn--cta" disabled={busy}>Open</button>
      </form>
      <h3>Purchase orders</h3>
      {o.data?.items.length === 0 && <Empty text="No orders yet. Awarding a tender makes one." />}
      {o.data?.items.map((x) => (
        <div key={x.id} className="card stack">
          <strong>{x.po_no} · {x.title} · {x.vendor} · Rs {x.amount} · {x.status}</strong>
          {x.status === "ordered" && (
            <>
              <input className="input" placeholder="What arrived, and its condition" value={note[x.id] ?? ""} onChange={(e) => setNote({ ...note, [x.id]: e.target.value })} />
              <button className="btn btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/procurement/orders/${x.id}/receive`, { note: note[x.id] ?? "" }), "Marked received")) reload(); }}>Mark received</button>
              <button className="btn btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/procurement/orders/${x.id}/cancel`), "Order cancelled")) reload(); }}>Cancel order</button>
            </>
          )}
          {x.status === "received" && (
            <>
              <input className="input" placeholder="Invoice number" value={inv[x.id]?.no ?? ""} onChange={(e) => setInv({ ...inv, [x.id]: { no: e.target.value, amount: inv[x.id]?.amount ?? "", ref: inv[x.id]?.ref ?? "" } })} />
              <input className="input" type="number" placeholder="Invoice amount (must match)" value={inv[x.id]?.amount ?? ""} onChange={(e) => setInv({ ...inv, [x.id]: { no: inv[x.id]?.no ?? "", amount: e.target.value, ref: inv[x.id]?.ref ?? "" } })} />
              <input className="input" placeholder="Payment reference" value={inv[x.id]?.ref ?? ""} onChange={(e) => setInv({ ...inv, [x.id]: { no: inv[x.id]?.no ?? "", amount: inv[x.id]?.amount ?? "", ref: e.target.value } })} />
              <button className="btn btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/procurement/orders/${x.id}/pay`, { invoice_no: inv[x.id]?.no ?? "", invoice_amount: Number(inv[x.id]?.amount), reference: inv[x.id]?.ref ?? "" }), "Paid")) reload(); }}>Pay</button>
            </>
          )}
          {x.status === "paid" && <span className="caption">Paid {x.paid_on} · invoice {x.invoice_no} · ref {x.paid_ref}</span>}
        </div>
      ))}
      <h3>Vendors</h3>
      {v.data?.items.map((o) => <div key={o.id} className="card">{o.name} · {o.contact}</div>)}
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/procurement/vendors", { ...vend, gstin: vend.gstin || null }), "Vendor added")) { setVend({ name: "", contact: "", gstin: "" }); reload(); } }}>
        <h3>Add a vendor</h3>
        <input className="input" placeholder="Name" value={vend.name} onChange={(e) => setVend({ ...vend, name: e.target.value })} required />
        <input className="input" placeholder="Contact" value={vend.contact} onChange={(e) => setVend({ ...vend, contact: e.target.value })} required />
        <input className="input" placeholder="GSTIN (optional)" maxLength={15} value={vend.gstin} onChange={(e) => setVend({ ...vend, gstin: e.target.value })} />
        <button className="btn" disabled={busy}>Add</button>
      </form>
    </div>
  );
}

// ================================================================= colleges (university view)

export function Colleges() {
  const d = useLoad(() => get<{ items: { code: string; name: string; city: string | null; students: number; active_students: number; open_requests: number; listed: boolean }[] }>("/api/university/colleges"), []);
  return (
    <div className="screen">
      <TopBar title="Colleges" back="/section/admin_tech" />
      <p className="caption">Counts only, read from the college code in each registration number.</p>
      <Err d={d} />
      {d.data?.items.map((c) => (
        <div key={c.code} className="card row row--between">
          <span><strong>{c.name}</strong><span className="caption" style={{ display: "block" }}>{c.code}{c.city ? ` · ${c.city}` : ""}{c.listed ? "" : " · check this code"}</span></span>
          <span className="caption">{c.active_students}/{c.students} students · {c.open_requests} open</span>
        </div>
      ))}
    </div>
  );
}

// ================================================================= staff leaving

export function OffboardDesk() {
  type Rep = { staff: string; code: string; status: string; open_requests: number; open_service_requests: number; classes_taught: number; projects_guided: number; future_lab_slots: number; roles: string[] };
  const [code, setCode] = useState("");
  const [heir, setHeir] = useState("");
  const [rep, setRep] = useState<Rep | null>(null);
  const [out, setOut] = useState<{ moved: Record<string, number>; needs_a_person: Record<string, number> } | null>(null);
  const { busy, run } = useDo();
  return (
    <div className="screen">
      <TopBar title="Staff leaving" back="/section/hr" />
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); setOut(null); const r = await run(() => get<Rep>(`/api/hr/offboard/${encodeURIComponent(code)}`)); if (r) setRep(r as Rep); }}>
        <input className="input" placeholder="Staff code of the person leaving" value={code} onChange={(e) => setCode(e.target.value)} required />
        <button className="btn" disabled={busy}>See what needs handing over</button>
      </form>
      {rep && (
        <div className="card stack">
          <strong>{rep.staff} · {rep.status} · {rep.roles.join(", ")}</strong>
          <span>Open items to move: {rep.open_requests + rep.open_service_requests}</span>
          <span className="caption">Needs a person to decide: {rep.classes_taught} classes, {rep.projects_guided} projects, {rep.future_lab_slots} lab slots</span>
          <input className="input" placeholder="Staff code of who takes over" value={heir} onChange={(e) => setHeir(e.target.value)} />
          <button className="btn btn--cta" disabled={busy || !heir} onClick={async () => { const r = await run(() => post<{ moved: Record<string, number>; needs_a_person: Record<string, number> }>(`/api/hr/offboard/${encodeURIComponent(code)}`, { handover_to: heir }), "Done: signed out and handed over"); if (r) setOut(r as { moved: Record<string, number>; needs_a_person: Record<string, number> }); }}>Close the account and hand over</button>
        </div>
      )}
      {out && (
        <div className="card">
          <p>Moved to the new person: {Object.entries(out.moved).map(([k, v]) => `${v} ${k.replace(/_/g, " ")}`).join(", ") || "nothing"}.</p>
          <p>Still for a person to reassign: {Object.entries(out.needs_a_person).map(([k, v]) => `${v} ${k.replace(/_/g, " ")}`).join(", ") || "nothing"}.</p>
        </div>
      )}
    </div>
  );
}
