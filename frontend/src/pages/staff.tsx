import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import { ApiError, get, post } from "../lib/api";
import { useT } from "../lib/i18n";
import { Chip, Empty, ErrorBox, fmt, Icon, Loading, Ring, TopBar, useLoad, useToast, Week } from "../ui/ui";
import { RequestList, type Kind } from "./requests";

type Kind3 = { total: number; open: number; overdue: number; escalated: number };
type Dash = {
  kinds: Record<"complaints" | "gate" | "certificates", Kind3>;
  open: number;
  overdue: number;
  escalated: number;
  total: number;
  on_time_pct: number | null;
  week: { date: string; count: number }[];
  open_complaints_by_category: Record<string, number>;
  ageing: Record<string, number>;
  resolution: { avg_hours: number | null; median_hours: number | null; count: number };
  sla: {
    open_overdue: number;
    closed_late: number;
    worst: { reference: string; kind: string; status: string; hours_over: number; level: number; assignee: string | null }[];
  };
  workload: { name: string; open: number; overdue: number; cap: number | null }[];
  repeat: {
    categories: string[];
    blocks: { label: string; counts: number[]; total: number }[];
    rooms: { block: string; room: string; category: string; times: number }[];
  };
  recent_notices: { id: number; title: string; sent: number; read: number; read_pct: number }[];
  notices: { sent: number; read: number; read_pct: number | null };
};
const KINDS: { kind: "complaints" | "gate" | "certificates"; tint: string; icon: string }[] = [
  { kind: "complaints", tint: "sky", icon: "wrench" },
  { kind: "gate", tint: "lav", icon: "gate" },
  { kind: "certificates", tint: "peach", icon: "file" },
];
const AGE_LABEL: Record<string, string> = { under_1d: "< 1 day", "1_3d": "1–3 days", "3_7d": "3–7 days", over_7d: "> 7 days" };
const KIND_PATH: Record<string, string> = { complaint: "complaints", gate_pass: "gate", gatepass: "gate", certificate: "certificates" };

const hrs = (h: number | null) => (h === null ? "–" : h < 48 ? `${h} h` : `${Math.round(h / 24)} d`);

