import { X } from "lucide-react";
import { useRef, useLayoutEffect, type ReactNode } from "react";

export function Modal({
  title,
  close,
  busy,
  children,
  side = false,
}: {
  title: string;
  close: () => void;
  busy?: boolean;
  children: ReactNode;
  side?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useLayoutEffect(() => {
    const dialog = ref.current!;
    const opener = document.activeElement;
    dialog.showModal();
    return () => {
      dialog.close();
      if (opener instanceof HTMLElement && opener.isConnected) opener.focus({ preventScroll: true });
    };
  }, []);
  return (
    <dialog
      className={side ? "sheet modal" : "modal"}
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        if (!busy) close();
      }}
      onClick={(e) => {
        if (e.target === ref.current && !busy) close();
      }}
    >
      {children}
      {side && (
        <button
          type="button"
          disabled={busy}
          className="sheet-exit tool"
          aria-label={`Close ${title}`}
          onClick={close}
        >
          <X />
        </button>
      )}
    </dialog>
  );
}
