import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Info,
  X,
} from "lucide-react";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { Link, useInRouterContext } from "react-router-dom";

export type NotifyTone = "success" | "info" | "warning" | "error";

export interface NotifyAction {
  label: string;
  to?: string;
  onClick?: () => void;
}

export interface NotifyOptions {
  tone?: NotifyTone;
  title: string;
  description?: string;
  durationMs?: number;
  action?: NotifyAction;
  dedupeKey?: string;
}

interface NotificationItem {
  id: string;
  tone: NotifyTone;
  title: string;
  description?: string;
  durationMs: number;
  action?: NotifyAction;
  dedupeKey?: string;
  createdAt: number;
}

export interface NotifyApi {
  show: (options: NotifyOptions) => string;
  success: (title: string, description?: string, extra?: Omit<NotifyOptions, "tone" | "title" | "description">) => string;
  info: (title: string, description?: string, extra?: Omit<NotifyOptions, "tone" | "title" | "description">) => string;
  warning: (title: string, description?: string, extra?: Omit<NotifyOptions, "tone" | "title" | "description">) => string;
  error: (title: string, description?: string, extra?: Omit<NotifyOptions, "tone" | "title" | "description">) => string;
  dismiss: (id: string) => void;
  clear: () => void;
}

const MAX_VISIBLE = 4;

const TONE_STYLES: Record<
  NotifyTone,
  {
    border: string;
    accentBar: string;
    progressBar: string;
    iconColor: string;
    actionClass: string;
  }
> = {
  success: {
    border: "border-[#C6DFD2]",
    accentBar: "bg-[#0F7B4F]",
    progressBar: "bg-[#0F7B4F]/45",
    iconColor: "text-[#0F7B4F]",
    actionClass: "bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF]",
  },
  info: {
    border: "border-[#D4E6DC]",
    accentBar: "bg-[#0F7B4F]",
    progressBar: "bg-[#0F7B4F]/40",
    iconColor: "text-[#0F7B4F]",
    actionClass: "bg-[#EBF4EF] hover:bg-[#DCEEE4] text-[#0F7B4F]",
  },
  warning: {
    border: "border-[#EFE0C4]",
    accentBar: "bg-[#B45309]",
    progressBar: "bg-[#B45309]/45",
    iconColor: "text-[#B45309]",
    actionClass: "bg-[#FFFBF2] hover:bg-[#F7EDD8] text-[#B45309] border border-[#EFE0C4]",
  },
  error: {
    border: "border-[#FECACA]",
    accentBar: "bg-[#C0362C]",
    progressBar: "bg-[#C0362C]/45",
    iconColor: "text-[#C0362C]",
    actionClass: "bg-[#FEF2F2] hover:bg-[#FDE2E2] text-[#C0362C] border border-[#FECACA]",
  },
};

function ToneIcon({ tone }: { tone: NotifyTone }) {
  const cls = `w-[18px] h-[18px] shrink-0 mt-0.5 ${TONE_STYLES[tone].iconColor}`;
  if (tone === "success") {
    return <CheckCircle2 className={cls} strokeWidth={1.8} aria-hidden="true" />;
  }
  if (tone === "warning") {
    return <AlertTriangle className={cls} strokeWidth={1.8} aria-hidden="true" />;
  }
  if (tone === "error") {
    return <AlertCircle className={cls} strokeWidth={1.8} aria-hidden="true" />;
  }
  return <Info className={cls} strokeWidth={1.8} aria-hidden="true" />;
}

