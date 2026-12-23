import { useEffect, useRef } from "react";
import { X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

/** The browser's own modal: it traps focus, closes on Escape and blocks the page. */
export function Dialog({
  title,
  onClose,
  className,
  children,
}: {
  title: string;
  onClose: () => void;
  className?: string;
  children: React.ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);

  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);

  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      onClick={(e) => {
        if (e.target === ref.current) onClose();
      }}
      className={cn(
        "m-auto max-h-[92dvh] w-[min(30rem,calc(100vw-2rem))] max-w-none rounded-2xl border border-line-strong bg-surface text-ink shadow-lift backdrop:bg-black/60",
        className
      )}
    >
      <div className="flex items-center justify-between gap-4 py-3 pr-3 pl-5">
        <h2 className="truncate font-medium">{title}</h2>
        <Button variant="ghost" size="icon" onClick={onClose} aria-label="Close">
          <X className="size-4" />
        </Button>
      </div>
      <div className="px-5 pb-5">{children}</div>
    </dialog>
  );
}
