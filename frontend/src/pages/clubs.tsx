import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ApiError, fileUrl, get, post } from "../lib/api";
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

type Q = { id: string; label: string; type: string; required: boolean; options?: string[] };
type Post = { id: number; club_id: number; club: string; kind: string; title: string; body: string; event_at: string | null; deadline: string | null; capacity: number | null; signups: number; status: string; open: boolean; form: { id: number; questions: Q[] } | null; my_signup: { status: string; answers: Record<string, unknown>; note: string | null } | null; leader: boolean };
type Club = { id: number; name: string; category: string; description: string; members: number; followers: number; following: boolean; leader: boolean; leaders: { registration_no: string; name: string }[] };

const KIND: Record<string, string> = { announcement: "Announcement", opening: "Openings", audition: "Audition", event: "Event" };

function SignupForm({ post: p, onDone }: { post: Post; onDone: () => void }) {
  const { busy, run } = useDo();
  const [ans, setAns] = useState<Record<string, unknown>>(p.my_signup?.answers ?? {});
  const set = (k: string, v: unknown) => setAns({ ...ans, [k]: v });
  if (!p.form) return null;
  return (
    <form className="stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post(`/api/clubs/posts/${p.id}/signup`, { answers: ans }), "You are signed up.")) onDone(); }}>
      {p.form.questions.map((q) => (
        <label key={q.id} className="stack">
          <span>{q.label}{q.required ? " *" : ""}</span>
          {q.type === "text" && <input className="input" maxLength={300} value={String(ans[q.id] ?? "")} onChange={(e) => set(q.id, e.target.value)} />}
          {q.type === "long_text" && <textarea className="input" rows={3} maxLength={2000} value={String(ans[q.id] ?? "")} onChange={(e) => set(q.id, e.target.value)} />}
          {q.type === "number" && <input className="input" type="number" value={String(ans[q.id] ?? "")} onChange={(e) => set(q.id, e.target.value)} />}
          {q.type === "yes_no" && (
            <span className="seg">
              {["yes", "no"].map((v) => <button type="button" key={v} aria-pressed={ans[q.id] === v || ans[q.id] === (v === "yes")} onClick={() => set(q.id, v)}>{v === "yes" ? "Yes" : "No"}</button>)}
            </span>
          )}
          {q.type === "choice" && (
            <select className="input" value={String(ans[q.id] ?? "")} onChange={(e) => set(q.id, e.target.value)}>
              <option value="">Choose</option>
              {q.options?.map((o) => <option key={o}>{o}</option>)}
            </select>
          )}
          {q.type === "multi" && (
            <span className="stack">
              {q.options?.map((o) => {
                const cur = (ans[q.id] as string[] | undefined) ?? [];
                return (
                  <label key={o} className="row">
                    <input type="checkbox" checked={cur.includes(o)} onChange={() => set(q.id, cur.includes(o) ? cur.filter((x) => x !== o) : [...cur, o])} /> {o}
                  </label>
                );
              })}
            </span>
          )}
        </label>
      ))}
      <button className="btn btn--primary" disabled={busy}>{p.my_signup ? "Update my sign-up" : "Sign up"}</button>
    </form>
  );
}

