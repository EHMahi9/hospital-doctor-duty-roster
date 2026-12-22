import { useEffect, useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import { HospitalArt } from "@/components/layout/HospitalArt";
import { Bell, ArrowLeftRight, CalendarDays, ChevronLeft, ChevronRight, RefreshCw } from "lucide-react";
import { toast } from "sonner";
import { api, errorMessage } from "@/api/client";
import { leaveApi } from "@/api/endpoints";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { useAuthStore } from "@/store/authStore";
import { isAdminRole } from "@/lib/roles";
import type { LeaveRequest, LeaveType } from "@/types/api";

type Slot = { id: number; name: string; doctor_id: number; date: string; duty: string };
type Agenda = { doctor_id: number; today: string; start: string; upcoming: Slot | null; week: Slot[] };
type Swap = { id: number; offered: Slot; requested: Slot; status: string };
type Alert = { id: number; created_at: string; title: string; message: string; read_at: string | null };
type View = "schedule" | "leave" | "swaps" | "inbox";
const titles = { schedule: "My schedule", leave: "My leave", swaps: "Duty swaps", inbox: "Notifications" };
const card = "rounded-xl border bg-card p-4 sm:p-5";
const muted = "text-sm text-muted-foreground";
const add = (day: string, n: number) => new Date(Date.parse(day) + n * 86400000).toISOString().slice(0, 10);
const label = (day: string) =>
  new Date(day).toLocaleDateString("en-GB", {
    weekday: "short",
    day: "numeric",
    month: "short",
    timeZone: "UTC",
  });

function Offer({ source, close }: { source: Slot; close: () => void }) {
  const [day, setDay] = useState(source.date);
  const [options, setOptions] = useState<Slot[]>();
  const [target, setTarget] = useState("");
  const [busy, setBusy] = useState(false);
  const navigate = useNavigate();
  useEffect(() => {
    let live = true;
    if (day)
      api
        .get<Slot[]>("/workforce/options", { params: { source_id: source.id, day } })
        .then((r) => {
          if (live) setOptions(r.data);
        })
        .catch((e) => {
          if (live) {
            setOptions([]);
            toast.error(errorMessage(e));
          }
        });
    return () => {
      live = false;
    };
  }, [source.id, day]);

  async function submit() {
    setBusy(true);
    try {
      await api.post("/workforce/swaps", { source_id: source.id, target_id: Number(target) });
      toast.success("Sent for your colleague’s consent");
      navigate("/swaps");
    } catch (e) {
      toast.error(errorMessage(e));
      setBusy(false);
    }
  }

  return (
    <section className={card + " space-y-3 border-primary/60"}>
      <h2 className="font-semibold">
        Offer {source.duty} · {label(source.date)}
      </h2>
      <label className="block text-sm">
        Preferred date
        <Input
          type="date"
          value={day}
          onChange={(e) => {
            setTarget("");
            setOptions(undefined);
            setDay(e.target.value);
          }}
        />
      </label>
      <label className="block text-sm">
        Eligible exchange
        <Select value={target} onChange={(e) => setTarget(e.target.value)}>
          <option value="">
            {!day
              ? "Choose a date"
              : !options
                ? "Checking…"
                : options.length
                  ? "Choose a duty"
                  : "No eligible duties on this day"}
          </option>
          {options?.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name} · {s.duty}
            </option>
          ))}
        </Select>
      </label>
      <p className={muted}>
        Only eligible colleagues with active accounts appear. Both doctors keep their current duties until
        coordinator approval.
      </p>
      <Button disabled={!target || busy} onClick={submit}>
        Send request
      </Button>
      <Button variant="ghost" onClick={close}>
        Cancel
      </Button>
    </section>
  );
}

