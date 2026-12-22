import { api } from "@/api/client";
import type {
  AcceptInvitationPayload,
  BalanceLedger,
  DashboardOverview,
  Department,
  Doctor,
  DoctorCreatePayload,
  DutyAssignment,
  DutyType,
  InvitationPayload,
  InvitationResponse,
  LeaveRequest,
  LeaveStatus,
  LoginResponse,
  MonthlySummary,
  ReplacementCandidate,
  RosterConflict,
  RosterEditPayload,
  RosterEditPreview,
  RosterEditResponse,
  RosterDraft,
  RosterDraftDetail,
  RosterDraftEditPayload,
  RosterDraftEditResponse,
  RosterGenerationImpact,
  RosterPublicationResponse,
  RosterRevision,
  RosterRollbackResponse,
  RosterVersion,
  WhatsAppDigestResponse
} from "@/types/api";

export const authApi = {
  login: async (email: string, password: string) => {
    const { data } = await api.post<LoginResponse>("/auth/login", { email, password });
    return data;
  },
  me: async () => {
    const { data } = await api.get<LoginResponse["user"]>("/auth/me");
    return data;
  },
  acceptInvitation: async (payload: AcceptInvitationPayload) => {
    const { data } = await api.post<LoginResponse>("/auth/accept-invitation", payload);
    return data;
  },
  createInvitation: async (payload: InvitationPayload) => {
    const { data } = await api.post<InvitationResponse>("/auth/invitations", payload);
    return data;
  },
  listInvitations: async () => {
    const { data } = await api.get<InvitationResponse[]>("/auth/invitations");
    return data;
  }
};

export const doctorApi = {
  list: async (params?: { search?: string; department_id?: number; is_active?: boolean }) => {
    const { data } = await api.get<Doctor[]>("/doctors", { params });
    return data;
  },
  create: async (payload: DoctorCreatePayload) => {
    const { data } = await api.post<Doctor>("/doctors", payload);
    return data;
  },
  update: async (id: number, payload: Partial<Doctor>, confirmDeactivation = false) => {
    const { data } = await api.patch<Doctor>(`/doctors/${id}`, payload, {
      params: confirmDeactivation ? { confirm_deactivation: true } : undefined
    });
    return data;
  },
  remove: async (id: number, confirmDeactivation = false) => {
    const { data } = await api.delete<{ message: string }>(`/doctors/${id}`, {
      params: confirmDeactivation ? { confirm_deactivation: true } : undefined
    });
    return data;
  },
  departments: async () => {
    const { data } = await api.get<Department[]>("/doctors/departments");
    return data;
  }
};

export const leaveApi = {
  list: async (params?: { doctor_id?: number; status?: LeaveStatus; from_date?: string; to_date?: string }) => {
    const { data } = await api.get<LeaveRequest[]>("/leaves", { params });
    return data;
  },
  apply: async (payload: Pick<LeaveRequest, "doctor_id" | "leave_date" | "leave_type" | "reason">) => {
    const { data } = await api.post<LeaveRequest>("/leaves", payload);
    return data;
  },
  decide: async (id: number, status: Exclude<LeaveStatus, "pending" | "cancelled">, review_note?: string) => {
    const { data } = await api.patch<LeaveRequest>(`/leaves/${id}/decision`, { status, review_note });
    return data;
  }
};

