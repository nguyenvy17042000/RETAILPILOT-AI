import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  BookmarkCheck,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ClipboardCheck,
  ClipboardList,
  Clock,
  Coins,
  Copy,
  HelpCircle,
  Info,
  Loader2,
  MessageCircle,
  Package,
  Pencil,
  Receipt,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
  Trash2,
  TrendingUp,
  XCircle,
} from "lucide-react";
import { Fragment, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

import { ApiError, apiRequest, formatCompactVnd, formatVnd } from "../../lib/api";
import type { ConfirmProposalResult } from "../../lib/copilot";
import type { DraftPlanHandoff, HorizonDays } from "../../lib/workspace";
import type {
  ActionProposalData,
  ActionProposalStatus,
  BudgetSimulationData,
  ClarificationData,
  ComparisonTableData,
  CopilotCard,
  CopilotChatMessage,
  CopilotCtaOut,
  CopilotSimulateBudgetResponse,
  ProductInsightData,
  ProductRankingData,
  PurchaseOrderCardData,
  RevenueChartData,
  ZaloDraftData,
} from "./types";

function formatQty(value: number): string {
  if (!Number.isFinite(value)) {
    return "0";
  }
  if (Math.abs(value - Math.round(value)) < 1e-6) {
    return String(Math.round(value));
  }
  return value.toFixed(1).replace(".", ",");
}

function formatDays(days: number): string {
  if (!Number.isFinite(days)) {
    return "0 ngày";
  }
  if (days >= 90) {
    return "> 90 ngày";
  }
  return `${formatQty(days)} ngày`;
}

function formatPresetChip(amount: number): string {
  if (amount >= 1_000_000) {
    const m = amount / 1_000_000;
    return Number.isInteger(m) ? `${m} triệu` : `${m.toFixed(1).replace(".", ",")} triệu`;
  }
  return `${Math.round(amount / 1_000)} nghìn`;
}

function toValidHorizon(value: number | null | undefined): HorizonDays {
  if (value === 14 || value === 30) {
    return value;
  }
  return 7;
}

function renderInlineCodeOnly(text: string): ReactNode[] {
  const parts: ReactNode[] = [];
  const regex = /`([^`]+)`/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null = null;
  let keyIdx = 0;

  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(
        <Fragment key={`bt-${keyIdx++}`}>{text.slice(lastIndex, match.index)}</Fragment>
      );
    }
    parts.push(
      <code
        key={`bc-${keyIdx++}`}
        className="px-1.5 py-0.5 rounded-[5px] bg-[#F6F7F6] border border-[#E3E7E4] text-[12.5px] font-mono text-[#111C16]"
      >
        {match[1]}
      </code>
    );
    lastIndex = match.index + match[0].length;
  }
  if (lastIndex < text.length) {
    parts.push(<Fragment key={`bt-${keyIdx++}`}>{text.slice(lastIndex)}</Fragment>);
  }
  return parts;
}

function renderInlineMarkdown(text: string): ReactNode[] {
  const parts: ReactNode[] = [];
  const regex = /(`[^`]+`|\*\*[^*]+\*\*|\*[^\s*](?:[^*]*[^\s*])?\*)/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null = null;
  let keyIdx = 0;

  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(
        <Fragment key={`t-${keyIdx++}`}>{text.slice(lastIndex, match.index)}</Fragment>
      );
    }
    const token = match[0];
    if (token.startsWith("`") && token.endsWith("`") && token.length >= 2) {
      parts.push(
        <code
          key={`c-${keyIdx++}`}
          className="px-1.5 py-0.5 rounded-[5px] bg-[#F6F7F6] border border-[#E3E7E4] text-[12.5px] font-mono text-[#111C16]"
        >
          {token.slice(1, -1)}
        </code>
      );
    } else if (token.startsWith("**") && token.endsWith("**") && token.length >= 4) {
      parts.push(
        <strong key={`b-${keyIdx++}`} className="font-semibold text-[#111C16]">
          {renderInlineCodeOnly(token.slice(2, -2))}
        </strong>
      );
    } else if (token.startsWith("*") && token.endsWith("*") && token.length >= 2) {
      parts.push(
        <em key={`i-${keyIdx++}`} className="italic text-[#111C16]">
          {renderInlineCodeOnly(token.slice(1, -1))}
        </em>
      );
    } else {
      parts.push(<Fragment key={`t-${keyIdx++}`}>{token}</Fragment>);
    }
    lastIndex = match.index + token.length;
  }
  if (lastIndex < text.length) {
    parts.push(<Fragment key={`t-${keyIdx++}`}>{text.slice(lastIndex)}</Fragment>);
  }
  return parts;
}

function splitMarkdownPipeRow(line: string): string[] {
  let trimmed = line.trim();
  if (trimmed.startsWith("|")) {
    trimmed = trimmed.slice(1);
  }
  if (trimmed.endsWith("|") && !trimmed.endsWith("\\|")) {
    trimmed = trimmed.slice(0, -1);
  }
  const cells: string[] = [];
  let current = "";
  for (let i = 0; i < trimmed.length; i += 1) {
    const ch = trimmed[i];
    if (ch === "\\" && i + 1 < trimmed.length && trimmed[i + 1] === "|") {
      current += "|";
      i += 1;
      continue;
    }
    if (ch === "|") {
      cells.push(current.trim());
      current = "";
      continue;
    }
    current += ch;
  }
  cells.push(current.trim());
  return cells;
}

function isMarkdownTableSeparator(line: string): boolean {
  const trimmed = line.trim();
  if (!trimmed.includes("|")) {
    return false;
  }
  const cells = splitMarkdownPipeRow(trimmed);
  if (cells.length === 0) {
    return false;
  }
  return cells.every((cell) => /^:?-+:?$/.test(cell));
}

function parseTableAlignments(line: string): Array<"left" | "center" | "right"> {
  return splitMarkdownPipeRow(line).map((cell) => {
    const starts = cell.startsWith(":");
    const ends = cell.endsWith(":");
    if (starts && ends) {
      return "center";
    }
    if (ends) {
      return "right";
    }
    return "left";
  });
}

function tableAlignClass(align: "left" | "center" | "right" | undefined): string {
  if (align === "right") {
    return "text-right";
  }
  if (align === "center") {
    return "text-center";
  }
  return "text-left";
}

