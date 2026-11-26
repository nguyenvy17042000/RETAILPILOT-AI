import { ArrowUp, AtSign, Loader2, Package, Square, Truck, X } from "lucide-react";
import {
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type FormEvent,
  type KeyboardEvent as ReactKeyboardEvent,
} from "react";

import { apiRequest } from "../../lib/api";
import type { MentionItem } from "./types";

export interface CopilotComposerProps {
  disabled?: boolean;
  isStreaming: boolean;
  placeholder?: string;
  modeLabel?: string;
  showFooterNote?: boolean;
  onSend: (text: string) => void;
  onSendWithContext?: (text: string, meta: { mentionedSkus: string[] }) => void;
  onStop: () => void;
  initialValue?: string;
}

interface MentionMatch {
  atIndex: number;
  endIndex: number;
  query: string;
}

interface SelectedMentionSku {
  sku: string;
  label: string;
}

function findActiveMention(text: string, caretPos: number): MentionMatch | null {
  const safeCaret = Math.max(0, Math.min(caretPos, text.length));
  const beforeCaret = text.slice(0, safeCaret);
  const match = beforeCaret.match(/(?:^|\s)@([^\n@]{0,40})$/);
  if (!match) {
    return null;
  }
  const query = match[1];
  // Avoid triggering when the user has typed trailing double spaces after a phrase
  if (/\s{2,}/.test(query)) {
    return null;
  }
  const atIndex = safeCaret - query.length - 1;
  if (atIndex < 0 || text[atIndex] !== "@") {
    return null;
  }
  return {
    atIndex,
    endIndex: safeCaret,
    query,
  };
}

