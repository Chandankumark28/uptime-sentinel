import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { AlertOctagon, CheckCircle2, Info, X } from "lucide-react";

type ToastKind = "success" | "error" | "info";
interface Toast {
  id: number;
  kind: ToastKind;
  message: string;
}

const ToastContext = createContext<(kind: ToastKind, message: string) => void>(() => {});

export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const push = useCallback((kind: ToastKind, message: string) => {
    const id = Date.now() + Math.random();
    setToasts((t) => [...t, { id, kind, message }]);
    window.setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4500);
  }, []);
  const icons = { success: CheckCircle2, error: AlertOctagon, info: Info };
  const colors = { success: "text-good", error: "text-crit", info: "text-info" };
  return (
    <ToastContext.Provider value={push}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-[60] flex w-[min(380px,calc(100vw-2rem))] flex-col gap-2" aria-live="polite">
        {toasts.map((t) => {
          const Icon = icons[t.kind];
          return (
            <div key={t.id} role="status" className="card fade-in pointer-events-auto flex items-start gap-3 px-4 py-3 text-sm shadow-xl shadow-black/40">
              <Icon size={17} className={`mt-0.5 shrink-0 ${colors[t.kind]}`} />
              <span className="flex-1 text-fg">{t.message}</span>
              <button aria-label="Dismiss notification" onClick={() => setToasts((x) => x.filter((y) => y.id !== t.id))} className="text-fg-subtle hover:text-fg">
                <X size={15} />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast() {
  return useContext(ToastContext);
}