export const rosterApi = {
  list: async (month: number, year: number, params?: { department_id?: number; doctor_id?: number }) => {
    const { data } = await api.get<DutyAssignment[]>("/roster", { params: { month, year, ...params } });
    return data;
  },
  revision: async (month: number, year: number) => {
    const { data } = await api.get<RosterRevision>("/roster/revision", { params: { month, year } });
    return data;
  },
  generationImpact: async (month: number, year: number) => {
    const { data } = await api.get<RosterGenerationImpact>("/roster/generation-impact", { params: { month, year } });
    return data;
  },
  generate: async (payload: { month: number; year: number; overwrite: boolean; preserve_manual_overrides: boolean; seed?: number }) => {
    const { data } = await api.post<{ assignments_created: number; conflicts: RosterConflict[] }>("/roster/generate", payload);
    return data;
  },
  listDrafts: async (month: number, year: number) => {
    const { data } = await api.get<RosterDraft[]>("/roster/drafts", { params: { month, year } });
    return data;
  },
  getDraft: async (draftId: number) => {
    const { data } = await api.get<RosterDraftDetail>(`/roster/drafts/${draftId}`);
    return data;
  },
  generateDraft: async (payload: { month: number; year: number; preserve_manual_overrides: boolean; seed?: number }) => {
    const { data } = await api.post<RosterDraftDetail>("/roster/drafts/generate", payload);
    return data;
  },
  validateDraft: async (draftId: number) => {
    const { data } = await api.post<{ draft: RosterDraft; comparison: RosterDraftDetail["comparison"] }>(
      `/roster/drafts/${draftId}/validate`
    );
    return data;
  },
  editDraft: async (draftId: number, payload: RosterDraftEditPayload) => {
    const { data } = await api.post<RosterDraftEditResponse>(`/roster/drafts/${draftId}/edits`, payload);
    return data;
  },
  publishDraft: async (draftId: number, payload: { expected_revision: number; expected_draft_revision: number; approval_note?: string | null }) => {
    const { data } = await api.post<RosterPublicationResponse>(`/roster/drafts/${draftId}/publish`, payload);
    return data;
  },
  listVersions: async (month: number, year: number) => {
    const { data } = await api.get<RosterVersion[]>("/roster/versions", { params: { month, year } });
    return data;
  },
  rollbackVersion: async (versionId: number, payload: { expected_revision?: number | null; reason?: string | null }) => {
    const { data } = await api.post<RosterRollbackResponse>(`/roster/versions/${versionId}/rollback`, payload);
    return data;
  },
  previewEdit: async (payload: RosterEditPayload) => {
    const { data } = await api.post<RosterEditPreview>("/roster/edits/preview", payload);
    return data;
  },
  edit: async (payload: RosterEditPayload) => {
    const { data } = await api.post<RosterEditResponse>("/roster/edits", payload);
    return data;
  },
  manualOverride: async (payload: { doctor_id: number; duty_date: string; duty_type: DutyType; notes?: string }) => {
    const { data } = await api.post<DutyAssignment>("/roster/manual-override", payload);
    return data;
  },
  conflicts: async (month: number, year: number) => {
    const { data } = await api.get<RosterConflict[]>("/roster/conflicts", { params: { month, year } });
    return data;
  },
  summary: async (month: number, year: number) => {
    const { data } = await api.get<MonthlySummary>("/roster/summary", { params: { month, year } });
    return data;
  },
  exportFile: async (month: number, year: number, type: "xlsx" | "pdf") => {
    const { data } = await api.get<Blob>(`/roster/export.${type}`, {
      params: { month, year },
      responseType: "blob"
    });
    return data;
  },
  replacements: async (params: { duty_date: string; duty_type: DutyType; exclude_doctor_id?: number; limit?: number }) => {
    const { data } = await api.get<ReplacementCandidate[]>("/roster/replacements", { params });
    return data;
  },
  whatsappDigest: async (target_date: string, lang: "bn" | "en" = "bn") => {
    const { data } = await api.get<WhatsAppDigestResponse>("/roster/whatsapp-digest", {
      params: { target_date, lang }
    });
    return data;
  }
};

export const analyticsApi = {
  overview: async (month: number, year: number) => {
    const { data } = await api.get<DashboardOverview>("/analytics/overview", { params: { month, year } });
    return data;
  },
  balanceLedger: async (month: number, year: number) => {
    const { data } = await api.get<BalanceLedger[]>("/analytics/balance-ledger", { params: { month, year } });
    return data;
  }
};
