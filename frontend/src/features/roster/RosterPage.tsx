import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import FullCalendar from "@fullcalendar/react";
import dayGridPlugin from "@fullcalendar/daygrid";
import interactionPlugin from "@fullcalendar/interaction";
import { format } from "date-fns";
import { AlertTriangle, CheckCircle2, Download, FileSpreadsheet, Info, MessageSquare, Printer, RefreshCw, Save, UserSearch, X } from "lucide-react";
import { toast } from "sonner";

import { errorMessage } from "@/api/client";
import { doctorApi, rosterApi } from "@/api/endpoints";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { useKeyboardShortcuts } from "@/hooks/useKeyboardShortcuts";
import { isAdminRole } from "@/lib/roles";
import { cn, downloadBlob, formatMonth, MONTH_OPTIONS, YEAR_OPTIONS } from "@/lib/utils";
import { useAuthStore } from "@/store/authStore";
import type { Doctor, DutyAssignment, DutyType, MonthlySummary, ReplacementCandidate, RosterConflict } from "@/types/api";

const dutyTypes: DutyType[] = [
  "Emergency Morning",
  "Emergency Evening",
  "Emergency Night",
  "Indoor Morning",
  "Indoor Night",
  "Outdoor"
];

const dutyColors: Record<DutyType, string> = {
  "Emergency Morning": "#ef4444",
  "Emergency Evening": "#f97316",
  "Emergency Night": "#be123c",
  "Indoor Morning": "#14b8a6",
  "Indoor Night": "#0ea5e9",
  Outdoor: "#f59e0b"
};

const noShortcuts: Record<string, () => void> = {};

