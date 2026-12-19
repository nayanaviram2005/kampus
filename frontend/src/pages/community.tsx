import { askText } from "../ui/ask";
import { useState, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ApiError, get, post } from "../lib/api";
import { useAuth } from "../lib/auth";
import { Chip, Empty, ErrorBox, fmt, Icon, Loading, TopBar, useLoad, useToast } from "../ui/ui";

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

type Post = {
  id: number; title: string; body: string; category: string; scope: string; status: string; votes: number;
  threshold: number; anonymous: boolean; author: string | null; mine: boolean; voted: boolean; comments: number;
  created_at: string; reply_due_at: string | null; official_reply: string | null; replied_at: string | null;
  hidden_reason: string | null; merged_into_id: number | null;
  comment_list?: { id: number; body: string; author: string | null; staff: boolean; anonymous: boolean; hidden: boolean; at: string }[];
};

const SCOPES = [
  ["", "Everyone I can see"],
  ["college", "Whole college"],
  ["hostel", "My hostel"],
  ["branch", "My branch"],
  ["year", "My year"],
];
const label = (s: string) => s.replace(/_/g, " ");

function VoteButton({ p, onDone }: { p: Post; onDone: () => void }) {
  const { busy, run } = useDo();
  const { me } = useAuth();
  if (me?.kind !== "student") return <span className="chip">{p.votes}</span>;
  return (
    <button
      className={`btn btn--sm${p.voted ? " btn--primary" : ""}`}
      disabled={busy || p.mine || ["hidden", "merged"].includes(p.status)}
      aria-pressed={p.voted}
      aria-label={`${p.voted ? "Remove your vote" : "Vote"}, ${p.votes} votes`}
      onClick={async () => {
        await run(() => post(`/api/forum/${p.id}/vote`, {}));
        onDone();
      }}
    >
      ▲ {p.votes}
    </button>
  );
}