function PostCard({ p, refresh }: { p: Post; refresh: () => void }) {
  const [open, setOpen] = useState(false);
  const { busy, run } = useDo();
  const mine = p.my_signup;
  return (
    <div className="card stack">
      <div className="row row--between"><Chip status={KIND[p.kind] ?? p.kind} /><span className="caption">{p.club}</span></div>
      <h3>{p.title}</h3>
      <p style={{ whiteSpace: "pre-wrap" }}>{p.body}</p>
      {p.event_at && <p className="caption">When: {fmt(p.event_at)}</p>}
      {p.deadline && <p className="caption">Sign up by: {fmt(p.deadline)}</p>}
      {p.capacity && <p className="caption">{p.signups} of {p.capacity} places taken</p>}
      {mine && <p>Your sign-up: <strong>{mine.status}</strong>{mine.note ? ` · ${mine.note}` : ""}</p>}
      {p.open && !mine?.status.match(/selected|rejected/) && (
        open ? <SignupForm post={p} onDone={() => { setOpen(false); refresh(); }} /> : <button className="btn btn--primary" onClick={() => setOpen(true)}>{mine && mine.status !== "withdrawn" ? "Edit my answers" : "Sign up"}</button>
      )}
      {!p.open && p.form && !mine && <p className="caption">Sign-ups are closed.</p>}
      {mine && !["withdrawn", "selected", "rejected"].includes(mine.status) && (
        <button className="btn btn--sm" disabled={busy} onClick={async () => { if (await run(() => post(`/api/clubs/posts/${p.id}/withdraw`), "Withdrawn.")) refresh(); }}>Withdraw</button>
      )}
      {p.leader && <Link className="btn btn--sm" to={`/clubs/post/${p.id}`}>See sign-ups ({p.signups})</Link>}
    </div>
  );
}