export function TextAnswer({ text }: { text: string }) {
  const rawLines = text.split(/\r?\n/);
  const blocks: ReactNode[] = [];
  let bulletBuffer: string[] = [];
  let orderedBuffer: string[] = [];

  const flushBullets = (keyPrefix: string) => {
    if (bulletBuffer.length === 0) {
      return;
    }
    blocks.push(
      <ul key={keyPrefix} className="space-y-1.5 pl-5 list-disc marker:text-[#0F7B4F]">
        {bulletBuffer.map((item, idx) => (
          <li key={`${keyPrefix}-${idx}`} className="leading-[1.65] text-[15px] text-[#111C16] tnum">
            {renderInlineMarkdown(item)}
          </li>
        ))}
      </ul>
    );
    bulletBuffer = [];
  };

  const flushOrdered = (keyPrefix: string) => {
    if (orderedBuffer.length === 0) {
      return;
    }
    blocks.push(
      <ol
        key={keyPrefix}
        className="space-y-1.5 pl-5 list-decimal marker:text-[#0F7B4F] marker:font-semibold"
      >
        {orderedBuffer.map((item, idx) => (
          <li key={`${keyPrefix}-${idx}`} className="leading-[1.65] text-[15px] text-[#111C16] tnum">
            {renderInlineMarkdown(item)}
          </li>
        ))}
      </ol>
    );
    orderedBuffer = [];
  };

  const flushLists = (idx: number | string) => {
    flushBullets(`ul-${idx}`);
    flushOrdered(`ol-${idx}`);
  };

  for (let i = 0; i < rawLines.length; i += 1) {
    const rawLine = rawLines[i];
    const trimmed = rawLine.trim();

    if (!trimmed) {
      flushLists(i);
      continue;
    }

    // GFM Markdown Table (header pipe row + separator row + optional body rows)
    if (
      trimmed.includes("|") &&
      i + 1 < rawLines.length &&
      isMarkdownTableSeparator(rawLines[i + 1])
    ) {
      flushLists(i);
      const headerCells = splitMarkdownPipeRow(trimmed);
      const alignments = parseTableAlignments(rawLines[i + 1]);
      const bodyRows: string[][] = [];
      let j = i + 2;
      while (j < rawLines.length) {
        const nextTrimmed = rawLines[j].trim();
        if (
          !nextTrimmed ||
          !nextTrimmed.includes("|") ||
          /^#{1,4}\s+/.test(nextTrimmed) ||
          /^(?:[-*•]|\d+[.)])\s+/.test(nextTrimmed)
        ) {
          break;
        }
        bodyRows.push(splitMarkdownPipeRow(nextTrimmed));
        j += 1;
      }

      const colCount = Math.max(
        1,
        headerCells.length,
        alignments.length,
        ...bodyRows.map((row) => row.length)
      );
      const normalizedHeaders = Array.from({ length: colCount }, (_, ci) => headerCells[ci] ?? "");

      blocks.push(
        <div key={`tbl-${i}`} className="w-full max-w-full overflow-x-auto rounded-[9px] border border-[#E3E7E4]">
          <table className="w-full text-xs border-collapse">
            <thead className="bg-[#F6F7F6] border-b border-[#E3E7E4]">
              <tr>
                {normalizedHeaders.map((cell, ci) => (
                  <th
                    key={`th-${i}-${ci}`}
                    className={`px-3 py-2 font-semibold text-[#111C16] whitespace-nowrap ${tableAlignClass(alignments[ci])}`}
                  >
                    {renderInlineMarkdown(cell)}
                  </th>
                ))}
              </tr>
            </thead>
            {bodyRows.length > 0 && (
              <tbody className="divide-y divide-[#E3E7E4] bg-[#FFFFFF]">
                {bodyRows.map((row, ri) => (
                  <tr key={`tr-${i}-${ri}`}>
                    {Array.from({ length: colCount }, (_, ci) => (
                      <td
                        key={`td-${i}-${ri}-${ci}`}
                        className={`px-3 py-2 text-[#111C16] tnum ${tableAlignClass(alignments[ci])}`}
                      >
                        {renderInlineMarkdown(row[ci] ?? "")}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            )}
          </table>
        </div>
      );

      i = j - 1;
      continue;
    }

    const bulletMatch = trimmed.match(/^(?:[-*•])\s+(.+)$/);
    if (bulletMatch) {
      flushOrdered(`ol-${i}`);
      bulletBuffer.push(bulletMatch[1]);
      continue;
    }

    const orderedMatch = trimmed.match(/^\d+[.)]\s+(.+)$/);
    if (orderedMatch) {
      flushBullets(`ul-${i}`);
      orderedBuffer.push(orderedMatch[1]);
      continue;
    }

    flushLists(i);

    const headingMatch = trimmed.match(/^(#{1,4})\s+(.+)$/);
    if (headingMatch) {
      const level = headingMatch[1].length;
      const sizeClass = level <= 2 ? "text-[16px]" : "text-[15px]";
      blocks.push(
        <p key={`h-${i}`} className={`${sizeClass} font-semibold text-[#111C16] leading-snug tnum`}>
          {renderInlineMarkdown(headingMatch[2])}
        </p>
      );
      continue;
    }

    blocks.push(
      <p key={`p-${i}`} className="leading-[1.65] text-[15px] text-[#111C16] tnum">
        {renderInlineMarkdown(trimmed)}
      </p>
    );
  }
  flushLists("end");

  return <div className="space-y-2.5">{blocks}</div>;
}

function ProductInsightCard({
  data,
}: {
  data: ProductInsightData;
}) {
  const statusColor =
    data.status === "low"
      ? "text-[#C0362C]"
      : data.status === "warning" || data.status === "overstock"
        ? "text-[#B45309]"
        : "text-[#0F7B4F]";

  const daysColor =
    data.days_of_cover < 5
      ? "text-[#C0362C]"
      : data.days_of_cover > 45
        ? "text-[#B45309]"
        : "text-[#111C16]";

  return (
    <div className="w-full max-w-full rounded-[12px] border border-[#E3E7E4] bg-[#FFFFFF] overflow-hidden">
      {/* Product Header */}
      <div className="p-3.5 border-b border-[#E3E7E4] flex items-start gap-3">
        <span className="w-10 h-10 rounded-[9px] bg-[#EBF4EF] border border-[#D4E6DC] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
          <Package className="w-5 h-5" strokeWidth={1.65} aria-hidden="true" />
        </span>
        <div className="min-w-0 flex-1">
          <p className="text-[14px] font-semibold text-[#111C16] leading-snug">
            {data.product_name}
          </p>
          <p className={`text-xs font-medium mt-0.5 ${statusColor}`}>
            {data.status_label}
          </p>
          <p className="text-[11px] text-[#6E7B73] mt-0.5 truncate tnum">
            Mã {data.sku} · {data.supplier}
          </p>
        </div>
      </div>

      {/* 2x2 Key Metrics */}
      <div className="p-3.5 space-y-3">
        <div className="w-full max-w-full grid grid-cols-2 gap-2.5">
          <div className="min-w-0 rounded-[9px] bg-[#F6F7F6] px-3 py-2.5">
            <p className="text-[11px] text-[#6E7B73]">Tồn hiện tại</p>
            <p className="text-[15px] font-bold text-[#111C16] tnum mt-0.5 break-words">
              {formatQty(data.current_stock)} {data.unit}
            </p>
            {data.incoming_stock > 0 && (
              <p className="text-[11px] text-[#0F7B4F] font-medium tnum">
                Đang về +{data.incoming_stock} {data.unit}
              </p>
            )}
          </div>

          <div className="min-w-0 rounded-[9px] bg-[#F6F7F6] px-3 py-2.5">
            <p className="text-[11px] text-[#6E7B73]">Dự kiến đủ bán</p>
            <p className={`text-[15px] font-bold tnum mt-0.5 ${daysColor}`}>
              {formatDays(data.days_of_cover)}
            </p>
          </div>

          <div className="min-w-0 rounded-[9px] bg-[#F6F7F6] px-3 py-2.5">
            <p className="text-[11px] text-[#6E7B73]">Nhu cầu {data.horizon_days} ngày</p>
            <p className="text-[15px] font-bold text-[#111C16] tnum mt-0.5 break-words">
              {formatQty(data.forecast_demand)} {data.unit}
            </p>
          </div>

          <div className="min-w-0 rounded-[9px] bg-[#F6F7F6] px-3 py-2.5">
            <p className="text-[11px] text-[#6E7B73]">Đề xuất nhập</p>
            <p
              className={`text-[15px] font-bold tnum mt-0.5 break-words ${
                data.recommended_qty > 0 ? "text-[#0F7B4F]" : "text-[#526058]"
              }`}
            >
              {data.recommended_qty > 0
                ? `${formatQty(data.recommended_qty)} ${data.unit}`
                : "0 (Chưa nhập)"}
            </p>
          </div>
        </div>

        {/* Estimated Cost Strip */}
        {data.estimated_cost_vnd !== null && data.recommended_qty > 0 && (
          <div className="pt-2.5 border-t border-[#E3E7E4] flex items-center justify-between gap-2 text-sm">
            <span className="text-[#526058] font-medium">Chi phí nhập dự kiến</span>
            <span className="font-bold text-[#0F7B4F] tnum">
              {formatVnd(data.estimated_cost_vnd)}
            </span>
          </div>
        )}

        {/* Why Prioritize / Key Reasons */}
        {data.reasons && data.reasons.length > 0 && (
          <div className="pt-2.5 border-t border-[#E3E7E4] space-y-2">
            <p className="text-xs font-semibold text-[#111C16]">
              {data.recommended_qty > 0 ? "Tại sao nên ưu tiên?" : "Phân tích chi tiết"}
            </p>
            <ul className="space-y-2">
              {data.reasons.map((reason, idx) => {
                const Icon =
                  reason.tone === "danger"
                    ? AlertCircle
                    : reason.tone === "warning"
                      ? AlertTriangle
                      : idx === 1
                        ? TrendingUp
                        : Coins;
                const iconColor =
                  reason.tone === "danger"
                    ? "text-[#C0362C]"
                    : reason.tone === "warning"
                      ? "text-[#B45309]"
                      : "text-[#0F7B4F]";
                return (
                  <li key={`${reason.title}-${idx}`} className="flex items-start gap-2 text-xs">
                    <Icon
                      className={`w-3.5 h-3.5 shrink-0 mt-0.5 ${iconColor}`}
                      strokeWidth={1.85}
                      aria-hidden="true"
                    />
                    <div className="space-y-0.5 min-w-0">
                      <p className="font-semibold text-[#111C16] leading-snug">{reason.title}</p>
                      <p className="text-[#526058] leading-snug tnum">{reason.detail}</p>
                    </div>
                  </li>
                );
              })}
            </ul>
          </div>
        )}

        {/* Explicit Profit Scope Formula Explanation (P0 Profit Accuracy) */}
        {data.profit_scope_note && (
          <div className="rounded-[9px] bg-[#F6F7F6] border border-[#E3E7E4] px-3 py-2 flex items-start gap-2 text-[11.5px] text-[#526058] leading-relaxed tnum">
            <Info className="w-3.5 h-3.5 text-[#0F7B4F] shrink-0 mt-0.5" strokeWidth={1.8} aria-hidden="true" />
            <span>{data.profit_scope_note}</span>
          </div>
        )}
      </div>
    </div>
  );
}

function BudgetSimulationCard({
  initialData,
  onTriggerCta,
  onApplyDraftHandoff,
}: {
  initialData: BudgetSimulationData;
  onTriggerCta: (cta: CopilotCtaOut) => void;
  onApplyDraftHandoff?: (handoff: Omit<DraftPlanHandoff, "nonce">, targetPath?: string) => void;
}) {
  const [simData, setSimData] = useState<BudgetSimulationData>(initialData);
  const [loadingBudget, setLoadingBudget] = useState<number | null>(null);
  const [simError, setSimError] = useState<string | null>(null);
  const [customOpen, setCustomOpen] = useState(false);
  const [customInput, setCustomInput] = useState("");
  const [itemsExpanded, setItemsExpanded] = useState(false);
  const [profitInfoOpen, setProfitInfoOpen] = useState(false);

  useEffect(() => {
    setSimData(initialData);
  }, [initialData]);

  const runLiveSimulation = async (targetBudgetVnd: number) => {
    if (loadingBudget !== null || targetBudgetVnd <= 0) {
      return;
    }
    setLoadingBudget(targetBudgetVnd);
    setSimError(null);
    try {
      const resp = await apiRequest<CopilotSimulateBudgetResponse>(
        "/api/v1/copilot/simulate-budget",
        {
          method: "POST",
          json: {
            horizon_days: simData.horizon_days,
            budget_vnd: targetBudgetVnd,
          },
        }
      );
      setSimData((prev) => ({
        ...resp.data,
        // Keep stable preset pills so buttons don't jump under the user's cursor
        presets_vnd:
          prev.presets_vnd && prev.presets_vnd.length > 0
            ? prev.presets_vnd
            : resp.data.presets_vnd,
      }));
      setCustomOpen(false);
    } catch (err) {
      setSimError(
        err instanceof ApiError
          ? err.detail
          : "Không thể chạy mô phỏng lúc này. Vui lòng thử lại."
      );
    } finally {
      setLoadingBudget(null);
    }
  };

  const handleCustomSubmit = (event: FormEvent) => {
    event.preventDefault();
    const digits = customInput.replace(/[^\d]/g, "");
    const raw = Number(digits);
    if (!Number.isFinite(raw) || raw <= 0) {
      setSimError("Vui lòng nhập số tiền vốn hợp lệ (ví dụ: 5000000).");
      return;
    }
    // Interpret small numbers like "5" as millions for shop-owner convenience
    const vnd = raw < 1000 ? raw * 1_000_000 : raw;
    void runLiveSimulation(vnd);
  };

  const handleApplyClick = () => {
    const validHorizon = toValidHorizon(simData.horizon_days);
    const hasItemQuantities = Boolean(
      simData.item_quantities && Object.keys(simData.item_quantities).length > 0
    );
    const isShocked = Boolean(simData.is_hypothetical_shock);

    if (onApplyDraftHandoff && (isShocked || hasItemQuantities)) {
      const mapFromItems: Record<string, number> = {};
      for (const row of simData.items || []) {
        if (row.sku) {
          mapFromItems[row.sku] = row.buy_qty;
        }
      }
      const itemOverrides = hasItemQuantities
        ? { ...(simData.item_quantities as Record<string, number>) }
        : mapFromItems;
      const shockLabel = simData.shock_summary || "thay đổi giá/sức mua";
      onApplyDraftHandoff(
        {
          budgetVnd: Math.round(simData.budget_vnd),
          horizonDays: validHorizon,
          itemOverrides,
          sourceNote: isShocked
            ? `Số lượng lấy từ kịch bản giả định (${shockLabel}), tính thành tiền theo giá KiotViet hiện tại.`
            : null,
        },
        "/app/orders"
      );
      return;
    }

    onTriggerCta({
      type: "apply_budget",
      label: isShocked
        ? "Áp dụng số lượng sang bản nháp"
        : "Áp dụng vào phương án nhập hàng",
      path: "/app/orders",
      budget_vnd: simData.budget_vnd,
      horizon_days: simData.horizon_days,
      variant: "primary",
    });
  };

  const visibleItems = itemsExpanded ? simData.items : simData.items.slice(0, 4);
  const utilPct = Math.min(100, Math.max(0, Math.round(simData.budget_utilization_pct)));
  const isShocked = Boolean(simData.is_hypothetical_shock);

  return (
    <div className="w-full max-w-full rounded-[12px] border border-[#E3E7E4] bg-[#FFFFFF] overflow-hidden">
      {/* Simulator Header */}
      <div className="p-3.5 border-b border-[#E3E7E4] space-y-2.5">
        <div className="flex items-center justify-between gap-2">
          <span className="text-[13.5px] font-semibold text-[#111C16]">
            Mô phỏng vốn nhập hàng
          </span>
          <span className="px-2 py-0.5 rounded-[6px] bg-[#EBF4EF] text-[#0F7B4F] text-[11px] font-semibold tnum">
            Tối ưu {simData.horizon_days} ngày
          </span>
        </div>

        {/* Hypothetical Shock Banner */}
        {isShocked && (
          <div className="rounded-[9px] bg-[#FFFBF2] border border-[#EFE0C4] px-3 py-2 flex items-start gap-2 text-xs text-[#9A4A0B]">
            <AlertTriangle
              className="w-3.5 h-3.5 shrink-0 mt-0.5 text-[#B45309]"
              strokeWidth={1.85}
              aria-hidden="true"
            />
            <div className="space-y-0.5 min-w-0 leading-snug">
              <p className="font-semibold text-[#9A4A0B] tnum">
                {simData.shock_summary || "Kịch bản giả định (giá/sức mua thay đổi)"}
              </p>
              <p className="text-[11.5px] text-[#9A4A0B]/90">
                Khi áp dụng sang bản nháp đơn nhập, hệ thống giữ nguyên số lượng mô phỏng và tính lại thành tiền theo giá KiotViet hiện tại.
              </p>
            </div>
          </div>
        )}

        {/* Interactive Budget Preset Pills */}
        <div className="flex flex-wrap items-center gap-1.5">
          {(simData.presets_vnd || []).map((preset) => {
            const active = Math.abs(preset - simData.budget_vnd) < 1000;
            const isBusy = loadingBudget === preset;
            return (
              <button
                key={preset}
                type="button"
                disabled={loadingBudget !== null}
                onClick={() => void runLiveSimulation(preset)}
                className={`min-h-[32px] px-3 rounded-[8px] border text-xs font-semibold tnum inline-flex items-center gap-1.5 transition-colors cursor-pointer disabled:opacity-60 ${
                  active
                    ? "border-[#0F7B4F] bg-[#0F7B4F] text-[#FFFFFF]"
                    : "border-[#E3E7E4] bg-[#F6F7F6] hover:bg-[#ECEFED] text-[#111C16]"
                }`}
              >
                {isBusy && <Loader2 className="w-3 h-3 animate-spin" strokeWidth={2} />}
                <span>{formatPresetChip(preset)}</span>
              </button>
            );
          })}

          <button
            type="button"
            disabled={loadingBudget !== null}
            onClick={() => {
              setCustomOpen((prev) => !prev);
              setCustomInput(String(simData.budget_vnd));
              setSimError(null);
            }}
            className="min-h-[32px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-medium text-[#526058] inline-flex items-center gap-1 cursor-pointer"
          >
            <Pencil className="w-3 h-3" strokeWidth={1.7} aria-hidden="true" />
            <span>Mức khác</span>
          </button>
        </div>

        {customOpen && (
          <form onSubmit={handleCustomSubmit} className="flex items-center gap-1.5 pt-0.5">
            <input
              type="text"
              inputMode="numeric"
              value={customInput}
              onChange={(e) => setCustomInput(e.target.value.replace(/[^\d]/g, ""))}
              placeholder="Nhập số tiền VNĐ (vd: 8000000)"
              aria-label="Nhập mức vốn mô phỏng"
              className="flex-1 min-h-[34px] px-2.5 rounded-[8px] border border-[#D4DAD6] bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-xs text-[#111C16] tnum"
            />
            <button
              type="submit"
              disabled={loadingBudget !== null}
              className="min-h-[34px] px-3 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs font-semibold cursor-pointer shrink-0"
            >
              Mô phỏng
            </button>
          </form>
        )}

        {simError && <p className="text-xs text-[#C0362C]">{simError}</p>}
      </div>

      {/* KPIs + Allocation Bar + Top Selected Items */}
      <div className={`p-3.5 space-y-3 ${loadingBudget !== null ? "opacity-65" : ""}`}>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <p className="text-[11px] text-[#6E7B73]">Tổng tiền nhập</p>
            <p className="text-base font-bold text-[#0F7B4F] tnum mt-0.5">
              {simData.total_cost_vnd !== null ? formatVnd(simData.total_cost_vnd) : "Chỉ hiển thị với chủ tiệm"}
            </p>
          </div>
          <div>
            <p className="text-[11px] text-[#6E7B73]">Ngân sách còn lại</p>
            <p className="text-base font-bold text-[#111C16] tnum mt-0.5">
              {simData.remaining_budget_vnd !== null
                ? formatVnd(simData.remaining_budget_vnd)
                : "—"}
            </p>
          </div>
          <div>
            <p className="text-[11px] text-[#6E7B73]">Mặt hàng được chọn</p>
            <p className="text-base font-bold text-[#111C16] tnum mt-0.5">
              {simData.item_count} mặt hàng
            </p>
          </div>
          <div>
            <div className="flex items-center gap-1">
              <p className="text-[11px] text-[#6E7B73]">Lãi gộp mô phỏng</p>
              {simData.profit_scope_note && (
                <button
                  type="button"
                  onClick={() => setProfitInfoOpen((prev) => !prev)}
                  aria-label="Xem phạm vi tính lãi gộp mô phỏng"
                  className="text-[#6E7B73] hover:text-[#0F7B4F] cursor-pointer"
                >
                  <Info className="w-3 h-3" strokeWidth={1.9} />
                </button>
              )}
            </div>
            <p className="text-base font-bold text-[#0F7B4F] tnum mt-0.5">
              {simData.projected_gross_profit_vnd !== null
                ? formatCompactVnd(simData.projected_gross_profit_vnd)
                : "—"}
            </p>
          </div>
        </div>

        {/* Explicit Profit Scope Note */}
        {simData.profit_scope_note && (profitInfoOpen || simData.new_purchase_gross_profit_vnd !== null) && (
          <p className="text-[11px] text-[#526058] bg-[#F6F7F6] rounded-[8px] px-2.5 py-2 leading-relaxed tnum">
            {simData.profit_scope_note}
          </p>
        )}

        {/* Allocation Progress Bar */}
        <div className="space-y-1">
          <div className="h-2 rounded-full bg-[#ECEFED] overflow-hidden">
            <div
              className="h-full rounded-full bg-[#0F7B4F] transition-[width] duration-300"
              style={{ width: `${utilPct}%` }}
            />
          </div>
          <div className="flex flex-wrap items-center justify-between gap-1 text-[11px] text-[#526058] tnum">
            <span>Phân bổ {utilPct}% ngân sách</span>
            <span>Đáp ứng ~{Math.round(simData.fill_rate_pct)}% nhu cầu</span>
          </div>
        </div>

        {/* Tradeoff Warning when Budget Caps Urgent Items */}
        {simData.unselected_low_count > 0 && (
          <div className="rounded-[8px] bg-[#FFFBF2] border border-[#EFE0C4] px-2.5 py-2 flex items-start gap-2 text-[11.5px] text-[#9A4A0B] tnum">
            <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" strokeWidth={1.85} aria-hidden="true" />
            <span>
              Còn <strong>{simData.unselected_low_count}</strong> mặt hàng sắp hết chưa được chọn do
              giới hạn vốn
              {simData.full_need_vnd
                ? ` (cần khoảng ${formatVnd(simData.full_need_vnd)} để nhập đủ nhu cầu).`
                : "."}
            </span>
          </div>
        )}

        {/* Selected Items Mini-Table */}
        {visibleItems.length > 0 && (
          <div className="rounded-[9px] border border-[#E3E7E4] overflow-hidden">
            <div className="divide-y divide-[#E3E7E4]">
              {visibleItems.map((row) => (
                <div
                  key={row.sku}
                  className="px-3 py-2 flex items-center justify-between gap-2 text-xs bg-[#FFFFFF]"
                >
                  <div className="min-w-0">
                    <p className="font-medium text-[#111C16] truncate">{row.product_name}</p>
                    <p className="text-[11px] text-[#6E7B73] tnum">
                      Đủ bán {formatDays(row.days_of_cover)} · Nhập{" "}
                      <strong className="text-[#0F7B4F]">
                        {row.buy_qty} {row.unit}
                      </strong>
                    </p>
                  </div>
                  {row.purchase_cost_vnd !== null && (
                    <span className="font-semibold text-[#111C16] tnum whitespace-nowrap shrink-0">
                      {formatVnd(row.purchase_cost_vnd)}
                    </span>
                  )}
                </div>
              ))}
            </div>
            {simData.items.length > 4 && (
              <button
                type="button"
                onClick={() => setItemsExpanded((prev) => !prev)}
                className="w-full py-1.5 bg-[#F6F7F6] hover:bg-[#ECEFED] border-t border-[#E3E7E4] text-[11.5px] font-semibold text-[#0F7B4F] inline-flex items-center justify-center gap-1 cursor-pointer"
              >
                {itemsExpanded ? (
                  <>
                    <ChevronUp className="w-3.5 h-3.5" />
                    <span>Thu gọn danh sách</span>
                  </>
                ) : (
                  <>
                    <ChevronDown className="w-3.5 h-3.5" />
                    <span>Xem tất cả {simData.items.length} mặt hàng</span>
                  </>
                )}
              </button>
            )}
          </div>
        )}

        {/* Draft Handoff Primary CTA + Safety Note */}
        <div className="pt-1 space-y-1.5">
          <button
            type="button"
            disabled={loadingBudget !== null}
            onClick={handleApplyClick}
            className="w-full min-h-[40px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-[13.5px] font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer"
          >
            <span>
              {isShocked
                ? "Áp dụng số lượng sang bản nháp"
                : "Áp dụng vào phương án nhập hàng"}
            </span>
            <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
          </button>
          <p className="text-[11px] text-[#6E7B73] text-center leading-snug">
            Phương án chỉ được đưa vào bản nháp để bạn rà soát, chưa tạo phiếu nhập KiotViet.
          </p>
        </div>
      </div>
    </div>
  );
}

function RevenueChartCard({ data }: { data: RevenueChartData }) {
  const chartPoints = (data.points || []).map((p) => ({
    label: p.label,
    value: p.revenue_vnd ?? p.units_sold,
    isForecast: Boolean(p.is_forecast),
    units: p.units_sold,
    invoices: p.invoice_count,
  }));

  const showMoney = data.can_view_financials !== false && data.points.some((p) => p.revenue_vnd !== null);

  return (
    <div className="w-full max-w-full rounded-[12px] border border-[#E3E7E4] bg-[#FFFFFF] p-3.5 space-y-3 overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="text-xs font-semibold text-[#111C16]">
            {data.projected_revenue_vnd !== null
              ? `Doanh thu dự kiến ${data.horizon_days} ngày tới`
              : `Doanh thu ${data.months_count} tháng gần đây`}
          </p>
          {data.sales_through && (
            <p className="text-[11px] text-[#6E7B73] tnum">Dữ liệu KiotViet đến {data.sales_through}</p>
          )}
        </div>
        {(data.projected_revenue_vnd !== null || data.total_revenue_vnd !== null) && (
          <p className="text-base font-bold text-[#0F7B4F] tnum">
            {data.projected_revenue_vnd !== null
              ? formatCompactVnd(data.projected_revenue_vnd)
              : formatCompactVnd(data.total_revenue_vnd!)}
          </p>
        )}
      </div>

      {chartPoints.length > 0 && (
        <div className="h-[170px] w-full">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={chartPoints} margin={{ top: 8, right: 6, left: -12, bottom: 0 }}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="#ECEFED" />
              <XAxis
                dataKey="label"
                tick={{ fontSize: 11, fill: "#526058" }}
                axisLine={{ stroke: "#E3E7E4" }}
                tickLine={false}
              />
              <YAxis
                tick={{ fontSize: 10.5, fill: "#6E7B73" }}
                axisLine={false}
                tickLine={false}
                tickFormatter={(v: number) =>
                  showMoney
                    ? v >= 1_000_000
                      ? `${Math.round(v / 1_000_000)}tr`
                      : `${Math.round(v / 1_000)}k`
                    : String(Math.round(v))
                }
              />
              <Tooltip
                cursor={{ fill: "#F6F7F6" }}
                contentStyle={{
                  backgroundColor: "#FFFFFF",
                  borderColor: "#E3E7E4",
                  borderRadius: "9px",
                  fontSize: "12px",
                }}
                formatter={(val: number) => [
                  showMoney ? formatVnd(val) : `${formatQty(val)} đơn vị`,
                  showMoney ? "Doanh thu" : "Sản lượng",
                ]}
              />
              <Bar dataKey="value" radius={[6, 6, 0, 0]} maxBarSize={36}>
                {chartPoints.map((entry, idx) => (
                  <Cell
                    key={`cell-${idx}`}
                    fill={
                      entry.isForecast || idx === chartPoints.length - 1
                        ? "#0F7B4F"
                        : "#A9BFB3"
                    }
                  />
                ))}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        </div>
      )}

      {data.trend_note && (
        <p className="text-xs text-[#526058] pt-2 border-t border-[#E3E7E4] tnum">
          {data.trend_note}
        </p>
      )}
    </div>
  );
}

function ProductRankingTable({ data }: { data: ProductRankingData }) {
  const isOverstock = data.ranking_kind === "overstock";
  const isMissingCost = data.ranking_kind === "missing_cost";

  return (
    <div className="w-full max-w-full rounded-[12px] border border-[#E3E7E4] bg-[#FFFFFF] overflow-hidden">
      <div className="px-3.5 py-3 border-b border-[#E3E7E4] flex items-start justify-between gap-2 bg-[#F6F7F6]/60">
        <div className="min-w-0">
          <p className="text-[13px] font-semibold text-[#111C16] leading-snug">{data.title}</p>
          {data.subtitle && (
            <p className="text-[11px] text-[#6E7B73] mt-0.5 leading-snug">{data.subtitle}</p>
          )}
        </div>
        {data.total_metric_vnd !== null && data.total_metric_vnd !== undefined && (
          <div className="text-right shrink-0">
            {data.total_metric_label && (
              <p className="text-[10.5px] text-[#6E7B73]">{data.total_metric_label}</p>
            )}
            <p
              className={`text-sm font-bold tnum ${
                isOverstock ? "text-[#B45309]" : "text-[#0F7B4F]"
              }`}
            >
              {formatVnd(data.total_metric_vnd)}
            </p>
          </div>
        )}
      </div>

      <div className="divide-y divide-[#E3E7E4]">
        {(data.rows || []).map((row, idx) => (
          <div
            key={`${row.sku}-${idx}`}
            className="px-3.5 py-2.5 flex items-center justify-between gap-3 text-xs"
          >
            <div className="min-w-0">
              <p className="font-semibold text-[#111C16] truncate">{row.product_name}</p>
              <p className="text-[11px] text-[#6E7B73] tnum mt-0.5">
                {isMissingCost ? (
                  <>Mã {row.sku} · {row.note || "Thiếu giá vốn"}</>
                ) : data.ranking_kind === "suppliers" ? (
                  <>
                    {row.current_stock ?? 0} mặt hàng · {row.supplier}
                  </>
                ) : (
                  <>
                    Tồn {formatQty(row.current_stock ?? 0)} {row.unit}
                    {typeof row.days_of_cover === "number" && (
                      <> · Đủ bán {formatDays(row.days_of_cover)}</>
                    )}
                  </>
                )}
              </p>
            </div>

            <div className="text-right shrink-0 space-y-0.5">
              {row.value_vnd !== null && row.value_vnd !== undefined ? (
                <p
                  className={`font-semibold tnum ${
                    isOverstock ? "text-[#B45309]" : "text-[#111C16]"
                  }`}
                >
                  {formatVnd(row.value_vnd)}
                </p>
              ) : row.forecast_demand !== undefined ? (
                <p className="font-semibold text-[#0F7B4F] tnum">
                  ~{formatQty(row.forecast_demand)} {row.unit}
                </p>
              ) : null}

              {row.badge && (
                <span
                  className={`inline-block px-1.5 py-0.5 rounded-[5px] text-[10.5px] font-semibold ${
                    isOverstock || isMissingCost
                      ? "bg-[#FFFBF2] text-[#B45309]"
                      : data.ranking_kind === "low_stock"
                        ? "bg-[#FEF2F2] text-[#C0362C]"
                        : "bg-[#EBF4EF] text-[#0F7B4F]"
                  }`}
                >
                  {row.badge}
                </span>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function PurchaseOrderCards({ data }: { data: PurchaseOrderCardData }) {
  return (
    <div className="w-full max-w-full space-y-2.5">
      {(data.orders || []).map((po) => {
        const badgeTone =
          po.status_tone === "success"
            ? "bg-[#EBF4EF] text-[#0F7B4F]"
            : po.status_tone === "warning"
              ? "bg-[#FFFBF2] text-[#B45309]"
              : po.status_tone === "danger"
                ? "bg-[#FEF2F2] text-[#C0362C]"
                : "bg-[#F6F7F6] text-[#526058]";
        return (
          <div
            key={po.order_id}
            className="w-full max-w-full min-w-0 rounded-[12px] border border-[#E3E7E4] bg-[#FFFFFF] p-3.5 space-y-2.5 overflow-hidden"
          >
            <div className="flex items-start justify-between gap-2">
              <div className="flex items-center gap-2">
                <Receipt className="w-4 h-4 text-[#0F7B4F] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                <div>
                  <p className="text-sm font-semibold text-[#111C16] tnum">{po.order_code}</p>
                  <p className="text-[11px] text-[#6E7B73] tnum">
                    {po.created_at} · {po.item_count} mặt hàng · {po.horizon_days} ngày
                  </p>
                </div>
              </div>
              <span className={`px-2 py-0.5 rounded-[6px] text-[11px] font-semibold ${badgeTone}`}>
                {po.status_label}
              </span>
            </div>

            {po.total_cost_vnd !== null && (
              <div className="flex items-center justify-between text-xs pt-2 border-t border-[#E3E7E4] tnum">
                <span className="text-[#526058]">Tổng tiền nhập</span>
                <span className="font-bold text-[#111C16]">{formatVnd(po.total_cost_vnd)}</span>
              </div>
            )}

            {po.suppliers.length > 0 && (
              <div className="space-y-1 pt-1.5 border-t border-[#E3E7E4]">
                {po.suppliers.slice(0, 4).map((sup, i) => (
                  <div
                    key={`${sup.supplier}-${i}`}
                    className="flex items-center justify-between gap-2 text-[11.5px]"
                  >
                    <span className="text-[#526058] truncate">
                      {sup.supplier} ({sup.item_count} mặt hàng)
                      {sup.po_code ? ` · ${sup.po_code}` : ""}
                    </span>
                    {sup.total_vnd !== null && (
                      <span className="font-medium text-[#111C16] tnum shrink-0">
                        {formatVnd(sup.total_vnd)}
                      </span>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function formatComparisonCell(
  value: string | number | null | undefined,
  format: "text" | "vnd" | "qty" | "days" | "pct" | undefined,
  unit?: string
): string {
  if (value === null || value === undefined || value === "") {
    return "—";
  }
  if (format === "vnd") {
    const num = typeof value === "number" ? value : Number(value);
    return Number.isFinite(num) ? formatVnd(num) : String(value);
  }
  if (format === "qty") {
    const num = typeof value === "number" ? value : Number(value);
    if (!Number.isFinite(num)) {
      return String(value);
    }
    return unit ? `${formatQty(num)} ${unit}` : formatQty(num);
  }
  if (format === "days") {
    const num = typeof value === "number" ? value : Number(value);
    return Number.isFinite(num) ? formatDays(num) : String(value);
  }
  if (format === "pct") {
    const num = typeof value === "number" ? value : Number(value);
    if (!Number.isFinite(num)) {
      return String(value);
    }
    return Number.isInteger(num)
      ? `${num}%`
      : `${num.toFixed(1).replace(".", ",")}%`;
  }
  return String(value);
}

function ComparisonTableCard({ data }: { data: ComparisonTableData }) {
  const products = Array.isArray(data.products) ? data.products : [];
  const rows = Array.isArray(data.rows) ? data.rows : [];

  return (
    <div className="w-full max-w-full rounded-[12px] border border-[#E3E7E4] bg-[#FFFFFF] overflow-hidden">
      <div className="px-3.5 py-3 border-b border-[#E3E7E4] bg-[#F6F7F6]/60 flex items-center justify-between gap-2">
        <p className="text-[13px] font-semibold text-[#111C16] leading-snug">
          {data.title || "So sánh mặt hàng"}
        </p>
        {typeof data.horizon_days === "number" && data.horizon_days > 0 && (
          <span className="px-2 py-0.5 rounded-[6px] bg-[#EBF4EF] text-[#0F7B4F] text-[11px] font-semibold tnum shrink-0">
            Khung {data.horizon_days} ngày
          </span>
        )}
      </div>

      {products.length === 0 ? (
        <p className="px-3.5 py-3 text-xs text-[#6E7B73]">
          Chưa đủ mặt hàng để hiển thị bảng so sánh.
        </p>
      ) : (
        <div className="w-full max-w-full overflow-x-auto">
          <table className="w-full text-xs border-collapse">
            <thead className="bg-[#FAFBF9] border-b border-[#E3E7E4]">
              <tr>
                <th className="px-3 py-2.5 text-left font-semibold text-[#526058] whitespace-nowrap">
                  Chỉ số
                </th>
                {products.map((prod, idx) => (
                  <th
                    key={`${prod.sku}-${idx}`}
                    className="px-3 py-2.5 text-right font-semibold text-[#111C16] min-w-[128px]"
                  >
                    <div className="font-semibold text-[#111C16] leading-snug">
                      {prod.product_name}
                    </div>
                    <div className="text-[10.5px] font-normal text-[#6E7B73] tnum mt-0.5">
                      Mã {prod.sku}
                    </div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E3E7E4]">
              {rows.map((row, rIdx) => {
                const isNumericFormat =
                  row.format === "vnd" ||
                  row.format === "qty" ||
                  row.format === "days" ||
                  row.format === "pct";
                return (
                  <tr key={`${row.metric_label}-${rIdx}`} className="bg-[#FFFFFF]">
                    <td className="px-3 py-2 font-medium text-[#526058] whitespace-nowrap bg-[#FAFBF9]/60">
                      {row.metric_label}
                    </td>
                    {products.map((prod, cIdx) => {
                      const rawVal = Array.isArray(row.values) ? row.values[cIdx] : null;
                      const formatted = formatComparisonCell(
                        rawVal,
                        row.format,
                        row.format === "qty" ? prod.unit : undefined
                      );
                      const toneClass =
                        row.format === "text" && typeof rawVal === "string"
                          ? rawVal === "Sắp hết" || rawVal === "Biên lãi âm"
                            ? "text-[#C0362C] font-semibold"
                            : rawVal === "Đang ôm vốn"
                              ? "text-[#B45309] font-semibold"
                              : rawVal === "Ổn định"
                                ? "text-[#0F7B4F] font-semibold"
                                : "text-[#111C16]"
                          : "text-[#111C16]";
                      return (
                        <td
                          key={`${row.metric_label}-${prod.sku}-${cIdx}`}
                          className={`px-3 py-2 text-right tnum ${
                            isNumericFormat ? "font-semibold whitespace-nowrap" : ""
                          } ${toneClass}`}
                        >
                          {formatted}
                        </td>
                      );
                    })}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

const PROPOSAL_STATUS_META: Record<
  ActionProposalStatus,
  { label: string; className: string }
> = {
  pending: {
    label: "Chờ xác nhận",
    className: "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]",
  },
  processing: {
    label: "Đang xử lý",
    className: "bg-[#EBF4EF] text-[#0F7B4F] border border-[#D4E6DC]",
  },
  confirmed: {
    label: "Đã xác nhận",
    className: "bg-[#EBF4EF] text-[#0F7B4F] border border-[#C6DFD2]",
  },
  cancelled: {
    label: "Đã hủy",
    className: "bg-[#F6F7F6] text-[#6E7B73] border border-[#E3E7E4]",
  },
  expired: {
    label: "Đã hết hạn",
    className: "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]",
  },
  failed: {
    label: "Thất bại",
    className: "bg-[#FEF2F2] text-[#C0362C] border border-[#FECACA]",
  },
};

const FIELD_LABEL_VI: Record<string, string> = {
  purchase_unit_cost: "Giá nhập",
  unit_cost: "Giá nhập",
  cost_price: "Giá nhập",
  ref_price: "Giá bán",
  selling_price: "Giá bán",
  price: "Giá bán",
  pack_size: "Quy cách đóng kiện",
  moq: "Đặt tối thiểu",
  minimum_order_qty: "Đặt tối thiểu",
  min_order_qty: "Đặt tối thiểu",
  days_of_cover: "Ngày đủ bán",
  opening_stock: "Tồn hiện tại",
  current_stock: "Tồn hiện tại",
  incoming_stock: "Hàng đang về",
  forecast_qty: "Sức bán dự kiến",
  projected_qty: "Sức bán dự kiến",
  monthly_demand: "Sức bán dự kiến",
  daily_demand: "Sức bán mỗi ngày",
  suggested_order_qty: "Đề xuất nhập",
  recommended_qty: "Đề xuất nhập",
  buy_qty: "Số lượng nhập",
  qty: "Số lượng",
  unit: "Đơn vị",
  supplier: "Nhà cung cấp",
  supplier_name: "Nhà cung cấp",
  lead_time_days: "Thời gian giao hàng",
  safety_days: "Ngày dự phòng",
  safety_stock: "Tồn tối thiểu",
  sku: "Mã hàng",
  product_name: "Tên mặt hàng",
  category: "Nhóm hàng",
  margin_pct: "Biên lợi nhuận",
  gross_margin_pct: "Biên lãi gộp",
  is_active: "Đang kinh doanh",
};

function resolveVietnameseFieldLabel(rawFieldKey: string, explicitLabel?: unknown): string {
  if (typeof explicitLabel === "string" && explicitLabel.trim()) {
    const trimmed = explicitLabel.trim();
    const mapped = FIELD_LABEL_VI[trimmed.toLowerCase()];
    if (mapped) {
      return mapped;
    }
    if (!/^[a-z0-9_]+$/i.test(trimmed)) {
      return trimmed;
    }
  }
  const normalizedKey = rawFieldKey.trim().toLowerCase();
  return FIELD_LABEL_VI[normalizedKey] || "Thông số sản phẩm";
}

function formatOverrideFieldValue(field: string, val: unknown): string {
  if (val === null || val === undefined || val === "") {
    return "—";
  }
  const norm = field.trim().toLowerCase();
  if (
    norm === "purchase_unit_cost" ||
    norm === "unit_cost" ||
    norm === "cost_price" ||
    norm === "ref_price" ||
    norm === "selling_price" ||
    norm === "price"
  ) {
    const num = Number(val);
    return Number.isFinite(num) ? formatVnd(num) : String(val);
  }
  if (norm === "days_of_cover" || norm === "lead_time_days" || norm === "safety_days") {
    const num = Number(val);
    return Number.isFinite(num) ? `${formatQty(num)} ngày` : String(val);
  }
  if (norm === "margin_pct" || norm === "gross_margin_pct") {
    const num = Number(val);
    return Number.isFinite(num) ? `${formatQty(num)}%` : String(val);
  }
  return String(val);
}

function getProposalActionIcon(actionType: string) {
  switch (actionType) {
    case "confirm_purchase_order":
      return ClipboardCheck;
    case "apply_order_draft":
      return ClipboardList;
    case "update_sku_overrides":
      return SlidersHorizontal;
    case "trigger_pos_sync":
      return RefreshCw;
    case "delete_store_memory":
      return Trash2;
    case "save_store_memory":
      return BookmarkCheck;
    default:
      return ClipboardCheck;
  }
}

const DEFAULT_CONFIRM_PO_SAFETY_NOTE =
  "Chỉ chốt lưu đơn trên RetailPilot AI — chưa tự đẩy phiếu nhập sang KiotViet.";

function formatProposalExpiresAt(iso: string | null | undefined): string | null {
  if (!iso) {
    return null;
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return null;
  }
  try {
    const tz = "Asia/Ho_Chi_Minh";
    const time = new Intl.DateTimeFormat("vi-VN", {
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
      timeZone: tz,
    }).format(date);
    const dayKeyFmt = new Intl.DateTimeFormat("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      timeZone: tz,
    });
    const sameDay = dayKeyFmt.format(date) === dayKeyFmt.format(new Date());
    if (sameDay) {
      return `Hiệu lực đến ${time}`;
    }
    const dayMonth = new Intl.DateTimeFormat("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      timeZone: tz,
    }).format(date);
    return `Hiệu lực đến ${time} · ${dayMonth}`;
  } catch {
    return null;
  }
}

function ActionProposalCard({
  data,
  onConfirmProposal,
  onCancelProposal,
  onRegenerateProposal,
  onTriggerCta,
}: {
  data: ActionProposalData;
  onConfirmProposal?: (proposalUid: string) => Promise<ConfirmProposalResult | void> | void;
  onCancelProposal?: (proposalUid: string) => Promise<ActionProposalData | null | void> | void;
  onRegenerateProposal?: (proposal: ActionProposalData) => void;
  onTriggerCta?: (cta: CopilotCtaOut) => void;
}) {
  const [submittingAction, setSubmittingAction] = useState<"confirm" | "cancel" | null>(null);
  const [localStatus, setLocalStatus] = useState<ActionProposalStatus | null>(null);
  const [localResult, setLocalResult] = useState<Record<string, unknown> | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [itemsExpanded, setItemsExpanded] = useState(false);
  const busyRef = useRef(false);

  // Full local state reset only when switching to a different proposal
  useEffect(() => {
    setLocalStatus(null);
    setLocalResult(null);
    setActionError(null);
  }, [data.proposal_uid]);

  // When parent updates proposal status, clear local overrides while preserving actionError on expired/failed
  useEffect(() => {
    setLocalStatus(null);
    setLocalResult(null);
    if (data.status === "confirmed" || data.status === "cancelled") {
      setActionError(null);
    }
  }, [data.status]);

  const effectiveStatus: ActionProposalStatus =
    submittingAction === "confirm"
      ? "processing"
      : data.status !== "pending"
        ? data.status
        : localStatus ?? data.status;

  const effectiveResult = (localResult ?? data.result ?? null) as Record<string, unknown> | null;
  const preview = (data.preview && typeof data.preview === "object" ? data.preview : {}) as Record<
    string,
    unknown
  >;
  const statusMeta = PROPOSAL_STATUS_META[effectiveStatus] ?? PROPOSAL_STATUS_META.pending;
  const Icon = getProposalActionIcon(data.action_type);

  const handleConfirm = async () => {
    if (busyRef.current || submittingAction !== null || effectiveStatus !== "pending") {
      return;
    }
    if (!onConfirmProposal) {
      return;
    }
    busyRef.current = true;
    setSubmittingAction("confirm");
    setActionError(null);
    try {
      const outcome = await onConfirmProposal(data.proposal_uid);
      if (outcome && typeof outcome === "object" && "status" in outcome) {
        const res = outcome as ConfirmProposalResult;
        setLocalStatus(res.status);
        if (res.proposal?.result) {
          setLocalResult(res.proposal.result);
        }
        if (res.conflict && res.message) {
          setActionError(res.message);
        } else if (!res.ok && res.message) {
          setActionError(res.message);
        }
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setLocalStatus("expired");
        setActionError(err.detail);
      } else if (err instanceof ApiError && (err.status === 422 || err.status >= 500)) {
        setLocalStatus("failed");
        setActionError(err.detail);
      } else {
        setActionError(
          err instanceof Error
            ? err.message
            : "Chưa thực hiện được yêu cầu này. Vui lòng thử lại."
        );
      }
    } finally {
      busyRef.current = false;
      setSubmittingAction(null);
    }
  };

  const handleCancel = async () => {
    if (busyRef.current || submittingAction !== null || effectiveStatus !== "pending") {
      return;
    }
    if (!onCancelProposal) {
      return;
    }
    busyRef.current = true;
    setSubmittingAction("cancel");
    setActionError(null);
    try {
      const outcome = await onCancelProposal(data.proposal_uid);
      if (outcome && typeof outcome === "object" && "status" in outcome && outcome.status) {
        setLocalStatus(outcome.status);
      } else {
        setLocalStatus("cancelled");
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setLocalStatus("expired");
        setActionError(err.detail);
      } else {
        setActionError(
          err instanceof Error ? err.message : "Không thể hủy đề xuất lúc này."
        );
      }
    } finally {
      busyRef.current = false;
      setSubmittingAction(null);
    }
  };

  const isOrderAction =
    data.action_type === "confirm_purchase_order" || data.action_type === "apply_order_draft";
  const previewItems = Array.isArray(preview.items)
    ? (preview.items as Array<Record<string, unknown>>)
    : [];
  const visibleOrderItems = itemsExpanded ? previewItems : previewItems.slice(0, 6);
  const snappedNotes = Array.isArray(preview.snapped_notes)
    ? preview.snapped_notes.filter((s): s is string => typeof s === "string" && Boolean(s.trim()))
    : [];
  const previewWarnings = Array.isArray(preview.warnings)
    ? preview.warnings.filter((s): s is string => typeof s === "string" && Boolean(s.trim()))
    : [];
  const safetyNote =
    (typeof data.safety_note === "string" && data.safety_note.trim()) ||
    (typeof preview.safety_note === "string" && preview.safety_note.trim()) ||
    (data.action_type === "confirm_purchase_order" ? DEFAULT_CONFIRM_PO_SAFETY_NOTE : null);
  const expiresLabel =
    effectiveStatus === "pending" ? formatProposalExpiresAt(data.expires_at) : null;
  const totalCostVnd =
    typeof preview.total_cost_vnd === "number" && Number.isFinite(preview.total_cost_vnd)
      ? preview.total_cost_vnd
      : null;

  const overrideChanges = Array.isArray(preview.changes)
    ? (preview.changes as Array<Record<string, unknown>>)
    : [];

  const resultOrderCode =
    effectiveResult && typeof effectiveResult.order_code === "string"
      ? effectiveResult.order_code
      : null;

  const isConfirmSubmitting = submittingAction === "confirm" || effectiveStatus === "processing";
  const isCancelSubmitting = submittingAction === "cancel";
  const isBusy = isConfirmSubmitting || isCancelSubmitting;

  return (
    <div className="w-full max-w-full rounded-[12px] border border-[#D4E6DC] bg-[#FFFFFF] overflow-hidden">
      {/* Header */}
      <div className="px-3.5 py-3 border-b border-[#E3E7E4] bg-[#FAFBF9] flex items-start justify-between gap-2.5">
        <div className="flex items-start gap-2.5 min-w-0">
          <span className="w-8 h-8 rounded-[8px] bg-[#EBF4EF] border border-[#D4E6DC] text-[#0F7B4F] inline-flex items-center justify-center shrink-0 mt-0.5">
            <Icon className="w-4 h-4" strokeWidth={1.75} aria-hidden="true" />
          </span>
          <div className="min-w-0">
            <p className="text-[13.5px] font-semibold text-[#111C16] leading-snug">
              {data.title || "Đề xuất hành động"}
            </p>
            {data.summary && (
              <p className="text-xs text-[#526058] mt-0.5 leading-snug tnum">
                {data.summary}
              </p>
            )}
            {expiresLabel && (
              <p className="text-[11px] text-[#6E7B73] mt-1 inline-flex items-center gap-1 tnum">
                <Clock className="w-3 h-3 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                <span>{expiresLabel}</span>
              </p>
            )}
          </div>
        </div>
        <span
          className={`px-2 py-0.5 rounded-[6px] text-[11px] font-semibold shrink-0 whitespace-nowrap ${statusMeta.className}`}
        >
          {statusMeta.label}
        </span>
      </div>

      {/* Preview Body */}
      <div className="p-3.5 space-y-3">
        {/* 1. confirm_purchase_order / apply_order_draft */}
        {isOrderAction && (
          <div className="space-y-2.5">
            {typeof preview.supplier_filter_note === "string" && preview.supplier_filter_note && (
              <p className="text-xs text-[#526058] bg-[#F6F7F6] rounded-[8px] px-2.5 py-1.5">
                {preview.supplier_filter_note}
              </p>
            )}

            {visibleOrderItems.length > 0 && (
              <div className="w-full max-w-full overflow-x-auto rounded-[9px] border border-[#E3E7E4]">
                <table className="w-full text-xs border-collapse">
                  <thead className="bg-[#F6F7F6] border-b border-[#E3E7E4]">
                    <tr>
                      <th className="px-2.5 py-2 text-left font-semibold text-[#526058]">
                        Mặt hàng
                      </th>
                      <th className="px-2.5 py-2 text-right font-semibold text-[#526058] whitespace-nowrap">
                        Số lượng
                      </th>
                      <th className="px-2.5 py-2 text-right font-semibold text-[#526058] whitespace-nowrap">
                        Thành tiền
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#E3E7E4] bg-[#FFFFFF]">
                    {visibleOrderItems.map((it, idx) => {
                      const sku = String(it.sku ?? idx);
                      const name = String(it.product_name ?? sku);
                      const unit = String(it.unit ?? "");
                      const supplier = String(it.supplier ?? "");
                      const qty = Number(it.qty ?? 0);
                      const subtotal =
                        typeof it.subtotal_vnd === "number" && Number.isFinite(it.subtotal_vnd)
                          ? it.subtotal_vnd
                          : typeof it.unit_cost_vnd === "number" && Number.isFinite(it.unit_cost_vnd)
                            ? it.unit_cost_vnd * qty
                            : null;
                      return (
                        <tr key={`${sku}-${idx}`}>
                          <td className="px-2.5 py-2">
                            <div className="font-medium text-[#111C16] leading-snug">{name}</div>
                            {supplier && (
                              <div className="text-[11px] text-[#6E7B73]">{supplier}</div>
                            )}
                          </td>
                          <td className="px-2.5 py-2 text-right font-semibold text-[#0F7B4F] tnum whitespace-nowrap">
                            {formatQty(qty)} {unit}
                          </td>
                          <td className="px-2.5 py-2 text-right font-semibold text-[#111C16] tnum whitespace-nowrap">
                            {subtotal !== null ? formatVnd(subtotal) : "—"}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
                {previewItems.length > 6 && (
                  <button
                    type="button"
                    onClick={() => setItemsExpanded((prev) => !prev)}
                    className="w-full py-1.5 bg-[#F6F7F6] hover:bg-[#ECEFED] border-t border-[#E3E7E4] text-[11.5px] font-semibold text-[#0F7B4F] inline-flex items-center justify-center gap-1 cursor-pointer"
                  >
                    {itemsExpanded ? (
                      <>
                        <ChevronUp className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>Thu gọn danh sách</span>
                      </>
                    ) : (
                      <>
                        <ChevronDown className="w-3.5 h-3.5" aria-hidden="true" />
                        <span>Xem tất cả {previewItems.length} mặt hàng</span>
                      </>
                    )}
                  </button>
                )}
              </div>
            )}

            {totalCostVnd !== null && (
              <div className="flex items-center justify-between gap-2 px-3 py-2 rounded-[8px] bg-[#F6F7F6] text-xs tnum">
                <span className="font-medium text-[#526058]">Tổng tiền dự kiến</span>
                <span className="text-sm font-bold text-[#0F7B4F]">{formatVnd(totalCostVnd)}</span>
              </div>
            )}

            {snappedNotes.length > 0 && (
              <div className="rounded-[8px] bg-[#F6F7F6] border border-[#E3E7E4] px-3 py-2 space-y-1 text-[11.5px] text-[#526058] tnum">
                <p className="font-semibold text-[#111C16] flex items-center gap-1.5">
                  <Info className="w-3.5 h-3.5 text-[#0F7B4F] shrink-0" aria-hidden="true" />
                  <span>Ghi chú làm tròn quy cách / số lượng tối thiểu</span>
                </p>
                {snappedNotes.map((note, idx) => (
                  <p key={`snap-${idx}`} className="leading-snug">
                    • {note}
                  </p>
                ))}
              </div>
            )}

            {previewWarnings.length > 0 && (
              <div className="rounded-[8px] bg-[#FFFBF2] border border-[#EFE0C4] px-3 py-2 space-y-1 text-[11.5px] text-[#9A4A0B] tnum">
                {previewWarnings.map((warn, idx) => (
                  <p key={`warn-${idx}`} className="flex items-start gap-1.5 leading-snug">
                    <AlertTriangle
                      className="w-3.5 h-3.5 shrink-0 mt-0.5 text-[#B45309]"
                      strokeWidth={1.85}
                      aria-hidden="true"
                    />
                    <span>{warn}</span>
                  </p>
                ))}
              </div>
            )}

            {safetyNote && (
              <div className="rounded-[8px] bg-[#FAFBF9] border border-[#D4E6DC] px-3 py-2 flex items-start gap-2 text-[11.5px] text-[#111C16] leading-snug">
                <ShieldCheck
                  className="w-3.5 h-3.5 shrink-0 mt-0.5 text-[#0F7B4F]"
                  strokeWidth={1.85}
                  aria-hidden="true"
                />
                <span className="font-medium">{safetyNote}</span>
              </div>
            )}
          </div>
        )}

        {/* 2. update_sku_overrides */}
        {data.action_type === "update_sku_overrides" && overrideChanges.length > 0 && (
          <div className="w-full max-w-full overflow-x-auto rounded-[9px] border border-[#E3E7E4]">
            <table className="w-full text-xs border-collapse">
              <thead className="bg-[#F6F7F6] border-b border-[#E3E7E4]">
                <tr>
                  <th className="px-2.5 py-2 text-left font-semibold text-[#526058]">
                    Mặt hàng / Thông số
                  </th>
                  <th className="px-2.5 py-2 text-right font-semibold text-[#526058]">Trước</th>
                  <th className="px-2.5 py-2 text-right font-semibold text-[#526058]">Sau</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E3E7E4] bg-[#FFFFFF]">
                {overrideChanges.flatMap((ch, chIdx) => {
                  const prodName = String(ch.product_name ?? ch.sku ?? "");
                  const fields = Array.isArray(ch.fields)
                    ? (ch.fields as Array<Record<string, unknown>>)
                    : [];
                  return fields.map((f, fIdx) => {
                    const fieldKey = String(f.field ?? "");
                    const fieldLabel = resolveVietnameseFieldLabel(fieldKey, f.label);
                    return (
                      <tr key={`${String(ch.sku ?? chIdx)}-${fieldKey}-${fIdx}`}>
                        <td className="px-2.5 py-2">
                          <div className="font-medium text-[#111C16]">{prodName}</div>
                          <div className="text-[11px] text-[#6E7B73]">{fieldLabel}</div>
                        </td>
                        <td className="px-2.5 py-2 text-right text-[#6E7B73] line-through tnum whitespace-nowrap">
                          {formatOverrideFieldValue(fieldKey, f.before)}
                        </td>
                        <td className="px-2.5 py-2 text-right font-semibold text-[#0F7B4F] tnum whitespace-nowrap">
                          {formatOverrideFieldValue(fieldKey, f.after)}
                        </td>
                      </tr>
                    );
                  });
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* 3. trigger_pos_sync */}
        {data.action_type === "trigger_pos_sync" && (
          <div className="rounded-[9px] bg-[#F6F7F6] border border-[#E3E7E4] px-3 py-2.5 space-y-1 text-xs text-[#526058]">
            {typeof preview.provider_label === "string" && (
              <p>
                Nguồn dữ liệu:{" "}
                <strong className="text-[#111C16]">{preview.provider_label}</strong>
                {typeof preview.retailer_name === "string" && preview.retailer_name
                  ? ` · ${preview.retailer_name}`
                  : ""}
              </p>
            )}
            {typeof preview.branch_name === "string" && preview.branch_name && (
              <p>
                Chi nhánh: <strong className="text-[#111C16]">{preview.branch_name}</strong>
              </p>
            )}
            {typeof preview.sync_scope_label === "string" && (
              <p>
                Phạm vi: <strong className="text-[#111C16]">{preview.sync_scope_label}</strong>
              </p>
            )}
          </div>
        )}

        {/* 4. save_store_memory / delete_store_memory */}
        {(data.action_type === "save_store_memory" ||
          data.action_type === "delete_store_memory") && (
          <div className="rounded-[9px] bg-[#F6F7F6] border border-[#E3E7E4] px-3 py-2.5 space-y-1 text-xs">
            {typeof preview.category_label === "string" && (
              <p className="text-[11px] font-semibold text-[#0F7B4F]">{preview.category_label}</p>
            )}
            {typeof preview.content === "string" && (
              <p className="text-[#111C16] leading-relaxed">{preview.content}</p>
            )}
          </div>
        )}

        {/* Inline action error when still pending */}
        {actionError && effectiveStatus === "pending" && (
          <p className="text-xs text-[#C0362C] leading-snug">{actionError}</p>
        )}

        {/* Status-driven Action Footer */}
        {(effectiveStatus === "pending" || effectiveStatus === "processing") && (
          <div className="flex items-center gap-2 pt-0.5">
            <button
              type="button"
              disabled={isBusy}
              onClick={() => void handleConfirm()}
              className="flex-1 min-h-[38px] px-3.5 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 disabled:cursor-not-allowed text-[#FFFFFF] text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
            >
              {isConfirmSubmitting ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" aria-hidden="true" />
                  <span>Đang xử lý...</span>
                </>
              ) : (
                <>
                  <CheckCircle2 className="w-3.5 h-3.5 shrink-0" strokeWidth={1.9} aria-hidden="true" />
                  <span>Xác nhận thực hiện</span>
                </>
              )}
            </button>
            <button
              type="button"
              disabled={isBusy}
              onClick={() => void handleCancel()}
              className="min-h-[38px] px-3.5 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] disabled:opacity-50 disabled:cursor-not-allowed text-[#526058] text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
            >
              {isCancelSubmitting && (
                <Loader2 className="w-3.5 h-3.5 animate-spin shrink-0" aria-hidden="true" />
              )}
              <span>Hủy</span>
            </button>
          </div>
        )}

        {effectiveStatus === "confirmed" && (
          <div className="rounded-[9px] bg-[#EBF4EF] border border-[#C6DFD2] px-3 py-2.5 space-y-2 text-xs text-[#0F7B4F]">
            <p className="font-semibold flex items-center gap-1.5 tnum">
              <CheckCircle2 className="w-4 h-4 shrink-0" strokeWidth={2} aria-hidden="true" />
              <span>
                {resultOrderCode
                  ? `Đã xác nhận · ${resultOrderCode}`
                  : typeof effectiveResult?.updated_count === "number"
                    ? `Đã xác nhận · Cập nhật ${effectiveResult.updated_count} mặt hàng`
                    : typeof effectiveResult?.synced_skus === "number"
                      ? `Đã xác nhận · Đồng bộ ${effectiveResult.synced_skus} mặt hàng`
                      : data.action_type === "save_store_memory"
                        ? "Đã xác nhận · Đã lưu quy tắc cửa hàng"
                        : data.action_type === "delete_store_memory"
                          ? "Đã xác nhận · Đã xóa quy tắc cửa hàng"
                          : data.action_type === "apply_order_draft"
                            ? "Đã xác nhận · Đã áp dụng sang bản nháp đơn nhập"
                            : "Đã hoàn tất thành công"}
              </span>
            </p>
            {resultOrderCode && onTriggerCta && (
              <button
                type="button"
                onClick={() =>
                  onTriggerCta({
                    type: "navigate",
                    label: "Xem lịch sử đơn nhập",
                    path: "/app/orders?tab=history",
                    variant: "secondary",
                  })
                }
                className="min-h-[32px] px-3 rounded-[7px] border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-xs font-semibold text-[#0F7B4F] inline-flex items-center gap-1.5 cursor-pointer"
              >
                <span>Xem lịch sử đơn nhập</span>
                <ArrowRight className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
              </button>
            )}
          </div>
        )}

        {effectiveStatus === "expired" && (
          <div className="rounded-[9px] bg-[#FFFBF2] border border-[#EFE0C4] px-3 py-2.5 space-y-2 text-xs text-[#9A4A0B]">
            <p className="flex items-start gap-1.5 leading-snug">
              <AlertTriangle
                className="w-4 h-4 shrink-0 mt-0.5 text-[#B45309]"
                strokeWidth={1.85}
                aria-hidden="true"
              />
              <span>
                {actionError ||
                  "Phương án đã hết hiệu lực hoặc tồn kho/giá vốn vừa thay đổi. Vui lòng tính lại phương án mới."}
              </span>
            </p>
            {onRegenerateProposal && (
              <button
                type="button"
                onClick={() => onRegenerateProposal(data)}
                className="min-h-[32px] px-3 rounded-[7px] border border-[#EFE0C4] bg-[#FFFFFF] hover:bg-[#FFF8EA] text-xs font-semibold text-[#9A4A0B] inline-flex items-center gap-1.5 cursor-pointer"
              >
                <RotateCcw className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                <span>Tính lại phương án mới</span>
              </button>
            )}
          </div>
        )}

        {effectiveStatus === "cancelled" && (
          <div className="rounded-[9px] bg-[#F6F7F6] border border-[#E3E7E4] px-3 py-2 flex items-center gap-1.5 text-xs text-[#6E7B73]">
            <XCircle className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
            <span>Đã hủy yêu cầu</span>
          </div>
        )}

        {effectiveStatus === "failed" && (
          <div className="rounded-[9px] bg-[#FEF2F2] border border-[#FECACA] px-3 py-2.5 space-y-2 text-xs text-[#C0362C]">
            <p className="flex items-start gap-1.5 leading-snug">
              <AlertCircle className="w-4 h-4 shrink-0 mt-0.5" aria-hidden="true" />
              <span>
                {actionError ||
                  (effectiveResult && typeof effectiveResult.error === "string"
                    ? effectiveResult.error
                    : "Chưa thực hiện được thao tác này.")}
              </span>
            </p>
            {onRegenerateProposal && (
              <button
                type="button"
                onClick={() => onRegenerateProposal(data)}
                className="min-h-[32px] px-3 rounded-[7px] border border-[#FECACA] bg-[#FFFFFF] hover:bg-[#FEF2F2] text-xs font-semibold text-[#C0362C] inline-flex items-center gap-1.5 cursor-pointer"
              >
                <RotateCcw className="w-3.5 h-3.5 shrink-0" aria-hidden="true" />
                <span>Tính lại phương án mới</span>
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function ClarificationCard({
  data,
  onSelectClarification,
}: {
  data: ClarificationData;
  onSelectClarification?: (value: string) => void;
}) {
  const options = Array.isArray(data.options) ? data.options : [];
  return (
    <div className="w-full max-w-full rounded-[12px] border border-[#D4E6DC] bg-[#FAFBF9] p-3.5 space-y-2.5 overflow-hidden">
      <div className="flex items-start gap-2">
        <HelpCircle
          className="w-4 h-4 text-[#0F7B4F] shrink-0 mt-0.5"
          strokeWidth={1.85}
          aria-hidden="true"
        />
        <p className="text-[13.5px] font-semibold text-[#111C16] leading-snug">
          {data.question}
        </p>
      </div>
      {options.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {options.map((opt, idx) => (
            <button
              key={`${opt.value}-${idx}`}
              type="button"
              onClick={() => onSelectClarification?.(opt.value)}
              className="min-h-[36px] px-3 py-1.5 rounded-[9px] border border-[#D4E6DC] bg-[#FFFFFF] hover:bg-[#EBF4EF] hover:border-[#0F7B4F] text-xs font-semibold text-[#111C16] hover:text-[#0F7B4F] inline-flex items-center gap-1.5 transition-colors cursor-pointer text-left"
            >
              <span>{opt.label}</span>
              <ArrowRight className="w-3 h-3 shrink-0 opacity-70" aria-hidden="true" />
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function ZaloDraftCard({ data }: { data: ZaloDraftData }) {
  const [copied, setCopied] = useState(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  const handleCopy = async () => {
    try {
      if (!navigator.clipboard || typeof navigator.clipboard.writeText !== "function") {
        return;
      }
      await navigator.clipboard.writeText(data.message_text || "");
      setCopied(true);
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
      timerRef.current = window.setTimeout(() => {
        setCopied(false);
      }, 1800);
    } catch {
      // Ignore clipboard permission denials cleanly
    }
  };

  return (
    <div className="w-full max-w-full rounded-[12px] border border-[#E3E7E4] bg-[#FFFFFF] overflow-hidden">
      <div className="px-3.5 py-2.5 border-b border-[#E3E7E4] bg-[#F6F7F6]/60 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <MessageCircle
            className="w-4 h-4 text-[#0F7B4F] shrink-0"
            strokeWidth={1.8}
            aria-hidden="true"
          />
          <div className="min-w-0">
            <p className="text-[13px] font-semibold text-[#111C16] truncate">
              Mẫu tin nhắn Zalo · {data.supplier}
            </p>
            {typeof data.item_count === "number" && data.item_count > 0 && (
              <p className="text-[11px] text-[#6E7B73] tnum">{data.item_count} mặt hàng</p>
            )}
          </div>
        </div>
        {data.order_code && (
          <span className="px-2 py-0.5 rounded-[6px] bg-[#EBF4EF] text-[#0F7B4F] text-[11px] font-semibold tnum shrink-0">
            {data.order_code}
          </span>
        )}
      </div>

      <div className="p-3.5 space-y-2.5">
        <pre className="w-full max-w-full overflow-x-auto whitespace-pre-wrap break-words font-sans text-xs leading-[1.6] text-[#111C16] bg-[#FAFBF9] border border-[#E3E7E4] rounded-[9px] p-3 tnum">
          {data.message_text}
        </pre>
        <button
          type="button"
          onClick={() => void handleCopy()}
          className="w-full min-h-[38px] px-3.5 rounded-[9px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] text-[#0F7B4F] text-xs font-semibold inline-flex items-center justify-center gap-1.5 transition-colors cursor-pointer"
        >
          {copied ? (
            <>
              <Check className="w-3.5 h-3.5 shrink-0" strokeWidth={2.2} aria-hidden="true" />
              <span>Đã sao chép</span>
            </>
          ) : (
            <>
              <Copy className="w-3.5 h-3.5 shrink-0" strokeWidth={1.8} aria-hidden="true" />
              <span>Sao chép gửi Zalo</span>
            </>
          )}
        </button>
      </div>
    </div>
  );
}

export interface CopilotCardRendererProps {
  card: CopilotCard;
  onTriggerCta: (cta: CopilotCtaOut) => void;
  onApplyDraftHandoff?: (handoff: Omit<DraftPlanHandoff, "nonce">, targetPath?: string) => void;
  onConfirmProposal?: (proposalUid: string) => Promise<ConfirmProposalResult | void> | void;
  onCancelProposal?: (proposalUid: string) => Promise<ActionProposalData | null | void> | void;
  onRegenerateProposal?: (proposal: ActionProposalData) => void;
  onSelectClarification?: (value: string) => void;
}

export function CopilotCardRenderer({
  card,
  onTriggerCta,
  onApplyDraftHandoff,
  onConfirmProposal,
  onCancelProposal,
  onRegenerateProposal,
  onSelectClarification,
}: CopilotCardRendererProps) {
  if (!card || !card.data || typeof card.data !== "object") {
    return null;
  }

  switch (card.card_type) {
    case "product_insight":
      return <ProductInsightCard data={card.data as unknown as ProductInsightData} />;
    case "budget_simulation":
      return (
        <BudgetSimulationCard
          initialData={card.data as unknown as BudgetSimulationData}
          onTriggerCta={onTriggerCta}
          onApplyDraftHandoff={onApplyDraftHandoff}
        />
      );
    case "comparison_table":
      return <ComparisonTableCard data={card.data as unknown as ComparisonTableData} />;
    case "revenue_chart":
      return <RevenueChartCard data={card.data as unknown as RevenueChartData} />;
    case "product_ranking":
      return <ProductRankingTable data={card.data as unknown as ProductRankingData} />;
    case "purchase_order":
      return <PurchaseOrderCards data={card.data as unknown as PurchaseOrderCardData} />;
    case "action_proposal":
      return (
        <ActionProposalCard
          data={card.data as unknown as ActionProposalData}
          onConfirmProposal={onConfirmProposal}
          onCancelProposal={onCancelProposal}
          onRegenerateProposal={onRegenerateProposal}
          onTriggerCta={onTriggerCta}
        />
      );
    case "clarification":
      return (
        <ClarificationCard
          data={card.data as unknown as ClarificationData}
          onSelectClarification={onSelectClarification}
        />
      );
    case "zalo_draft":
      return <ZaloDraftCard data={card.data as unknown as ZaloDraftData} />;
    default:
      return null;
  }
}

export interface ResponseRendererProps {
  message: CopilotChatMessage;
  onTriggerCta: (cta: CopilotCtaOut) => void;
  onApplyDraftHandoff?: (handoff: Omit<DraftPlanHandoff, "nonce">, targetPath?: string) => void;
  onConfirmProposal?: (proposalUid: string) => Promise<ConfirmProposalResult | void> | void;
  onCancelProposal?: (proposalUid: string) => Promise<ActionProposalData | null | void> | void;
  onRegenerateProposal?: (proposal: ActionProposalData) => void;
  onSelectClarification?: (value: string) => void;
}

export function ResponseRenderer({
  message,
  onTriggerCta,
  onApplyDraftHandoff,
  onConfirmProposal,
  onCancelProposal,
  onRegenerateProposal,
  onSelectClarification,
}: ResponseRendererProps) {
  const responseType = message.responseType || "text";
  const multiCards = Array.isArray(message.cards) ? message.cards : [];
  const hasMultiCards = multiCards.length > 0;
  const hasStructuredCard = hasMultiCards || (responseType !== "text" && Boolean(message.data));
  const hasBudgetSimCard = hasMultiCards
    ? multiCards.some((card) => card.card_type === "budget_simulation")
    : responseType === "budget_simulation";

  // Build deduplicated CTAs (BudgetSimulationCard already embeds its own primary apply button)
  const externalActions: CopilotCtaOut[] = (() => {
    if (!hasMultiCards && responseType === "budget_simulation") {
      return [];
    }
    let candidates: CopilotCtaOut[] = [];
    if (message.actions && message.actions.length > 0) {
      candidates = message.actions;
    } else if (message.action && message.action.type === "apply_budget") {
      candidates = [
        {
          type: "apply_budget",
          label: message.action.label,
          path: "/app/orders",
          budget_vnd: message.action.budget_vnd,
          horizon_days: message.action.horizon_days,
          variant: "primary",
        },
      ];
    }
    if (hasBudgetSimCard) {
      return candidates.filter((cta) => cta.type !== "apply_budget");
    }
    return candidates;
  })();

  const hasMatchingClarificationLead =
    hasMultiCards &&
    multiCards.some(
      (card) =>
        card.card_type === "clarification" &&
        typeof card.data?.question === "string" &&
        card.data.question.trim() === (message.text || "").trim()
    );

  return (
    <div className="w-full max-w-full min-w-0 space-y-3">
      {/* Conversational Lead-In Text (omit duplicate when ClarificationCard renders identical question) */}
      {message.text && !hasMatchingClarificationLead && <TextAnswer text={message.text} />}

      {/* v3 Multi-Card Array Rendering */}
      {hasMultiCards &&
        multiCards.map((card, idx) => {
          const cardKey =
            card.card_type === "action_proposal" &&
            typeof card.data?.proposal_uid === "string"
              ? `proposal-${card.data.proposal_uid}`
              : `${card.card_type}-${idx}`;
          return (
            <CopilotCardRenderer
              key={cardKey}
              card={card}
              onTriggerCta={onTriggerCta}
              onApplyDraftHandoff={onApplyDraftHandoff}
              onConfirmProposal={onConfirmProposal}
              onCancelProposal={onCancelProposal}
              onRegenerateProposal={onRegenerateProposal}
              onSelectClarification={onSelectClarification}
            />
          );
        })}

      {/* Single Rich Card Fallback (when message.cards is empty) */}
      {!hasMultiCards && responseType !== "text" && message.data && (
        <CopilotCardRenderer
          card={{
            card_type: responseType,
            data: message.data as Record<string, unknown>,
          }}
          onTriggerCta={onTriggerCta}
          onApplyDraftHandoff={onApplyDraftHandoff}
          onConfirmProposal={onConfirmProposal}
          onCancelProposal={onCancelProposal}
          onRegenerateProposal={onRegenerateProposal}
          onSelectClarification={onSelectClarification}
        />
      )}

      {/* Legacy text highlights (only shown for plain TextAnswer to prevent metric repetition) */}
      {!hasStructuredCard && message.highlights && message.highlights.length > 0 && (
        <ul className="space-y-1 pt-2 border-t border-[#E3E7E4] text-xs text-[#526058] tnum">
          {message.highlights.map((item) => (
            <li key={item} className="leading-relaxed">
              • {item}
            </li>
          ))}
        </ul>
      )}

      {/* Safe User-Confirmed Action CTAs */}
      {externalActions.length > 0 && (
        <div className="space-y-1.5 pt-0.5">
          {externalActions.map((cta, idx) => {
            const isPrimary = cta.variant === "primary" || idx === 0;
            return (
              <button
                key={`${cta.label}-${idx}`}
                type="button"
                onClick={() => onTriggerCta(cta)}
                className={`w-full min-h-[40px] px-4 rounded-[9px] text-[13.5px] font-semibold inline-flex items-center justify-center gap-2 transition-colors cursor-pointer ${
                  isPrimary
                    ? "bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF]"
                    : "border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#111C16]"
                }`}
              >
                <span className="tnum">{cta.label}</span>
                {isPrimary && (
                  <ArrowRight className="w-4 h-4 shrink-0" strokeWidth={1.8} aria-hidden="true" />
                )}
              </button>
            );
          })}
        </div>
      )}

      {/* Show inline data-scope detail ONLY when the user explicitly queried data quality */}
      {message.dataScopeNote &&
        !message.securityBlocked &&
        !message.isError &&
        Array.isArray(message.toolsUsed) &&
        message.toolsUsed.includes("get_data_quality_and_sync") && (
          <p className="text-xs text-[#6E7B73] flex items-start gap-1.5 leading-snug tnum">
            <CheckCircle2 className="w-3.5 h-3.5 text-[#6E7B73] shrink-0 mt-0.5" strokeWidth={1.8} aria-hidden="true" />
            <span>{message.dataScopeNote}</span>
          </p>
        )}
    </div>
  );
}