export function Workforce({ view }: { view: View }) {
  const user = useAuthStore((s) => s.user);
  const doctor = user?.role === "doctor";
  const admin = isAdminRole(user?.role);
  const allowed = doctor || view === "inbox" || (admin && view === "swaps");
  const [agenda, setAgenda] = useState<Agenda>();
  const [start, setStart] = useState("");
  const [offer, setOffer] = useState<Slot>();
  const [leaves, setLeaves] = useState<LeaveRequest[]>([]);
  const [swaps, setSwaps] = useState<Swap[]>([]);
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [unread, setUnread] = useState(false);
  const [offset, setOffset] = useState(0);
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const reload = () => setRefresh((n) => n + 1);

  useEffect(() => {
    if (!allowed) return;
    let live = true;
    setLoading(true);
    setError("");
    Promise.all([
      doctor && view !== "inbox"
        ? api.get<Agenda>("/workforce/schedule", { params: { start: start || undefined } })
        : null,
      view === "schedule" || view === "leave" ? leaveApi.list() : [],
      view === "swaps" || view === "schedule" ? api.get<Swap[]>("/workforce/swaps") : null,
      view === "inbox" || view === "schedule"
        ? api.get<Alert[]>("/notifications", {
            params: {
              unread: view === "schedule" || unread,
              offset,
              limit: 21,
            },
          })
        : null,
    ])
      .then(([week, requests, exchanges, messages]) => {
        if (!live) return;
        setAgenda(week?.data);
        setLeaves(requests);
        setSwaps(exchanges?.data ?? []);
        setAlerts(messages?.data ?? []);
      })
      .catch((e) => {
        if (live) setError(errorMessage(e));
      })
      .finally(() => {
        if (live) setLoading(false);
      });
    return () => {
      live = false;
    };
  }, [allowed, doctor, view, start, refresh, unread, offset]);

  async function act(task: () => Promise<unknown>, success: string) {
    if (busy) return;
    setBusy(true);
    try {
      await task();
      toast.success(success);
      window.dispatchEvent(new window.Event("inbox-update"));
      reload();
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  if (!allowed) return <Navigate to="/" replace />;
  const next = agenda?.upcoming;
  const incoming = swaps.filter((r) => r.status === "pending" && r.requested.doctor_id === agenda?.doctor_id);
  function changeWeek(value: string) {
    setOffer(undefined);
    setStart(value);
  }

  return (
    <div className="workforce mx-auto max-w-4xl space-y-4 pb-10 [&_button]:min-h-11 [&_input]:min-h-11 [&_select]:min-h-11">
      <div className="flex items-center justify-between">
        <div>
          <p className="text-xs font-semibold uppercase tracking-widest text-primary">
            {view === "schedule" ? "Published duties" : user?.full_name}
          </p>
          <h1 className="text-2xl font-bold">{titles[view]}</h1>
        </div>
        <Button variant="outline" aria-label="Refresh" disabled={loading} onClick={reload}>
          <RefreshCw className="size-4" />
        </Button>
      </div>
      {error ? (
        <p role="alert">{error}</p>
      ) : loading ? (
        <p role="status">Loading…</p>
      ) : (
        <>
          {view === "schedule" && agenda && (
            <>
              <section className={card + " next-day"}><HospitalArt/>
                <p className="flex items-center gap-2 text-sm text-teal-200">
                  <CalendarDays className="size-4" />
                  Next assigned day
                </p>
                <h2 className="mt-2 text-xl font-semibold">{next?.duty ?? "No upcoming duties"}</h2>
                {next && (
                  <p className="mt-1">
                    {label(next.date)} {next.date.slice(0, 4)} {next.date === agenda.today && "· Today"}
                  </p>
                )}
                <div className="mt-4 flex flex-wrap gap-2">
                  <Button asChild>
                    <Link to="/my-leave">Request leave</Link>
                  </Button>
                  {next && (
                    <Button variant="secondary" onClick={() => setOffer(next)}>
                      Swap duty
                    </Button>
                  )}
                </div>
              </section>
              {offer && <Offer key={offer.id} source={offer} close={() => setOffer(undefined)} />}
              <div className="grid grid-cols-3 gap-2 text-sm">
                {[
                  [leaves.filter((l) => l.status === "pending").length, "Pending leave", "/my-leave"],
                  [incoming.length, "Swap invites", "/swaps"],
                  [alerts.length > 20 ? "20+" : alerts.length, "Unread", "/inbox"],
                ].map(([n, title, url]) => (
                  <Link
                    key={title}
                    to={String(url)}
                    className="rounded-lg border bg-card p-3 hover:border-primary"
                  >
                    <b className="block text-xl">{n}</b>
                    <span className="text-xs text-muted-foreground">{title}</span>
                  </Link>
                ))}
              </div>
              <section className={card}>
                <div className="flex items-center justify-between gap-1">
                  <Button
                    aria-label="Previous week"
                    variant="outline"
                    size="icon"
                    onClick={() => changeWeek(add(agenda.start, -7))}
                  >
                    <ChevronLeft />
                  </Button>
                  <Button variant="ghost" onClick={() => changeWeek("")}>
                    Today
                  </Button>
                  <Button
                    aria-label="Next week"
                    variant="outline"
                    size="icon"
                    onClick={() => changeWeek(add(agenda.start, 7))}
                  >
                    <ChevronRight />
                  </Button>
                </div>
                <p className={muted + " my-3"}>
                  {label(agenda.start)} – {label(add(agenda.start, 6))} · {add(agenda.start, 6).slice(0, 4)}
                </p>
                {Array.from({ length: 7 }, (_, i) => {
                  const day = add(agenda.start, i);
                  const duty = agenda.week.find((s) => s.date === day);
                  const leave = leaves.find((l) => l.leave_date === day && l.status === "approved");
                  return (
                    <div key={day} className="flex items-center gap-3 border-t py-3 text-sm">
                      <time className={day === agenda.today ? "w-24 shrink-0 text-primary" : "w-24 shrink-0"}>
                        {label(day)}
                      </time>
                      <span className={duty ? "flex-1 font-semibold" : "flex-1 text-muted-foreground"}>
                        {duty?.duty ?? (leave ? "On leave" : "No duty")}
                      </span>
                      {duty && day >= agenda.today && (
                        <Button
                          variant="outline"
                          size="icon"
                          aria-label={"Swap " + day}
                          onClick={() => {
                            setOffer(duty);
                            window.scrollTo(0, 0);
                          }}
                        >
                          <ArrowLeftRight className="size-4" />
                        </Button>
                      )}
                    </div>
                  );
                })}
              </section>
            </>
          )}
          {view === "leave" && agenda && (
            <>
              <form
                className={card + " space-y-4"}
                onSubmit={(e) => {
                  e.preventDefault();
                  const form = new window.FormData(e.currentTarget);
                  void act(
                    () =>
                      leaveApi.apply({
                        doctor_id: agenda.doctor_id,
                        leave_date: String(form.get("date")),
                        leave_type: form.get("type") as LeaveType,
                        reason: String(form.get("reason")).trim(),
                      }),
                    "Leave submitted",
                  );
                }}
              >
                <h2 className="text-lg font-semibold">Request a day off</h2>
                <div className="grid gap-4 sm:grid-cols-2">
                  <label>
                    Leave date
                    <Input name="date" type="date" min={agenda.today} required />
                  </label>
                  <label>
                    Leave type
                    <Select name="type">
                      {["casual", "sick", "earned", "training", "other"].map((t) => (
                        <option key={t}>{t}</option>
                      ))}
                    </Select>
                  </label>
                </div>
                <label className="block">
                  Reason
                  <Textarea required name="reason" minLength={3} maxLength={1200} />
                </label>
                <p className={muted}>
                  Your coordinator reviews this request. Existing duties remain assigned until approval.
                </p>
                <Button disabled={busy}>Submit leave</Button>
              </form>
              <h2 className="font-semibold">Request history</h2>
              {!leaves.length && <p>No requests yet.</p>}
              {[...leaves].reverse().map((l) => (
                <article key={l.id} className={card + " space-y-2 break-words"}>
                  <p>
                    {l.leave_date} · {l.leave_type} ·{" "}
                    <strong className="capitalize text-primary">{l.status}</strong>
                  </p>
                  <p className={muted}>{l.reason}</p>
                  {l.reviewed_at && (
                    <p className={muted}>Updated {new Date(l.reviewed_at).toLocaleString()}</p>
                  )}
                  {l.status === "pending" && (
                    <Button
                      variant="outline"
                      disabled={busy}
                      onClick={() => act(() => api.patch(`/leaves/${l.id}/cancel`), "Request cancelled")}
                    >
                      Cancel request
                    </Button>
                  )}
                </article>
              ))}
            </>
          )}
          {view === "swaps" && (
            <>
              <p className={muted}>
                {doctor
                  ? "Offer a duty from My week. Both doctors must agree before coordinator review."
                  : "Only accepted exchanges can be approved. Approval updates the published roster immediately."}
              </p>
              {!swaps.length && <section className="empty-panel surface"><ArrowLeftRight/><h2>No exchanges yet</h2><p>{doctor?"Your incoming and outgoing requests will appear here.":"Accepted duty swaps will appear here for review."}</p>{doctor&&<Link to="/">Open my week</Link>}</section>}
              {swaps.map((s) => {
                const actions = admin
                  ? s.status === "accepted"
                    ? ["approve", "reject"]
                    : []
                  : s.offered.doctor_id === agenda?.doctor_id
                    ? ["pending", "accepted"].includes(s.status)
                      ? ["cancel"]
                      : []
                    : s.status === "pending"
                      ? ["accept", "decline"]
                      : [];
                return (
                  <article className={card + " space-y-3"} key={s.id}>
                    <p className="font-semibold text-primary">
                      #{s.id} ·{" "}
                      {s.status === "pending"
                        ? "Awaiting colleague"
                        : s.status === "accepted"
                          ? "Awaiting coordinator"
                          : s.status}
                    </p>
                    {[s.offered, s.requested].map((d, i) => (
                      <div className="rounded-lg bg-secondary p-3" key={d.id}>
                        <p className={muted}>
                          {i ? "Requested" : "Offered"} · {d.name}
                        </p>
                        <b>
                          {d.date} · {d.duty}
                        </b>
                      </div>
                    ))}
                    <div className="flex flex-wrap gap-2">
                      {actions.map((action, i) => (
                        <Button
                          key={action}
                          variant={i ? "outline" : "default"}
                          disabled={busy}
                          onClick={() =>
                            act(() => api.patch(`/workforce/swaps/${s.id}`, { action }), "Exchange updated")
                          }
                        >
                          {action[0].toUpperCase() + action.slice(1)} swap
                        </Button>
                      ))}
                    </div>
                  </article>
                );
              })}
            </>
          )}
          {view === "inbox" && (
            <>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={unread}
                  onChange={(e) => {
                    setOffset(0);
                    setUnread(e.target.checked);
                  }}
                />
                Unread only
              </label>
              {!alerts.length && <section className="empty-panel surface"><Bell/><h2>{unread?"All caught up":"No notifications yet"}</h2><p>Schedule updates and request decisions appear here.</p></section>}
              {alerts.slice(0, 20).map((a) => (
                <article
                  key={a.id}
                  className={
                    card + " space-y-2 break-words" + (!a.read_at ? " border-l-4 border-l-primary" : "")
                  }
                >
                  <p className={muted}>
                    {new Date(a.created_at).toLocaleString()} · {a.read_at ? "Read" : "Unread"}
                  </p>
                  <h2 className="font-semibold">{a.title}</h2>
                  <p>{a.message}</p>
                  {!a.read_at && (
                    <Button
                      disabled={busy}
                      variant="outline"
                      onClick={() => act(() => api.patch(`/notifications/${a.id}/read`), "Marked read")}
                    >
                      Mark read
                    </Button>
                  )}
                </article>
              ))}
              {offset > 0 && <Button onClick={() => setOffset(offset - 20)}>Previous</Button>}
              {alerts.length > 20 && <Button onClick={() => setOffset(offset + 20)}>Next</Button>}
            </>
          )}
        </>
      )}
    </div>
  );
}
