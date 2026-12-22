import { create } from "zustand";

interface ServerState {
  isWakingUp: boolean;
  setWakingUp: (waking: boolean) => void;
}

export const useServerStore = create<ServerState>((set) => ({
  isWakingUp: false,
  setWakingUp: (isWakingUp) => set({ isWakingUp })
}));
