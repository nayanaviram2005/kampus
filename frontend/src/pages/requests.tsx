import { useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { QRCodeSVG } from "qrcode.react";
import { get, post, ApiError, fileUrl, upload } from "../lib/api";
import { useAuth } from "../lib/auth";
import { enqueue } from "../lib/queue";
import { useT } from "../lib/i18n";
import { Chip, Empty, ErrorBox, fmt, Icon, Loading, TopBar, useLoad, useToast } from "../ui/ui";

type Summary = Record<string, string | number | null | undefined> & { reference: string; status: string };

const KINDS = {
  complaints: { api: "/api/complaints", title: "complaints", icon: "wrench", cta: "new_complaint" },
  gate: { api: "/api/gatepasses", title: "gate", icon: "gate", cta: "new_pass" },
  certificates: { api: "/api/certificates", title: "certificates", icon: "file", cta: "new_cert" },
  finance: { api: "/api/finance", title: "finance", icon: "rupee", cta: "new_finance" },
} as const;
export type Kind = keyof typeof KINDS;

function headline(kind: Kind, r: Summary, t: (k: string) => string): { title: string; sub: string } {
  if (kind === "complaints") return { title: t(String(r.category)), sub: String(r.place ?? "") };
  if (kind === "gate") return { title: `${t(String(r.type))} · ${r.destination}`, sub: fmt(String(r.from_at)) };
  if (kind === "finance") return { title: String(r.title), sub: r.amount ? `₹${r.amount} · ${r.reason}` : String(r.reason ?? "") };
  return { title: String(r.title), sub: String(r.purpose ?? "") };
}

export function RequestList({ kind, staff = false }: { kind: Kind; staff?: boolean }) {
  const { t } = useT();
  const { me } = useAuth();
  const k = KINDS[kind];
  const { data, error, loading, refresh } = useLoad(() => get<{ items: Summary[] }>(k.api), [kind]);
  const isStaff = staff || me?.kind === "staff";
  const noCreate = kind === "finance" && isStaff;
  const canProxy = !!me?.roles.some((r) => ["warden", "admin", "super_admin"].includes(r));
  const toast = useToast();
  const [picked, setPicked] = useState<string[]>([]);
  const [bulkBusy, setBulkBusy] = useState(false);
  const bulk = kind === "gate" && canProxy;
  const waiting = (data?.items ?? []).filter((r) => r.status === "awaiting_warden");
  async function approvePicked() {
    setBulkBusy(true);
    try {
      const r = await post<{ approved: number; results: { ok: boolean; error?: string }[] }>(
        "/api/gatepasses/bulk-approve",
        { references: picked },
      );
      const failed = r.results.filter((x) => !x.ok).length;
      toast(`✓ ${r.approved}${failed ? ` · ${failed} not approved` : ""}`, failed > 0);
      setPicked([]);
      refresh();
    } catch (e) {
      toast(e instanceof Error ? e.message : String(e), true);
    } finally {
      setBulkBusy(false);
    }
  }
  return (
    <div className="screen">
      <div className="topbar">
        <h1>{t(k.title)}</h1>
        {!noCreate && (!isStaff || (canProxy && kind !== "certificates")) && (
          <Link to={`/${kind}/new`} className="btn btn--cta">
            <Icon name="plus" size={18} />
            {isStaff ? t("for_student") : t("new")}
          </Link>
        )}
      </div>
      {loading && !data && <Loading />}
      {error ? <ErrorBox error={error} retry={refresh} /> : null}
      {data && data.items.length === 0 && <Empty />}
      {bulk && waiting.length > 0 && (
        <div className="card row row--between">
          <label className="row">
            <input
              type="checkbox"
              checked={picked.length === waiting.length}
              onChange={(e) => setPicked(e.target.checked ? waiting.map((w) => w.reference) : [])}
            />
            <span>
              {waiting.length} waiting for approval
              {picked.length > 0 && ` · ${picked.length} selected`}
            </span>
          </label>
          <button className="btn btn--primary btn--sm" disabled={!picked.length || bulkBusy} onClick={approvePicked}>
            Approve selected
          </button>
        </div>
      )}
      <div className="list">
        {data?.items.map((r) => {
          const h = headline(kind, r, t);
          return (
            <div key={r.reference} className="row" style={{ gap: 8 }}>
              {bulk && waiting.length > 0 && (
                <input
                  type="checkbox"
                  aria-label={`Select ${r.reference}`}
                  disabled={r.status !== "awaiting_warden"}
                  checked={picked.includes(r.reference)}
                  onChange={(e) =>
                    setPicked((p) => (e.target.checked ? [...p, r.reference] : p.filter((x) => x !== r.reference)))
                  }
                />
              )}
            <Link style={{ flex: 1 }} className="item" to={`/${kind}/${r.reference}`}>
              <span className="avatar">
                <Icon name={k.icon} />
              </span>
              <span className="meta">
                <strong>{h.title}</strong>
                <span className="caption">
                  {r.reference} · {h.sub}
                </span>
              </span>
              <Chip status={r.status} />
            </Link>
            </div>
          );
        })}
      </div>
    </div>
  );
}

type Detail = Summary & {
  actions: string[];
  timeline?: { at: string; action: string; to: string; by: string; note?: string }[];
  qr_token?: string;
  description?: string;
  reason?: string;
};

export function RequestDetail({ kind }: { kind: Kind }) {
  const { ref = "" } = useParams();
  const { t } = useT();
  const toast = useToast();
  const { me } = useAuth();
  const k = KINDS[kind];
  const { data, error, loading, refresh } = useLoad(() => get<Detail>(`${k.api}/${ref}`), [ref]);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState("");
  const [tech, setTech] = useState("");
  const canAssign = kind === "complaints" && !!data?.actions.some((a) => a === "assign" || a === "reassign");
  const techs = useLoad(
    () => (canAssign ? get<{ items: { staff_code: string; name: string }[] }>(`${k.api}/staff/technicians/${data?.category}`) : Promise.resolve(null)),
    [canAssign, data?.category],
  );

  async function act(action: string) {
    const assigning = action === "assign" || action === "reassign";
    if (assigning && !tech) return toast(t("choose"), true);
    setBusy(action);
    try {
      await post(`${k.api}/${ref}/actions`, {
        action,
        note: note || null,
        expected_version: data?.version,
        ...(assigning ? { technician: tech } : {}),
      });
      setNote("");
      refresh();
    } catch (e) {
      toast(e instanceof ApiError ? (e.status === 0 ? t("offline") : e.message) : String(e), true);
    } finally {
      setBusy("");
    }
  }

  const rows: [string, string][] = [];
  if (data) {
    const d = data;
    if (kind === "complaints") {
      rows.push([t("category"), t(String(d.category))], [t("location"), String(d.place ?? "")]);
      if (d.due_at) rows.push([t("due"), fmt(String(d.due_at))]);
    } else if (kind === "gate") {
      rows.push([t("type"), t(String(d.type))], [t("destination"), String(d.destination)], [t("from"), fmt(String(d.from_at))], [t("to"), fmt(String(d.to_at))]);
    } else if (kind === "finance") {
      rows.push([t("type"), String(d.title)]);
      if (d.amount) rows.push(["Amount", `₹${d.amount}`]);
      const stu = d.student as unknown as { name: string; registration_no: string } | undefined;
      if (stu) rows.push(["Student", `${stu.name} (${stu.registration_no})`]);
    } else {
      rows.push([t("type"), String(d.title)], [t("purpose"), String(d.purpose)]);
    }
  }

  return (
    <div className="screen screen--cols">
      <TopBar title={ref} back={`/${kind}`} />
      {loading && !data && <Loading />}
      {error ? <ErrorBox error={error} retry={refresh} /> : null}
      {data && (
        <>
          <div className="tint tint--lav stack">
            <div className="row row--between">
              <h2>{kind === "complaints" ? t(String(data.category)) : kind === "gate" ? t(String(data.type)) : String(data.title)}</h2>
              <Chip status={data.status} />
            </div>
            {(data.description || data.reason) && <p>{data.description ?? data.reason}</p>}
            <dl className="kv">
              {rows.map(([a, b]) => (
                <div key={a} style={{ display: "contents" }}>
                  <dt>{a}</dt>
                  <dd>{b}</dd>
                </div>
              ))}
            </dl>
          </div>

          {kind === "complaints" && Number(data.also_reported) > 0 && (
            <div className="tint stack">
              <strong>
                {Number(data.also_reported) + 1} students reported this problem
              </strong>
              <span className="caption">Repeat reports in the same room are joined into one ticket.</span>
            </div>
          )}

          {kind === "complaints" && (
            <Photos
              reference={ref}
              ids={(data.photos as unknown as string[]) ?? []}
              canAdd={me?.kind === "staff" || data.status !== "closed"}
              onAdded={refresh}
            />
          )}

          {kind === "gate" && data.qr_token && ["approved", "out"].includes(data.status) && (
            <div className="qrframe">
              <div>
                <QRCodeSVG value={data.qr_token} size={208} level="M" />
              </div>
              <p className="caption" style={{ marginTop: 12, textAlign: "center" }}>
                {t("qr_help")}
              </p>
            </div>
          )}

          {kind === "certificates" && data.status === "issued" && <CertificateDoc reference={ref} />}

          {data.actions.length > 0 && (
            <div className="card stack">
              <h3>{t("actions")}</h3>
              {canAssign && (
                <label className="field">
                  <span>{t("assign_to")}</span>
                  <select className="input" value={tech} onChange={(e) => setTech(e.target.value)}>
                    <option value="">{t("choose")}</option>
                    {techs.data?.items.map((x) => (
                      <option key={x.staff_code} value={x.staff_code}>
                        {x.name} ({x.staff_code})
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label className="field">
                <span>{t("note")}</span>
                <textarea className="input" value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} />
              </label>
              <div className="row" style={{ flexWrap: "wrap" }}>
                {data.actions.map((a) => (
                  <button
                    key={a}
                    className={`btn ${["reject", "withdraw", "revoke"].includes(a) ? "btn--danger" : ["approve", "confirm", "resolve", "take", "assign", "reassign", "start"].includes(a) ? "btn--primary" : ""}`}
                    disabled={!!busy}
                    aria-busy={busy === a}
                    onClick={() => act(a)}
                  >
                    {t(a)}
                  </button>
                ))}
              </div>
            </div>
          )}

          {data.timeline && data.timeline.length > 0 && (
            <div className="card">
              <h3 style={{ marginBottom: 12 }}>{t("history")}</h3>
              <ul className="timeline">
                {data.timeline.map((e, i) => (
                  <li key={i}>
                    <strong>{t(e.to)}</strong>
                    <div className="caption">
                      {fmt(e.at)} · {e.by}
                    </div>
                    {e.note && <div className="muted">{e.note}</div>}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </>
      )}
    </div>
  );
}

function Thumb({ reference, id }: { reference: string; id: string }) {
  const [src, setSrc] = useState("");
  useEffect(() => {
    let url = "";
    fileUrl(`/api/complaints/${reference}/photos/${id}`)
      .then((u) => {
        url = u;
        setSrc(u);
      })
      .catch(() => {});
    return () => {
      if (url) URL.revokeObjectURL(url);
    };
  }, [reference, id]);
  return src ? (
    <a href={src} target="_blank" rel="noreferrer">
      <img className="thumb" src={src} alt="Photo of the problem" />
    </a>
  ) : (
    <span className="thumb" />
  );
}

function Photos({
  reference,
  ids,
  canAdd,
  onAdded,
}: {
  reference: string;
  ids: string[];
  canAdd: boolean;
  onAdded: () => void;
}) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  async function pick(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (!f) return;
    if (f.size > 5 * 1024 * 1024) return toast("The photo is larger than 5 MB", true);
    setBusy(true);
    try {
      const form = new FormData();
      form.append("file", f);
      await upload(`/api/complaints/${reference}/photos`, form);
      onAdded();
    } catch (x) {
      toast(x instanceof ApiError ? (x.status === 0 ? "You are offline" : x.message) : String(x), true);
    } finally {
      setBusy(false);
    }
  }
  if (!ids.length && !canAdd) return null;
  return (
    <div className="card stack">
      <h3>Photos</h3>
      <div className="row" style={{ flexWrap: "wrap" }}>
        {ids.map((id) => (
          <Thumb key={id} reference={reference} id={id} />
        ))}
        {canAdd && ids.length < 3 && (
          <label className="btn btn--sm" aria-busy={busy}>
            + Add photo
            <input type="file" accept="image/*" capture="environment" hidden onChange={pick} disabled={busy} />
          </label>
        )}
      </div>
      <span className="caption">Up to 3 photos, 5 MB each. Location data is removed.</span>
    </div>
  );
}

type Doc = Record<string, string | number | null> & { verify_code: string; title: string };

function CertificateDoc({ reference }: { reference: string }) {
  const { t } = useT();
  const { data } = useLoad(() => get<Doc>(`/api/certificates/${reference}/document`), [reference]);
  if (!data) return null;
  const url = `${location.origin}/verify/${encodeURIComponent(data.verify_code)}`;
  return (
    <div className="card stack">
      <h3>{data.title}</h3>
      <p>
        {data.student} ({data.registration_no}) · {data.programme} · {data.branch} · {data.batch}
      </p>
      <p className="caption">{data.college}</p>
      <div className="qrframe">
        <div>
          <QRCodeSVG value={url} size={160} />
        </div>
        <p className="caption" style={{ marginTop: 8 }}>
          {t("verify_title")}
        </p>
      </div>
      <div className="row">
        <button
          className="btn btn--primary"
          onClick={async () => window.open(await fileUrl(`/api/certificates/${reference}/pdf`), "_blank")}
        >
          Download PDF
        </button>
        <button className="btn" onClick={() => window.print()}>
          Print
        </button>
      </div>
    </div>
  );
}

// ---------- new request forms ----------

function useSubmit(path: string, body: () => unknown, kind: Kind) {
  const nav = useNavigate();
  const toast = useToast();
  const { t } = useT();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  // One key per form instance: tapping Submit twice (or a retry after a dropped connection)
  // is the same request, never two.
  const [key] = useState(() => crypto.randomUUID());
  const { me } = useAuth();
  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr("");
    try {
      const r = await post<{ reference: string }>(path, body(), key);
      toast("✓ " + r.reference);
      nav(`/${kind}/${r.reference}`, { replace: true });
    } catch (x) {
      if (x instanceof ApiError && x.status === 0 && me) {
        // No connection: keep it, send it later with this same key.
        enqueue({ key, path, body: body(), label: t(kind), owner: me.key });
        toast(t("queued"));
        nav(`/${kind}`, { replace: true });
      } else {
        setErr(x instanceof ApiError ? x.message : String(x));
      }
    } finally {
      setBusy(false);
    }
  }
  return { submit, busy, err };
}

const CATEGORIES = ["electrical", "plumbing", "carpentry", "cleaning", "internet", "mess", "safety", "transport", "classroom", "library", "canteen", "other"];

export function NewComplaint() {
  const { t } = useT();
  const [category, setCategory] = useState("electrical");
  const [description, setDescription] = useState("");
  const [location, setLocation] = useState("");
  const [student, setStudent] = useState("");
  const { me } = useAuth();
  const proxy = me?.kind === "staff";
  const { submit, busy, err } = useSubmit(
    "/api/complaints",
    () => ({ category, description, location: location || null, ...(proxy ? { on_behalf_of: student.trim() } : {}) }),
    "complaints",
  );
  return (
    <div className="screen">
      <TopBar title={t("new_complaint")} back="/complaints" />
      <form className="stack stack--lg" onSubmit={submit}>
        {proxy && <StudentField value={student} onChange={setStudent} />}
        <div className="seg" role="group" aria-label={t("category")}>
          {CATEGORIES.map((c) => (
            <button type="button" key={c} aria-pressed={category === c} onClick={() => setCategory(c)}>
              {t(c)}
            </button>
          ))}
        </div>
        <label className="field">
          <span>{t("description")}</span>
          <textarea className="input" required minLength={5} maxLength={2000} value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        <label className="field">
          <span>{t("location")}</span>
          <input className="input" maxLength={120} value={location} onChange={(e) => setLocation(e.target.value)} />
        </label>
        {err && <p className="error" role="alert">{err}</p>}
        <button className="btn btn--cta btn--block" disabled={busy}>{t("submit")}</button>
      </form>
    </div>
  );
}

const HOSTEL_PASSES = ["day_out", "night_out", "home_leave", "emergency"];
const CAMPUS_PASSES = ["early_leave", "late_stay"];

const localInput = (d: Date) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);

export function NewPass() {
  const { t } = useT();
  const [type, setType] = useState("day_out");
  const [from, setFrom] = useState(() => localInput(new Date(Date.now() + 3600e3)));
  const [to, setTo] = useState(() => localInput(new Date(Date.now() + 6 * 3600e3)));
  const [destination, setDestination] = useState("");
  const [reason, setReason] = useState("");
  const [student, setStudent] = useState("");
  const { me, summary } = useAuth();
  const proxy = me?.kind === "staff";
  const dayScholar = summary?.residence === "day_scholar";
  const PASS_TYPES = proxy ? [...HOSTEL_PASSES, ...CAMPUS_PASSES] : dayScholar ? CAMPUS_PASSES : HOSTEL_PASSES;
  useEffect(() => {
    if (!PASS_TYPES.includes(type)) setType(PASS_TYPES[0]);
  }, [dayScholar]); // eslint-disable-line react-hooks/exhaustive-deps
  const { submit, busy, err } = useSubmit(
    "/api/gatepasses",
    () => ({
      type,
      from_at: new Date(from).toISOString(),
      to_at: new Date(to).toISOString(),
      destination,
      reason,
      ...(proxy ? { on_behalf_of: student.trim() } : {}),
    }),
    "gate",
  );
  return (
    <div className="screen">
      <TopBar title={t("new_pass")} back="/gate" />
      <form className="stack stack--lg" onSubmit={submit}>
        {proxy && <StudentField value={student} onChange={setStudent} />}
        <div className="seg" role="group" aria-label={t("type")}>
          {PASS_TYPES.map((c) => (
            <button type="button" key={c} aria-pressed={type === c} onClick={() => setType(c)}>
              {t(c)}
            </button>
          ))}
        </div>
        <label className="field">
          <span>{t("from")}</span>
          <input className="input" type="datetime-local" required value={from} onChange={(e) => setFrom(e.target.value)} />
        </label>
        <label className="field">
          <span>{t("to")}</span>
          <input className="input" type="datetime-local" required value={to} onChange={(e) => setTo(e.target.value)} />
        </label>
        <label className="field">
          <span>{t("destination")}</span>
          <input className="input" required maxLength={120} value={destination} onChange={(e) => setDestination(e.target.value)} />
        </label>
        <label className="field">
          <span>{t("reason")}</span>
          <textarea className="input" required maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
        </label>
        {err && <p className="error" role="alert">{err}</p>}
        <button className="btn btn--cta btn--block" disabled={busy}>{t("submit")}</button>
      </form>
    </div>
  );
}

const CERT_TYPES = ["bonafide", "bonafide_signed", "study_letter", "conduct", "character", "noc", "internship_noc", "no_dues", "fee_structure", "transfer"];

export function NewCertificate() {
  const { t } = useT();
  const [type, setType] = useState("bonafide");
  const [purpose, setPurpose] = useState("");
  const [copies, setCopies] = useState(1);
  const { submit, busy, err } = useSubmit("/api/certificates", () => ({ type, purpose, copies }), "certificates");
  return (
    <div className="screen">
      <TopBar title={t("new_cert")} back="/certificates" />
      <form className="stack stack--lg" onSubmit={submit}>
        <label className="field">
          <span>{t("type")}</span>
          <select className="input" value={type} onChange={(e) => setType(e.target.value)}>
            {CERT_TYPES.map((c) => (
              <option key={c} value={c}>{t(c)}</option>
            ))}
          </select>
          {["bonafide_signed", "study_letter", "conduct", "internship_noc", "transfer"].includes(type) && (
            <span className="hint">Signed by the Principal on college letterhead. It takes a little longer.</span>
          )}
        </label>
        <label className="field">
          <span>{t("purpose")}</span>
          <input className="input" required maxLength={300} value={purpose} onChange={(e) => setPurpose(e.target.value)} />
        </label>
        <label className="field">
          <span>{t("copies")}</span>
          <input className="input" type="number" min={1} max={5} value={copies} onChange={(e) => setCopies(Number(e.target.value))} />
        </label>
        {err && <p className="error" role="alert">{err}</p>}
        <button className="btn btn--cta btn--block" disabled={busy}>{t("submit")}</button>
      </form>
    </div>
  );
}

function StudentField({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const { t } = useT();
  return (
    <label className="field">
      <span>{t("student_reg")}</span>
      <input
        className="input"
        required
        inputMode="numeric"
        pattern="[0-9]{10}"
        maxLength={10}
        placeholder="2301289003"
        value={value}
        onChange={(e) => onChange(e.target.value)}
      />
      <span className="hint">{t("proxy_hint")}</span>
    </label>
  );
}
