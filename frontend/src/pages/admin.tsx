import { useState } from "react";
import { ApiError, get, post } from "../lib/api";
import { ErrorBox, Loading, TopBar, useLoad, useToast } from "../ui/ui";

const msg = (e: unknown) => (e instanceof ApiError ? (e.status === 0 ? "You are offline." : e.message) : String(e));
type Matrix = { matrix: Record<string, string[]>; roles: string[]; grantable: string[]; scope_field: Record<string, string>; scopes: Record<string, { id: number; name: string }[]> };
type Found = { staff_code: string; name: string; designation: string | null; roles: { id: number; role: string; hostel_id: number | null; department_id: number | null; gate_id: number | null; mess_id: number | null; trade: string | null }[] };
const label = (s: string) => s.replace(/_/g, " ");
const scopeOf = (r: Found["roles"][number], m: Matrix) => {
  for (const k of ["hostel_id", "department_id", "gate_id", "mess_id"] as const) {
    const v = r[k];
    if (v != null) return m.scopes[k]?.find((o) => o.id === v)?.name ?? String(v);
  }
  return r.trade ?? "";
};

export function RolesAdmin() {
  const toast = useToast();
  const rb = useLoad(() => get<Matrix>("/api/admin/rbac"), []);
  const [q, setQ] = useState("");
  const [found, setFound] = useState<Found[] | null>(null);
  const [grant, setGrant] = useState<{ code: string; role: string; scope: number } | null>(null);
  const [view, setView] = useState(false);

  async function search() {
    try {
      setFound((await get<{ items: Found[] }>(`/api/admin/staff?q=${encodeURIComponent(q)}`)).items);
    } catch (e) {
      toast(msg(e), true);
    }
  }
  async function act(fn: () => Promise<unknown>, ok: string) {
    try {
      await fn();
      toast(ok);
      await search();
    } catch (e) {
      toast(msg(e), true);
    }
  }
  const scopeKey = (role: string) => rb.data?.scope_field[role];
  return (
    <div className="screen">
      <TopBar title="Roles and access" back="/more" />
      {rb.error ? <ErrorBox error={rb.error} retry={rb.refresh} /> : null}
      {rb.loading && !rb.data && <Loading />}
      {rb.data && (
        <>
          <form className="card stack" onSubmit={(e) => { e.preventDefault(); search(); }}>
            <h3>Find a staff member</h3>
            <div className="row">
              <input className="input" placeholder="Name or staff code" value={q} onChange={(e) => setQ(e.target.value)} />
              <button className="btn btn--primary">Search</button>
            </div>
            <p className="caption">You can give: {rb.data.grantable.map(label).join(", ") || "nothing"}. Nobody can change their own roles. Every change is recorded.</p>
          </form>
          {found?.map((s) => (
            <div key={s.staff_code} className="card stack">
              <div><strong>{s.name}</strong><span className="caption" style={{ display: "block" }}>{s.staff_code} · {s.designation}</span></div>
              {s.roles.map((r) => (
                <div key={r.id} className="row row--between">
                  <span>{label(r.role)}{scopeOf(r, rb.data!) ? <span className="caption"> · {scopeOf(r, rb.data!)}</span> : null}</span>
                  {rb.data!.grantable.includes(r.role) && <button className="btn btn--sm" onClick={() => act(() => post(`/api/admin/staff/${s.staff_code}/roles/${r.id}/revoke`), "Role removed.")}>Remove</button>}
                </div>
              ))}
              {grant?.code === s.staff_code ? (
                <div className="stack">
                  <select className="input" value={grant.role} onChange={(e) => setGrant({ code: s.staff_code, role: e.target.value, scope: 0 })}>
                    <option value="">Choose a role</option>
                    {rb.data!.grantable.map((r) => <option key={r} value={r}>{label(r)}</option>)}
                  </select>
                  {grant.role && scopeKey(grant.role) && scopeKey(grant.role) !== "trade" && (
                    <select className="input" value={grant.scope} onChange={(e) => setGrant({ ...grant, scope: Number(e.target.value) })}>
                      <option value={0}>Where? ({label(scopeKey(grant.role)!.replace("_id", ""))})</option>
                      {rb.data!.scopes[scopeKey(grant.role)!]?.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
                    </select>
                  )}
                  {grant.role && scopeKey(grant.role) === "trade" && (
                    <select className="input" value={String(grant.scope)} onChange={() => undefined} disabled><option>Set the trade in the staff record</option></select>
                  )}
                  <div className="row">
                    <button className="btn btn--primary" disabled={!grant.role} onClick={() => act(() => {
                      const k = scopeKey(grant.role);
                      return post(`/api/admin/staff/${s.staff_code}/roles`, { role: grant.role, ...(k && k !== "trade" ? { [k]: grant.scope || null } : {}) });
                    }, "Role given.").then(() => setGrant(null))}>Give role</button>
                    <button className="btn" onClick={() => setGrant(null)}>Cancel</button>
                  </div>
                </div>
              ) : (
                <button className="btn btn--sm" onClick={() => setGrant({ code: s.staff_code, role: "", scope: 0 })}>Give a role</button>
              )}
            </div>
          ))}
          <div className="card stack">
            <div className="row row--between"><h3>What each role may do</h3><button className="btn btn--sm" onClick={() => setView(!view)}>{view ? "Hide" : "Show"}</button></div>
            {view && Object.entries(rb.data.matrix).map(([perm, roles]) => (
              <p key={perm} className="caption"><strong>{perm}</strong>: {roles.map(label).join(", ")}</p>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
