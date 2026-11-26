import { Check, ChevronDown } from "lucide-react";
import {
  Children,
  isValidElement,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ChangeEvent,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
} from "react";

interface ParsedOption {
  value: string;
  label: string;
  disabled?: boolean;
}

export interface SelectProps {
  id?: string;
  value?: string;
  onChange?: (event: ChangeEvent<HTMLSelectElement>) => void;
  disabled?: boolean;
  className?: string;
  wrapperClassName?: string;
  "aria-label"?: string;
  children?: ReactNode;
}

function extractOptions(children: ReactNode): ParsedOption[] {
  const result: ParsedOption[] = [];
  Children.forEach(children, (child) => {
    if (!isValidElement(child)) {
      return;
    }
    const props = child.props as {
      value?: string | number;
      disabled?: boolean;
      children?: ReactNode;
    };
    if (child.type === "option") {
      const label =
        typeof props.children === "string" || typeof props.children === "number"
          ? String(props.children)
          : Children.toArray(props.children)
              .map((node) => (typeof node === "string" || typeof node === "number" ? String(node) : ""))
              .join("")
              .trim();
      const val = props.value !== undefined ? String(props.value) : label;
      result.push({
        value: val,
        label: label || val,
        disabled: Boolean(props.disabled),
      });
    }
  });
  return result;
}

function findNextEnabledIndex(
  options: ParsedOption[],
  startIndex: number,
  step: 1 | -1
): number {
  if (options.length === 0) {
    return -1;
  }
  for (let i = 0; i < options.length; i += 1) {
    const idx = (startIndex + step * (i + 1) + options.length) % options.length;
    if (!options[idx]?.disabled) {
      return idx;
    }
  }
  return -1;
}

