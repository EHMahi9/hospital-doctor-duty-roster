import { Loader2 } from "lucide-react";

import { useServerStore } from "@/store/serverStore";

export function ServerStatusBanner() {
  const isWakingUp = useServerStore((state) => state.isWakingUp);

  if (!isWakingUp) return null;

  return (
    <div className="no-print sticky top-0 z-50 flex items-center justify-center gap-2.5 bg-amber-500/15 border-b border-amber-500/30 px-4 py-2.5 text-xs font-medium text-amber-200 backdrop-blur animate-in fade-in slide-in-from-top-1 duration-200">
      <Loader2 className="h-4 w-4 animate-spin text-amber-400" />
      <span>
        Connecting to API server... Render free tier instances wake up from cold sleep in ~20–40 seconds.
      </span>
      <span className="flex h-2 w-2 relative">
        <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-amber-400 opacity-75"></span>
        <span className="relative inline-flex rounded-full h-2 w-2 bg-amber-500"></span>
      </span>
    </div>
  );
}
