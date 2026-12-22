import { FormEvent, useEffect, useMemo, useState } from "react";
import { ArrowLeft, CalendarDays, Clock3, MapPin, RefreshCw, Search, ShieldAlert } from "lucide-react";
import { Link } from "react-router-dom";

import { publicClinicScheduleApi } from "@/api/endpoints";
import type { PublicClinicCancellation, PublicClinicSchedule, PublicClinicSession } from "@/types/api";
import "./clinicSchedule.css";

function localDateString(date: Date) {
  const year = date.getFullYear();
  const month = String(date.getMonth() + 1).padStart(2, "0");
  const day = String(date.getDate()).padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function addCalendarDays(day: string, amount: number) {
  const date = new Date(`${day}T12:00:00`);
  date.setDate(date.getDate() + amount);
  return localDateString(date);
}

function dateStart(day: string) {
  return new Date(`${day}T00:00:00`);
}

function formatSessionTime(start: string, end: string, timezone: string) {
  try {
    const options: Intl.DateTimeFormatOptions = {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: timezone,
    };
    const formatter = new Intl.DateTimeFormat("en-BD", options);
    return `${formatter.format(new Date(start))} – ${new Intl.DateTimeFormat("en-BD", {
      timeStyle: "short",
      timeZone: timezone,
    }).format(new Date(end))} (${timezone})`;
  } catch {
    return `${new Date(start).toLocaleString()} – ${new Date(end).toLocaleTimeString()}`;
  }
}

function formatSessionStart(value: string, timezone: string) {
  try {
    return new Intl.DateTimeFormat("en-BD", {
      dateStyle: "medium",
      timeStyle: "short",
      timeZone: timezone,
    }).format(new Date(value));
  } catch {
    return new Date(value).toLocaleString();
  }
}

function rangeBounds(from: string, to: string) {
  const fromDay = dateStart(from);
  const today = localDateString(new Date());
  const startsAfter = from === today ? new Date() : fromDay;
  const endsBefore = dateStart(addCalendarDays(to, 1));
  return { starts_after: startsAfter.toISOString(), starts_before: endsBefore.toISOString() };
}

function SessionCard({ session }: { session: PublicClinicSession }) {
  return (
    <article className="clinic-session-card">
      <div className="clinic-session-card__topline">
        <span className="clinic-status clinic-status--open">Published session</span>
        <span className="clinic-session-card__zone">{session.timezone}</span>
      </div>
      <h2>{session.title}</h2>
      <div className="clinic-session-card__detail">
        <Clock3 aria-hidden="true" size={18} />
        <span>{formatSessionTime(session.starts_at, session.ends_at, session.timezone)}</span>
      </div>
      <div className="clinic-session-card__detail">
        <MapPin aria-hidden="true" size={18} />
        <span>{session.location}</span>
      </div>
      {session.public_note ? <p className="clinic-session-card__note">{session.public_note}</p> : null}
    </article>
  );
}

function CancellationCard({ item }: { item: PublicClinicCancellation }) {
  return (
    <article className="clinic-session-card clinic-session-card--cancelled">
      <div className="clinic-session-card__topline">
        <span className="clinic-status clinic-status--cancelled">Cancelled</span>
        <span className="clinic-session-card__zone">{item.timezone}</span>
      </div>
      <h3>{item.title}</h3>
      <div className="clinic-session-card__detail">
        <CalendarDays aria-hidden="true" size={18} />
        <span>{formatSessionStart(item.starts_at, item.timezone)}</span>
      </div>
      <div className="clinic-session-card__detail">
        <MapPin aria-hidden="true" size={18} />
        <span>{item.location}</span>
      </div>
      <p className="clinic-session-card__note">{item.public_notice}</p>
    </article>
  );
}

export function ClinicSchedulePage() {
  const today = useMemo(() => localDateString(new Date()), []);
  const [from, setFrom] = useState(today);
  const [to, setTo] = useState(() => addCalendarDays(today, 6));
  const [search, setSearch] = useState("");
  const [applied, setApplied] = useState({ from: today, to: addCalendarDays(today, 6), search: "" });
  const [data, setData] = useState<PublicClinicSchedule | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [unavailable, setUnavailable] = useState(false);
  const [filterError, setFilterError] = useState("");
  const [requestVersion, setRequestVersion] = useState(0);

  useEffect(() => {
    let active = true;
    const bounds = rangeBounds(applied.from, applied.to);
    setLoading(true);
    setUnavailable(false);
    setData(null);
    publicClinicScheduleApi
      .list({ ...bounds, q: applied.search || undefined, limit: 50, offset: 0 })
      .then((result) => {
        if (active) setData(result);
      })
      .catch(() => {
        if (active) setUnavailable(true);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [applied, requestVersion]);

  function submit(event: FormEvent) {
    event.preventDefault();
    setFilterError("");
    if (!from || !to) {
      setFilterError("Choose both a start date and an end date.");
      return;
    }
    const start = Date.parse(`${from}T00:00:00Z`);
    const end = Date.parse(`${to}T00:00:00Z`);
    if (end < start) {
      setFilterError("The end date must be on or after the start date.");
      return;
    }
    if (end - start > 30 * 24 * 60 * 60 * 1000) {
      setFilterError("Choose a range of 31 days or fewer.");
      return;
    }
    setApplied({ from, to, search: search.trim() });
  }

  async function loadMore() {
    if (!data || (data.next_offset === null && data.cancellations_next_offset === null)) return;
    setLoadingMore(true);
    try {
      const bounds = rangeBounds(applied.from, applied.to);
      const more = await publicClinicScheduleApi.list({
        ...bounds,
        q: applied.search || undefined,
        limit: 50,
        offset: data.next_offset ?? 0,
        cancellation_offset: data.cancellations_next_offset ?? 0,
      });
      setData((current) =>
        current
          ? {
              ...more,
              sessions: current.next_offset === null
                ? current.sessions
                : [...current.sessions, ...more.sessions],
              cancellations: current.cancellations_next_offset === null
                ? current.cancellations
                : [...current.cancellations, ...more.cancellations],
            }
          : more,
      );
    } catch {
      setFilterError("More sessions could not be loaded. Try again.");
    } finally {
      setLoadingMore(false);
    }
  }

  const maxEnd = addCalendarDays(from || today, 30);

  return (
    <main className="patient-schedule-page">
      <header className="patient-schedule-header">
        <Link className="patient-schedule-brand" to="/login" aria-label="Hospital staff sign-in">
          <span className="patient-schedule-brand__mark"><CalendarDays aria-hidden="true" size={21} /></span>
          <span>Clinic schedule</span>
        </Link>
        <Link className="patient-schedule-staff-link" to="/login">
          <ArrowLeft aria-hidden="true" size={16} /> Staff sign in
        </Link>
      </header>

      <section className="patient-schedule-hero" aria-labelledby="clinic-schedule-title">
        <div className="patient-schedule-hero__copy">
          <span className="patient-schedule-eyebrow">Outpatient visits</span>
          <h1 id="clinic-schedule-title">Plan your clinic visit with confidence.</h1>
          <p>Browse published clinic sessions and check for changes before you travel.</p>
          <div className="patient-schedule-reminder" role="note">
            <ShieldAlert aria-hidden="true" size={19} />
            <span>Schedules can change. Please confirm with the hospital before travelling.</span>
          </div>
        </div>
        <div className="patient-schedule-hero__art" aria-hidden="true">
          <div className="patient-schedule-art-card patient-schedule-art-card--back" />
          <div className="patient-schedule-art-card patient-schedule-art-card--front">
            <CalendarDays size={50} strokeWidth={1.5} />
            <span>Published hours</span>
            <i /><i /><i />
          </div>
          <span className="patient-schedule-art-dot patient-schedule-art-dot--one" />
          <span className="patient-schedule-art-dot patient-schedule-art-dot--two" />
        </div>
      </section>

      <section className="patient-schedule-content" aria-label="Clinic sessions">
        <form className="patient-schedule-filters" onSubmit={submit}>
          <div className="patient-schedule-filter patient-schedule-filter--search">
            <label htmlFor="clinic-search">Search service or location</label>
            <div className="patient-schedule-input-wrap">
              <Search aria-hidden="true" size={18} />
              <input
                id="clinic-search"
                type="search"
                maxLength={80}
                placeholder="For example, outpatient clinic"
                value={search}
                onChange={(event) => setSearch(event.target.value)}
              />
            </div>
          </div>
          <div className="patient-schedule-filter">
            <label htmlFor="clinic-from">From</label>
            <input id="clinic-from" type="date" value={from} min={today} max={maxEnd} onChange={(event) => setFrom(event.target.value)} />
          </div>
          <div className="patient-schedule-filter">
            <label htmlFor="clinic-to">Through</label>
            <input id="clinic-to" type="date" value={to} min={from || today} max={maxEnd} onChange={(event) => setTo(event.target.value)} />
          </div>
          <button className="patient-schedule-submit" type="submit">Find sessions</button>
        </form>
        {filterError ? <p className="patient-schedule-filter-error" role="alert">{filterError}</p> : null}

        <div className="patient-schedule-results-heading">
          <div>
            <span className="patient-schedule-eyebrow">Published schedule</span>
            <h2>Upcoming clinic sessions</h2>
          </div>
          {data ? <span className="patient-schedule-updated">Updated {new Date(data.last_updated).toLocaleString()}</span> : null}
        </div>

        {loading ? (
          <div className="patient-schedule-grid" aria-label="Loading clinic sessions" aria-busy="true">
            {[0, 1, 2].map((item) => <div className="clinic-session-skeleton" key={item} />)}
          </div>
        ) : unavailable ? (
          <div className="patient-schedule-state" role="status">
            <span className="patient-schedule-state__icon"><CalendarDays aria-hidden="true" size={25} /></span>
            <h3>Online schedule temporarily unavailable</h3>
            <p>Please contact the hospital directly to confirm clinic hours before travelling.</p>
            <button className="patient-schedule-secondary" type="button" onClick={() => setRequestVersion((value) => value + 1)}>
              <RefreshCw aria-hidden="true" size={16} /> Try again
            </button>
          </div>
        ) : data ? (
          <>
            {data.sessions.length ? (
              <div className="patient-schedule-grid">
                {data.sessions.map((session, index) => <SessionCard key={`${session.title}-${session.starts_at}-${index}`} session={session} />)}
              </div>
            ) : (
              <div className="patient-schedule-state">
                <span className="patient-schedule-state__icon"><Search aria-hidden="true" size={24} /></span>
                <h3>No published sessions found</h3>
                <p>Try a different service or location, or widen your date range.</p>
              </div>
            )}

            {data.cancellations.length ? (
              <section className="patient-schedule-cancellations" aria-labelledby="clinic-cancellations-title">
                <div className="patient-schedule-results-heading">
                  <div>
                    <span className="patient-schedule-eyebrow">Schedule changes</span>
                    <h2 id="clinic-cancellations-title">Cancellation notices</h2>
                  </div>
                </div>
                <div className="patient-schedule-grid">
                  {data.cancellations.map((item: PublicClinicCancellation, index) => (
                    <CancellationCard key={`${item.title}-${item.starts_at}-${index}`} item={item} />
                  ))}
                </div>
              </section>
            ) : null}

            {data.next_offset !== null || data.cancellations_next_offset !== null ? (
              <div className="patient-schedule-load-more-wrap">
                <button className="patient-schedule-secondary" type="button" onClick={loadMore} disabled={loadingMore}>
                  {loadingMore ? "Loading…" : "Load more sessions"}
                </button>
              </div>
            ) : null}
          </>
        ) : null}
      </section>
      <footer className="patient-schedule-footer">
        Clinic information is provided for planning. Confirm current availability with the hospital before your visit.
      </footer>
    </main>
  );
}
