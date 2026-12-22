import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";

import type { User } from "@/types/api";

interface AuthState {
  token: string | null;
  user: User | null;
  setSession: (token: string, user: User) => void;
  logout: () => void;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set) => ({
      token: null,
      user: null,
      setSession: (token, user) => set({ token, user }),
      logout: () => set({ token: null, user: null })
    }),
    {
      name: import.meta.env.VITE_DEMO_MODE==="true"?"dutyroster-demo":"hospital-roster-auth",
      storage: createJSONStorage(() => window.sessionStorage)
    }
  )
);
