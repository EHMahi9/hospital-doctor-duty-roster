import axios from "axios";

import { useAuthStore } from "@/store/authStore";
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

export function errorMessage(error: unknown) {
  if (axios.isAxiosError(error)) {
    if (error.code === "ECONNABORTED") {
      return "The server took too long to respond. The free tier backend may still be waking up — please refresh in a moment.";
    }
    if (error.code === "ERR_NETWORK" || error.message === "Network Error") {
      return "Cannot reach the backend API. If the server is in sleep mode, it will take 20–40 seconds to wake up.";
    }
    const detail = error.response?.data?.detail;
    if (Array.isArray(detail)) {
      return detail.map((item) => item.message ?? JSON.stringify(item)).join(", ");
    }
    if (typeof detail === "string") {
      return detail;
    }
    if (detail) {
      return JSON.stringify(detail);
    }
    return error.message;
  }
  return "Unexpected error. Please try again.";
}
