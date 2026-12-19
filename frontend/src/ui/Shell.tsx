import { NavLink, Outlet, Navigate } from "react-router-dom";
import { useAuth } from "../lib/auth";
import { useQueue } from "../lib/queue";
import { useT } from "../lib/i18n";
import { get } from "../lib/api";
import { Icon, useLoad } from "./ui";

type Item = { to: string; icon: string; label: string; end?: boolean };

const STUDENT: Item[] = [
  { to: "/", icon: "home", label: "home", end: true },
  { to: "/gate", icon: "gate", label: "gate" },
  { to: "/complaints", icon: "wrench", label: "complaints" },
  { to: "/fees", icon: "rupee", label: "fees" },
  { to: "/more", icon: "dots", label: "more" },
];

const STAFF: Item[] = [
  { to: "/staff", icon: "grid", label: "dashboard", end: true },
  { to: "/staff/queue", icon: "list", label: "queue" },
  { to: "/staff/notices", icon: "mega", label: "notices" },
  { to: "/staff/scan", icon: "scan", label: "scan" },
  { to: "/more", icon: "dots", label: "more" },
];

export function Shell() {
  const { me, summary, ready, signOut } = useAuth();
  const pending = useQueue().filter((x) => x.owner === me?.key).length;
  const { t, lang, setLang } = useT();
  const unread = useLoad(() => get<{ unread: number }>("/api/notifications"), [me?.key]);
  if (!ready) return null;
  if (!me) return <Navigate to="/login" replace />;
  const staff = me.kind === "staff";
  const items = staff ? STAFF : STUDENT;
  const count = unread.data?.unread ?? 0;

  const links = items.map((i) => (
    <NavLink key={i.to} to={i.to} end={i.end} aria-label={t(i.label)} title={t(i.label)}>
      <Icon name={i.icon} />
      {i.to === "/inbox" && count > 0 && <span className="dot">{count > 9 ? "9+" : count}</span>}
    </NavLink>
  ));

  const langBtn = (
    <button className="iconbtn" onClick={() => setLang(lang === "en" ? "or" : "en")} aria-label={t("language")} title={t("language")}>
      <Icon name="lang" />
    </button>
  );

  const bar = pending > 0 && (
    <div className="queuebar" role="status">
      {pending} {t("waiting")}
    </div>
  );
  const head = (
    <div className="head">
      <NavLink to="/me" className="initial" aria-label={t("profile")}>
        {(summary?.name ?? me.key).replace(/^(Dr|Prof|Mr|Mrs|Ms)\.?\s+/i, "").slice(0, 1).toUpperCase()}
      </NavLink>
      <div className="head__me">
        <p>{t("hello")}</p>
        <strong>{summary?.name ?? me.key}</strong>
      </div>
      {langBtn}
      <NavLink to="/inbox" className="iconbtn" aria-label={count > 0 ? `${t("inbox")} (${count})` : t("inbox")}>
        <Icon name="bell" size={20} />
        {count > 0 && <span className="bell__dot" aria-hidden="true" />}
      </NavLink>
    </div>
  );

  return (
    <div className="dash">
      <nav className="dash__side" aria-label="Main">
        <div className="brand__mark" style={{ marginBottom: 12 }}>
          <Icon name={staff ? "grid" : "home"} />
        </div>
        {links}
        <div className="grow" />
        <button onClick={() => setLang(lang === "en" ? "or" : "en")} aria-label={t("language")} title={t("language")}>
          <Icon name="lang" />
        </button>
        <button onClick={signOut} aria-label={t("signout")} title={t("signout")}>
          <Icon name="out" />
        </button>
      </nav>
      <main className="dash__main">
        {bar}
        {head}
        <Outlet />
      </main>
      <nav className="pillnav" aria-label="Main">
        {links}
      </nav>
    </div>
  );
}
