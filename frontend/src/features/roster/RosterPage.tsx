import { FormEvent, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Modal } from "@/components/ui/Modal";
import { ScheduleBoard } from "./ScheduleBoard";
import { format } from "date-fns";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Copy,
  Download,
  FileSpreadsheet,
  Info,
  Printer,
  RefreshCw,
  Save,
  UserSearch,
  X
} from "lucide-react";
import { toast } from "sonner";

import { apiErrorInfo, errorMessage } from "@/api/client";
import { doctorApi, rosterApi } from "@/api/endpoints";
import { PageHeader } from "@/components/layout/PageHeader";
import { DraftPublicationPanel } from "@/features/roster/DraftPublicationPanel";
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
import type {
  Doctor,
  DutyAssignment,
  DutyType,
  MonthlySummary,
  ReplacementCandidate,
  RosterConflict,
  RosterEditOperation,
  RosterEditPayload,
  RosterEditPreview,
  RosterGenerationImpact
} from "@/types/api";

const dutyTypes: DutyType[] = [
  "Emergency Morning",
  "Emergency Evening",
  "Emergency Night",
  "Indoor Morning",
  "Indoor Night",
  "Outdoor"
];

const editOperationLabels: Record<RosterEditOperation, string> = {
  assign: "Assignment",
  move: "Move",
  replace: "Replacement",
  swap: "Swap"
};

const noShortcuts: Record<string, () => void> = {};

function periodKey(month: number, year: number) {
  return `${year}-${String(month).padStart(2, "0")}`;
}

function formatDutyItem(item: Record<string, unknown>): string {
  const date = typeof item.duty_date === "string" ? item.duty_date : "";
  const type = typeof item.duty_type === "string" ? item.duty_type : "";
  const doctor = typeof item.doctor_name === "string" ? item.doctor_name : "";
  return [date, type, doctor].filter(Boolean).join(" · ");
}

function formatDutyRecord(value: unknown): string {
  if (!value || typeof value !== "object") return "";
  return formatDutyItem(value as Record<string, unknown>);
}

function formatChangedDuty(item: Record<string, unknown>): string {
  return `${formatDutyRecord(item.before)} → ${formatDutyRecord(item.after)}`;
}