export function CopilotComposer({
  disabled = false,
  isStreaming,
  placeholder,
  modeLabel,
  showFooterNote = true,
  onSend,
  onSendWithContext,
  onStop,
  initialValue,
}: CopilotComposerProps) {
  const [value, setValue] = useState(initialValue ?? "");
  const [mentionMatch, setMentionMatch] = useState<MentionMatch | null>(null);
  const [mentionItems, setMentionItems] = useState<MentionItem[]>([]);
  const [mentionLoading, setMentionLoading] = useState(false);
  const [activeIndex, setActiveIndex] = useState(0);
  const [selectedSkus, setSelectedSkus] = useState<SelectedMentionSku[]>([]);

  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const dismissedAtIndexesRef = useRef<Set<number>>(new Set());
  const debounceTimerRef = useRef<number | null>(null);
  const fetchAbortRef = useRef<AbortController | null>(null);
  const fetchSeqRef = useRef(0);
  const listboxId = useId();

  useEffect(() => {
    if (initialValue !== undefined) {
      setValue(initialValue);
    }
  }, [initialValue]);

  // Auto-grow textarea between 44px and 140px
  useEffect(() => {
    const el = textareaRef.current;
    if (!el) {
      return;
    }
    el.style.height = "auto";
    const nextHeight = Math.min(140, Math.max(44, el.scrollHeight));
    el.style.height = `${nextHeight}px`;
    el.style.overflowY = el.scrollHeight > 140 ? "auto" : "hidden";
  }, [value]);

  // Close mention popup when disabled or streaming starts
  useEffect(() => {
    if (disabled || isStreaming) {
      setMentionMatch(null);
      setMentionItems([]);
      setMentionLoading(false);
    }
  }, [disabled, isStreaming]);

  // Order mention items by group (SKUs first, then Suppliers) so keyboard navigation matches rendered groups
  const { skuItems, supplierItems, orderedItems } = useMemo(() => {
    const skus = mentionItems.filter((item) => item.kind === "sku");
    const suppliers = mentionItems.filter((item) => item.kind !== "sku");
    return {
      skuItems: skus,
      supplierItems: suppliers,
      orderedItems: [...skus, ...suppliers],
    };
  }, [mentionItems]);

  // Debounced @mention query (150ms)
  useEffect(() => {
    if (debounceTimerRef.current !== null) {
      window.clearTimeout(debounceTimerRef.current);
      debounceTimerRef.current = null;
    }
    if (fetchAbortRef.current) {
      fetchAbortRef.current.abort();
      fetchAbortRef.current = null;
    }

    if (!mentionMatch || disabled || isStreaming) {
      setMentionLoading(false);
      setMentionItems([]);
      setActiveIndex(0);
      return;
    }

    const query = mentionMatch.query.trim();
    const seq = ++fetchSeqRef.current;
    setMentionItems([]);
    setActiveIndex(0);
    setMentionLoading(true);

    debounceTimerRef.current = window.setTimeout(() => {
      const controller = new AbortController();
      fetchAbortRef.current = controller;
      void (async () => {
        try {
          const items = await apiRequest<MentionItem[]>(
            `/api/v1/copilot/mentions?q=${encodeURIComponent(query)}`,
            { method: "GET", signal: controller.signal }
          );
          if (seq !== fetchSeqRef.current || controller.signal.aborted) {
            return;
          }
          const normalized = Array.isArray(items) ? items : [];
          setMentionItems(normalized);
          setActiveIndex(0);
        } catch {
          if (seq === fetchSeqRef.current && !controller.signal.aborted) {
            setMentionItems([]);
          }
        } finally {
          if (seq === fetchSeqRef.current) {
            setMentionLoading(false);
          }
        }
      })();
    }, 150);

    return () => {
      if (debounceTimerRef.current !== null) {
        window.clearTimeout(debounceTimerRef.current);
        debounceTimerRef.current = null;
      }
      if (fetchAbortRef.current) {
        fetchAbortRef.current.abort();
        fetchAbortRef.current = null;
      }
    };
  }, [mentionMatch?.atIndex, mentionMatch?.query, disabled, isStreaming]);

  const syncMentionForCaret = useCallback(
    (nextText: string, caretPos: number) => {
      for (const idx of Array.from(dismissedAtIndexesRef.current)) {
        if (idx >= nextText.length || nextText[idx] !== "@" || caretPos <= idx) {
          dismissedAtIndexesRef.current.delete(idx);
        }
      }
      if (disabled || isStreaming) {
        setMentionMatch(null);
        return;
      }
      const detected = findActiveMention(nextText, caretPos);
      if (detected && !dismissedAtIndexesRef.current.has(detected.atIndex)) {
        setMentionMatch(detected);
      } else {
        setMentionMatch(null);
      }
    },
    [disabled, isStreaming]
  );

  const handleChange = (event: ChangeEvent<HTMLTextAreaElement>) => {
    const nextText = event.target.value;
    const caretPos = event.target.selectionStart ?? nextText.length;
    setValue(nextText);
    setSelectedSkus((prev) => prev.filter((item) => nextText.includes(`@${item.label}`)));
    syncMentionForCaret(nextText, caretPos);
  };

  const handleTriggerMentionButton = () => {
    if (disabled || isStreaming) {
      return;
    }
    const el = textareaRef.current;
    const caretPos = el?.selectionStart ?? value.length;
    const before = value.slice(0, caretPos);
    const after = value.slice(caretPos);
    const needsLeadingSpace = before.length > 0 && !/\s$/.test(before);
    const insert = needsLeadingSpace ? " @" : "@";
    const nextText = `${before}${insert}${after}`;
    const nextCaret = before.length + insert.length;
    setValue(nextText);
    syncMentionForCaret(nextText, nextCaret);
    requestAnimationFrame(() => {
      const target = textareaRef.current;
      if (target) {
        target.focus();
        target.setSelectionRange(nextCaret, nextCaret);
      }
    });
  };

  const handleSelectMention = useCallback(
    (item: MentionItem) => {
      if (!mentionMatch) {
        return;
      }
      const before = value.slice(0, mentionMatch.atIndex);
      const after = value.slice(mentionMatch.endIndex);
      const inserted = `@${item.label} `;
      const nextText = `${before}${inserted}${after}`;
      const nextCaret = before.length + inserted.length;

      dismissedAtIndexesRef.current.add(mentionMatch.atIndex);
      setValue(nextText);
      if (item.kind === "sku" && item.id) {
        setSelectedSkus((prev) =>
          prev.some((s) => s.sku === item.id)
            ? prev
            : [...prev, { sku: item.id, label: item.label }]
        );
      }
      setMentionMatch(null);
      setMentionItems([]);
      setActiveIndex(0);

      requestAnimationFrame(() => {
        const el = textareaRef.current;
        if (el) {
          el.focus();
          el.setSelectionRange(nextCaret, nextCaret);
        }
      });
    },
    [mentionMatch, value]
  );

  const handleRemoveSelectedSku = (sku: string, label: string) => {
    setSelectedSkus((prev) => prev.filter((s) => s.sku !== sku));
    setValue((prev) => prev.replace(`@${label}`, "").replace(/\s{2,}/g, " ").trimStart());
  };

  const submitCurrentValue = useCallback(() => {
    const trimmed = value.trim();
    if (!trimmed || disabled || isStreaming) {
      return;
    }
    const verifiedSkus = selectedSkus
      .filter((s) => trimmed.includes(`@${s.label}`))
      .map((s) => s.sku);
    setValue("");
    setSelectedSkus([]);
    setMentionMatch(null);
    setMentionItems([]);
    dismissedAtIndexesRef.current.clear();
    if (onSendWithContext) {
      onSendWithContext(trimmed, { mentionedSkus: verifiedSkus });
    } else {
      onSend(trimmed);
    }
  }, [value, selectedSkus, disabled, isStreaming, onSend, onSendWithContext]);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    submitCurrentValue();
  };

  const handleKeyDown = (event: ReactKeyboardEvent<HTMLTextAreaElement>) => {
    if (event.nativeEvent.isComposing) {
      return;
    }

    const popoverVisible = Boolean(mentionMatch);
    if (popoverVisible) {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        if (orderedItems.length > 0) {
          setActiveIndex((prev) => (prev + 1) % orderedItems.length);
        }
        return;
      }
      if (event.key === "ArrowUp") {
        event.preventDefault();
        if (orderedItems.length > 0) {
          setActiveIndex((prev) => (prev - 1 + orderedItems.length) % orderedItems.length);
        }
        return;
      }
      if ((event.key === "Enter" || event.key === "Tab") && (mentionLoading || orderedItems.length > 0)) {
        event.preventDefault();
        if (mentionLoading) {
          return;
        }
        const chosen = orderedItems[activeIndex] ?? orderedItems[0];
        if (chosen) {
          handleSelectMention(chosen);
        }
        return;
      }
      if (event.key === "Escape") {
        event.preventDefault();
        if (mentionMatch) {
          dismissedAtIndexesRef.current.add(mentionMatch.atIndex);
        }
        setMentionMatch(null);
        setMentionItems([]);
        setActiveIndex(0);
        return;
      }
    }

    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      submitCurrentValue();
    }
  };

  const mentionOpen = Boolean(mentionMatch) && !disabled && !isStreaming;
  const activeOptionId =
    mentionOpen && orderedItems[activeIndex]
      ? `${listboxId}-opt-${activeIndex}`
      : undefined;

  const renderMentionOption = (item: MentionItem, flatIndex: number) => {
    const isActive = flatIndex === activeIndex;
    const isSku = item.kind === "sku";
    return (
      <button
        key={`${item.kind}-${item.id}-${flatIndex}`}
        id={`${listboxId}-opt-${flatIndex}`}
        type="button"
        role="option"
        aria-selected={isActive}
        onMouseEnter={() => setActiveIndex(flatIndex)}
        onMouseDown={(e) => {
          e.preventDefault();
        }}
        onClick={() => handleSelectMention(item)}
        className={`w-full px-3 py-2 text-left flex items-center justify-between gap-2.5 transition-colors cursor-pointer ${
          isActive ? "bg-[#EBF4EF]" : "bg-[#FFFFFF] hover:bg-[#F6F7F6]"
        }`}
      >
        <span className="flex items-center gap-2.5 min-w-0">
          <span
            className={`w-7 h-7 rounded-[7px] inline-flex items-center justify-center shrink-0 ${
              isSku ? "bg-[#EBF4EF] text-[#0F7B4F]" : "bg-[#FFFBF2] text-[#B45309]"
            }`}
          >
            {isSku ? (
              <Package className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
            ) : (
              <Truck className="w-3.5 h-3.5" strokeWidth={1.8} aria-hidden="true" />
            )}
          </span>
          <span className="min-w-0 flex flex-col">
            <span className="text-[13px] font-semibold text-[#111C16] truncate">
              {item.label}
            </span>
            {(isSku || item.sublabel) && (
              <span className="text-[11px] text-[#6E7B73] truncate tnum">
                {isSku && item.id && !item.sublabel?.includes(item.id)
                  ? item.sublabel
                    ? `${item.id} · ${item.sublabel}`
                    : item.id
                  : item.sublabel}
              </span>
            )}
          </span>
        </span>
      </button>
    );
  };

  return (
    <div className="relative space-y-2 w-full max-w-full min-w-0">
      {/* Grouped @mention Autocomplete Popover */}
      {mentionOpen && (
        <div
          id={listboxId}
          role="listbox"
          aria-label="Gợi ý mặt hàng và nhà cung cấp"
          className="absolute bottom-full left-0 right-0 mb-2 z-40 rounded-[13px] border border-[#E3E7E4] bg-[#FFFFFF] shadow-[0_12px_30px_rgba(17,28,22,0.12)] overflow-hidden"
        >
          <div className="px-3 py-1.5 bg-[#F6F7F6] border-b border-[#E3E7E4] flex items-center justify-between gap-2 text-[11px] text-[#6E7B73]">
            <span className="font-medium">Chọn mặt hàng hoặc nhà cung cấp</span>
            {mentionLoading && (
              <Loader2 className="w-3 h-3 animate-spin text-[#0F7B4F]" aria-hidden="true" />
            )}
          </div>

          {mentionLoading && orderedItems.length === 0 ? (
            <div className="px-3 py-3 text-xs text-[#6E7B73] flex items-center gap-2">
              <Loader2 className="w-3.5 h-3.5 animate-spin text-[#0F7B4F]" aria-hidden="true" />
              <span>Đang tìm kiếm...</span>
            </div>
          ) : orderedItems.length === 0 ? (
            <div className="px-3 py-3 text-xs text-[#6E7B73]">
              Không tìm thấy mặt hàng hoặc nhà cung cấp phù hợp.
            </div>
          ) : (
            <div className="max-h-[240px] overflow-y-auto py-1">
              {skuItems.length > 0 && (
                <div>
                  <p className="px-3 pt-1.5 pb-1 text-[10.5px] font-semibold uppercase tracking-wide text-[#6E7B73]">
                    Sản phẩm
                  </p>
                  <div className="divide-y divide-[#F4F6F5]">
                    {skuItems.map((item, idx) => renderMentionOption(item, idx))}
                  </div>
                </div>
              )}

              {supplierItems.length > 0 && (
                <div className={skuItems.length > 0 ? "border-t border-[#ECEFED] mt-1 pt-1" : ""}>
                  <p className="px-3 pt-1 pb-1 text-[10.5px] font-semibold uppercase tracking-wide text-[#6E7B73]">
                    Nhà cung cấp
                  </p>
                  <div className="divide-y divide-[#F4F6F5]">
                    {supplierItems.map((item, idx) =>
                      renderMentionOption(item, skuItems.length + idx)
                    )}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Unified ChatGPT-Style Rounded Composer Box */}
      <form
        onSubmit={handleSubmit}
        className="w-full max-w-full min-w-0 rounded-[16px] border border-[#DCE2DE] bg-[#FFFFFF] shadow-[0_2px_12px_rgba(17,28,22,0.04)] focus-within:border-[#0F7B4F] focus-within:ring-2 focus-within:ring-[#0F7B4F]/10 transition-all"
      >
        {/* Selected verified SKU pills */}
        {selectedSkus.length > 0 && (
          <div className="px-3.5 pt-2.5 flex flex-wrap items-center gap-1.5">
            {selectedSkus.map((item) => (
              <span
                key={item.sku}
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[7px] bg-[#EBF4EF] border border-[#C6DFD2] text-[11.5px] font-medium text-[#0F7B4F]"
              >
                <Package className="w-3 h-3 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                <span className="max-w-[180px] truncate">{item.label}</span>
                <button
                  type="button"
                  onClick={() => handleRemoveSelectedSku(item.sku, item.label)}
                  aria-label={`Bỏ chọn ${item.label}`}
                  className="text-[#0F7B4F]/70 hover:text-[#0F7B4F] cursor-pointer"
                >
                  <X className="w-3 h-3" aria-hidden="true" />
                </button>
              </span>
            ))}
          </div>
        )}

        <textarea
          ref={textareaRef}
          rows={1}
          value={value}
          onChange={handleChange}
          onKeyDown={handleKeyDown}
          onClick={(e) => {
            const el = e.currentTarget;
            syncMentionForCaret(el.value, el.selectionStart ?? el.value.length);
          }}
          onBlur={() => setMentionMatch(null)}
          disabled={disabled || isStreaming}
          aria-label="Câu hỏi cho Trợ lý AI"
          aria-autocomplete="list"
          aria-expanded={mentionOpen}
          aria-controls={mentionOpen ? listboxId : undefined}
          aria-activedescendant={activeOptionId}
          placeholder={
            placeholder ??
            (disabled ? "Nâng cấp gói để hỏi Trợ lý AI..." : "Hỏi về cửa hàng của bạn...")
          }
          className="w-full min-h-[44px] max-h-[140px] pt-3 pb-1.5 px-4 bg-transparent focus:outline-none disabled:opacity-60 text-[15px] text-[#111C16] placeholder:text-[#7D8A82] resize-none overflow-hidden leading-[1.5]"
        />

        {/* Bottom Composer Toolbar */}
        <div className="px-3 pb-2.5 pt-1 flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 min-w-0">
            <button
              type="button"
              disabled={disabled || isStreaming}
              onMouseDown={(e) => e.preventDefault()}
              onClick={handleTriggerMentionButton}
              title="Nhắc đến sản phẩm hoặc nhà cung cấp"
              className="h-8 px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#F8FAF9] hover:bg-[#EBF4EF] hover:border-[#C6DFD2] hover:text-[#0F7B4F] disabled:opacity-50 text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 transition-colors cursor-pointer shrink-0"
            >
              <AtSign className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
              <span>Nhắc đến</span>
            </button>

            {modeLabel && (
              <span className="hidden sm:inline-flex items-center px-2.5 h-8 rounded-[8px] bg-[#F6F7F6] text-[11.5px] font-medium text-[#526058] truncate">
                {modeLabel}
              </span>
            )}
          </div>

          {isStreaming ? (
            <button
              type="button"
              onClick={onStop}
              aria-label="Dừng phản hồi"
              title="Dừng phản hồi"
              className="h-9 px-3 rounded-[10px] border border-[#FECACA] bg-[#FEF2F2] hover:bg-[#FEE2E2] text-[#C0362C] text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors shrink-0 cursor-pointer"
            >
              <Square className="w-3 h-3 fill-current shrink-0" aria-hidden="true" />
              <span>Dừng</span>
            </button>
          ) : (
            <button
              type="submit"
              disabled={disabled || !value.trim()}
              aria-label="Gửi câu hỏi"
              title="Gửi câu hỏi"
              className="w-9 h-9 rounded-[10px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-40 disabled:cursor-not-allowed text-[#FFFFFF] inline-flex items-center justify-center transition-colors shrink-0 cursor-pointer"
            >
              <ArrowUp className="w-4 h-4" strokeWidth={2.2} aria-hidden="true" />
            </button>
          )}
        </div>
      </form>

      {showFooterNote && (
        <p className="text-[11px] text-[#6E7B73] text-center">
          Trợ lý AI hỗ trợ quyết định kinh doanh. Kết quả dự báo có thể khác thực tế.
        </p>
      )}
    </div>
  );
}