export function Clubs() {
  const feed = useLoad(() => get<Post[]>("/api/clubs/feed"), []);
  const clubs = useLoad(() => get<Club[]>("/api/clubs"), []);
  const { run } = useDo();
  const [tab, setTab] = useState<"feed" | "clubs">("feed");
  const led = clubs.data?.filter((c) => c.leader) ?? [];
  return (
    <div className="screen">
      <TopBar title="Clubs" back="/more" />
      <div className="seg" role="group" aria-label="View">
        <button type="button" aria-pressed={tab === "feed"} onClick={() => setTab("feed")}>Notices and openings</button>
        <button type="button" aria-pressed={tab === "clubs"} onClick={() => setTab("clubs")}>All clubs</button>
      </div>
      {led.length > 0 && (
        <div className="card stack tint tint--mint">
          <strong>You lead</strong>
          {led.map((c) => <Link key={c.id} className="btn btn--sm" to={`/clubs/${c.id}/manage`}>{c.name}: post and manage sign-ups</Link>)}
        </div>
      )}
      {tab === "feed" && (
        <>
          {feed.error ? <ErrorBox error={feed.error} retry={feed.refresh} /> : null}
          {feed.loading && !feed.data && <Loading />}
          {feed.data?.length === 0 && <Empty text="Nothing posted yet. Follow clubs to hear about openings and auditions." />}
          {feed.data?.map((p) => <PostCard key={p.id} p={p} refresh={() => { feed.refresh(); }} />)}
        </>
      )}
      {tab === "clubs" && (
        <>
          {clubs.data?.map((c) => (
            <div key={c.id} className="card stack">
              <div className="row row--between"><strong>{c.name}</strong><span className="caption">{c.category}</span></div>
              <p>{c.description}</p>
              <p className="caption">{c.members} members · {c.followers} following{c.leaders.length ? ` · led by ${c.leaders.map((l) => l.name).join(", ")}` : ""}</p>
              <button className="btn btn--sm" onClick={async () => { await run(() => post(`/api/clubs/${c.id}/follow`, { on: !c.following }), c.following ? "Unfollowed." : "You will hear about new posts."); clubs.refresh(); }}>{c.following ? "Following" : "Follow"}</button>
            </div>
          ))}
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- leader console

const QTYPES: [string, string][] = [["text", "Short answer"], ["long_text", "Paragraph"], ["number", "Number"], ["yes_no", "Yes / No"], ["choice", "Pick one"], ["multi", "Pick several"]];
type Form = { id: number; name: string; version: number; questions: Q[] };

export function ClubManage() {
  const { id } = useParams();
  const forms = useLoad(() => get<Form[]>(`/api/clubs/${id}/forms`), [id]);
  const feed = useLoad(() => get<Post[]>(`/api/clubs/feed?club_id=${id}`), [id]);
  const { busy, run } = useDo();
  const [formId, setFormId] = useState<number | null>(null);
  const [fname, setFname] = useState("Join form");
  const [qs, setQs] = useState<Q[]>([{ id: "q1", label: "Why do you want to join?", type: "long_text", required: true }]);
  const [p, setP] = useState({ kind: "opening", title: "", body: "", event_at: "", deadline: "", capacity: "", form_id: 0 });

  const upd = (i: number, patch: Partial<Q>) => setQs(qs.map((q, j) => (j === i ? { ...q, ...patch } : q)));
  const load = (f: Form) => { setFormId(f.id); setFname(f.name); setQs(f.questions); };
  const needsForm = p.kind === "opening" || p.kind === "audition";
  return (
    <div className="screen">
      <TopBar title="Club console" back="/clubs" />
      <div className="card stack">
        <h3>Sign-up form</h3>
        <p className="caption">Build the questions students answer. Saving a changed form never alters answers already given.</p>
        {forms.data && forms.data.length > 0 && (
          <div className="row">
            {forms.data.map((f) => <button key={f.id} className="btn btn--sm" onClick={() => load(f)}>{f.name} (v{f.version})</button>)}
            <button className="btn btn--sm" onClick={() => { setFormId(null); setFname("New form"); setQs([{ id: "q1", label: "", type: "text", required: true }]); }}>+ New</button>
          </div>
        )}
        <input className="input" value={fname} onChange={(e) => setFname(e.target.value)} aria-label="Form name" />
        {qs.map((q, i) => (
          <div key={i} className="card stack">
            <div className="row">
              <input className="input" placeholder={`Question ${i + 1}`} value={q.label} onChange={(e) => upd(i, { label: e.target.value })} />
              <select className="input" value={q.type} onChange={(e) => upd(i, { type: e.target.value })}>
                {QTYPES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            </div>
            {(q.type === "choice" || q.type === "multi") && (
              <input className="input" placeholder="Options, separated by commas" value={(q.options ?? []).join(", ")} onChange={(e) => upd(i, { options: e.target.value.split(",").map((s) => s.trimStart()) })} onBlur={(e) => upd(i, { options: e.target.value.split(",").map((s) => s.trim()).filter(Boolean) })} />
            )}
            <div className="row row--between">
              <label className="row"><input type="checkbox" checked={q.required} onChange={(e) => upd(i, { required: e.target.checked })} /> Required</label>
              <span className="row">
                <button className="btn btn--sm" disabled={i === 0} onClick={() => { const n = [...qs]; [n[i - 1], n[i]] = [n[i], n[i - 1]]; setQs(n); }}>Up</button>
                <button className="btn btn--sm" disabled={qs.length === 1} onClick={() => setQs(qs.filter((_, j) => j !== i))}>Remove</button>
              </span>
            </div>
          </div>
        ))}
        <div className="row">
          <button className="btn" disabled={qs.length >= 20} onClick={() => setQs([...qs, { id: `q${Date.now() % 100000}`, label: "", type: "text", required: false }])}>Add a question</button>
          <button className="btn btn--primary" disabled={busy} onClick={async () => { const r = await run(() => post<{ id: number }>(`/api/clubs/${id}/forms`, { id: formId, name: fname, questions: qs }), "Form saved."); if (r) { setFormId(r.id); forms.refresh(); } }}>Save form</button>
        </div>
      </div>

      <form className="card stack" onSubmit={async (e) => {
        e.preventDefault();
        const r = await run(() => post(`/api/clubs/${id}/posts`, { kind: p.kind, title: p.title, body: p.body, event_at: p.event_at ? new Date(p.event_at).toISOString() : null, deadline: p.deadline ? new Date(p.deadline).toISOString() : null, capacity: p.capacity ? Number(p.capacity) : null, form_id: p.form_id || null }), "Posted. Followers have been told.");
        if (r) { setP({ ...p, title: "", body: "" }); feed.refresh(); }
      }}>
        <h3>Post something</h3>
        <div className="seg" role="group" aria-label="Kind of post">
          {Object.entries(KIND).map(([k, l]) => <button type="button" key={k} aria-pressed={p.kind === k} onClick={() => setP({ ...p, kind: k })}>{l}</button>)}
        </div>
        <input className="input" required minLength={4} placeholder="Title" value={p.title} onChange={(e) => setP({ ...p, title: e.target.value })} />
        <textarea className="input" required minLength={5} rows={4} placeholder="Details: what, where, who can join" value={p.body} onChange={(e) => setP({ ...p, body: e.target.value })} />
        <label className="stack"><span className="caption">{p.kind === "audition" ? "Audition date and time (required)" : "Event date and time (optional)"}</span><input className="input" type="datetime-local" required={p.kind === "audition"} value={p.event_at} onChange={(e) => setP({ ...p, event_at: e.target.value })} /></label>
        {(needsForm || p.kind === "event") && (
          <>
            <label className="stack"><span className="caption">Sign up by</span><input className="input" type="datetime-local" value={p.deadline} onChange={(e) => setP({ ...p, deadline: e.target.value })} /></label>
            <input className="input" type="number" min={1} placeholder="Places (leave empty for no limit)" value={p.capacity} onChange={(e) => setP({ ...p, capacity: e.target.value })} />
            <select className="input" required={needsForm} value={p.form_id} onChange={(e) => setP({ ...p, form_id: Number(e.target.value) })}>
              <option value={0}>{needsForm ? "Choose the sign-up form" : "No sign-up form"}</option>
              {forms.data?.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
            </select>
          </>
        )}
        <button className="btn btn--primary" disabled={busy}>Post</button>
      </form>

      <h3>Your posts</h3>
      {feed.data?.length === 0 && <Empty text="Nothing posted yet." />}
      {feed.data?.map((x) => (
        <div key={x.id} className="card row row--between">
          <span><strong>{x.title}</strong><span className="caption" style={{ display: "block" }}>{KIND[x.kind]} · {x.signups} sign-ups · {x.status}</span></span>
          <span className="row">
            <Link className="btn btn--sm" to={`/clubs/post/${x.id}`}>Sign-ups</Link>
            {x.status === "published" && <button className="btn btn--sm" onClick={async () => { await run(() => post(`/api/clubs/posts/${x.id}/close`, { withdraw: false }), "Closed."); feed.refresh(); }}>Close</button>}
            <button className="btn btn--sm" onClick={async () => { await run(() => post(`/api/clubs/posts/${x.id}/close`, { withdraw: true }), "Withdrawn."); feed.refresh(); }}>Withdraw</button>
          </span>
        </div>
      ))}
    </div>
  );
}

type Signups = { post: { id: number; title: string; kind: string }; questions: Q[]; items: { id: number; registration_no: string; name: string; branch: string; status: string; note: string | null; answers: Record<string, unknown>; snapshot: Q[] }[] };

export function PostSignups() {
  const { id } = useParams();
  const d = useLoad(() => get<Signups>(`/api/clubs/posts/${id}/signups`), [id]);
  const { busy, run } = useDo();
  const toast = useToast();
  async function decide(sid: number, status: string) {
    const note = status === "rejected" ? "" : undefined;
    if (await run(() => post(`/api/clubs/signups/${sid}/decide`, { status, note }), `Marked ${status}.`)) d.refresh();
  }
  async function csv() {
    try {
      const url = await fileUrl(`/api/clubs/posts/${id}/signups.csv`);
      const a = document.createElement("a");
      a.href = url;
      a.download = `signups-${id}.csv`;
      a.click();
    } catch (e) {
      toast(msg(e), true);
    }
  }
  return (
    <div className="screen">
      <TopBar title={d.data ? d.data.post.title : "Sign-ups"} back="/clubs" />
      {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
      {d.loading && !d.data && <Loading />}
      {d.data && (
        <>
          <div className="row row--between"><span className="caption">{d.data.items.length} sign-ups</span><button className="btn btn--sm" onClick={csv}>Download CSV</button></div>
          {d.data.items.length === 0 && <Empty text="No sign-ups yet." />}
          {d.data.items.map((s) => (
            <div key={s.id} className="card stack">
              <div className="row row--between"><strong>{s.name}</strong><Chip status={s.status} /></div>
              <p className="caption">{s.registration_no} · {s.branch}</p>
              {s.snapshot.map((q) => <p key={q.id}><span className="caption">{q.label}</span><br />{Array.isArray(s.answers[q.id]) ? (s.answers[q.id] as string[]).join(", ") : String(s.answers[q.id] ?? "-")}</p>)}
              <div className="row">
                {["shortlisted", "selected", "rejected"].map((st) => <button key={st} className="btn btn--sm" disabled={busy || s.status === st} onClick={() => decide(s.id, st)}>{st[0].toUpperCase() + st.slice(1)}</button>)}
              </div>
            </div>
          ))}
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------- admin: clubs and leaders

export function AdminClubs() {
  const { me } = useAuth();
  const d = useLoad(() => get<Club[]>("/api/clubs"), []);
  const { busy, run } = useDo();
  const [n, setN] = useState({ name: "", category: "general", description: "" });
  const [reg, setReg] = useState<Record<number, string>>({});
  if (!me) return null;
  return (
    <div className="screen">
      <TopBar title="Clubs and leaders" back="/more" />
      <form className="card stack" onSubmit={async (e) => { e.preventDefault(); if (await run(() => post("/api/clubs", n), "Club created.")) { setN({ name: "", category: "general", description: "" }); d.refresh(); } }}>
        <h3>New club</h3>
        <input className="input" required minLength={3} placeholder="Club name" value={n.name} onChange={(e) => setN({ ...n, name: e.target.value })} />
        <select className="input" value={n.category} onChange={(e) => setN({ ...n, category: e.target.value })}>
          {["general", "technical", "cultural", "sports", "service", "literary"].map((c) => <option key={c}>{c}</option>)}
        </select>
        <textarea className="input" rows={2} placeholder="What the club does" value={n.description} onChange={(e) => setN({ ...n, description: e.target.value })} />
        <button className="btn btn--primary" disabled={busy}>Create</button>
      </form>
      {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
      {d.data?.map((c) => (
        <div key={c.id} className="card stack">
          <strong>{c.name}</strong>
          <p className="caption">Leaders: they can post notices, openings and auditions and see sign-ups for this club only.</p>
          {c.leaders.length === 0 && <p className="caption">No leaders yet.</p>}
          {c.leaders.map((l) => (
            <div key={l.registration_no} className="row row--between">
              <span>{l.name} <span className="caption">{l.registration_no}</span></span>
              <button className="btn btn--sm" disabled={busy} onClick={async () => { await run(() => post(`/api/clubs/${c.id}/leaders`, { registration_no: l.registration_no, on: false }), "Removed."); d.refresh(); }}>Remove</button>
            </div>
          ))}
          <div className="row">
            <input className="input" inputMode="numeric" placeholder="Student registration number" value={reg[c.id] ?? ""} onChange={(e) => setReg({ ...reg, [c.id]: e.target.value })} />
            <button className="btn btn--primary" disabled={busy || !(reg[c.id] ?? "").trim()} onClick={async () => { if (await run(() => post(`/api/clubs/${c.id}/leaders`, { registration_no: reg[c.id].trim(), on: true }), "Leader appointed. They have been told.")) { setReg({ ...reg, [c.id]: "" }); d.refresh(); } }}>Make leader</button>
          </div>
        </div>
      ))}
    </div>
  );
}