export function StaffDashboard() {
  const { t, lang } = useT();
  const { data: d, error, loading, refresh } = useLoad(() => get<Dash>("/api/dashboard"), []);
  const maxWeek = Math.max(1, ...(d?.week.map((w) => w.count) ?? [1]));
  const cats = Object.entries(d?.open_complaints_by_category ?? {});
  const maxCat = Math.max(1, ...cats.map(([, n]) => n));
  const maxAge = Math.max(1, ...Object.values(d?.ageing ?? { x: 1 }));
  const maxLoad = Math.max(1, ...(d?.workload.map((w) => w.open) ?? [1]));
  const maxCell = Math.max(1, ...(d?.repeat.blocks.flatMap((b) => b.counts) ?? [1]));
  const loc = lang === "or" ? "or-IN" : "en-IN";

  return (
    <>
      <Week />
      <div className="hero">
        <div className="hero__row">
          <div>
            <p className="caption">{t("open_tasks")}</p>
            <h1>{d?.open ?? "–"}</h1>
            <p className="caption">{d ? `${d.sla.open_overdue} overdue · ${d.total} total` : ""}</p>
          </div>
          <Ring pct={d?.on_time_pct ?? 100} label="on time" />
        </div>
        <svg className="hero__art" viewBox="0 0 140 140" aria-hidden="true">
          <circle cx="110" cy="30" r="46" fill="#fff" opacity=".07" />
          <circle cx="30" cy="130" r="40" fill="#fff" opacity=".06" />
        </svg>
      </div>
      {loading && !d && <Loading />}
      {error && (error as { status?: number }).status === 403 ? (
        <div className="card">
          <p>The request-handling numbers are not part of your role. Your work is in your section.</p>
          <Link className="btn btn--primary" to="/sections">Open my sections</Link>
        </div>
      ) : error ? <ErrorBox error={error} retry={refresh} /> : null}
      {d && (
        <>
          <div className="tiles tiles--4">
            {KINDS.map((k) => (
              <Link key={k.kind} to={`/staff/queue?kind=${k.kind}`} className={`tile tint tint--${k.tint}`}>
                <span className="tile__icon">
                  <Icon name={k.icon} size={20} />
                </span>
                <span>
                  <strong style={{ fontSize: 22, fontWeight: 600 }}>{d.kinds[k.kind].open}</strong>
                  <span className="caption">
                    {t(k.kind)}
                    {d.kinds[k.kind].overdue ? ` · ${d.kinds[k.kind].overdue} overdue` : ""}
                  </span>
                </span>
              </Link>
            ))}
            <div className="tile tint tint--rose">
              <span className="tile__icon">
                <Icon name="clock" size={20} />
              </span>
              <span>
                <strong style={{ fontSize: 22, fontWeight: 600 }}>{hrs(d.resolution.median_hours)}</strong>
                <span className="caption">median time to fix · avg {hrs(d.resolution.avg_hours)}</span>
              </span>
            </div>
          </div>

          <div className="split split--2">
            <div className="card stack">
              <h2>Requests this week</h2>
              <div className="bars" role="img" aria-label="Requests per day, last 7 days">
                {d.week.map((w) => (
                  <div key={w.date} title={`${w.date}: ${w.count}`}>
                    <i style={{ height: `${(w.count / maxWeek) * 100}%`, minHeight: w.count ? 8 : 0 }} />
                  </div>
                ))}
              </div>
              <div className="bar-labels">
                {d.week.map((w) => (
                  <span key={w.date}>{new Date(w.date).toLocaleDateString(loc, { weekday: "short" }).slice(0, 3)}</span>
                ))}
              </div>
            </div>
            <div className="card stack">
              <h2>How long open items have waited</h2>
              {Object.entries(d.ageing).map(([k, n]) => (
                <div key={k} className="stack" style={{ gap: 6 }}>
                  <div className="row row--between">
                    <span>{AGE_LABEL[k]}</span>
                    <span className="caption">{n}</span>
                  </div>
                  <div className="track">
                    <i style={{ width: `${(n / maxAge) * 100}%` }} />
                  </div>
                </div>
              ))}
            </div>
          </div>

          <div className="split split--2">
            <div className="card stack">
              <div className="row row--between">
                <h2>Past deadline</h2>
                <span className="chip chip--bad">{d.sla.open_overdue} open</span>
              </div>
              {d.sla.worst.length === 0 && <Empty />}
              <div className="list">
                {d.sla.worst.map((r) => (
                  <Link key={r.reference} className="item" to={`/${KIND_PATH[r.kind] ?? "complaints"}/${r.reference}`}>
                    <span className="avatar">
                      <Icon name="clock" size={20} />
                    </span>
                    <span className="meta">
                      <strong>{r.reference}</strong>
                      <span className="caption">
                        {hrs(r.hours_over)} late{r.assignee ? ` · ${r.assignee}` : " · unassigned"}
                        {r.level ? ` · level ${r.level}` : ""}
                      </span>
                    </span>
                    <Chip status={r.status} />
                  </Link>
                ))}
              </div>
              <p className="caption">{d.sla.closed_late} closed after their deadline</p>
            </div>
            <div className="card stack">
              <h2>Work per technician</h2>
              {d.workload.length === 0 && <Empty />}
              {d.workload.map((w) => (
                <div key={w.name} className="stack" style={{ gap: 6 }}>
                  <div className="row row--between">
                    <span>{w.name}</span>
                    <span className="caption">
                      {w.open} open{w.overdue ? ` · ${w.overdue} late` : ""}
                    </span>
                  </div>
                  <div className="track">
                    <i style={{ width: `${(w.open / maxLoad) * 100}%` }} />
                  </div>
                </div>
              ))}
            </div>
          </div>

          {d.repeat.blocks.length > 0 && (
            <div className="card stack">
              <h2>Where problems keep happening (last 90 days)</h2>
              <div className="heat" style={{ overflowX: "auto" }}>
                <table>
                  <thead>
                    <tr>
                      <th />
                      {d.repeat.categories.map((c) => (
                        <th key={c}>{t(c)}</th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {d.repeat.blocks.map((b) => (
                      <tr key={b.label}>
                        <th>{b.label}</th>
                        {b.counts.map((n, i) => (
                          <td
                            key={i}
                            style={{
                              background: n ? `rgba(122, 90, 240, ${0.12 + 0.78 * (n / maxCell)})` : "transparent",
                              color: n / maxCell > 0.55 ? "#fff" : "inherit",
                            }}
                          >
                            {n || ""}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              {d.repeat.rooms.length > 0 && (
                <>
                  <h3>Same fault again in the same room</h3>
                  <div className="row" style={{ flexWrap: "wrap" }}>
                    {d.repeat.rooms.map((r, i) => (
                      <span key={i} className="chip chip--warn">
                        {r.block} · room {r.room} · {t(r.category)} ×{r.times}
                      </span>
                    ))}
                  </div>
                </>
              )}
            </div>
          )}

          <div className="split split--2">
            {cats.length > 0 && (
              <div className="card stack">
                <h2>Open complaints by type</h2>
                {cats.map(([c, n]) => (
                  <div key={c} className="stack" style={{ gap: 6 }}>
                    <div className="row row--between">
                      <span>{t(c)}</span>
                      <span className="caption">{n}</span>
                    </div>
                    <div className="track">
                      <i style={{ width: `${(n / maxCat) * 100}%` }} />
                    </div>
                  </div>
                ))}
              </div>
            )}
            <div className="card stack">
              <h2>{t("notices")}</h2>
              {d.recent_notices.length === 0 && <Empty />}
              {d.recent_notices.map((n) => (
                <div key={n.id} className="stack" style={{ gap: 6 }}>
                  <div className="row row--between">
                    <span>{n.title}</span>
                    <span className="caption">
                      {n.read}/{n.sent} read
                    </span>
                  </div>
                  <div className="track">
                    <i style={{ width: `${n.read_pct}%` }} />
                  </div>
                </div>
              ))}
            </div>
          </div>
        </>
      )}
    </>
  );
}

export function StaffQueue() {
  const { t } = useT();
  const initial = (new URLSearchParams(location.search).get("kind") as Kind) || "complaints";
  const [kind, setKind] = useState<Kind>(initial);
  return (
    <>
      <div className="seg" role="group">
        {KINDS.map((k) => (
          <button key={k.kind} aria-pressed={kind === k.kind} onClick={() => setKind(k.kind)}>
            {t(k.kind)}
          </button>
        ))}
      </div>
      <div key={kind}>
        <RequestList kind={kind} staff />
      </div>
    </>
  );
}

// ---------- notices ----------

type Sent = { id: number; title: string; status: string; audience_size: number; requires_ack: boolean; published_at: string | null };
type Stat = { sent: number; delivered: number; read: number; unread: number; requires_ack: boolean; acknowledged?: number; awaiting_ack?: number };

export function StaffNotices() {
  const { t } = useT();
  const toast = useToast();
  const sent = useLoad(() => get<{ items: Sent[] }>("/api/notices/sent"), []);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [group, setGroup] = useState("all");
  const [year, setYear] = useState("");
  const [ack, setAck] = useState(false);
  const [priority, setPriority] = useState("normal");
  const [pv, setPv] = useState<{ students: number; staff: number; sample: string[] } | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const [stat, setStat] = useState<Stat | null>(null);

  const audience = () => ({
    students: {
      everyone: group === "all" && !year,
      residence: group === "hosteller" || group === "day_scholar" ? group : null,
      admission_years: year ? [Number(year)] : [],
    },
  });

  async function preview() {
    setErr("");
    try {
      setPv(await post("/api/notices/preview", audience()));
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  }
  async function send(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr("");
    try {
      await post("/api/notices", { title, body, audience: audience(), priority, requires_ack: ack, send_now: true });
      toast("✓");
      setTitle("");
      setBody("");
      setPv(null);
      sent.refresh();
    } catch (x) {
      setErr(x instanceof Error ? x.message : String(x));
    } finally {
      setBusy(false);
    }
  }
  async function show(id: number) {
    if (open === id) return setOpen(null);
    setOpen(id);
    setStat(null);
    try {
      setStat(await get<Stat>(`/api/notices/${id}/stats`));
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), true);
    }
  }
  async function remind(id: number) {
    try {
      const r = await post<{ reminded: number }>(`/api/notices/${id}/remind`);
      toast(`✓ ${r.reminded}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), true);
    }
  }

  return (
    <div className="split split--2">
      <form className="card stack" onSubmit={send}>
        <TopBar title={t("send_notice")} />
        <label className="field">
          <span>{t("title")}</span>
          <input className="input" required maxLength={160} value={title} onChange={(e) => setTitle(e.target.value)} />
        </label>
        <label className="field">
          <span>{t("body")}</span>
          <textarea className="input" required maxLength={5000} value={body} onChange={(e) => setBody(e.target.value)} />
        </label>
        <div className="field">
          <span>{t("audience")}</span>
          <div className="seg" role="group">
            {[["all", t("everyone")], ["hosteller", "Hostellers"], ["day_scholar", "Day scholars"]].map(([v, l]) => (
              <button type="button" key={v} aria-pressed={group === v} onClick={() => { setGroup(v); setPv(null); }}>
                {l}
              </button>
            ))}
          </div>
        </div>
        <label className="field">
          <span>Admission year (optional)</span>
          <input className="input" inputMode="numeric" pattern="20[0-9]{2}" placeholder="2023" value={year} onChange={(e) => { setYear(e.target.value); setPv(null); }} />
        </label>
        <div className="row">
          <label className="row"><input type="checkbox" checked={ack} onChange={(e) => setAck(e.target.checked)} /> {t("ack")}</label>
          <label className="row"><input type="checkbox" checked={priority === "urgent"} onChange={(e) => setPriority(e.target.checked ? "urgent" : "normal")} /> Urgent</label>
        </div>
        {pv && (
          <div className="banner">
            {pv.students + pv.staff} people · {pv.sample.join(", ")}
          </div>
        )}
        {err && <p className="error" role="alert">{err}</p>}
        <div className="row">
          <button type="button" className="btn" onClick={preview}>{t("preview")}</button>
          <button className="btn btn--cta" disabled={busy || !pv}>{t("publish")}</button>
        </div>
      </form>

      <div className="stack">
        <h2>{t("notices")}</h2>
        {sent.loading && !sent.data && <Loading />}
        {sent.data && sent.data.items.length === 0 && <Empty />}
        {sent.data?.items.map((n) => (
          <div key={n.id} className="card stack">
            <button className="row row--between" style={{ background: "none", border: 0, padding: 0, textAlign: "left", cursor: "pointer" }} onClick={() => show(n.id)}>
              <span>
                <strong>{n.title}</strong>
                <span className="caption" style={{ display: "block" }}>{fmt(n.published_at)} · {n.audience_size}</span>
              </span>
              <span className="chip">{n.status}</span>
            </button>
            {open === n.id && (stat ? (
              <>
                <div className="track" aria-label={`${stat.read} of ${stat.sent} read`}>
                  <i style={{ width: `${stat.sent ? (stat.read / stat.sent) * 100 : 0}%` }} />
                </div>
                <p className="caption">
                  {t("delivered")} {stat.delivered}/{stat.sent} · {t("read_by")} {stat.read} · {t("unread")} {stat.unread}
                  {stat.requires_ack ? ` · ${t("acked")} ${stat.acknowledged}` : ""}
                </p>
                <button className="btn btn--sm" onClick={() => remind(n.id)}>{t("remind")}</button>
              </>
            ) : <Loading />)}
          </div>
        ))}
      </div>
    </div>
  );
}

// ---------- gate scan ----------

type Verdict = { ok: boolean; verdict: string; message?: string; [k: string]: unknown };
type Detector = { detect: (v: HTMLVideoElement) => Promise<{ rawValue: string }[]> };

export function GateScan() {
  const { t } = useT();
  const [token, setToken] = useState("");
  const [res, setRes] = useState<Verdict | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [cam, setCam] = useState(false);
  const video = useRef<HTMLVideoElement>(null);
  const BD = (window as unknown as { BarcodeDetector?: new (o: object) => Detector }).BarcodeDetector;

  async function send(code: string) {
    setBusy(true);
    setErr("");
    try {
      setRes(await post<Verdict>("/api/gate/scan", { token: code.trim() }));
      setToken("");
    } catch (x) {
      setRes(null);
      setErr(x instanceof ApiError ? (x.status === 0 ? t("offline") : x.message) : String(x));
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    if (!cam || !BD) return;
    let stop = false;
    let stream: MediaStream | undefined;
    let last = "";
    let lastAt = 0;
    const detector = new BD({ formats: ["qr_code"] });
    navigator.mediaDevices
      .getUserMedia({ video: { facingMode: "environment" } })
      .then(async (s) => {
        stream = s;
        if (!video.current) return;
        video.current.srcObject = s;
        await video.current.play();
        const loop = async () => {
          if (stop || !video.current) return;
          try {
            const codes = await detector.detect(video.current);
            const v = codes[0]?.rawValue;
            // the same pass in front of the camera is not scanned again for 4 seconds
            if (v && (v !== last || Date.now() - lastAt > 4000)) {
              last = v;
              lastAt = Date.now();
              await send(v);
            }
          } catch {
            /* frame not ready */
          }
          setTimeout(loop, 400);
        };
        loop();
      })
      .catch(() => {
        setErr("Camera not available. Paste the code instead.");
        setCam(false);
      });
    return () => {
      stop = true;
      stream?.getTracks().forEach((x) => x.stop());
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cam]);

  const tone = res ? (res.ok ? "ok" : ["too_early", "expired"].includes(res.verdict) ? "warn" : "bad") : "";
  const rest = res ? Object.entries(res).filter(([k, v]) => !["ok", "verdict", "message"].includes(k) && typeof v !== "object") : [];
  return (
    <div className="stack" style={{ maxWidth: 560 }}>
      <TopBar title={t("scan")} />
      {BD && (
        <button className="btn btn--primary" onClick={() => setCam(!cam)}>
          {cam ? t("stop") : t("camera")}
        </button>
      )}
      {cam && <video ref={video} className="video" playsInline muted />}
      <form className="card stack" onSubmit={(e: FormEvent) => { e.preventDefault(); send(token); }}>
        <label className="field">
          <span>{t("token")}</span>
          <input className="input" autoCapitalize="off" autoComplete="off" spellCheck={false} required value={token} onChange={(e) => setToken(e.target.value)} placeholder="GP1.…" />
        </label>
        {err && <p className="error" role="alert">{err}</p>}
        <button className="btn btn--cta btn--block" disabled={busy}>{t("scan")}</button>
      </form>
      {res && (
        <>
          <div className={`verdict verdict--${tone}`} role="status">
            {res.ok ? "✓ " : "✕ "}
            {res.message ?? res.verdict}
          </div>
          <dl className="kv card">
            {rest.map(([k, v]) => (
              <div key={k} style={{ display: "contents" }}>
                <dt>{k.replace(/_/g, " ")}</dt>
                <dd>{String(v)}</dd>
              </div>
            ))}
          </dl>
        </>
      )}
    </div>
  );
}
