import { FormEvent, useEffect, useMemo, useState } from "react";
import { CalendarClock, Clock3, Eye, History, MapPin, Plus, RefreshCw, X } from "lucide-react";
import { toast } from "sonner";

import { clinicSessionApi, doctorApi } from "@/api/endpoints";
import { errorMessage } from "@/api/client";
import { Modal } from "@/components/ui/Modal";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import "./clinicSessionsAdmin.css";
import type {
  ClinicSessionAdmin,
  ClinicSessionEvent,
  ClinicSessionPayload,
  Department,
  Doctor,
} from "@/types/api";

type DialogMode = "edit" | "preview" | "publish" | "cancel" | "events" | null;
type SessionForm = {
  department_id: string;
  doctor_id: string;
  display_title: string;
  starts_at: string;
  ends_at: string;
  timezone: string;
  location_name: string;
  public_note: string;
  change_reason: string;
};

function blankForm(): SessionForm {
  return {
    department_id: "",
    doctor_id: "",
    display_title: "",
    starts_at: "",
    ends_at: "",
    timezone: "",
    location_name: "",
    public_note: "",
    change_reason: "",
  };
}

function formatLocalDateTime(value: string, timezone: string) {
  try {
    const parts = new Intl.DateTimeFormat("sv-SE", {
      timeZone: timezone,
      year: "numeric",
      month: "2-digit",
      day: "2-digit",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    }).format(new Date(value));
    return parts.replace(" ", "T");
  } catch {
    return "";
  }
}

function zonedDateTimeToIso(value: string, timezone: string) {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})$/.exec(value);
  if (!match) throw new Error("Choose a valid start and end time.");
  const [, year, month, day, hour, minute] = match;
  const wallTime = Date.UTC(Number(year), Number(month) - 1, Number(day), Number(hour), Number(minute));
  const formatter = new Intl.DateTimeFormat("en-US", {
    timeZone: timezone,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  });
  let instant = wallTime;
  for (let attempt = 0; attempt < 2; attempt += 1) {
    const parts = Object.fromEntries(formatter.formatToParts(new Date(instant)).map((part) => [part.type, part.value]));
    const renderedWallTime = Date.UTC(
      Number(parts.year), Number(parts.month) - 1, Number(parts.day), Number(parts.hour), Number(parts.minute),
    );
    instant = wallTime - (renderedWallTime - instant);
  }
  return new Date(instant).toISOString();
}

function dateLabel(value: string, timezone: string) {
  try {
    return new Intl.DateTimeFormat("en-BD", {
      dateStyle: "medium", timeStyle: "short", timeZone: timezone,
    }).format(new Date(value));
  } catch {
    return new Date(value).toLocaleString();
  }
}

function toForm(session: ClinicSessionAdmin): SessionForm {
  return {
    department_id: String(session.department_id),
    doctor_id: session.doctor_id === null ? "" : String(session.doctor_id),
    display_title: session.display_title,
    starts_at: formatLocalDateTime(session.starts_at, session.timezone),
    ends_at: formatLocalDateTime(session.ends_at, session.timezone),
    timezone: session.timezone,
    location_name: session.location_name,
    public_note: session.public_note ?? "",
    change_reason: "",
  };
}

function statusClass(status: ClinicSessionAdmin["status"]) {
  return `clinic-admin-status clinic-admin-status--${status}`;
}