export function Select({
  id,
  value = "",
  onChange,
  disabled = false,
  className = "",
  wrapperClassName = "",
  "aria-label": ariaLabel,
  children,
}: SelectProps) {
  const [open, setOpen] = useState(false);
  const [highlightedIndex, setHighlightedIndex] = useState(-1);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const optionRefs = useRef<Array<HTMLButtonElement | null>>([]);
  const generatedId = useId();
  const listboxId = `${id || generatedId}-listbox`;

  const options = useMemo(() => extractOptions(children), [children]);
  const selectedIndex = useMemo(() => {
    const idx = options.findIndex((opt) => opt.value === value);
    return idx >= 0 ? idx : 0;
  }, [options, value]);
  const selected = useMemo(
    () => options.find((opt) => opt.value === value) ?? options[0] ?? null,
    [options, value]
  );

  useEffect(() => {
    if (!open) {
      setHighlightedIndex(-1);
      return;
    }
    const initialIdx =
      selectedIndex >= 0 && !options[selectedIndex]?.disabled
        ? selectedIndex
        : options.findIndex((opt) => !opt.disabled);
    setHighlightedIndex(initialIdx);

    const handleOutside = (event: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    const handleWindowKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setOpen(false);
        triggerRef.current?.focus();
      }
    };
    document.addEventListener("mousedown", handleOutside);
    window.addEventListener("keydown", handleWindowKey);
    return () => {
      document.removeEventListener("mousedown", handleOutside);
      window.removeEventListener("keydown", handleWindowKey);
    };
  }, [open, options, selectedIndex]);

  useEffect(() => {
    if (open && highlightedIndex >= 0) {
      optionRefs.current[highlightedIndex]?.scrollIntoView({ block: "nearest" });
    }
  }, [open, highlightedIndex]);

  const handleSelect = (nextValue: string) => {
    setOpen(false);
    triggerRef.current?.focus();
    if (nextValue === value || !onChange) {
      return;
    }
    const syntheticEvent = {
      target: { value: nextValue },
      currentTarget: { value: nextValue },
    } as ChangeEvent<HTMLSelectElement>;
    onChange(syntheticEvent);
  };

  const handleKeyDown = (event: ReactKeyboardEvent<HTMLElement>) => {
    if (disabled || options.length === 0) {
      return;
    }

    if (!open) {
      if (
        event.key === "ArrowDown" ||
        event.key === "ArrowUp" ||
        event.key === "Enter" ||
        event.key === " "
      ) {
        event.preventDefault();
        setOpen(true);
      }
      return;
    }

    if (event.key === "ArrowDown") {
      event.preventDefault();
      const base = highlightedIndex >= 0 ? highlightedIndex : selectedIndex - 1;
      const next = findNextEnabledIndex(options, base, 1);
      if (next >= 0) {
        setHighlightedIndex(next);
      }
      return;
    }

    if (event.key === "ArrowUp") {
      event.preventDefault();
      const base = highlightedIndex >= 0 ? highlightedIndex : selectedIndex + 1;
      const prev = findNextEnabledIndex(options, base, -1);
      if (prev >= 0) {
        setHighlightedIndex(prev);
      }
      return;
    }

    if (event.key === "Home") {
      event.preventDefault();
      const first = options.findIndex((opt) => !opt.disabled);
      if (first >= 0) {
        setHighlightedIndex(first);
      }
      return;
    }

    if (event.key === "End") {
      event.preventDefault();
      for (let i = options.length - 1; i >= 0; i -= 1) {
        if (!options[i]?.disabled) {
          setHighlightedIndex(i);
          break;
        }
      }
      return;
    }

    if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      const targetOption = highlightedIndex >= 0 ? options[highlightedIndex] : null;
      if (targetOption && !targetOption.disabled) {
        handleSelect(targetOption.value);
      } else {
        setOpen(false);
      }
      return;
    }

    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      setOpen(false);
      triggerRef.current?.focus();
      return;
    }

    if (event.key === "Tab") {
      setOpen(false);
    }
  };

  return (
    <div ref={rootRef} className={`relative inline-block ${wrapperClassName}`}>
      <button
        ref={triggerRef}
        id={id}
        type="button"
        role="combobox"
        aria-label={ariaLabel}
        aria-expanded={open}
        aria-haspopup="listbox"
        aria-controls={open ? listboxId : undefined}
        aria-activedescendant={
          open && highlightedIndex >= 0 ? `${listboxId}-opt-${highlightedIndex}` : undefined
        }
        disabled={disabled}
        onClick={() => setOpen((prev) => !prev)}
        onKeyDown={handleKeyDown}
        className={`w-full h-[38px] px-3 rounded-[9px] bg-[#FFFFFF] border border-[#E3E7E4] text-[13px] font-medium text-[#111C16] inline-flex items-center justify-between gap-2 cursor-pointer transition-colors hover:border-[#C6CEC9] focus:border-[#0F7B4F] focus:ring-2 focus:ring-[#0F7B4F]/15 focus:outline-none disabled:opacity-50 disabled:cursor-not-allowed ${
          open ? "border-[#0F7B4F] ring-2 ring-[#0F7B4F]/15" : ""
        } ${className}`}
      >
        <span className="truncate">{selected?.label ?? ""}</span>
        <ChevronDown
          className={`w-4 h-4 text-[#6E7B73] shrink-0 transition-transform duration-150 ${
            open ? "rotate-180 text-[#0F7B4F]" : ""
          }`}
          strokeWidth={1.7}
          aria-hidden="true"
        />
      </button>

      {open && options.length > 0 && (
        <ul
          id={listboxId}
          role="listbox"
          aria-label={ariaLabel}
          onKeyDown={handleKeyDown}
          className="absolute right-0 left-0 mt-1.5 z-40 max-h-[260px] overflow-y-auto rounded-[10px] bg-[#FFFFFF] border border-[#D6DDD8] shadow-[0_12px_28px_rgba(17,28,22,0.12)] p-1 space-y-0.5"
        >
          {options.map((opt, idx) => {
            const isSelected = opt.value === value;
            const isHighlighted = idx === highlightedIndex;
            return (
              <li
                key={opt.value}
                id={`${listboxId}-opt-${idx}`}
                role="option"
                aria-selected={isSelected}
              >
                <button
                  ref={(el) => {
                    optionRefs.current[idx] = el;
                  }}
                  type="button"
                  tabIndex={-1}
                  disabled={opt.disabled}
                  onMouseEnter={() => {
                    if (!opt.disabled) {
                      setHighlightedIndex(idx);
                    }
                  }}
                  onClick={() => handleSelect(opt.value)}
                  className={`w-full min-h-[34px] px-2.5 py-1.5 rounded-[7px] text-left text-[13px] inline-flex items-center justify-between gap-2 transition-colors cursor-pointer disabled:opacity-45 disabled:cursor-not-allowed ${
                    isSelected
                      ? isHighlighted
                        ? "bg-[#DCEEE4] text-[#0F7B4F] font-semibold"
                        : "bg-[#EBF4EF] text-[#0F7B4F] font-semibold"
                      : isHighlighted
                        ? "bg-[#F1F3F1] text-[#111C16] font-medium"
                        : "text-[#111C16] hover:bg-[#F6F7F6] font-normal"
                  }`}
                >
                  <span className="truncate">{opt.label}</span>
                  {isSelected && (
                    <Check
                      className="w-3.5 h-3.5 text-[#0F7B4F] shrink-0"
                      strokeWidth={2}
                      aria-hidden="true"
                    />
                  )}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
