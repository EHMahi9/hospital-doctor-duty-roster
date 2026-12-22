import axios from "axios";

import { useAuthStore } from "@/store/authStore";
import type { RosterConflict } from "@/types/api";
import { useServerStore } from "@/store/serverStore";

export const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL ?? "/api",
  timeout: 60000
});

let pendingRequests = 0;
let slowTimer: number | null = null;

function requestStarted() {
  pendingRequests++;
  if (pendingRequests === 1 && !slowTimer) {
    slowTimer = window.setTimeout(() => {
      if (pendingRequests > 0) {
        useServerStore.getState().setWakingUp(true);
      }
    }, 2500);
  }
}

function requestFinished() {
  pendingRequests = Math.max(0, pendingRequests - 1);
  if (pendingRequests === 0) {
    if (slowTimer) {
      window.clearTimeout(slowTimer);
      slowTimer = null;
    }
    useServerStore.getState().setWakingUp(false);
  }
}

api.interceptors.request.use((config) => {
  requestStarted();
  const token = useAuthStore.getState().token;
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

api.interceptors.response.use(
  (response) => {
    requestFinished();
    return response;
  },
  (error) => {
    requestFinished();
    if (error.response?.status === 401) {
      useAuthStore.getState().logout();
    }
    return Promise.reject(error);
  }
);

export interface ApiErrorInfo {
  message: string;
  code?: string;
  conflicts: RosterConflict[];
  affectedDuties: Array<Record<string, unknown>>;
  currentRevisions: Record<string, number>;
}

export function apiErrorInfo(error: unknown): ApiErrorInfo {
  if (!axios.isAxiosError(error)) {
    return { message: "Unexpected error. Please try again.", conflicts: [], affectedDuties: [], currentRevisions: {} };
  }
  if (error.code === "ECONNABORTED") {
    return {
      message: "The server took too long to respond. The free tier backend may still be waking up — please refresh in a moment.",
      conflicts: [],
      affectedDuties: [],
      currentRevisions: {}
    };
  }
  if (error.code === "ERR_NETWORK" || error.message === "Network Error") {
    return {
      message: "Cannot reach the backend API. If the server is in sleep mode, it will take 20–40 seconds to wake up.",
      conflicts: [],
      affectedDuties: [],
      currentRevisions: {}
    };
  }
  const detail = error.response?.data?.detail;
  if (Array.isArray(detail)) {
    const conflicts = detail.filter((item): item is RosterConflict => Boolean(item && typeof item === "object" && "code" in item));
    const message = detail
      .map((item) => (item && typeof item === "object" && "message" in item ? String(item.message) : JSON.stringify(item)))
      .join(", ");
    return { message: message || error.message, conflicts, affectedDuties: [], currentRevisions: {} };
  }
  if (typeof detail === "string") {
    return { message: detail, conflicts: [], affectedDuties: [], currentRevisions: {} };
  }
  if (detail && typeof detail === "object") {
    const obj = detail as Record<string, unknown>;
    const conflicts = Array.isArray(obj.conflicts) ? (obj.conflicts as RosterConflict[]) : [];
    const affectedDuties = Array.isArray(obj.affected_duties) ? (obj.affected_duties as Array<Record<string, unknown>>) : [];
    const currentRevisions =
      obj.current_revisions && typeof obj.current_revisions === "object"
        ? (obj.current_revisions as Record<string, number>)
        : {};
    let message = typeof obj.message === "string" ? obj.message : "";
    if (!message && conflicts.length) {
      message = conflicts.map((item) => item.message).join(", ");
    }
    if (!message && affectedDuties.length) {
      message = `${affectedDuties.length} affected duty(s) require reassignment first.`;
    }
    return {
      message: message || JSON.stringify(detail),
      code: typeof obj.code === "string" ? obj.code : undefined,
      conflicts,
      affectedDuties,
      currentRevisions
    };
  }
  return { message: error.message, conflicts: [], affectedDuties: [], currentRevisions: {} };
}

export function errorMessage(error: unknown) {
  return apiErrorInfo(error).message;
}