export function RosterPage() {
  const today = new Date();
  const user = useAuthStore((state) => state.user);
  const canManageRoster = isAdminRole(user?.role);
  const [month, setMonth] = useState(today.getMonth() + 1);
  const [year, setYear] = useState(today.getFullYear());
  const [assignments, setAssignments] = useState<DutyAssignment[]>([]);
  const [conflicts, setConflicts] = useState<RosterConflict[]>([]);
  const [summary, setSummary] = useState<MonthlySummary | null>(null);
  const [doctors, setDoctors] = useState<Doctor[]>([]);
  const [doctorFilter, setDoctorFilter] = useState("");
  const [departmentFilter, setDepartmentFilter] = useState("");
  const [conflictSeverityFilter, setConflictSeverityFilter] = useState<"all" | "high" | "medium">("all");
  const [generating, setGenerating] = useState(false);
  const [confirmModalOpen, setConfirmModalOpen] = useState(false);
  const [copyingDigest, setCopyingDigest] = useState(false);
  const [replacements, setReplacements] = useState<ReplacementCandidate[]>([]);
  const [loadingReplacements, setLoadingReplacements] = useState(false);
  const [manual, setManual] = useState({
    doctor_id: 0,
    duty_date: today.toISOString().slice(0, 10),
    duty_type: "Emergency Morning" as DutyType,
    notes: ""
  });

  const load = useCallback(async () => {
    try {
      const [assignmentRows, conflictRows, summaryRow, doctorRows] = await Promise.all([
        rosterApi.list(month, year, {
          doctor_id: doctorFilter ? Number(doctorFilter) : undefined,
          department_id: departmentFilter ? Number(departmentFilter) : undefined
        }),
        rosterApi.conflicts(month, year),
        rosterApi.summary(month, year),
        doctorApi.list({ is_active: true })
      ]);
      setAssignments(assignmentRows);
      setConflicts(conflictRows);
      setSummary(summaryRow);
      setDoctors(doctorRows);
      if (!manual.doctor_id && doctorRows[0]) {
        setManual((current) => ({ ...current, doctor_id: doctorRows[0].id }));
      }
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }, [departmentFilter, doctorFilter, manual.doctor_id, month, year]);

  useEffect(() => {
    load();
  }, [load]);

  const generate = useCallback(async () => {
    setGenerating(true);
    setConfirmModalOpen(false);
    try {
      const result = await rosterApi.generate({
        month,
        year,
        overwrite: true,
        preserve_manual_overrides: true,
        seed: Number(`${year}${String(month).padStart(2, "0")}`)
      });
      toast.success(`Generated ${result.assignments_created} duty assignments`);
      if (result.conflicts.length) {
        toast.warning(`${result.conflicts.length} roster conflicts need review`);
      }
      load();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setGenerating(false);
    }
  }, [load, month, year]);

  const handleGenerateClick = useCallback(() => {
    if (assignments.length > 0) {
      setConfirmModalOpen(true);
    } else {
      void generate();
    }
  }, [assignments.length, generate]);

  const shortcuts = useMemo<Record<string, () => void>>(() => {
    if (!canManageRoster) {
      return noShortcuts;
    }
    return {
      "Ctrl+G": () => {
        handleGenerateClick();
      }
    };
  }, [canManageRoster, handleGenerateClick]);
  useKeyboardShortcuts(shortcuts);

  const eventData = useMemo(
    () =>
      assignments.map((assignment) => {
        const conflict = conflicts.some(
          (item) => item.duty_date === assignment.duty_date && (!item.duty_type || item.duty_type === assignment.duty_type)
        );
        return {
          id: String(assignment.id),
          title: `${assignment.duty_type}: ${assignment.doctor.name}`,
          start: assignment.duty_date,
          backgroundColor: dutyColors[assignment.duty_type],
          borderColor: "transparent",
          classNames: conflict ? ["roster-conflict"] : [],
          extendedProps: {
            doctor_id: assignment.doctor_id,
            duty_type: assignment.duty_type
          }
        };
      }),
    [assignments, conflicts]
  );

  async function submitManual(event: FormEvent) {
    event.preventDefault();
    try {
      await rosterApi.manualOverride({ ...manual, force: true });
      toast.success("Manual override saved");
      load();
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  async function exportRoster(type: "xlsx" | "pdf") {
    try {
      const blob = await rosterApi.exportFile(month, year, type);
      downloadBlob(blob, `hospital-roster-${year}-${String(month).padStart(2, "0")}.${type}`);
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  async function copyWhatsAppDigest() {
    setCopyingDigest(true);
    try {
      const targetDate = manual.duty_date || `${year}-${String(month).padStart(2, "0")}-01`;
      const digest = await rosterApi.whatsappDigest(targetDate, "bn");
      await navigator.clipboard.writeText(digest.message);
      toast.success(`Copied WhatsApp shift digest for ${digest.target_date}`);
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setCopyingDigest(false);
    }
  }

  async function findReplacements() {
    setLoadingReplacements(true);
    try {
      const candidates = await rosterApi.replacements({
        duty_date: manual.duty_date,
        duty_type: manual.duty_type
      });
      setReplacements(candidates);
      if (!candidates.length) {
        toast.warning("No zero-conflict replacement doctors found for this slot.");
      }
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setLoadingReplacements(false);
    }
  }

  const filteredConflicts = useMemo(() => {
    if (conflictSeverityFilter === "all") return conflicts;
    return conflicts.filter((c) => c.severity === conflictSeverityFilter);
  }, [conflicts, conflictSeverityFilter]);

  const highConflictCount = useMemo(() => conflicts.filter((c) => c.severity === "high").length, [conflicts]);
  const mediumConflictCount = useMemo(() => conflicts.filter((c) => c.severity === "medium").length, [conflicts]);

  return (
    <div>
      <PageHeader
        eyebrow="Monthly Roster Generator"
        title={formatMonth(month, year)}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Select className="w-36" value={month} onChange={(event) => setMonth(Number(event.target.value))}>
              {MONTH_OPTIONS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </Select>
            <Select className="w-28" value={year} onChange={(event) => setYear(Number(event.target.value))}>
              {YEAR_OPTIONS.map((y) => (
                <option key={y} value={y}>
                  {y}
                </option>
              ))}
            </Select>
            {canManageRoster ? (
              <Button onClick={handleGenerateClick} disabled={generating}>
                <RefreshCw className={cn("h-4 w-4", generating && "animate-spin")} />
                {generating ? "Generating" : "Generate"}
              </Button>
            ) : null}
            <Button variant="secondary" onClick={() => exportRoster("xlsx")}>
              <FileSpreadsheet className="h-4 w-4" />
              Excel
            </Button>
            <Button variant="secondary" onClick={() => exportRoster("pdf")}>
              <Download className="h-4 w-4" />
              PDF
            </Button>
            <Button variant="outline" onClick={copyWhatsAppDigest} disabled={copyingDigest}>
              <MessageSquare className="h-4 w-4" />
              {copyingDigest ? "Copying" : "WhatsApp"}
            </Button>
            <Button variant="outline" onClick={() => window.print()}>
              <Printer className="h-4 w-4" />
              Print
            </Button>
          </div>
        }
      />

      {confirmModalOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm p-4 animate-in fade-in duration-150">
          <Card className="max-w-md w-full border-amber-500/30 bg-background shadow-2xl">
            <CardHeader className="flex flex-row items-start justify-between pb-2">
              <div className="flex items-center gap-2.5">
                <AlertTriangle className="h-5 w-5 text-amber-400" />
                <CardTitle className="text-lg">Regenerate Monthly Roster?</CardTitle>
              </div>
              <Button variant="ghost" size="icon" className="h-6 w-6" onClick={() => setConfirmModalOpen(false)}>
                <X className="h-4 w-4" />
              </Button>
            </CardHeader>
            <CardContent className="space-y-4 pt-2">
              <p className="text-sm text-muted-foreground">
                There are already <span className="font-semibold text-foreground">{assignments.length} duty assignments</span> scheduled for{" "}
                <span className="font-semibold text-foreground">{formatMonth(month, year)}</span>.
              </p>
              <p className="text-sm text-muted-foreground">
                Regenerating will recalculate the entire shift schedule using fairness scoring and department constraints. Any manual overrides flagged as preserved will be kept.
              </p>
              <div className="flex gap-2 justify-end pt-2">
                <Button variant="secondary" onClick={() => setConfirmModalOpen(false)}>
                  Cancel
                </Button>
                <Button onClick={generate} disabled={generating}>
                  <RefreshCw className="mr-2 h-4 w-4" />
                  Confirm & Regenerate
                </Button>
              </div>
            </CardContent>
          </Card>
        </div>
      )}

      <section className="mb-6 grid gap-4 md:grid-cols-2 xl:grid-cols-5">
        <Card>
          <CardContent className="p-4">
            <p className="text-sm text-muted-foreground">Total duties</p>
            <p className="mt-1 text-2xl font-bold">{summary?.total_duties ?? 0}</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-sm text-muted-foreground">Emergency</p>
            <p className="mt-1 text-2xl font-bold">{summary?.emergency_duties ?? 0}</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-sm text-muted-foreground">Indoor</p>
            <p className="mt-1 text-2xl font-bold">{summary?.indoor_duties ?? 0}</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-sm text-muted-foreground">Outdoor</p>
            <p className="mt-1 text-2xl font-bold">{summary?.outdoor_duties ?? 0}</p>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="p-4">
            <p className="text-sm text-muted-foreground">Overtime hours</p>
            <p className="mt-1 text-2xl font-bold">{summary?.overtime_hours ?? 0}</p>
          </CardContent>
        </Card>
      </section>

      <section className={cn("grid gap-6", canManageRoster ? "2xl:grid-cols-[1fr_420px]" : "")}>
        <Card className="print-surface min-w-0">
          <CardHeader>
            <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
              <CardTitle>Scheduler</CardTitle>
              <div className="no-print flex flex-col gap-2 sm:flex-row">
                <Select className="w-56" value={departmentFilter} onChange={(event) => setDepartmentFilter(event.target.value)}>
                  <option value="">All departments</option>
                  {Array.from(new Map(doctors.map((doctor) => [doctor.department.id, doctor.department])).values()).map((department) => (
                    <option key={department.id} value={department.id}>
                      {department.name}
                    </option>
                  ))}
                </Select>
                <Select className="w-56" value={doctorFilter} onChange={(event) => setDoctorFilter(event.target.value)}>
                  <option value="">All doctors</option>
                  {doctors.map((doctor) => (
                    <option key={doctor.id} value={doctor.id}>
                      {doctor.name}
                    </option>
                  ))}
                </Select>
              </div>
            </div>
          </CardHeader>
          <CardContent>
            <FullCalendar
              key={`${year}-${month}`}
              plugins={[dayGridPlugin, interactionPlugin]}
              initialView="dayGridMonth"
              initialDate={`${year}-${String(month).padStart(2, "0")}-01`}
              height="auto"
              editable={canManageRoster}
              events={eventData}
              headerToolbar={{ left: "prev,next today", center: "title", right: "dayGridMonth" }}
              eventDrop={async (info) => {
                if (!canManageRoster) {
                  info.revert();
                  return;
                }
                const dutyType = info.event.extendedProps.duty_type as DutyType;
                const doctorId = Number(info.event.extendedProps.doctor_id);
                const dutyDate = info.event.start ? format(info.event.start, "yyyy-MM-dd") : "";
                try {
                  await rosterApi.manualOverride({ doctor_id: doctorId, duty_date: dutyDate, duty_type: dutyType, force: true });
                  toast.success("Roster updated");
                  load();
                } catch (error) {
                  info.revert();
                  toast.error(errorMessage(error));
                }
              }}
            />
          </CardContent>
        </Card>

        {canManageRoster ? (
          <div className="space-y-6">
            <Card>
              <CardHeader>
                <CardTitle>Manual Override</CardTitle>
              </CardHeader>
              <CardContent>
                <form className="space-y-4" onSubmit={submitManual}>
                  <div className="space-y-2">
                    <Label>Doctor</Label>
                    <Select value={manual.doctor_id} onChange={(event) => setManual({ ...manual, doctor_id: Number(event.target.value) })}>
                      {doctors.map((doctor) => (
                        <option key={doctor.id} value={doctor.id}>
                          {doctor.name}
                        </option>
                      ))}
                    </Select>
                  </div>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="space-y-2">
                      <Label>Date</Label>
                      <Input type="date" value={manual.duty_date} onChange={(event) => setManual({ ...manual, duty_date: event.target.value })} />
                    </div>
                    <div className="space-y-2">
                      <Label>Duty</Label>
                      <Select value={manual.duty_type} onChange={(event) => setManual({ ...manual, duty_type: event.target.value as DutyType })}>
                        {dutyTypes.map((dutyType) => (
                          <option key={dutyType} value={dutyType}>
                            {dutyType}
                          </option>
                        ))}
                      </Select>
                    </div>
                  </div>
                  <div className="space-y-2">
                    <Label>Notes</Label>
                    <Textarea value={manual.notes} onChange={(event) => setManual({ ...manual, notes: event.target.value })} />
                  </div>
                  <div className="flex flex-col gap-2">
                    <Button type="button" variant="secondary" className="w-full" onClick={findReplacements} disabled={loadingReplacements}>
                      <UserSearch className="h-4 w-4" />
                      {loadingReplacements ? "Checking eligible doctors..." : "Find conflict-free cover"}
                    </Button>
                    {replacements.length > 0 && (
                      <div className="rounded-md border bg-background/60 p-2.5 space-y-1.5">
                        <p className="text-xs font-medium text-muted-foreground">Eligible replacements (click to select):</p>
                        <div className="flex flex-wrap gap-1.5">
                          {replacements.map((cand) => (
                            <button
                              key={cand.doctor_id}
                              type="button"
                              onClick={() => setManual({ ...manual, doctor_id: cand.doctor_id })}
                              className={cn(
                                "rounded border px-2 py-1 text-left text-xs transition-colors",
                                manual.doctor_id === cand.doctor_id
                                  ? "border-emerald-500 bg-emerald-500/15 text-emerald-300"
                                  : "border-border hover:bg-secondary"
                              )}
                            >
                              <span className="font-semibold">{cand.doctor_name}</span> ({cand.monthly_duties}/{cand.max_monthly_duty})
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                    <Button className="w-full">
                      <Save className="h-4 w-4" />
                      Save override
                    </Button>
                  </div>
                </form>
              </CardContent>
            </Card>

            <Card>
              <CardHeader className="pb-3">
                <div className="flex items-center justify-between">
                  <CardTitle>Conflict Monitor</CardTitle>
                  {conflicts.length > 0 && (
                    <div className="flex gap-1 text-xs">
                      <button
                        className={cn("px-2 py-0.5 rounded", conflictSeverityFilter === "all" ? "bg-secondary font-semibold" : "text-muted-foreground")}
                        onClick={() => setConflictSeverityFilter("all")}
                      >
                        All ({conflicts.length})
                      </button>
                      {highConflictCount > 0 && (
                        <button
                          className={cn("px-2 py-0.5 rounded text-rose-400", conflictSeverityFilter === "high" ? "bg-rose-500/20 font-semibold" : "")}
                          onClick={() => setConflictSeverityFilter("high")}
                        >
                          High ({highConflictCount})
                        </button>
                      )}
                      {mediumConflictCount > 0 && (
                        <button
                          className={cn("px-2 py-0.5 rounded text-amber-400", conflictSeverityFilter === "medium" ? "bg-amber-500/20 font-semibold" : "")}
                          onClick={() => setConflictSeverityFilter("medium")}
                        >
                          Medium ({mediumConflictCount})
                        </button>
                      )}
                    </div>
                  )}
                </div>
              </CardHeader>
              <CardContent className="max-h-[420px] space-y-3 overflow-y-auto">
                {filteredConflicts.map((conflict, index) => (
                  <div key={`${conflict.code}-${index}`} className="rounded-md border bg-background/70 p-3">
                    <div className="mb-2 flex items-center justify-between gap-3">
                      <Badge variant={conflict.severity === "high" ? "destructive" : "warning"}>{conflict.code}</Badge>
                      <span className="text-xs text-muted-foreground">{conflict.duty_date}</span>
                    </div>
                    <p className="text-sm text-muted-foreground">{conflict.message}</p>
                  </div>
                ))}
                {!conflicts.length ? (
                  <div className="py-8 text-center text-emerald-400">
                    <CheckCircle2 className="mx-auto h-8 w-8 mb-2 opacity-80" />
                    <p className="font-semibold text-sm">Zero Conflicts Detected</p>
                    <p className="text-xs text-muted-foreground mt-1">All shift assignments comply with leave, rest, and coverage constraints.</p>
                  </div>
                ) : null}
              </CardContent>
            </Card>
          </div>
        ) : null}
      </section>

      <section className="mt-6">
        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <CardTitle>Monthly Summary</CardTitle>
              <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                <Info className="h-3.5 w-3.5" />
                <span>Fairness score (0–100) reflects balanced distribution across weekends and night shifts</span>
              </div>
            </div>
          </CardHeader>
          <CardContent>
            <div className="overflow-x-auto">
              <table className="w-full min-w-[820px] text-sm">
                <thead className="text-left text-muted-foreground">
                  <tr>
                    <th className="border-b p-3 font-medium">Doctor</th>
                    <th className="border-b p-3 font-medium">Department</th>
                    <th className="border-b p-3 font-medium">Emergency</th>
                    <th className="border-b p-3 font-medium">Indoor</th>
                    <th className="border-b p-3 font-medium">Outdoor</th>
                    <th className="border-b p-3 font-medium">Night</th>
                    <th className="border-b p-3 font-medium">Total</th>
                    <th className="border-b p-3 font-medium text-emerald-400">Fairness</th>
                  </tr>
                </thead>
                <tbody>
                  {(summary?.by_doctor ?? []).map((row) => (
                    <tr key={String(row.doctor_id)} className="hover:bg-secondary/40">
                      <td className="border-b p-3 font-semibold">{row.doctor_name}</td>
                      <td className="border-b p-3">{row.department}</td>
                      <td className="border-b p-3">{row.emergency}</td>
                      <td className="border-b p-3">{row.indoor}</td>
                      <td className="border-b p-3">{row.outdoor}</td>
                      <td className="border-b p-3">{row.night}</td>
                      <td className="border-b p-3">{row.total}</td>
                      <td className="border-b p-3 font-medium text-emerald-400">{row.fairness_score}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </CardContent>
        </Card>
      </section>
    </div>
  );
}
