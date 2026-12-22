import { useState } from "react";
import { toast } from "sonner";
import { api, errorMessage } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Select } from "@/components/ui/select";
import type { LeaveRequest, ReplacementCandidate } from "@/types/api";

interface CoveragePlan {
  duty: string | null;
  assignment_id: number;
  expected_revision: number;
  candidates: ReplacementCandidate[];
}

export function Coverage({ leave, reload }: { leave: LeaveRequest; reload: () => Promise<void> }) {
  const [plan, setPlan] = useState<CoveragePlan>();
  const [choice, setChoice] = useState(0);
  const [busy, setBusy] = useState(false);
  const selected = plan?.candidates.find((c) => c.doctor_id === choice);
  async function check() {
    setBusy(true);
    setChoice(0);
    try {
      setPlan((await api.get<CoveragePlan>(`/leaves/${leave.id}/coverage`)).data);
    } catch (e) {
      toast.error(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  async function approve() {
    if (!plan || !selected) return;
    setBusy(true);
    try {
      await api.patch(`/leaves/${leave.id}/decision`, {
        status: "approved",
        replacement_id: choice,
        assignment_id: plan.assignment_id,
        expected_revision: plan.expected_revision,
      });
      toast.success("Leave approved and published coverage updated");
      await reload();
    } catch (e) {
      toast.error(errorMessage(e));
      setPlan(undefined);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="mb-3 space-y-2 text-sm">
      <Button variant="outline" disabled={busy} onClick={check}>
        Check coverage
      </Button>
      {plan &&
        (!plan.duty ? (
          <p>No duty to replace.</p>
        ) : (
          <>
            <p>
              {plan.duty} · {leave.leave_date}
            </p>
            {!plan.candidates.length ? (
              <p>No eligible replacement. Review the roster before approval.</p>
            ) : (
              <label>
                Recommended cover
                <Select value={choice} onChange={(e) => setChoice(Number(e.target.value))}>
                  <option value={0}>Choose an eligible doctor</option>
                  {plan.candidates.map((c) => (
                    <option key={c.doctor_id} value={c.doctor_id}>
                      {c.doctor_name} · {c.monthly_duties}/{c.max_monthly_duty} duties
                    </option>
                  ))}
                </Select>
              </label>
            )}
            {selected && (
              <>
                <p>
                  {selected.department} · {selected.night_duties} nights · Prefers {selected.preferred_shift}
                </p>
                <p>
                  Move this published duty from {leave.doctor.name} to {selected.doctor_name} and approve
                  leave?
                </p>
                <Button disabled={busy} onClick={approve}>
                  Confirm cover and approve
                </Button>
              </>
            )}
          </>
        ))}
    </div>
  );
}
