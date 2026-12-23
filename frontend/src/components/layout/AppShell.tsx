import {DemoBar} from "@/features/demo/Portfolio";
import { Assistant } from "@/features/assistant/Assistant";
import { Suspense, useEffect, useRef, useState } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  ArrowLeftRight,
  BarChart3,
  Bell,
  CalendarDays,
  CalendarOff,
  CalendarClock,
  ChevronRight,
  LayoutDashboard,
  LogOut,
  Menu,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Stethoscope,
  Sun,
  X,
  Hospital,
} from "lucide-react";
import { ServerStatusBanner } from "./ServerStatusBanner";
import { isAdminRole } from "@/lib/roles";
import { useAuthStore } from "@/store/authStore";
import { api } from "@/api/client";

export function Brand() {
  return (
    <span className="brand">
      <img src="/mark.svg" alt="" width="38" height="38" />
      <span>
        Duty<span>Roster</span>
      </span>
    </span>
  );
}
export function ThemeSwitch() {
  const [dark, setDark] = useState(document.documentElement.classList.contains("dark"));
  return (
    <button
      className="tool"
      aria-label={dark ? "Light mode" : "Dark mode"}
      title={dark ? "Light mode" : "Dark mode"}
      onClick={() => {
        document.documentElement.classList.toggle("dark", !dark);
        setDark(!dark);
        try {
          window.localStorage.setItem("duty-theme", dark ? "light" : "dark");
        } catch {
          /* Storage may be unavailable. */
        }
      }}
    >
      {dark ? <Sun /> : <Moon />}
    </button>
  );
}

export function AppShell() {
  const { user, logout } = useAuthStore();
  const admin = isAdminRole(user?.role);
  const doctor = user?.role === "doctor";
  const [compact, setCompact] = useState(false);
  const [unread, setUnread] = useState(false);
  const drawer = useRef<HTMLDialogElement>(null);
  const navigate = useNavigate();
  const { pathname } = useLocation();
  const links = [
    { href: "/", label: doctor ? "My week" : "Dashboard", icon: LayoutDashboard, show: admin || doctor },
    { href: "/roster", label: "Roster", icon: CalendarDays, show: true },
    { href: "/doctors", label: "Doctors", icon: Stethoscope, show: admin },
    {
      href: doctor ? "/my-leave" : "/leaves",
      label: doctor ? "My leave" : "Leaves",
      icon: CalendarOff,
      show: doctor || admin,
    },
    { href: "/swaps", label: "Duty swaps", icon: ArrowLeftRight, show: admin || doctor },
    { href: "/analytics", label: "Analytics", icon: BarChart3, show: admin },
    { href: "/clinic-sessions", label: "Clinic sessions", icon: CalendarClock, show: admin },
    { href: "/clinic-schedule", label: "Clinic schedule", icon: CalendarClock, show: true },
    { href: "/inbox", label: "Inbox", icon: Bell, show: true },
  ].filter((l) => l.show);
  const current = links.find((l) => l.href === pathname)?.label;
  useEffect(() => {
    document.title = (current ?? "Hospital") + " · DutyRoster";
    drawer.current?.close();
    window.scrollTo(0, 0);
    let live = true;
    const update = () =>
      api
        .get("/notifications?unread=true&limit=1")
        .then((r) => {
          if (live) setUnread(Boolean(r.data.length));
        })
        .catch(() => {});
    void update();
    window.addEventListener("inbox-update", update);
    return () => {
      live = false;
      window.removeEventListener("inbox-update", update);
    };
  }, [pathname, current]);
  const navigation = (
    <>
      <div className="brand-row">
        <Brand />
        <button
          className="tool drawer-close"
          aria-label="Close navigation"
          onClick={() => drawer.current?.close()}
        >
          <X />
        </button>
      </div>
      <div className="nav-label">Workspace</div>
      <nav aria-label="Primary">
        {links.map(({ href, label, icon: Icon }) => (
          <NavLink
            title={label}
            key={href}
            to={href}
            end
            aria-label={label}
            onClick={() => drawer.current?.close()}
          >
            <Icon />
            <span>{label}</span>
            {href === "/inbox" && unread && <i className="unread" />}
          </NavLink>
        ))}
      </nav>
      <div className="account">
        <span className="initials">
          {user?.full_name
            .split(" ")
            .slice(0, 2)
            .map((s) => s[0])
            .join("")}
        </span>
        <div>
          <strong>{user?.full_name}</strong>
          <small>{user?.role.replace("_", " ")}</small>
        </div>
        <button
          aria-label="Sign out"
          title="Sign out"
          className="tool"
          onClick={() => {
            logout();
            navigate("/login");
          }}
        >
          <LogOut />
        </button>
      </div>
    </>
  );
  return (
    <div className={"workspace" + (compact ? " compact" : "")}>
      <a className="skip" href="#workspace">
        Skip to content
      </a>
      <aside className="rail no-print">{navigation}</aside>
      <dialog
        className="rail rail-mobile"
        ref={drawer}
        aria-label="Navigation"
        onClick={(e) => {
          if (e.target === drawer.current && e.clientX > e.currentTarget.clientWidth) drawer.current.close();
        }}
      >
        {navigation}
      </dialog>
      {doctor && (
        <nav aria-label="Quick access" className="quick-nav no-print">
          {links.map(({ href, label, icon: Icon }) => (
            <NavLink key={href} to={href} end>
              <Icon size={18} />
              {label === "Duty swaps" ? "Swaps" : label}
            </NavLink>
          ))}
        </nav>
      )}
      <div className="work-area">
        <header className="toolbar no-print">
          <button
            className="tool mobile-menu"
            aria-label="Open navigation"
            onClick={() => drawer.current?.showModal()}
          >
            <Menu />
          </button>
          <button
            className="tool rail-toggle"
            aria-label={compact ? "Expand sidebar" : "Collapse sidebar"}
            onClick={() => setCompact(!compact)}
          >
            {compact ? <PanelLeftOpen /> : <PanelLeftClose />}
          </button>
          <span className="crumb">
            <Hospital size={17} /> Hospital workspace <ChevronRight size={14} />
          </span>
          <strong>{current}</strong>
          <div className="tools">
            <span className="top-date">
              {new Date().toLocaleDateString("en-GB", {
                weekday: "short",
                day: "numeric",
                month: "short",
                year: "numeric",
                timeZone: "Asia/Dhaka",
              })}
            </span>
            {user && <Assistant key={user.id} role={user.role} />}
            <ThemeSwitch />
            <Link className="tool" aria-label="Notifications" to="/inbox">
              <Bell />
              {unread && <i className="unread" />}
            </Link>
          </div>
        </header>
        {import.meta.env.VITE_DEMO_MODE==="true"&&<DemoBar/>}
        <ServerStatusBanner />
        <main id="workspace" key={pathname} tabIndex={-1}>
          <Suspense
            fallback={
              <div role="status" className="loading-line">
                <span className="sr-only">Loading page</span>
              </div>
            }
          >
            <Outlet />
          </Suspense>
        </main>
      </div>
    </div>
  );
}