function NotificationCard({
  item,
  onDismiss,
}: {
  item: NotificationItem;
  onDismiss: (id: string) => void;
}) {
  const inRouter = useInRouterContext();
  const [paused, setPaused] = useState(false);
  const remainingRef = useRef<number>(item.durationMs);
  const startedAtRef = useRef<number>(Date.now());

  useEffect(() => {
    remainingRef.current = item.durationMs;
    startedAtRef.current = Date.now();
  }, [item.createdAt, item.durationMs]);

  useEffect(() => {
    if (item.durationMs <= 0) {
      return;
    }
    if (paused) {
      return;
    }
    startedAtRef.current = Date.now();
    const timer = window.setTimeout(() => {
      onDismiss(item.id);
    }, Math.max(250, remainingRef.current));

    return () => {
      window.clearTimeout(timer);
      const elapsed = Date.now() - startedAtRef.current;
      remainingRef.current = Math.max(0, remainingRef.current - elapsed);
    };
  }, [item.id, item.createdAt, item.durationMs, paused, onDismiss]);

  const style = TONE_STYLES[item.tone];
  const isAssertive = item.tone === "error" || item.tone === "warning";

  const handleActionClick = () => {
    item.action?.onClick?.();
    onDismiss(item.id);
  };

  return (
    <div
      role={isAssertive ? "alert" : "status"}
      aria-live={isAssertive ? "assertive" : "polite"}
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={() => setPaused(false)}
      className={`rp-toast-in pointer-events-auto relative overflow-hidden rounded-[12px] bg-[#FFFFFF] border ${style.border} shadow-[0_12px_28px_rgba(17,28,22,0.12),0_2px_6px_rgba(17,28,22,0.05)]`}
    >
      <span
        className={`absolute inset-y-0 left-0 w-[3.5px] ${style.accentBar}`}
        aria-hidden="true"
      />

      <div className="pl-4 pr-3 py-3 flex items-start gap-3">
        <ToneIcon tone={item.tone} />

        <div className="min-w-0 flex-1 space-y-1">
          <p className="text-sm font-semibold text-[#111C16] leading-snug break-words">
            {item.title}
          </p>
          {item.description && (
            <p className="text-xs sm:text-[13px] text-[#526058] leading-relaxed break-words">
              {item.description}
            </p>
          )}
          {item.action && (
            <div className="pt-1">
              {item.action.to && inRouter ? (
                <Link
                  to={item.action.to}
                  onClick={handleActionClick}
                  className={`min-h-[30px] px-2.5 py-1 rounded-[7px] text-xs font-semibold inline-flex items-center gap-1 transition-colors duration-150 ${style.actionClass}`}
                >
                  <span>{item.action.label}</span>
                  <ArrowRight className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                </Link>
              ) : (
                <button
                  type="button"
                  onClick={handleActionClick}
                  className={`min-h-[30px] px-2.5 py-1 rounded-[7px] text-xs font-semibold inline-flex items-center gap-1 transition-colors duration-150 cursor-pointer ${style.actionClass}`}
                >
                  <span>{item.action.label}</span>
                  <ArrowRight className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                </button>
              )}
            </div>
          )}
        </div>

        <button
          type="button"
          onClick={() => onDismiss(item.id)}
          aria-label="Đóng thông báo"
          className="w-7 h-7 -mr-0.5 -mt-0.5 rounded-[7px] inline-flex items-center justify-center text-[#6E7B73] hover:text-[#111C16] hover:bg-[#F1F3F1] transition-colors duration-150 shrink-0 cursor-pointer"
        >
          <X className="w-4 h-4" strokeWidth={1.6} aria-hidden="true" />
        </button>
      </div>

      {item.durationMs > 0 && (
        <div className="h-[2px] w-full bg-[#F1F3F1]" aria-hidden="true">
          <div
            key={`${item.id}-${item.createdAt}`}
            className={`h-full origin-left ${style.progressBar}`}
            style={{
              animationName: "rp-toast-progress",
              animationDuration: `${item.durationMs}ms`,
              animationTimingFunction: "linear",
              animationFillMode: "forwards",
              animationPlayState: paused ? "paused" : "running",
            }}
          />
        </div>
      )}
    </div>
  );
}

const NOOP_NOTIFY: NotifyApi = {
  show: () => "",
  success: () => "",
  info: () => "",
  warning: () => "",
  error: () => "",
  dismiss: () => undefined,
  clear: () => undefined,
};

const NotificationContext = createContext<NotifyApi>(NOOP_NOTIFY);

export function NotificationProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<NotificationItem[]>([]);
  const seqRef = useRef(0);

  const dismiss = useCallback((id: string) => {
    setItems((prev) => prev.filter((item) => item.id !== id));
  }, []);

  const clear = useCallback(() => {
    setItems([]);
  }, []);

  const show = useCallback((options: NotifyOptions): string => {
    const tone: NotifyTone = options.tone ?? "info";
    const defaultDuration = tone === "error" ? 6000 : tone === "warning" ? 5500 : 4500;
    const durationMs = options.durationMs ?? defaultDuration;
    const now = Date.now();
    seqRef.current += 1;
    const generatedId = `rp-notify-${now}-${seqRef.current}`;

    setItems((prev) => {
      if (options.dedupeKey) {
        const existingIndex = prev.findIndex((item) => item.dedupeKey === options.dedupeKey);
        if (existingIndex !== -1) {
          const updated: NotificationItem = {
            id: prev[existingIndex].id,
            tone,
            title: options.title,
            description: options.description,
            durationMs,
            action: options.action,
            dedupeKey: options.dedupeKey,
            createdAt: now,
          };
          const without = prev.filter((_, idx) => idx !== existingIndex);
          return [updated, ...without].slice(0, MAX_VISIBLE);
        }
      }

      const next: NotificationItem = {
        id: generatedId,
        tone,
        title: options.title,
        description: options.description,
        durationMs,
        action: options.action,
        dedupeKey: options.dedupeKey,
        createdAt: now,
      };
      return [next, ...prev].slice(0, MAX_VISIBLE);
    });

    return generatedId;
  }, []);

  const api = useMemo<NotifyApi>(
    () => ({
      show,
      success: (title, description, extra) =>
        show({ ...extra, tone: "success", title, description }),
      info: (title, description, extra) =>
        show({ ...extra, tone: "info", title, description }),
      warning: (title, description, extra) =>
        show({ ...extra, tone: "warning", title, description }),
      error: (title, description, extra) =>
        show({ ...extra, tone: "error", title, description }),
      dismiss,
      clear,
    }),
    [show, dismiss, clear]
  );

  return (
    <NotificationContext.Provider value={api}>
      {children}
      {items.length > 0 && (
        <div
          aria-label="Thông báo hệ thống"
          className="fixed top-[64px] left-3 right-3 sm:left-auto sm:top-[72px] sm:right-4 z-[70] flex flex-col gap-2.5 sm:w-full sm:max-w-[392px] pointer-events-none"
        >
          {items.map((item) => (
            <NotificationCard key={item.id} item={item} onDismiss={dismiss} />
          ))}
        </div>
      )}
    </NotificationContext.Provider>
  );
}

export function useNotify(): NotifyApi {
  return useContext(NotificationContext);
}