export function ClinicSessionsPage() {
  const [sessions, setSessions] = useState<ClinicSessionAdmin[]>([]);
  const [departments, setDepartments] = useState<Department[]>([]);
  const [doctors, setDoctors] = useState<Doctor[]>([]);
  const [selected, setSelected] = useState<ClinicSessionAdmin | null>(null);
  const [form, setForm] = useState<SessionForm>(blankForm);
  const [mode, setMode] = useState<DialogMode>(null);
  const [events, setEvents] = useState<ClinicSessionEvent[]>([]);
  const [preview, setPreview] = useState<Awaited<ReturnType<typeof clinicSessionApi.preview>> | null>(null);
  const [publicNotice, setPublicNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [pageError, setPageError] = useState("");
  const [formError, setFormError] = useState("");

  async function load() {
    setLoading(true);
    setPageError("");
    try {
      const [sessionRows, departmentRows, doctorRows] = await Promise.all([
        clinicSessionApi.list({ limit: 100, offset: 0 }),
        doctorApi.departments(),
        doctorApi.list({ is_active: true }),
      ]);
      setSessions(sessionRows);
      setDepartments(departmentRows.filter((department) => department.is_active));
      setDoctors(doctorRows.filter((doctor) => doctor.is_active));
    } catch (error) {
      setPageError(errorMessage(error));
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  const activeDoctors = useMemo(
    () => doctors.filter((doctor) => !form.department_id || doctor.department_id === Number(form.department_id)),
    [doctors, form.department_id],
  );

  function resetDialog() {
    setMode(null);
    setSelected(null);
    setPreview(null);
    setFormError("");
    setPublicNotice("");
  }

  function closeDialog() {
    if (busy) return;
    resetDialog();
  }

  function openCreate() {
    setSelected(null);
    setForm(blankForm());
    setFormError("");
    setMode("edit");
  }

  function openEdit(session: ClinicSessionAdmin) {
    setSelected(session);
    setForm(toForm(session));
    setFormError("");
    setMode("edit");
  }

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setFormError("");
    try {
      const payload: ClinicSessionPayload = {
        department_id: Number(form.department_id),
        doctor_id: form.doctor_id ? Number(form.doctor_id) : null,
        display_title: form.display_title.trim(),
        starts_at: zonedDateTimeToIso(form.starts_at, form.timezone),
        ends_at: zonedDateTimeToIso(form.ends_at, form.timezone),
        timezone: form.timezone.trim(),
        location_name: form.location_name.trim(),
        public_note: form.public_note.trim() || null,
      };
      if (selected) {
        await clinicSessionApi.update(selected.id, {
          ...payload,
          expected_revision: selected.revision,
          change_reason: form.change_reason.trim() || undefined,
        });
        toast.success("Clinic session updated");
      } else {
        await clinicSessionApi.create(payload);
        toast.success("Draft clinic session created");
      }
      resetDialog();
      await load();
    } catch (error) {
      setFormError(errorMessage(error));
      if (errorMessage(error).toLowerCase().includes("changed")) {
        toast.error(errorMessage(error));
        resetDialog();
        await load();
      }
    } finally {
      setBusy(false);
    }
  }

  async function openPreview(session: ClinicSessionAdmin) {
    setSelected(session);
    setBusy(true);
    setFormError("");
    try {
      setPreview(await clinicSessionApi.preview(session.id));
      setMode("preview");
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function openEvents(session: ClinicSessionAdmin) {
    setSelected(session);
    setBusy(true);
    try {
      setEvents(await clinicSessionApi.events(session.id));
      setMode("events");
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function publish() {
    if (!selected) return;
    setBusy(true);
    try {
      await clinicSessionApi.publish(selected.id, selected.revision);
      toast.success("Clinic session published");
      resetDialog();
      await load();
    } catch (error) {
      toast.error(errorMessage(error));
      if (errorMessage(error).toLowerCase().includes("changed")) {
        toast.error(errorMessage(error));
        resetDialog();
        await load();
      }
    } finally {
      setBusy(false);
    }
  }

  async function cancelSession() {
    if (!selected || publicNotice.trim().length < 3) {
      setFormError("Write the patient-facing cancellation notice before continuing.");
      return;
    }
    setBusy(true);
    try {
      await clinicSessionApi.cancel(selected.id, selected.revision, publicNotice.trim());
      toast.success("Clinic session cancelled");
      resetDialog();
      await load();
    } catch (error) {
      setFormError(errorMessage(error));
      if (errorMessage(error).toLowerCase().includes("changed")) {
        toast.error(errorMessage(error));
        resetDialog();
        await load();
      }
    } finally {
      setBusy(false);
    }
  }

  function setField<K extends keyof SessionForm>(key: K, value: SessionForm[K]) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  return (
    <section className="space-y-5">
      <PageHeader
        eyebrow="Patient-facing sessions"
        title="Clinic sessions"
        actions={
          <Button onClick={openCreate}><Plus size={16} /> New draft session</Button>
        }
      />
      <Card className="border-amber-500/30 bg-amber-500/5">
        <CardContent className="flex items-start gap-3 pt-5 text-sm text-muted-foreground">
          <CalendarClock className="mt-0.5 shrink-0 text-amber-500" size={18} />
          <p className="m-0">Clinic sessions are managed separately from staff duties. Publishing changes the session status, but public access remains disabled until the hospital approves the patient-facing schedule.</p>
        </CardContent>
      </Card>

      {pageError ? (
        <Card><CardContent className="flex flex-col items-start gap-3 pt-5">
          <p role="alert" className="m-0 text-sm text-destructive">{pageError}</p>
          <Button variant="outline" onClick={() => void load()}><RefreshCw size={15} /> Try again</Button>
        </CardContent></Card>
      ) : null}

      {loading ? <p role="status" className="text-sm text-muted-foreground">Loading clinic sessions…</p> : null}
      {!loading && !pageError && sessions.length === 0 ? (
        <Card><CardContent className="py-10 text-center">
          <CalendarClock className="mx-auto mb-3 text-muted-foreground" size={28} />
          <p className="m-0 font-semibold">No clinic sessions yet</p>
          <p className="mb-4 mt-1 text-sm text-muted-foreground">Create a draft, review its patient-safe preview, then publish when approved.</p>
          <Button variant="outline" onClick={openCreate}><Plus size={15} /> Create a draft</Button>
        </CardContent></Card>
      ) : null}

      <div className="grid gap-3 lg:grid-cols-2">
        {sessions.map((session) => (
          <Card key={session.id} className="overflow-hidden">
            <CardHeader className="flex-row items-start justify-between gap-3 pb-3">
              <div className="min-w-0">
                <CardTitle className="break-words">{session.display_title}</CardTitle>
                <p className="mt-1 text-xs text-muted-foreground">Revision {session.revision} · {session.timezone}</p>
              </div>
              <span className={statusClass(session.status)}>{session.status}</span>
            </CardHeader>
            <CardContent>
              <div className="space-y-2 text-sm text-muted-foreground">
                <p className="flex items-start gap-2"><Clock3 size={16} className="mt-0.5 shrink-0" />{dateLabel(session.starts_at, session.timezone)} – {new Intl.DateTimeFormat("en-BD", { timeStyle: "short", timeZone: session.timezone }).format(new Date(session.ends_at))}</p>
                <p className="flex items-start gap-2"><MapPin size={16} className="mt-0.5 shrink-0" />{session.location_name}</p>
              </div>
              {session.public_note ? <p className="mt-3 border-t pt-3 text-sm text-muted-foreground">{session.public_note}</p> : null}
              <div className="mt-4 flex flex-wrap gap-2">
                {(session.status === "draft" || session.status === "published") ? (
                  <Button variant="outline" size="sm" onClick={() => openEdit(session)}>Edit</Button>
                ) : null}
                <Button variant="outline" size="sm" onClick={() => void openPreview(session)}><Eye size={14} /> Preview</Button>
                <Button variant="outline" size="sm" onClick={() => void openEvents(session)}><History size={14} /> History</Button>
                {session.status === "draft" ? <Button size="sm" onClick={() => { setSelected(session); setMode("publish"); }}>Publish</Button> : null}
                {session.status === "published" ? <Button size="sm" variant="destructive" onClick={() => { setSelected(session); setMode("cancel"); }}>Cancel</Button> : null}
              </div>
            </CardContent>
          </Card>
        ))}
      </div>

      {mode === "edit" ? (
        <Modal title={selected ? "Edit clinic session" : "Create clinic session draft"} close={closeDialog} busy={busy}>
          <div className="modal-head"><h2>{selected ? "Edit clinic session" : "Create draft session"}</h2><button className="tool" aria-label="Close" onClick={closeDialog}><X /></button></div>
          <form className="clinic-admin-form" onSubmit={save}>
            <div className="clinic-admin-form-grid">
              <div className="clinic-admin-field">
                <Label htmlFor="clinic-title">Public session title</Label>
                <Input id="clinic-title" required minLength={2} maxLength={160} value={form.display_title} onChange={(event) => setField("display_title", event.target.value)} />
              </div>
              <div className="clinic-admin-field">
                <Label htmlFor="clinic-department">Department</Label>
                <Select id="clinic-department" required value={form.department_id} onChange={(event) => {
                  setField("department_id", event.target.value);
                  setField("doctor_id", "");
                }}>
                  <option value="">Select a department</option>
                  {departments.map((department) => <option key={department.id} value={department.id}>{department.name}</option>)}
                </Select>
              </div>
              <div className="clinic-admin-field">
                <Label htmlFor="clinic-doctor">Doctor (optional)</Label>
                <Select id="clinic-doctor" value={form.doctor_id} onChange={(event) => setField("doctor_id", event.target.value)}>
                  <option value="">Department-wide session</option>
                  {activeDoctors.map((doctor) => <option key={doctor.id} value={doctor.id}>{doctor.name} · {doctor.designation}</option>)}
                </Select>
              </div>
              <div className="clinic-admin-field">
                <Label htmlFor="clinic-zone">IANA timezone</Label>
                <Input id="clinic-zone" required maxLength={64} placeholder="e.g. Asia/Dhaka" value={form.timezone} onChange={(event) => setField("timezone", event.target.value)} />
              </div>
              <div className="clinic-admin-field">
                <Label htmlFor="clinic-start">Starts at in selected timezone</Label>
                <Input id="clinic-start" type="datetime-local" required value={form.starts_at} onChange={(event) => setField("starts_at", event.target.value)} />
              </div>
              <div className="clinic-admin-field">
                <Label htmlFor="clinic-end">Ends at in selected timezone</Label>
                <Input id="clinic-end" type="datetime-local" required value={form.ends_at} onChange={(event) => setField("ends_at", event.target.value)} />
              </div>
              <div className="clinic-admin-field clinic-admin-field--wide">
                <Label htmlFor="clinic-location">Public location</Label>
                <Input id="clinic-location" required minLength={2} maxLength={160} value={form.location_name} onChange={(event) => setField("location_name", event.target.value)} />
              </div>
              <div className="clinic-admin-field clinic-admin-field--wide">
                <Label htmlFor="clinic-note">Patient-facing note (optional)</Label>
                <Textarea id="clinic-note" maxLength={500} value={form.public_note} onChange={(event) => setField("public_note", event.target.value)} />
              </div>
              {selected?.status === "published" ? (
                <div className="clinic-admin-field clinic-admin-field--wide">
                  <Label htmlFor="clinic-reason">Reason for changing a published session</Label>
                  <Textarea id="clinic-reason" required minLength={3} maxLength={500} value={form.change_reason} onChange={(event) => setField("change_reason", event.target.value)} />
                </div>
              ) : null}
            </div>
            {formError ? <p className="clinic-admin-error" role="alert">{formError}</p> : null}
            <p className="clinic-admin-hint">Times are converted using the selected timezone. Confirm the hospital timezone before publishing.</p>
            <div className="clinic-admin-actions"><Button type="button" variant="outline" disabled={busy} onClick={closeDialog}>Close</Button><Button disabled={busy}>{busy ? "Saving…" : selected ? "Save changes" : "Save draft"}</Button></div>
          </form>
        </Modal>
      ) : null}

      {mode === "preview" && preview ? (
        <Modal title="Patient-safe session preview" close={closeDialog}>
          <div className="modal-head"><h2>Patient-safe preview</h2><button className="tool" aria-label="Close preview" onClick={closeDialog}><X /></button></div>
          <div className="clinic-admin-preview">
            <span className={statusClass(preview.status)}>{preview.status}</span>
            <h3>{preview.title}</h3>
            <p><Clock3 size={16} />{dateLabel(preview.starts_at, preview.timezone)} – {new Intl.DateTimeFormat("en-BD", { timeStyle: "short", timeZone: preview.timezone }).format(new Date(preview.ends_at))}</p>
            <p><MapPin size={16} />{preview.location}</p>
            {preview.public_note ? <p className="clinic-admin-preview-note">{preview.public_note}</p> : null}
          </div>
          <div className="clinic-admin-actions"><Button variant="outline" onClick={closeDialog}>Done</Button></div>
        </Modal>
      ) : null}

      {mode === "publish" && selected ? (
        <Modal title="Confirm clinic session publication" close={closeDialog} busy={busy}>
          <div className="modal-head"><h2>Publish this clinic session?</h2><button className="tool" aria-label="Close" onClick={closeDialog}><X /></button></div>
          <p className="clinic-admin-confirm-copy">This records an explicit publication by you. Public schedule access remains controlled by the environment feature flag.</p>
          <div className="clinic-admin-actions"><Button variant="outline" disabled={busy} onClick={closeDialog}>Review later</Button><Button disabled={busy} onClick={() => void publish()}>{busy ? "Publishing…" : "Confirm publish"}</Button></div>
        </Modal>
      ) : null}

      {mode === "cancel" && selected ? (
        <Modal title="Cancel clinic session" close={closeDialog} busy={busy}>
          <div className="modal-head"><h2>Cancel clinic session</h2><button className="tool" aria-label="Close" onClick={closeDialog}><X /></button></div>
          <p className="clinic-admin-confirm-copy">The internal cancellation reason is not requested here. Enter only the notice approved for patients.</p>
          <div className="clinic-admin-field"><Label htmlFor="cancel-notice">Patient-facing cancellation notice</Label><Textarea id="cancel-notice" required minLength={3} maxLength={300} value={publicNotice} onChange={(event) => setPublicNotice(event.target.value)} /></div>
          {formError ? <p className="clinic-admin-error" role="alert">{formError}</p> : null}
          <div className="clinic-admin-actions"><Button variant="outline" disabled={busy} onClick={closeDialog}>Keep session</Button><Button variant="destructive" disabled={busy} onClick={() => void cancelSession()}>{busy ? "Cancelling…" : "Confirm cancellation"}</Button></div>
        </Modal>
      ) : null}

      {mode === "events" && selected ? (
        <Modal title="Clinic session history" close={closeDialog}>
          <div className="modal-head"><h2>Session history</h2><button className="tool" aria-label="Close history" onClick={closeDialog}><X /></button></div>
          <div className="clinic-admin-event-list">
            {events.length ? events.map((event) => (
              <article className="clinic-admin-event" key={event.id}>
                <div><strong>{event.action.replace("clinic_session.", "").replace(/_/g, " ")}</strong><span>Revision {event.revision}</span></div>
                <time>{new Date(event.created_at).toLocaleString()}</time>
                {event.change_reason ? <p>Reason: {event.change_reason}</p> : null}
              </article>
            )) : <p className="text-sm text-muted-foreground">No change events recorded.</p>}
          </div>
          <div className="clinic-admin-actions"><Button variant="outline" onClick={closeDialog}>Close history</Button></div>
        </Modal>
      ) : null}
    </section>
  );
}