export function Forum({ staff = false }: { staff?: boolean }) {
  const [scope, setScope] = useState("");
  const [sort, setSort] = useState("top");
  const [status, setStatus] = useState(staff ? "escalated" : "");
  const d = useLoad(() => get<{ items: Post[] }>(`/api/forum?sort=${sort}&scope=${scope}&status=${status}`), [scope, sort, status]);
  const { me } = useAuth();
  return (
    <div className="screen">
      <TopBar title={staff ? "Forum" : "Student forum"} />
      <div className="row" style={{ flexWrap: "wrap" }}>
        {!staff && (
          <select className="input" style={{ maxWidth: 190 }} value={scope} onChange={(e) => setScope(e.target.value)} aria-label="Group">
            {SCOPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        )}
        <select className="input" style={{ maxWidth: 150 }} value={sort} onChange={(e) => setSort(e.target.value)} aria-label="Sort">
          <option value="top">Most votes</option>
          <option value="new">Newest</option>
        </select>
        <select className="input" style={{ maxWidth: 150 }} value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Status">
          <option value="">Any status</option>
          <option value="open">Open</option>
          <option value="escalated">Needs a reply</option>
          <option value="answered">Answered</option>
          <option value="resolved">Resolved</option>
          {staff && <option value="hidden">Hidden</option>}
        </select>
        {me?.kind === "student" && <Link className="btn btn--cta btn--sm" to="/forum/new">New post</Link>}
      </div>
      {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
      {d.loading && !d.data && <Loading />}
      {d.data?.items.length === 0 && <Empty text="Nothing here yet" />}
      <div className="list">
        {d.data?.items.map((p) => (
          <div key={p.id} className="item">
            <VoteButton p={p} onDone={d.refresh} />
            <Link to={`${staff ? "/staff/forum" : "/forum"}/${p.id}`} className="meta" style={{ flex: 1 }}>
              <strong>{p.title}</strong>
              <span className="caption">
                {label(p.scope)} · {label(p.category)} · {p.comments} comments · {fmt(p.created_at)}
              </span>
              {p.status === "open" && <span className="caption">{Math.max(0, p.threshold - p.votes)} more votes and the college must reply</span>}
            </Link>
            <Chip status={p.status} />
          </div>
        ))}
      </div>
    </div>
  );
}

export function ForumNew() {
  const nav = useNavigate();
  const { busy, run } = useDo();
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [scope, setScope] = useState("college");
  const [category, setCategory] = useState("general");
  const [anon, setAnon] = useState(false);
  const [key] = useState(() => crypto.randomUUID());
  const sim = useLoad(
    () => (title.trim().length >= 8 ? get<{ items: { id: number; title: string; votes: number; status: string }[] }>(`/api/forum/similar?title=${encodeURIComponent(title)}`) : Promise.resolve({ items: [] })),
    [title.length >= 8 ? title.trim().toLowerCase().split(/\s+/).slice(0, 6).join(" ") : ""],
  );
  async function submit(e: FormEvent) {
    e.preventDefault();
    const r = await run(() => post<{ id: number }>("/api/forum", { title, body, scope, category, anonymous: anon }, key));
    if (r) nav(`/forum/${r.id}`, { replace: true });
  }
  return (
    <div className="screen">
      <TopBar title="New post" back="/forum" />
      <form className="stack stack--lg" onSubmit={submit}>
        <label className="field">
          <span>Title</span>
          <input className="input" required minLength={8} maxLength={140} value={title} onChange={(e) => setTitle(e.target.value)} />
        </label>
        {sim.data && sim.data.items.length > 0 && (
          <div className="notice">
            <strong>Already raised?</strong> Vote there instead of starting a new one:
            {sim.data.items.map((s) => (
              <p key={s.id}><Link to={`/forum/${s.id}`}>{s.title}</Link> <span className="caption">({s.votes} votes)</span></p>
            ))}
          </div>
        )}
        <label className="field">
          <span>What is the problem?</span>
          <textarea className="input" required minLength={15} maxLength={2000} value={body} onChange={(e) => setBody(e.target.value)} />
        </label>
        <div className="row">
          <label className="field" style={{ flex: 1 }}>
            <span>Who is affected</span>
            <select className="input" value={scope} onChange={(e) => setScope(e.target.value)}>
              {SCOPES.slice(1).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </label>
          <label className="field" style={{ flex: 1 }}>
            <span>Topic</span>
            <select className="input" value={category} onChange={(e) => setCategory(e.target.value)}>
              {["general", "hostel", "mess", "academics", "transport", "facilities", "fees", "safety"].map((c) => <option key={c}>{c}</option>)}
            </select>
          </label>
        </div>
        <label className="row">
          <input type="checkbox" checked={anon} onChange={(e) => setAnon(e.target.checked)} />
          <span>Hide my name from other students <span className="caption">(the administration can still see it, to keep the forum safe)</span></span>
        </label>
        <p className="caption">Harassment, ragging or anything about a person? Do not post it here. <Link to="/report">Report it privately</Link>.</p>
        <button className="btn btn--cta btn--block" disabled={busy}>Post</button>
      </form>
    </div>
  );
}

export function ForumPost({ staff = false }: { staff?: boolean }) {
  const { id = "" } = useParams();
  const d = useLoad(() => get<Post>(`/api/forum/${id}`), [id]);
  const { me } = useAuth();
  const { busy, run } = useDo();
  const [text, setText] = useState("");
  const [anon, setAnon] = useState(false);
  const p = d.data;
  const mod = !!me?.roles.some((r) => ["admin", "super_admin"].includes(r));
  const responder = !!me?.roles.some((r) => ["admin", "super_admin", "principal", "warden", "hod"].includes(r));

  async function send(e: FormEvent) {
    e.preventDefault();
    if (await run(() => post(`/api/forum/${id}/comments`, { body: text, anonymous: anon }))) {
      setText("");
      d.refresh();
    }
  }
  async function official() {
    const t = await askText("Official reply (visible to everyone in this group)");
    if (!t) return;
    await run(() => post(`/api/forum/${id}/reply`, { text: t }), "Reply sent");
    d.refresh();
  }
  async function moderate(action: string, extra: Record<string, unknown> = {}) {
    const reason = await askText("Reason (the author sees it)") || "";
    if (!reason) return;
    await run(() => post(`/api/forum/${id}/moderate`, { action, reason, ...extra }), "Done");
    d.refresh();
  }
  async function report(commentId?: number) {
    const reason = await askText("What is wrong with this?");
    if (!reason) return;
    await run(() => post(`/api/forum/${id}/report`, { reason, comment_id: commentId ?? null }), "Reported to the moderators");
  }
  return (
    <div className="screen">
      <TopBar title="Forum" back={staff ? "/staff/forum" : "/forum"} />
      {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
      {d.loading && !p && <Loading />}
      {p && (
        <>
          <div className="card stack">
            <div className="row row--between">
              <h2>{p.title}</h2>
              <Chip status={p.status} />
            </div>
            <p className="caption">
              {label(p.scope)} · {label(p.category)} · {p.anonymous ? (p.author ? `${p.author} (hidden from students)` : "Anonymous") : p.author} · {fmt(p.created_at)}
            </p>
            <p style={{ whiteSpace: "pre-wrap" }}>{p.body}</p>
            <div className="row">
              <VoteButton p={p} onDone={d.refresh} />
              <span className="caption">{p.votes} of {p.threshold} votes needed for a college reply</span>
            </div>
            {p.status === "escalated" && p.reply_due_at && <p className="notice">The college has until {fmt(p.reply_due_at)} to reply.</p>}
            {p.hidden_reason && <p className="notice">Hidden: {p.hidden_reason}</p>}
          </div>
          {p.official_reply && (
            <div className="card stack tint tint--mint">
              <strong>Reply from the college · {fmt(p.replied_at)}</strong>
              <p style={{ whiteSpace: "pre-wrap" }}>{p.official_reply}</p>
            </div>
          )}
          <div className="row" style={{ flexWrap: "wrap" }}>
            {responder && <button className="btn btn--primary btn--sm" onClick={official}>Official reply</button>}
            {mod && p.status !== "hidden" && <button className="btn btn--danger btn--sm" onClick={() => moderate("hide")}>Hide</button>}
            {mod && p.status === "hidden" && <button className="btn btn--sm" onClick={() => run(() => post(`/api/forum/${id}/moderate`, { action: "unhide" })).then(d.refresh)}>Unhide</button>}
            {mod && (
              <button className="btn btn--sm" onClick={async () => { const into = Number(await askText("Merge into post number")); if (into) moderate("merge", { into }); }}>Merge</button>
            )}
            {me?.kind === "student" && p.mine && ["answered", "resolved"].includes(p.status) && (
              <button className="btn btn--sm" onClick={() => run(() => post(`/api/forum/${id}/resolve`, { resolved: p.status !== "resolved" })).then(d.refresh)}>
                {p.status === "resolved" ? "Reopen" : "Mark solved"}
              </button>
            )}
            {me?.kind === "student" && !p.mine && <button className="btn btn--ghost btn--sm" onClick={() => report()}>Report</button>}
          </div>
          <div className="card stack">
            <h3>Comments</h3>
            {p.comment_list?.length === 0 && <p className="caption">No comments yet</p>}
            {p.comment_list?.map((c) => (
              <div key={c.id} className="stack" style={{ gap: 2, opacity: c.hidden ? 0.5 : 1 }}>
                <p className="caption">{c.staff ? "★ " : ""}{c.author ?? "Anonymous"} · {fmt(c.at)}{c.hidden ? " · hidden" : ""}</p>
                <p style={{ whiteSpace: "pre-wrap" }}>{c.body}</p>
                {me?.kind === "student" && <button className="btn btn--ghost btn--sm" style={{ alignSelf: "start" }} onClick={() => report(c.id)}>Report</button>}
                {mod && !c.hidden && (
                  <button className="btn btn--ghost btn--sm" style={{ alignSelf: "start" }} onClick={() => moderate("hide_comment", { comment_id: c.id })}>Hide comment</button>
                )}
              </div>
            ))}
            {!["hidden", "merged"].includes(p.status) && (
              <form className="stack" onSubmit={send}>
                <textarea className="input" required minLength={2} maxLength={1000} placeholder="Add to the discussion" value={text} onChange={(e) => setText(e.target.value)} />
                <div className="row row--between">
                  {me?.kind === "student" ? (
                    <label className="row"><input type="checkbox" checked={anon} onChange={(e) => setAnon(e.target.checked)} /> <span className="caption">Hide my name</span></label>
                  ) : <span />}
                  <button className="btn btn--primary btn--sm" disabled={busy}>Comment</button>
                </div>
              </form>
            )}
          </div>
        </>
      )}
    </div>
  );
}

export function Reports() {
  const d = useLoad(() => get<{ items: { id: number; post_id: number; post_title: string; reason: string; comment_id: number | null }[] }>("/api/forum/reports"), []);
  return (
    <div className="screen">
      <TopBar title="Reported posts" back="/staff/forum" />
      {d.data?.items.length === 0 && <Empty text="No open reports" />}
      <div className="list">
        {d.data?.items.map((r) => (
          <Link key={r.id} to={`/staff/forum/${r.post_id}`} className="item">
            <span className="meta"><strong>{r.post_title}</strong><span className="caption">{r.comment_id ? "A comment" : "The post"}: {r.reason}</span></span>
            <Icon name="forum" />
          </Link>
        ))}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- private reports

const GTYPES: [string, string][] = [
  ["harassment", "Harassment"],
  ["ragging", "Ragging"],
  ["discrimination", "Discrimination"],
  ["staff_conduct", "Conduct of a staff member"],
  ["other", "Something else"],
];

type G = { reference: string; title: string; status: string; created_at: string };

export function PrivateReport() {
  const nav = useNavigate();
  const { busy, run } = useDo();
  const mine = useLoad(() => get<{ items: G[] }>("/api/grievances"), []);
  const [type, setType] = useState("harassment");
  const [text, setText] = useState("");
  const [about, setAbout] = useState("");
  const [anon, setAnon] = useState(false);
  async function submit(e: FormEvent) {
    e.preventDefault();
    const r = await run(() => post<{ reference: string }>("/api/grievances", { type, text, about: about || null, anonymous: anon }));
    if (r) nav(`/report/${r.reference}`, { replace: true });
  }
  return (
    <div className="screen">
      <TopBar title="Report privately" back="/more" />
      <p className="notice">Only the grievance officer and the Principal can read this. Wardens, teachers and the office cannot. It is never shown on the forum.</p>
      <form className="stack stack--lg" onSubmit={submit}>
        <label className="field">
          <span>What kind of problem?</span>
          <select className="input" value={type} onChange={(e) => setType(e.target.value)}>
            {GTYPES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
          </select>
        </label>
        <label className="field">
          <span>What happened?</span>
          <textarea className="input" required minLength={15} maxLength={3000} value={text} onChange={(e) => setText(e.target.value)} />
        </label>
        <label className="field">
          <span>Who or where (optional)</span>
          <input className="input" maxLength={120} value={about} onChange={(e) => setAbout(e.target.value)} />
        </label>
        <label className="row">
          <input type="checkbox" checked={anon} onChange={(e) => setAnon(e.target.checked)} />
          <span>Do not show my name to the officer <span className="caption">(you will still get the replies here)</span></span>
        </label>
        <button className="btn btn--cta btn--block" disabled={busy}>Send privately</button>
      </form>
      {mine.data && mine.data.items.length > 0 && (
        <div className="card stack">
          <h3>Your earlier reports</h3>
          <div className="list">
            {mine.data.items.map((g) => (
              <Link key={g.reference} to={`/report/${g.reference}`} className="item">
                <span className="meta"><strong>{g.title}</strong><span className="caption">{g.reference} · {fmt(g.created_at)}</span></span>
                <Chip status={g.status} />
              </Link>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

type GD = G & { text: string; about: string | null; anonymous: boolean; student: { name: string; registration_no: string } | null; actions: string[] };

export function PrivateReportDetail({ staff = false }: { staff?: boolean }) {
  const { ref = "" } = useParams();
  const d = useLoad(() => get<GD>(`/api/grievances/${ref}`), [ref]);
  const { busy, run } = useDo();
  async function act(action: string) {
    const note = ["request_info", "resolve", "dismiss", "provide_info"].includes(action) ? await askText("Note") || "" : undefined;
    if (note === "") return;
    await run(() => post(`/api/grievances/${ref}/actions`, { action, note }), "Done");
    d.refresh();
  }
  const g = d.data;
  return (
    <div className="screen">
      <TopBar title="Private report" back={staff ? "/staff/grievances" : "/report"} />
      {d.error ? <ErrorBox error={d.error} retry={d.refresh} /> : null}
      {g && (
        <div className="card stack">
          <div className="row row--between"><h2>{g.title}</h2><Chip status={g.status} /></div>
          <p className="caption">{g.reference} · {fmt(g.created_at)} · {g.student ? `${g.student.name} (${g.student.registration_no})` : "Name not shared"}</p>
          {g.about && <p className="caption">About: {g.about}</p>}
          <p style={{ whiteSpace: "pre-wrap" }}>{g.text}</p>
          <div className="row" style={{ flexWrap: "wrap" }}>
            {g.actions.map((a) => (
              <button key={a} className="btn btn--sm" disabled={busy} onClick={() => act(a)}>{label(a)}</button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

export function GrievanceInbox() {
  const d = useLoad(() => get<{ items: G[] }>("/api/grievances"), []);
  return (
    <div className="screen">
      <TopBar title="Private reports" />
      {d.data?.items.length === 0 && <Empty text="No private reports" />}
      <div className="list">
        {d.data?.items.map((g) => (
          <Link key={g.reference} to={`/staff/grievances/${g.reference}`} className="item">
            <span className="meta"><strong>{g.title}</strong><span className="caption">{g.reference} · {fmt(g.created_at)}</span></span>
            <Chip status={g.status} />
          </Link>
        ))}
      </div>
    </div>
  );
}