function DutyList({ title, items }: { title: string; items: Array<Record<string, unknown>> }) {
  if (!items.length) return null;
  return (
    <div className="space-y-1">
      <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">{title}</p>
      <ul className="space-y-1 text-xs text-foreground/90">
        {items.map((item, index) => (
          <li key={`${title}-${index}`} className="rounded border bg-background/60 px-2 py-1">
            {formatDutyItem(item)}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function RosterPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const [today] = useState(() => new Date());
  const todayStr = format(today, "yyyy-MM-dd");
  const user = useAuthStore((state) => state.user);
  const canManageRoster = isAdminRole(user?.role);

  const defaultMonth = today.getMonth() + 1;
  const defaultYear = today.getFullYear();
  const rawMonth = Number(searchParams.get("month"));
  const rawYear = Number(searchParams.get("year"));
  const month = Number.isInteger(rawMonth) && rawMonth >= 1 && rawMonth <= 12 ? rawMonth : defaultMonth;
  const year = Number.isInteger(rawYear) && rawYear >= 2020 && rawYear <= 2100 ? rawYear : defaultYear;
  const periodStart = `${year}-${String(month).padStart(2, "0")}-01`;
  const daysInMonth = new Date(year, month, 0).getDate();
  const periodEnd = `${year}-${String(month).padStart(2, "0")}-${String(daysInMonth).padStart(2, "0")}`;
  const defaultPeriodDate = todayStr >= periodStart && todayStr <= periodEnd ? todayStr : periodStart;

  const [assignments, setAssignments] = useState<DutyAssignment[]>([]);
  const [conflicts, setConflicts] = useState<RosterConflict[]>([]);
  const [summary, setSummary] = useState<MonthlySummary | null>(null);
  const [doctors, setDoctors] = useState<Doctor[]>([]);
  const [revision, setRevision] = useState(0);
  const [loading, setLoading] = useState(false);
  const [doctorFilter, setDoctorFilter] = useState("");
  const [departmentFilter, setDepartmentFilter] = useState("");
  const [conflictSeverityFilter, setConflictSeverityFilter] = useState<"all" | "high" | "medium">("all");
  const [generating, setGenerating] = useState(false);
  const [impactModalOpen, setImpactModalOpen] = useState(false);
  const [impact, setImpact] = useState<RosterGenerationImpact | null>(null);
  const [impactLoading, setImpactLoading] = useState(false);
  const [impactError, setImpactError] = useState("");
  const [generatedDraftId, setGeneratedDraftId] = useState<number | null>(null);
  const [digestModalOpen, setDigestModalOpen] = useState(false);
  const [digestDate, setDigestDate] = useState(defaultPeriodDate);
  const [digestTargetDate, setDigestTargetDate] = useState(defaultPeriodDate);
  const [digestMessage, setDigestMessage] = useState("");
  const [digestLoading, setDigestLoading] = useState(false);
  const [copyingDigest, setCopyingDigest] = useState(false);
  const [assignReplacements, setAssignReplacements] = useState<ReplacementCandidate[]>([]);
  const [loadingAssignReplacements, setLoadingAssignReplacements] = useState(false);
  const [replacements, setReplacements] = useState<ReplacementCandidate[]>([]);
  const [loadingReplacements, setLoadingReplacements] = useState(false);
  const [selectedAssignmentId, setSelectedAssignmentId] = useState<number | null>(null);
  const [editMode, setEditMode] = useState<"move" | "replace" | "swap">("move");
  const [moveDate, setMoveDate] = useState(defaultPeriodDate);
  const [moveDutyType, setMoveDutyType] = useState<DutyType>("Emergency Morning");
  const [replaceDoctorId, setReplaceDoctorId] = useState(0);
  const [swapTargetId, setSwapTargetId] = useState(0);
  const [pendingEdit, setPendingEdit] = useState<{ payload: RosterEditPayload; preview: RosterEditPreview } | null>(null);
  const [previewLoading, setPreviewLoading] = useState(false);
  const [savingEdit, setSavingEdit] = useState(false);
  const [manual, setManual] = useState({
    doctor_id: 0,
    duty_date: defaultPeriodDate,
    duty_type: "Emergency Morning" as DutyType,
    notes: ""
  });

  const loadRequestRef = useRef(0);
  const impactRequestRef = useRef(0);
  const digestRequestRef = useRef(0);
  const digestTextareaRef = useRef<HTMLTextAreaElement>(null);

  const selectedAssignment = assignments.find((item) => item.id === selectedAssignmentId) ?? null;
  const swapTargets = assignments.filter((item) => item.id !== selectedAssignmentId);

  useEffect(() => {
    if (searchParams.get("month") !== String(month) || searchParams.get("year") !== String(year)) {
      const next = new URLSearchParams(searchParams);
      next.set("month", String(month));
      next.set("year", String(year));
      setSearchParams(next, { replace: true });
    }
  }, [month, searchParams, setSearchParams, year]);

  useEffect(() => {
    loadRequestRef.current += 1;
    impactRequestRef.current += 1;
    digestRequestRef.current += 1;
    setManual((current) =>
      current.duty_date >= periodStart && current.duty_date <= periodEnd
        ? current
        : { ...current, duty_date: defaultPeriodDate }
    );
    setDigestDate((current) => (current >= periodStart && current <= periodEnd ? current : defaultPeriodDate));
    setDigestMessage("");
    setDigestModalOpen(false);
    setDigestLoading(false);
    setImpactModalOpen(false);
    setImpact(null);
    setImpactError("");
    setImpactLoading(false);
    setGeneratedDraftId(null);
    setSelectedAssignmentId(null);
    setPendingEdit(null);
    setAssignReplacements([]);
    setReplacements([]);
    setReplaceDoctorId(0);
    setSwapTargetId(0);
  }, [defaultPeriodDate, periodEnd, periodStart]);

  useEffect(() => {
    setSelectedAssignmentId(null);
    setPendingEdit(null);
    setReplacements([]);
    setSwapTargetId(0);
  }, [departmentFilter, doctorFilter]);

  const load = useCallback(async () => {
    const requestId = ++loadRequestRef.current;
    setLoading(true);
    try {
      if (canManageRoster) {
        const listParams = {
          doctor_id: doctorFilter ? Number(doctorFilter) : undefined,
          department_id: departmentFilter ? Number(departmentFilter) : undefined
        };
        const [assignmentRows, conflictRows, summaryRow, doctorRows, revisionRow] = await Promise.all([
          rosterApi.list(month, year, listParams),
          rosterApi.conflicts(month, year),
          rosterApi.summary(month, year),
          doctorApi.list({ is_active: true }),
          rosterApi.revision(month, year)
        ]);
        if (loadRequestRef.current !== requestId) return;
        setAssignments(assignmentRows);
        setConflicts(conflictRows);
        setSummary(summaryRow);
        setDoctors(doctorRows);
        setRevision(revisionRow.revision);
        setManual((current) =>
          current.doctor_id || !doctorRows[0] ? current : { ...current, doctor_id: doctorRows[0].id }
        );
      } else {
        const [assignmentRows, revisionRow] = await Promise.all([
          rosterApi.list(month, year),
          rosterApi.revision(month, year)
        ]);
        if (loadRequestRef.current !== requestId) return;
        setAssignments(assignmentRows);
        setConflicts([]);
        setSummary(null);
        setDoctors([]);
        setRevision(revisionRow.revision);
      }
    } catch (error) {
      if (loadRequestRef.current !== requestId) return;
      toast.error(errorMessage(error));
    } finally {
      if (loadRequestRef.current === requestId) setLoading(false);
    }
  }, [canManageRoster, departmentFilter, doctorFilter, month, year]);

  useEffect(() => {
    void load();
  }, [load]);

  const setPeriod = useCallback(
    (nextMonth: number, nextYear: number) => {
      const next = new URLSearchParams(searchParams);
      next.set("month", String(nextMonth));
      next.set("year", String(nextYear));
      setSearchParams(next);
    },
    [searchParams, setSearchParams]
  );

  const shiftPeriod = useCallback(
    (delta: number) => {
      const target = new Date(year, month - 1 + delta, 1);
      setPeriod(target.getMonth() + 1, target.getFullYear());
    },
    [month, setPeriod, year]
  );

  const goToday = useCallback(() => {
    setPeriod(today.getMonth() + 1, today.getFullYear());
  }, [setPeriod, today]);

  const openGenerateModal = useCallback(async () => {
    const requestId = ++impactRequestRef.current;
    setImpactModalOpen(true);
    setImpact(null);
    setImpactError("");
    setImpactLoading(true);
    try {
      const data = await rosterApi.generationImpact(month, year);
      if (impactRequestRef.current !== requestId) return;
      setImpact(data);
    } catch (error) {
      if (impactRequestRef.current !== requestId) return;
      setImpactError(errorMessage(error));
    } finally {
      if (impactRequestRef.current === requestId) setImpactLoading(false);
    }
  }, [month, year]);

  const shortcuts = useMemo<Record<string, () => void>>(() => {
    if (!canManageRoster) return noShortcuts;
    return {
      "Ctrl+G": () => {
        void openGenerateModal();
      }
    };
  }, [canManageRoster, openGenerateModal]);
  useKeyboardShortcuts(shortcuts);

  async function generate() {
    if (generating || !impact) return;
    setGenerating(true);
    try {
      const result = await rosterApi.generateDraft({
        month,
        year,
        preserve_manual_overrides: true,
        seed: Number(`${year}${String(month).padStart(2, "0")}`)
      });
      toast.success(
        `Draft #${result.draft.id} prepared with ${result.assignments.length} assignments. Published roster is unchanged.`
      );
      if (result.comparison.blocking_reasons.length) {
        toast.warning(`${result.comparison.blocking_reasons.length} blocker(s) need review before publishing.`);
      }
      setImpactModalOpen(false);
      setPendingEdit(null);
      setGeneratedDraftId(result.draft.id);
      await load();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setGenerating(false);
    }
  }

  const loadDigest = useCallback(async (targetDate: string) => {
    const requestId = ++digestRequestRef.current;
    setDigestLoading(true);
    try {
      const digest = await rosterApi.whatsappDigest(targetDate, "bn");
      if (digestRequestRef.current !== requestId) return;
      setDigestMessage(digest.message);
      setDigestTargetDate(digest.target_date);
    } catch (error) {
      if (digestRequestRef.current !== requestId) return;
      toast.error(errorMessage(error));
    } finally {
      if (digestRequestRef.current === requestId) setDigestLoading(false);
    }
  }, []);

  function openDigestModal() {
    setDigestModalOpen(true);
    void loadDigest(digestDate);
  }

  function changeDigestDate(value: string) {
    if (!value) return;
    setDigestDate(value);
    setDigestMessage("");
    void loadDigest(value);
  }

  async function copyDigest() {
    if (!digestMessage) return;
    setCopyingDigest(true);
    try {
      if (!window.navigator.clipboard?.writeText) {
        throw new Error("Clipboard is unavailable in this browser.");
      }
      await window.navigator.clipboard.writeText(digestMessage);
      toast.success(`Copied daily roster for ${digestTargetDate}`);
    } catch {
      const textarea = digestTextareaRef.current;
      if (textarea) {
        textarea.focus();
        textarea.select();
      }
      toast.error("Clipboard unavailable. The roster text is selected — press Ctrl+C or long-press to copy.");
    } finally {
      setCopyingDigest(false);
    }
  }

  async function findAssignReplacements() {
    if (manual.duty_date < periodStart || manual.duty_date > periodEnd) {
      toast.error(`Choose a date within ${formatMonth(month, year)}.`);
      return;
    }
    setLoadingAssignReplacements(true);
    try {
      const candidates = await rosterApi.replacements({
        duty_date: manual.duty_date,
        duty_type: manual.duty_type,
        limit: 20
      });
      setAssignReplacements(candidates);
      if (!candidates.length) {
        toast.warning("No conflict-free replacement doctors found for this slot.");
      }
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setLoadingAssignReplacements(false);
    }
  }

  async function findReplacements() {
    if (!selectedAssignment) return;
    setLoadingReplacements(true);
    try {
      const candidates = await rosterApi.replacements({
        duty_date: selectedAssignment.duty_date,
        duty_type: selectedAssignment.duty_type,
        exclude_doctor_id: selectedAssignment.doctor_id,
        limit: 20
      });
      setReplacements(candidates);
      if (!candidates.length) {
        toast.warning("No conflict-free replacement doctors found for this slot.");
      } else if (!candidates.some((item) => item.doctor_id === replaceDoctorId)) {
        setReplaceDoctorId(candidates[0].doctor_id);
      }
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setLoadingReplacements(false);
    }
  }

  async function runPreview(payload: RosterEditPayload) {
    if (previewLoading) return;
    setPreviewLoading(true);
    setPendingEdit(null);
    try {
      const preview = await rosterApi.previewEdit(payload);
      setPendingEdit({ payload, preview });
      if (!preview.allowed) {
        const stale = preview.conflicts.some((item) => item.code === "STALE_REVISION");
        if (stale) {
          const current = preview.current_revisions[periodKey(payload.month, payload.year)];
          if (typeof current === "number") setRevision(current);
          toast.error("Roster changed since it was loaded. Review the latest revision and preview again.");
        } else {
          toast.error(preview.message || "This edit is blocked.");
        }
      } else if (!preview.changed) {
        toast.info(preview.message || "No changes are needed.");
      }
    } catch (error) {
      const info = apiErrorInfo(error);
      toast.error(info.message);
      if (info.conflicts.some((item) => item.code === "STALE_REVISION")) {
        await load();
      }
    } finally {
      setPreviewLoading(false);
    }
  }

  function previewAssign(event: FormEvent) {
    event.preventDefault();
    if (!manual.doctor_id) {
      toast.error("Select a doctor first.");
      return;
    }
    if (manual.duty_date < periodStart || manual.duty_date > periodEnd) {
      toast.error(`Choose a date within ${formatMonth(month, year)}.`);
      return;
    }
    void runPreview({
      operation: "assign",
      month,
      year,
      expected_revision: revision,
      doctor_id: manual.doctor_id,
      duty_date: manual.duty_date,
      duty_type: manual.duty_type,
      notes: manual.notes.trim() || null
    });
  }

  function selectAssignment(assignment: DutyAssignment) {
    setSelectedAssignmentId(assignment.id);
    setEditMode("move");
    setMoveDate(assignment.duty_date);
    setMoveDutyType(assignment.duty_type);
    setReplaceDoctorId(0);
    setSwapTargetId(0);
    setReplacements([]);
    setPendingEdit(null);
  }

  function previewMove() {
    if (!selectedAssignment) return;
    if (moveDate < periodStart || moveDate > periodEnd) {
      toast.error(`Move date must be within ${formatMonth(month, year)}.`);
      return;
    }
    void runPreview({
      operation: "move",
      month,
      year,
      expected_revision: revision,
      source_assignment_id: selectedAssignment.id,
      duty_date: moveDate,
      duty_type: moveDutyType
    });
  }

  function previewReplace() {
    if (!selectedAssignment) return;
    if (!replaceDoctorId) {
      toast.error("Select a replacement doctor first.");
      return;
    }
    void runPreview({
      operation: "replace",
      month,
      year,
      expected_revision: revision,
      source_assignment_id: selectedAssignment.id,
      doctor_id: replaceDoctorId
    });
  }

  function previewSwap() {
    if (!selectedAssignment) return;
    if (!swapTargetId) {
      toast.error("Select a duty to swap with first.");
      return;
    }
    void runPreview({
      operation: "swap",
      month,
      year,
      expected_revision: revision,
      source_assignment_id: selectedAssignment.id,
      target_assignment_id: swapTargetId
    });
  }

  async function confirmEdit() {
    if (!pendingEdit || !pendingEdit.preview.allowed || !pendingEdit.preview.changed || savingEdit) return;
    setSavingEdit(true);
    try {
      const result = await rosterApi.edit(pendingEdit.payload);
      const newRevision = result.revisions[periodKey(month, year)];
      if (result.changed) {
        const label = editOperationLabels[result.operation as RosterEditOperation] ?? result.operation;
        toast.success(`${label} saved${typeof newRevision === "number" ? ` · revision ${newRevision}` : ""}`);
      } else {
        toast.info("No changes were needed.");
      }
      setPendingEdit(null);
      setSelectedAssignmentId(null);
      setReplacements([]);
      await load();
    } catch (error) {
      const info = apiErrorInfo(error);
      toast.error(info.message);
      if (info.conflicts.length) {
        setPendingEdit((current) =>
          current
            ? { ...current, preview: { ...current.preview, allowed: false, conflicts: info.conflicts } }
            : current
        );
      }
      const serverRevision = info.currentRevisions[periodKey(month, year)];
      if (typeof serverRevision === "number") setRevision(serverRevision);
      if (info.conflicts.some((item) => item.code === "STALE_REVISION")) {
        await load();
      }
    } finally {
      setSavingEdit(false);
    }
  }

  useEffect(() => {
    const anchor = pendingEdit ? "edit-preview" : selectedAssignmentId ? "selected-duty" : "";
    if (anchor) {
      const panel=document.getElementById(anchor);
      panel?.focus({preventScroll:true});
      panel?.scrollIntoView({block:"start"});
    }
  }, [pendingEdit, selectedAssignmentId]);
  useEffect(() => {
    if(generatedDraftId) document.getElementById("draft-review")?.focus();
  }, [generatedDraftId]);

  const filteredConflicts = useMemo(() => {
    if (conflictSeverityFilter === "all") return conflicts;
    return conflicts.filter((item) => item.severity === conflictSeverityFilter);
  }, [conflicts, conflictSeverityFilter]);

  const highConflictCount = useMemo(() => conflicts.filter((item) => item.severity === "high").length, [conflicts]);
  const mediumConflictCount = useMemo(() => conflicts.filter((item) => item.severity === "medium").length, [conflicts]);
  const filtersActive = Boolean(doctorFilter || departmentFilter);

  async function exportRoster(type: "xlsx" | "pdf") {
    try {
      const blob = await rosterApi.exportFile(month, year, type);
      downloadBlob(blob, `hospital-roster-${year}-${String(month).padStart(2, "0")}.${type}`);
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  return (
    <div>
      <PageHeader
        eyebrow="Monthly Roster"
        title={formatMonth(month, year)}
        actions={
          <div className="period-actions flex flex-wrap items-center gap-2">
            <div className="flex items-center gap-1 rounded-md border bg-background/50 p-1">
              <Button variant="ghost" size="icon" aria-label="Previous month" onClick={() => shiftPeriod(-1)}>
                <ChevronLeft className="h-4 w-4" />
              </Button>
              <Button variant="ghost" size="sm" onClick={goToday}>
                Today
              </Button>
              <Button variant="ghost" size="icon" aria-label="Next month" onClick={() => shiftPeriod(1)}>
                <ChevronRight className="h-4 w-4" />
              </Button>
            </div>
            <Select aria-label="Month" className="w-36" value={month} onChange={(event) => setPeriod(Number(event.target.value), year)}>
              {MONTH_OPTIONS.map((item) => (
                <option key={item.value} value={item.value}>
                  {item.label}
                </option>
              ))}
            </Select>
            <Select aria-label="Year" className="w-28" value={year} onChange={(event) => setPeriod(month, Number(event.target.value))}>
              {YEAR_OPTIONS.map((item) => (
                <option key={item} value={item}>
                  {item}
                </option>
              ))}
            </Select>
            {canManageRoster ? (
              <Button onClick={() => void openGenerateModal()} disabled={generating}>
                <RefreshCw className={cn("h-4 w-4", generating && "animate-spin")} />
                {generating ? "Preparing draft" : "Generate draft"}
              </Button>
            ) : null}
            <details className="share" onKeyDown={e=>{if(e.key==="Escape"){e.currentTarget.open=false;e.currentTarget.querySelector("summary")?.focus()}}} onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget))e.currentTarget.open=false}}><summary><Download size={16}/>Export</summary><div onClick={e=>{if((e.target as HTMLElement).closest("button"))e.currentTarget.closest("details")?.removeAttribute("open")}}>
            {canManageRoster ? (
              <>
                <Button variant="secondary" onClick={() => void exportRoster("xlsx")}>
                  <FileSpreadsheet className="h-4 w-4" />
                  Excel
                </Button>
                <Button variant="secondary" onClick={() => void exportRoster("pdf")}>
                  <Download className="h-4 w-4" />
                  PDF
                </Button>
                <Button variant="outline" onClick={openDigestModal}>
                  <Copy className="h-4 w-4" />
                  Copy daily roster
                </Button>
              </>
            ) : null}
            <Button variant="outline" onClick={() => window.print()}>
              <Printer className="h-4 w-4" />
              Print
            </Button></div></details>
          </div>
        }
      />

      {impactModalOpen && (
        <Modal title="Generate draft roster" close={()=>setImpactModalOpen(false)} busy={generating}>
          <Card className="w-full max-w-lg border-amber-500/30 bg-background shadow-2xl">
            <CardHeader className="flex flex-row items-start justify-between pb-2">
              <div className="flex items-center gap-2.5">
                <AlertTriangle className="h-5 w-5 text-amber-400" />
                <CardTitle className="text-lg">Generate draft for {formatMonth(month, year)}?</CardTitle>
              </div>
              <Button
                variant="ghost"
                size="icon"
                className="h-6 w-6"
                aria-label="Close generation dialog"
                onClick={() => setImpactModalOpen(false)}
                disabled={generating}
              >
                <X className="h-4 w-4" />
              </Button>
            </CardHeader>
            <CardContent className="space-y-4 pt-2">
              <p className="text-sm text-muted-foreground">
                Affected period: <span className="font-semibold text-foreground">{formatMonth(month, year)}</span>.
                Scope: the <span className="font-semibold text-foreground">entire month</span> across all departments and
                doctors. Calendar filters do not change generation scope.
              </p>
              {impactLoading ? (
                <p className="text-sm text-muted-foreground">Calculating full-month impact...</p>
              ) : null}
              {impactError ? (
                <div className="space-y-2 rounded-md border border-rose-500/40 bg-rose-500/10 p-3 text-sm">
                  <p className="text-rose-200">{impactError}</p>
                  <Button variant="secondary" size="sm" onClick={() => void openGenerateModal()}>
                    Retry
                  </Button>
                </div>
              ) : null}
              {impact ? (
                <div className="grid gap-2 rounded-md border bg-background/60 p-3 text-sm sm:grid-cols-2">
                  <p>
                    Total month slots: <span className="font-semibold">{impact.total_slots}</span>
                  </p>
                  <p>
                    Existing assignments: <span className="font-semibold">{impact.total_assignments}</span>
                  </p>
                  <p>
                    Manual overrides kept: <span className="font-semibold">{impact.preserved_manual}</span>
                  </p>
                  <p>
                    Auto assignments replaced: <span className="font-semibold">{impact.would_remove}</span>
                  </p>
                  <p>
                    Vacant slots currently: <span className="font-semibold">{impact.vacant_slots}</span>
                  </p>
                  <p>
                    Auto assignments now: <span className="font-semibold">{impact.auto_assignments}</span>
                  </p>
                </div>
              ) : null}
              <p className="text-sm text-muted-foreground">
                Generation creates a separate draft for {formatMonth(month, year)}. The currently published roster stays
                unchanged while you review changes, resolve conflicts, validate and publish.
              </p>
              <div className="flex justify-end gap-2 pt-2">
                <Button variant="secondary" onClick={() => setImpactModalOpen(false)} disabled={generating}>
                  Cancel
                </Button>
                <Button onClick={() => void generate()} disabled={generating || impactLoading || !impact}>
                  <RefreshCw className={cn("h-4 w-4", generating && "animate-spin")} />
                  {generating ? "Preparing draft..." : `Generate draft for ${formatMonth(month, year)}`}
                </Button>
              </div>
            </CardContent>
          </Card>
        </Modal>
      )}

      {digestModalOpen && (
        <Modal title="Copy daily roster" close={()=>setDigestModalOpen(false)} busy={copyingDigest}>
          <Card className="w-full max-w-xl bg-background shadow-2xl">
            <CardHeader className="flex flex-row items-start justify-between pb-2">
              <CardTitle className="text-lg">Copy daily roster</CardTitle>
              <Button
                variant="ghost"
                size="icon"
                className="h-6 w-6"
                aria-label="Close daily roster dialog"
                onClick={() => setDigestModalOpen(false)}
              >
                <X className="h-4 w-4" />
              </Button>
            </CardHeader>
            <CardContent className="space-y-4 pt-2">
              <div className="space-y-2">
                <Label htmlFor="digest-date">Roster date</Label>
                <Input
                  id="digest-date"
                  type="date"
                  min={periodStart}
                  max={periodEnd}
                  value={digestDate}
                  onChange={(event) => changeDigestDate(event.target.value)}
                />
                <p className="text-xs text-muted-foreground">
                  Date is limited to {formatMonth(month, year)} so the copied roster matches the selected period.
                </p>
              </div>
              {digestLoading ? (
                <p className="text-sm text-muted-foreground">Loading daily roster...</p>
              ) : (
                <Textarea
                  ref={digestTextareaRef}
                  readOnly
                  rows={12}
                  value={digestMessage}
                  placeholder="Daily roster text will appear here."
                  aria-label="Daily roster preview"
                />
              )}
              <p className="text-xs text-muted-foreground">
                Manual handoff only. Review the dated preview before sending; personal phone numbers are not included.
              </p>
              <div className="flex justify-end gap-2">
                <Button variant="secondary" onClick={() => setDigestModalOpen(false)}>
                  Close
                </Button>
                <Button onClick={() => void copyDigest()} disabled={digestLoading || !digestMessage || copyingDigest}>
                  <Copy className="h-4 w-4" />
                  {copyingDigest ? "Copying..." : `Copy roster for ${digestTargetDate}`}
                </Button>
              </div>
            </CardContent>
          </Card>
        </Modal>
      )}

      {canManageRoster ? (
        <section className="roster-summary mb-5 grid gap-3 grid-cols-4">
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
        </section>
      ) : (
        <section className="mb-6 grid gap-4 md:grid-cols-2">
          <Card>
            <CardContent className="p-4">
              <p className="text-sm text-muted-foreground">Assigned duties in {formatMonth(month, year)}</p>
              <p className="mt-1 text-2xl font-bold">{assignments.length}</p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="p-4">
              <p className="text-sm text-muted-foreground">Roster revision</p>
              <p className="mt-1 text-2xl font-bold">{revision}</p>
            </CardContent>
          </Card>
        </section>
      )}

      <section className="roster-layout grid gap-5">
        <Card className="print-surface min-w-0">
          <CardHeader>
            <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
              <div className="flex flex-wrap items-center gap-2">
                <CardTitle>Scheduler</CardTitle>
                <Badge variant="outline">Revision {revision}</Badge>
                {loading ? <span className="text-xs text-muted-foreground">Refreshing...</span> : null}
              </div>
              {canManageRoster ? (
                <div className="roster-filters no-print flex flex-col gap-2 sm:flex-row">
                  <Select aria-label="Filter department" className="w-56" value={departmentFilter} onChange={(event) => setDepartmentFilter(event.target.value)}>
                    <option value="">All departments</option>
                    {Array.from(new Map(doctors.map((doctor) => [doctor.department.id, doctor.department])).values()).map(
                      (department) => (
                        <option key={department.id} value={department.id}>
                          {department.name}
                        </option>
                      )
                    )}
                  </Select>
                  <Select aria-label="Filter doctor" className="w-56" value={doctorFilter} onChange={(event) => setDoctorFilter(event.target.value)}>
                    <option value="">All doctors</option>
                    {doctors.map((doctor) => (
                      <option key={doctor.id} value={doctor.id}>
                        {doctor.name}
                      </option>
                    ))}
                  </Select>
                </div>
              ) : null}
            </div>
            {filtersActive ? (
              <p className="text-xs text-muted-foreground">
                Calendar filter is active. Summary, conflicts, and generation always use the full month.
              </p>
            ) : null}
            {canManageRoster ? (
              <p className="text-xs text-muted-foreground">
                Select a duty to preview a move, replacement or swap.
              </p>
            ) : null}
          </CardHeader>
          <CardContent>
            <ScheduleBoard initialDay={searchParams.get("day")} key={periodStart + searchParams.get("day")} start={periodStart} rows={assignments} conflicts={conflicts}
              manage={canManageRoster} filtered={filtersActive} selected={selectedAssignmentId}
              choose={selectAssignment} loading={loading}/>
          </CardContent>
        </Card>

        {canManageRoster && <div id="draft-review" tabIndex={-1}>
        <DraftPublicationPanel
          month={month}
          year={year}
          doctors={doctors}
          revision={revision}
          key={`${year}-${month}-${generatedDraftId ?? "latest"}`}
          initialDraftId={generatedDraftId}
          onPublished={load}
        />
        </div>}
        {canManageRoster ? (
          <div className="roster-actions grid items-start gap-5 xl:grid-cols-2">
            <Card>
              <CardHeader>
                <div className="flex items-center justify-between gap-2">
                  <CardTitle>Assign Duty</CardTitle>
                  <Badge variant="outline">Revision {revision}</Badge>
                </div>
              </CardHeader>
              <CardContent>
                <form className="space-y-4" onSubmit={previewAssign}>
                  <div className="space-y-2">
                    <Label htmlFor="roster-doctor">Doctor</Label>
                    <Select id="roster-doctor"
                      value={manual.doctor_id}
                      onChange={(event) => setManual({ ...manual, doctor_id: Number(event.target.value) })}
                    >
                      {doctors.map((doctor) => (
                        <option key={doctor.id} value={doctor.id}>
                          {doctor.name}
                        </option>
                      ))}
                    </Select>
                  </div>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="space-y-2">
                      <Label htmlFor="roster-date">Date</Label>
                      <Input id="roster-date"
                        type="date"
                        min={periodStart}
                        max={periodEnd}
                        value={manual.duty_date}
                        onChange={(event) => setManual({ ...manual, duty_date: event.target.value })}
                      />
                    </div>
                    <div className="space-y-2">
                      <Label htmlFor="roster-duty">Duty</Label>
                      <Select id="roster-duty"
                        value={manual.duty_type}
                        onChange={(event) => setManual({ ...manual, duty_type: event.target.value as DutyType })}
                      >
                        {dutyTypes.map((dutyType) => (
                          <option key={dutyType} value={dutyType}>
                            {dutyType}
                          </option>
                        ))}
                      </Select>
                    </div>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="roster-notes">Notes</Label>
                    <Textarea id="roster-notes" value={manual.notes} onChange={(event) => setManual({ ...manual, notes: event.target.value })} />
                  </div>
                  <div className="flex flex-col gap-2">
                    <Button
                      type="button"
                      variant="secondary"
                      className="w-full"
                      onClick={() => void findAssignReplacements()}
                      disabled={loadingAssignReplacements}
                    >
                      <UserSearch className="h-4 w-4" />
                      {loadingAssignReplacements ? "Checking eligible doctors..." : "Find conflict-free cover"}
                    </Button>
                    {assignReplacements.length > 0 && (
                      <div className="space-y-1.5 rounded-md border bg-background/60 p-2.5">
                        <p className="text-xs font-medium text-muted-foreground">Eligible replacements (click to select):</p>
                        <div className="flex flex-wrap gap-1.5">
                          {assignReplacements.map((candidate) => (
                            <button
                              key={candidate.doctor_id}
                              type="button"
                              onClick={() => setManual({ ...manual, doctor_id: candidate.doctor_id })}
                              className={cn(
                                "rounded border px-2 py-1 text-left text-xs transition-colors",
                                manual.doctor_id === candidate.doctor_id
                                  ? "border-emerald-500 bg-emerald-500/15 text-emerald-300"
                                  : "border-border hover:bg-secondary"
                              )}
                            >
                              <span className="font-semibold">{candidate.doctor_name}</span> ({candidate.monthly_duties}/
                              {candidate.max_monthly_duty})
                            </button>
                          ))}
                        </div>
                      </div>
                    )}
                    <Button className="w-full" disabled={previewLoading}>
                      <Save className="h-4 w-4" />
                      {previewLoading ? "Previewing..." : "Preview assignment"}
                    </Button>
                  </div>
                </form>
              </CardContent>
            </Card>

            <Card id="selected-duty" tabIndex={-1}>
              <CardHeader>
                <div className="flex items-center justify-between gap-2">
                  <CardTitle>Selected Duty</CardTitle>
                  {selectedAssignment ? (
                    <Button
                      variant="ghost"
                      size="icon"
                      aria-label="Clear selected duty"
                      onClick={() => {
                        setSelectedAssignmentId(null);
                        setPendingEdit(null);
                        setReplacements([]);
                      }}
                    >
                      <X className="h-4 w-4" />
                    </Button>
                  ) : null}
                </div>
              </CardHeader>
              <CardContent>
                {!selectedAssignment ? (
                  <p className="text-sm text-muted-foreground">
                    Select a duty on the calendar to preview an explicit move, replacement, or swap.
                  </p>
                ) : (
                  <div className="space-y-4">
                    <div className="rounded-md border bg-background/60 p-3 text-sm">
                      <p className="font-semibold">{selectedAssignment.doctor.name}</p>
                      <p className="text-muted-foreground">
                        {selectedAssignment.duty_date} · {selectedAssignment.duty_type}
                      </p>
                      <div className="mt-2 flex gap-1.5">
                        <Badge variant={selectedAssignment.is_manual_override ? "warning" : "secondary"}>
                          {selectedAssignment.is_manual_override ? "Manual" : "Auto"}
                        </Badge>
                        <Badge variant="outline">{selectedAssignment.source}</Badge>
                      </div>
                    </div>

                    <div className="grid grid-cols-3 gap-1.5">
                      {(["move", "replace", "swap"] as const).map((mode) => (
                        <Button
                          key={mode}
                          type="button"
                          size="sm"
                          variant={editMode === mode ? "default" : "secondary"}
                          onClick={() => {
                            setEditMode(mode);
                            setPendingEdit(null);
                          }}
                        >
                          {mode === "move" ? "Move" : mode === "replace" ? "Replace" : "Swap"}
                        </Button>
                      ))}
                    </div>

                    {editMode === "move" ? (
                      <div className="space-y-3">
                        <div className="grid gap-3 sm:grid-cols-2">
                          <div className="space-y-2">
                            <Label htmlFor="roster-new-date">New date</Label>
                            <Input id="roster-new-date"
                              type="date"
                              min={periodStart}
                              max={periodEnd}
                              value={moveDate}
                              onChange={(event) => setMoveDate(event.target.value)}
                            />
                          </div>
                          <div className="space-y-2">
                            <Label htmlFor="roster-new-duty">New duty</Label>
                            <Select id="roster-new-duty"
                              value={moveDutyType}
                              onChange={(event) => setMoveDutyType(event.target.value as DutyType)}
                            >
                              {dutyTypes.map((dutyType) => (
                                <option key={dutyType} value={dutyType}>
                                  {dutyType}
                                </option>
                              ))}
                            </Select>
                          </div>
                        </div>
                        <Button className="w-full" onClick={previewMove} disabled={previewLoading}>
                          Preview move
                        </Button>
                      </div>
                    ) : null}

                    {editMode === "replace" ? (
                      <div className="space-y-3">
                        <div className="space-y-2">
                          <Label htmlFor="roster-replacement-doctor">Replacement doctor</Label>
                          <Select id="roster-replacement-doctor"
                            value={replaceDoctorId}
                            onChange={(event) => setReplaceDoctorId(Number(event.target.value))}
                          >
                            <option value={0}>Select doctor</option>
                            {doctors
                              .filter((doctor) => doctor.id !== selectedAssignment.doctor_id)
                              .map((doctor) => (
                                <option key={doctor.id} value={doctor.id}>
                                  {doctor.name}
                                </option>
                              ))}
                          </Select>
                        </div>
                        <Button
                          type="button"
                          variant="secondary"
                          className="w-full"
                          onClick={() => void findReplacements()}
                          disabled={loadingReplacements}
                        >
                          <UserSearch className="h-4 w-4" />
                          {loadingReplacements ? "Checking eligible doctors..." : "Find conflict-free cover"}
                        </Button>
                        {replacements.length > 0 && (
                          <div className="space-y-1.5 rounded-md border bg-background/60 p-2.5">
                            <p className="text-xs font-medium text-muted-foreground">
                              Eligible replacements (click to select):
                            </p>
                            <div className="flex flex-wrap gap-1.5">
                              {replacements.map((candidate) => (
                                <button
                                  key={candidate.doctor_id}
                                  type="button"
                                  onClick={() => setReplaceDoctorId(candidate.doctor_id)}
                                  className={cn(
                                    "rounded border px-2 py-1 text-left text-xs transition-colors",
                                    replaceDoctorId === candidate.doctor_id
                                      ? "border-emerald-500 bg-emerald-500/15 text-emerald-300"
                                      : "border-border hover:bg-secondary"
                                  )}
                                >
                                  <span className="font-semibold">{candidate.doctor_name}</span> (
                                  {candidate.monthly_duties}/{candidate.max_monthly_duty})
                                </button>
                              ))}
                            </div>
                          </div>
                        )}
                        <Button className="w-full" onClick={previewReplace} disabled={previewLoading}>
                          Preview replacement
                        </Button>
                      </div>
                    ) : null}

                    {editMode === "swap" ? (
                      <div className="space-y-3">
                        <div className="space-y-2">
                          <Label htmlFor="roster-swap-with-duty">Swap with duty</Label>
                          <Select id="roster-swap-with-duty"
                            value={swapTargetId}
                            onChange={(event) => setSwapTargetId(Number(event.target.value))}
                          >
                            <option value={0}>Select another duty</option>
                            {swapTargets.map((item) => (
                              <option key={item.id} value={item.id}>
                                {item.duty_date} · {item.duty_type} · {item.doctor.name}
                              </option>
                            ))}
                          </Select>
                        </div>
                        <Button className="w-full" onClick={previewSwap} disabled={previewLoading}>
                          Preview swap
                        </Button>
                      </div>
                    ) : null}
                  </div>
                )}
              </CardContent>
            </Card>

            {pendingEdit ? (
              <Card id="edit-preview" tabIndex={-1} className="border-primary/40">
                <CardHeader>
                  <div className="flex items-center justify-between gap-2">
                    <CardTitle>
                      Edit Preview · {editOperationLabels[pendingEdit.payload.operation]}
                    </CardTitle>
                    <Badge variant={pendingEdit.preview.allowed ? "default" : "destructive"}>
                      {pendingEdit.preview.allowed ? (pendingEdit.preview.changed ? "Ready" : "No change") : "Blocked"}
                    </Badge>
                  </div>
                </CardHeader>
                <CardContent className="space-y-3">
                  <p className="text-sm text-muted-foreground">{pendingEdit.preview.message}</p>
                  {pendingEdit.preview.conflicts.length > 0 ? (
                    <div className="space-y-1">
                      <p className="text-xs font-semibold uppercase tracking-wide text-rose-300">Blockers</p>
                      {pendingEdit.preview.conflicts.map((conflict, index) => (
                        <div
                          key={`${conflict.code}-${index}`}
                          className="rounded border border-rose-500/40 bg-rose-500/10 p-2 text-xs"
                        >
                          <span className="font-semibold text-rose-200">{conflict.code}</span>
                          <p className="mt-0.5 text-muted-foreground">{conflict.message}</p>
                        </div>
                      ))}
                    </div>
                  ) : null}
                  <DutyList title="Removed duties" items={pendingEdit.preview.removed_duties} />
                  <DutyList title="Added duties" items={pendingEdit.preview.added_duties} />
                  {pendingEdit.preview.changed_duties.length > 0 ? (
                    <div className="space-y-1">
                      <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Changed duties</p>
                      <ul className="space-y-1 text-xs text-foreground/90">
                        {pendingEdit.preview.changed_duties.map((item, index) => (
                          <li key={`changed-${index}`} className="rounded border bg-background/60 px-2 py-1">
                            {formatChangedDuty(item)}
                          </li>
                        ))}
                      </ul>
                    </div>
                  ) : null}
                  <DutyList title="Resulting gaps" items={pendingEdit.preview.resulting_gaps} />
                  {Object.keys(pendingEdit.preview.current_revisions).length > 0 ? (
                    <p className="text-xs text-muted-foreground">
                      Server revisions:{" "}
                      {Object.entries(pendingEdit.preview.current_revisions)
                        .map(([key, value]) => `${key}: r${value}`)
                        .join(" · ")}
                    </p>
                  ) : null}
                  <div className="flex gap-2">
                    <Button variant="secondary" className="flex-1" onClick={() => setPendingEdit(null)} disabled={savingEdit}>
                      Cancel
                    </Button>
                    <Button
                      className="flex-1"
                      onClick={() => void confirmEdit()}
                      disabled={
                        savingEdit ||
                        !pendingEdit.preview.allowed ||
                        !pendingEdit.preview.changed
                      }
                    >
                      {savingEdit ? "Saving..." : `Confirm ${editOperationLabels[pendingEdit.payload.operation].toLowerCase()}`}
                    </Button>
                  </div>
                </CardContent>
              </Card>
            ) : null}

            <Card>
              <CardHeader className="pb-3">
                <div className="flex items-center justify-between gap-2">
                  <div>
                    <CardTitle>Conflict Monitor</CardTitle>
                    <p className="mt-1 text-xs text-muted-foreground">Full month across all departments and doctors.</p>
                  </div>
                  {conflicts.length > 0 && (
                    <div className="flex gap-1 text-xs">
                      <button
                        className={cn(
                          "rounded px-2 py-0.5",
                          conflictSeverityFilter === "all" ? "bg-secondary font-semibold" : "text-muted-foreground"
                        )}
                        onClick={() => setConflictSeverityFilter("all")}
                      >
                        All ({conflicts.length})
                      </button>
                      {highConflictCount > 0 && (
                        <button
                          className={cn(
                            "rounded px-2 py-0.5 text-rose-400",
                            conflictSeverityFilter === "high" ? "bg-rose-500/20 font-semibold" : ""
                          )}
                          onClick={() => setConflictSeverityFilter("high")}
                        >
                          High ({highConflictCount})
                        </button>
                      )}
                      {mediumConflictCount > 0 && (
                        <button
                          className={cn(
                            "rounded px-2 py-0.5 text-amber-400",
                            conflictSeverityFilter === "medium" ? "bg-amber-500/20 font-semibold" : ""
                          )}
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
                    <CheckCircle2 className="mx-auto mb-2 h-8 w-8 opacity-80" />
                    <p className="text-sm font-semibold">Zero Conflicts Detected</p>
                    <p className="mt-1 text-xs text-muted-foreground">
                      All shift assignments comply with leave, rest, and coverage constraints.
                    </p>
                  </div>
                ) : null}
              </CardContent>
            </Card>
          </div>
        ) : null}
      </section>

      {canManageRoster ? (
        <section className="mt-6">
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between gap-2 flex-wrap">
                <CardTitle>Monthly Summary</CardTitle>
                <div className="flex items-center gap-1.5 text-xs text-muted-foreground">
                  <Info className="h-3.5 w-3.5" />
                  <span>Fairness score (0–100) reflects balanced distribution across weekends and night shifts</span>
                </div>
              </div>
            </CardHeader>
            <CardContent>
              <div className="overflow-x-auto">
                <table className="ledger w-full min-w-[820px] text-sm">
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
                        <td data-label="Doctor" className="border-b p-3 font-semibold">{row.doctor_name}</td>
                        <td data-label="Department" className="border-b p-3">{row.department}</td>
                        <td data-label="Emergency" className="border-b p-3">{row.emergency}</td>
                        <td data-label="Indoor" className="border-b p-3">{row.indoor}</td>
                        <td data-label="Outdoor" className="border-b p-3">{row.outdoor}</td>
                        <td data-label="Night" className="border-b p-3">{row.night}</td>
                        <td data-label="Total" className="border-b p-3">{row.total}</td>
                        <td data-label="Fairness" className="border-b p-3 font-medium text-emerald-400">{row.fairness_score}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </CardContent>
          </Card>
        </section>
      ) : null}
    </div>
  );
}
