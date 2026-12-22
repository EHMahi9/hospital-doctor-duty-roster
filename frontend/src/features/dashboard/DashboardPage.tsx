import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowUpRight,
  ArrowRight,
  CalendarCheck,
  CalendarOff,
  Clock3,
  Stethoscope,
  Sun,
  Moon,
  Sunset,
  ChartNoAxesColumn,
} from "lucide-react";
import { analyticsApi, rosterApi } from "@/api/endpoints";
import { errorMessage } from "@/api/client";
import { HospitalArt } from "@/components/layout/HospitalArt";
import { useAuthStore } from "@/store/authStore";
import { MONTH_OPTIONS, YEAR_OPTIONS } from "@/lib/utils";
import type { DashboardOverview, DutyAssignment } from "@/types/api";

export function DashboardPage() {
  const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Dhaka" });
  const [year, setYear] = useState(Number(today.slice(0, 4)));
  const [month, setMonth] = useState(Number(today.slice(5, 7)));
  const [data, setData] = useState<DashboardOverview>();
  const [rows, setRows] = useState<DutyAssignment[]>([]);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const user = useAuthStore((s) => s.user);
  const period = year + "-" + String(month).padStart(2, "0");
  const link = `/roster?month=${month}&year=${year}`;
  useEffect(() => {
    let live = true;
    setError("");
    setData(undefined);
    setRows([]);
    Promise.all([analyticsApi.overview(month, year), rosterApi.list(month, year)])
      .then(([stats, duties]) => {
        if (live) {
          setData(stats);
          setRows(duties);
        }
      })
      .catch((e) => {
        if (live) setError(errorMessage(e));
      });
    return () => {
      live = false;
    };
  }, [month, year, retry]);
  const mix = data?.duty_mix.filter((d) => d.name !== "Night") ?? [];
  const total = data?.total_duties ?? 0;
  const day = today.startsWith(period) ? today : period + "-01";
  const shifts = rows.filter((r) => r.duty_date === day);
  const colors = ["#0aab94", "#5888e7", "#f4b857"];
  let start = 0;
  const pending = data?.leave_status.find((l) => l.status === "pending")?.count ?? 0;
  const stats = [
    {
      title: "Active doctors",
      value: data?.total_doctors,
      icon: Stethoscope,
      href: "/doctors",
      tone: "teal",
    },
    { title: "Scheduled duties", value: total, icon: CalendarCheck, href: link, tone: "blue" },
    {
      title: "Open slots",
      value: 6 * new Date(year, month, 0).getDate() - total,
      icon: Clock3,
      href: link,
      tone: "amber",
    },
    { title: "Pending leave", value: pending, icon: CalendarOff, href: "/leaves", tone: "violet" },
  ];
  return (
    <div className="overview">
      <div className="overview-title">
        <h1>Overview</h1>
        <div className="period">
          <select aria-label="Month" value={month} onChange={(e) => setMonth(+e.target.value)}>
            {MONTH_OPTIONS.map((m) => (
              <option key={m.value} value={m.value}>
                {m.label}
              </option>
            ))}
          </select>
          <select aria-label="Year" value={year} onChange={(e) => setYear(+e.target.value)}>
            {YEAR_OPTIONS.map((y) => (
              <option key={y}>{y}</option>
            ))}
          </select>
        </div>
      </div>
      <section className="welcome">
        <HospitalArt />
        <div>
          <h2>Welcome back, {user?.full_name}</h2>
          <p>
            {data
              ? `${total} duties scheduled for ${MONTH_OPTIONS[month - 1].label}. ${pending ? pending + " leave request" + (pending === 1 ? "" : "s") + " pending." : "No pending leave requests."}`
              : "Monthly staffing and leave overview"}
          </p>
          <Link to={link}>
            View roster <ArrowRight size={16} />
          </Link>
        </div>
      </section>
      {error ? (
        <div role="alert">
          {error} <button onClick={() => setRetry((r) => r + 1)}>Try again</button>
        </div>
      ) : (
        <>
          <section className="stats" aria-label="Monthly summary">
            {stats.map(({ icon: Icon, ...s }) => (
              <Link key={s.title} to={s.href} className="surface">
                <div className={"tint " + s.tone}>
                  <Icon />
                </div>
                <div>
                  <small>{s.title}</small>
                  <b>{data ? s.value : "—"}</b>
                </div>
                <ArrowUpRight size={16} />
              </Link>
            ))}
          </section>
          <div className="overview-content">
            <section className="surface team">
              <div className="block-title">
                <h2>{day === today ? "Today’s duties" : MONTH_OPTIONS[month - 1].label + " 1"}</h2>
                <Link to={link}>
                  Full roster <ArrowRight size={15} />
                </Link>
              </div>
              {!data ? (
                <div className="loading-line" />
              ) : !shifts.length ? (
                <p className="quiet">No duties scheduled on {day}.</p>
              ) : (
                shifts.map((row, i) => {
                  const Icon = row.shift === "night" ? Moon : row.shift === "evening" ? Sunset : Sun;
                  return (
                    <div className="team-row" key={row.id}>
                      <span className={"initials " + ["teal", "blue", "violet", "amber"][i % 4]}>
                        {row.doctor.name
                          .replace(/^Dr\. /, "")
                          .split(" ")
                          .slice(0, 2)
                          .map((s) => s[0])
                          .join("")}
                      </span>
                      <div>
                        <strong>{row.doctor.name}</strong>
                        <small>{row.doctor.department?.name || row.doctor.designation}</small>
                      </div>
                      <span className={"service " + row.duty_type.split(" ")[0]}>
                        <Icon size={14} />
                        {row.duty_type}
                      </span>
                    </div>
                  );
                })
              )}
            </section>
            <section className="surface distribution">
              <div className="block-title">
                <h2>Duty distribution</h2>
                <Link to="/analytics" aria-label="Workload analytics">
                  <ChartNoAxesColumn size={19} />
                </Link>
              </div>
              <div className="donut">
                <svg viewBox="0 0 120 120" aria-hidden="true">
                  <circle
                    cx="60"
                    cy="60"
                    r="51"
                    fill="none"
                    stroke="hsl(var(--secondary))"
                    strokeWidth="13"
                  />
                  {mix.map((m, i) => {
                    const length = total ? (100 * m.value) / total : 0;
                    const offset = start;
                    start += length;
                    return (
                      <circle
                        key={m.name}
                        cx="60"
                        cy="60"
                        r="51"
                        pathLength="100"
                        fill="none"
                        stroke={colors[i]}
                        strokeWidth="13"
                        strokeDasharray={Math.max(0, length - 0.55) + " 100"}
                        strokeDashoffset={-offset}
                      />
                    );
                  })}
                </svg>
                <div>
                  <b>{data ? total : "—"}</b>
                  <small>Total duties</small>
                </div>
              </div>
              {mix.map((m, i) => (
                <div className="mix-row" key={m.name}>
                  <i style={{ background: colors[i] }} />
                  {m.name}
                  <strong>{m.value}</strong>
                  <small>{total ? Math.round((m.value / total) * 100) : 0}%</small>
                </div>
              ))}
            </section>
          </div>
          <section className="surface workload">
            <div className="block-title">
              <h2>Doctor workload</h2>
              <Link to="/analytics">
                Analytics <ArrowRight size={15} />
              </Link>
            </div>
            <div>
              {data?.workload_analytics.map((row) => (
                <div key={row.doctor_id}>
                  <strong>{row.doctor_name}</strong>
                  <span>
                    {row.total} / {row.max_monthly_duty}
                  </span>
                  <progress
                    aria-label={String(row.doctor_name)}
                    value={Number(row.total)}
                    max={Number(row.max_monthly_duty) || 1}
                  />
                </div>
              ))}
            </div>
          </section>
        </>
      )}
    </div>
  );
}
