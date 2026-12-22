import { useState } from "react";
import { Navigate, Link } from "react-router-dom";
import { ArrowRight, CalendarDays, Stethoscope, ClipboardList, RotateCcw, ShieldCheck } from "lucide-react";
import { api, errorMessage } from "@/api/client";
import { useAuthStore } from "@/store/authStore";
import type { LoginResponse } from "@/types/api";
import { HospitalArt } from "@/components/layout/HospitalArt";
import "./demo.css";

const roles = [
  {
    role: "admin",
    label: "Coordinator",
    icon: CalendarDays,
    summary: "Fill an uncovered shift, review leave and publish a draft.",
    href: "/roster",
    step: "Open the roster and use Ask → Eligible doctors to fill today's Outdoor shift.",
  },
  {
    role: "doctor",
    label: "Doctor",
    icon: Stethoscope,
    summary: "See your week, track a leave request and check the inbox.",
    href: "/my-leave",
    step: "Check your training request. Switch to Coordinator to review cover in Leaves.",
  },
  {
    role: "staff",
    label: "Staff",
    icon: ClipboardList,
    summary: "Browse the published roster with read-only schedule access.",
    href: "/roster",
    step: "Select a date to see the team on duty. Changes belong to the coordinator.",
  },
] as const;

function useEntry() {
  const [progress, setProgress] = useState(""),
    [error, setError] = useState("");
  async function enter(role: string) {
    if (progress) return;
    setError("");
    setProgress(role);
    try {
      const { data } = await api.post<LoginResponse>("/demo/session", { role });
      useAuthStore.getState().setSession(data.access_token, data.user);
      // Reset mounted role-specific queries and volatile component state together.
      window.location.replace("/");
    } catch (e) {
      setProgress("");
      setError(errorMessage(e));
    }
  }
  return { enter, progress, error };
}

export function Portfolio() {
  const { enter, progress, error } = useEntry();
  const token = useAuthStore((s) => s.token);
  if (token) return <Navigate to="/" replace />;
  return (
    <main className="showcase">
      <header>
        <img src="/mark.svg" width={36} height={36} alt="" />
        DutyRoster <span>Interactive demo</span>
      </header>
      <section className="showcase-intro">
        <div>
          <small>Hospital scheduling</small>
          <h1>
            One roster.
            <br />
            Three perspectives.
          </h1>
          <p>
            Step into a hospital team with 18 doctors. Cover a gap in today's schedule and see how the change
            reaches the team.
          </p>
        </div>
        <HospitalArt />
      </section>
      <h2>Choose your role</h2>
      <p>Switch roles at any time in the same 30-minute workspace.</p>
      <div className="persona-grid">
        {roles.map(({ role, label, icon: Icon, summary }) => (
          <button key={role} disabled={!!progress} onClick={() => enter(role)}>
            <Icon />
            <strong>{label}</strong>
            <span>{summary}</span>
            <b>
              {progress === role ? "Preparing roster…" : "Explore as " + label.toLowerCase()}{" "}
              <ArrowRight size={16} />
            </b>
          </button>
        ))}
      </div>
      {error && <p role="alert">{error}</p>}
      <footer>
        <ShieldCheck size={18} />
        Fictional data only. No sign-up needed. Please don't enter real information.
      </footer>
    </main>
  );
}

export function DemoBar() {
  const user = useAuthStore((s) => s.user);
  const { enter, progress, error } = useEntry();
  const current = roles.find((r) => r.role === user?.role);
  return (
    <div className="demo-box no-print">
      <div className="demo-bar">
        <strong>Demo · Fictional data</strong>
        <select
          aria-label="Switch demo role"
          value={progress || user?.role}
          disabled={!!progress}
          onChange={(e) => enter(e.target.value)}
        >
          {roles.map((r) => (
            <option key={r.role} value={r.role}>
              {r.label}
            </option>
          ))}
        </select>
        <button
          aria-label="Start over"
          title="Start over"
          disabled={!!progress}
          onClick={() => {
            if (
              window.confirm(
                "Leave this workspace and return to the demo start? Your changes will no longer be accessible here.",
              )
            ) {
              useAuthStore.getState().logout();
              window.location.replace("/login");
            }
          }}
        >
          <RotateCcw size={16} />
        </button>
      </div>
      {current && (
        <details>
          <summary>Demo guide</summary>
          <Link to={current.href}>{current.step}</Link>
          <p>
            Use fictional information only. Directory changes and invitations are disabled. Start over for
            fresh data.
          </p>
        </details>
      )}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}
