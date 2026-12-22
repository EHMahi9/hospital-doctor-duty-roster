import { useState } from "react";
import {
  AlertTriangle,
  ChevronRight,
  ChevronLeft,
  CalendarDays,
  CalendarRange,
  List,
  Sun,
  Sunset,
  Moon,
} from "lucide-react";
import type { DutyAssignment, RosterConflict } from "@/types/api";

type Props = {
  start: string;
  initialDay?: string | null;
  rows: DutyAssignment[];
  manage: boolean;
  filtered: boolean;
  conflicts: RosterConflict[];
  selected: number | null;
  choose: (row: DutyAssignment) => void;
  loading: boolean;
};
const label = (date: string) =>
  new Date(date).toLocaleDateString("en-GB", {
    timeZone: "UTC",
    weekday: "long",
    month: "short",
    day: "numeric",
  });

export function ScheduleBoard({
  start,
  initialDay,
  rows,
  manage,
  filtered,
  conflicts,
  selected,
  choose,
  loading,
}: Props) {
  const today = new Date().toLocaleDateString("sv-SE", { timeZone: "Asia/Dhaka" });
  const days = new Date(Date.UTC(+start.slice(0, 4), +start.slice(5, 7), 0)).getUTCDate();
  const dates = Array.from({ length: days }, (_, i) => start.slice(0, 8) + String(i + 1).padStart(2, "0"));
  const [focus, setFocus] = useState(Math.max(0, dates.indexOf(initialDay && dates.includes(initialDay) ? initialDay : today)));
  const [mode, setMode] = useState(() =>
    window.matchMedia("(max-width: 680px)").matches ? "Agenda" : "Month",
  );
  const full = manage && !filtered;
  const weekStart = Math.min(Math.max(0, focus - 3), days - 7);
  const list = dates.map((date) => rows.filter((r) => r.duty_date === date));
  const duty = (r: DutyAssignment) => {
    const Icon = r.shift === "night" ? Moon : r.shift === "evening" ? Sunset : Sun;
    const flagged = conflicts.some(
      (c) => c.duty_date === r.duty_date && (!c.duty_type || c.duty_type === r.duty_type),
    );
    const content = (
      <>
        <span className={"shift-icon " + r.duty_type.split(" ")[0]}>
          <Icon size={16} />
        </span>
        <span>
          <small>{r.duty_type}</small>
          <strong>{r.doctor.name}</strong>
        </span>
        {flagged && <AlertTriangle aria-label="Conflict" size={16} className="text-destructive" />}
      </>
    );
    return manage ? (
      <button
        key={r.id}
        type="button"
        className="duty-row"
        aria-pressed={selected === r.id}
        onClick={() => choose(r)}
      >
        {content}
        <ChevronRight size={16} />
      </button>
    ) : (
      <div className="duty-row" key={r.id}>
        {content}
      </div>
    );
  };
  return (
    <div className="board" aria-busy={loading}>
      <div className="board-top">
        <div className="modes">
          {[
            { name: "Month", Icon: CalendarDays },
            { name: "Week", Icon: CalendarRange },
            { name: "Agenda", Icon: List },
          ].map(({ name, Icon }) => (
            <button type="button" key={name} aria-pressed={mode === name} onClick={() => setMode(name)}>
              <Icon size={15} />
              {name}
            </button>
          ))}
        </div>
        <small>{filtered ? "Filtered results" : full ? "Published coverage" : "Published assignments"}</small>
      </div>
      {loading ? (
        <div role="status" className="loading-line">
          <span className="sr-only">Loading roster</span>
        </div>
      ) : (
        <div className={"board-body " + mode.toLowerCase()}>
          {mode === "Month" ? (
            <div>
              <div className="month-grid">
                {["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].map((d) => (
                  <small key={d}>{d}</small>
                ))}
                {dates.map((day, i) => {
                  const count = list[i].length;
                  const issue = full && conflicts.some((c) => c.duty_date === day);
                  return (
                    <button
                      type="button"
                      key={day}
                      className="day-button"
                      style={i === 0 ? { gridColumnStart: 1 + new Date(start).getUTCDay() } : undefined}
                      aria-current={day === today ? "date" : undefined}
                      aria-pressed={focus === i}
                      aria-label={label(day) + ", " + count + " duties" + (issue ? ", needs review" : "")}
                      onClick={() => setFocus(i)}
                    >
                      <b>{i + 1}</b>
                      <span className={issue ? "needs-review" : ""}>
                        {count}
                        {full ? "/6" : ""}
                      </span>
                      <i className={issue ? "needs-review" : ""}>
                        <i style={{ width: Math.min(100, (count / 6) * 100) + "%" }} />
                      </i>
                    </button>
                  );
                })}
              </div>
              <p className="quiet">
                {full
                  ? "Filled positions per day · Amber indicates a gap or conflict."
                  : "Choose a date to see matching duties."}
              </p>
            </div>
          ) : (
            <div className="day-strip">
              <button
                aria-label="Earlier dates"
                disabled={focus === 0}
                onClick={() => setFocus(Math.max(0, focus - 7))}
              >
                <ChevronLeft size={16} />
              </button>
              {dates.slice(weekStart, weekStart + 7).map((day, i) => (
                <button
                  key={day}
                  aria-label={label(day)}
                  aria-pressed={focus === i + weekStart}
                  onClick={() => setFocus(i + weekStart)}
                >
                  <small>{label(day).slice(0, 2)}</small>
                  {i + weekStart + 1}
                </button>
              ))}
              <button
                aria-label="Later dates"
                disabled={focus === days - 1}
                onClick={() => setFocus(Math.min(days - 1, focus + 7))}
              >
                <ChevronRight size={16} />
              </button>
            </div>
          )}
          <div className="days" key={focus}>
            {dates.map((day, i) => (
              <section
                className={"day-list" + (focus === i ? " focused" : "")}
                key={day}
                hidden={mode === "Week" ? i < weekStart || i > weekStart + 6 : i !== focus}
              >
                <h3>
                  {label(day)}
                  <span>{list[i].length} duties</span>
                </h3>
                {list[i].length ? (
                  list[i].map(duty)
                ) : (
                  <p className="quiet">{filtered ? "No matching duties." : "No assignments."}</p>
                )}
              </section>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
