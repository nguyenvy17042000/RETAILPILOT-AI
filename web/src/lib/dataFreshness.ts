import type { StoreOut } from "./api";

export type FreshnessLevel = "fresh" | "aging" | "stale" | "unknown";
export type FreshnessSourceMode = "none" | "demo" | "kiotviet_live" | "manual_file";

export interface DataFreshnessSummary {
  mode: FreshnessSourceMode;
  level: FreshnessLevel;
  daysSinceUpdate: number | null;
  stockDateMissing: boolean;
  referenceDateIso: string | null;
  sourceLabel: string;
  badgeLabel: string;
  ageLabel: string;
  bannerMessage: string | null;
  isStaleAlert: boolean;
}

export interface ReadinessBadgeInfo {
  status: string;
  label: string;
  tone: "success" | "info" | "warning" | "neutral";
  coverageLabel: string;
  explanation: string;
}

const VN_OFFSET_MS = 7 * 60 * 60 * 1000;

function toVnDayIndex(rawIsoOrDate: string | null | undefined): number | null {
  if (!rawIsoOrDate) {
    return null;
  }
  const trimmed = rawIsoOrDate.trim();
  const isoDateMatch = /^(\d{4})-(\d{2})-(\d{2})$/.exec(trimmed);
  if (isoDateMatch) {
    const yyyy = Number(isoDateMatch[1]);
    const mm = Number(isoDateMatch[2]) - 1;
    const dd = Number(isoDateMatch[3]);
    return Math.floor(Date.UTC(yyyy, mm, dd) / 86_400_000);
  }
  const parsed = new Date(trimmed);
  if (Number.isNaN(parsed.getTime())) {
    return null;
  }
  const vn = new Date(parsed.getTime() + VN_OFFSET_MS);
  return Math.floor(Date.UTC(vn.getUTCFullYear(), vn.getUTCMonth(), vn.getUTCDate()) / 86_400_000);
}

export function formatDateViShort(iso: string | null | undefined): string {
  if (!iso) {
    return "—";
  }
  const datePart = iso.trim().slice(0, 10);
  const parts = /^(\d{4})-(\d{2})-(\d{2})$/.exec(datePart);
  if (parts) {
    return `${parts[3]}/${parts[2]}/${parts[1]}`;
  }
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) {
    return iso;
  }
  try {
    return new Intl.DateTimeFormat("vi-VN", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      timeZone: "Asia/Ho_Chi_Minh",
    }).format(dt);
  } catch {
    return dt.toLocaleDateString("vi-VN");
  }
}

export function formatUpdateScopeLabel(scope: string | null | undefined): string {
  const s = (scope || "").trim().toLowerCase();
  if (s === "sales_only") {
    return "Chỉ cập nhật hóa đơn";
  }
  if (s === "stock_only") {
    return "Chỉ cập nhật tồn kho";
  }
  if (s === "terms_only") {
    return "Chỉ cập nhật điều kiện nhập";
  }
  return "Trọn bộ dữ liệu";
}

function resolveManualSourceDisplay(posSource: string | null | undefined): string {
  const norm = (posSource || "").trim().toLowerCase();
  if (norm === "sapo") {
    return "Sapo (Excel / CSV)";
  }
  if (norm === "misa") {
    return "MISA eShop (Excel / CSV)";
  }
  if (norm === "sobanhang") {
    return "Sổ Bán Hàng (Excel / CSV)";
  }
  if (norm === "ipos") {
    return "iPOS (Excel / CSV)";
  }
  if (norm === "kiotviet") {
    return "Excel xuất từ KiotViet";
  }
  return "Excel / CSV";
}

export function computeDataFreshness(
  store: StoreOut | null | undefined,
  fallbackLastSyncedAt?: string | null,
  nowMs: number = Date.now()
): DataFreshnessSummary {
  if (!store || store.active_upload_id === null) {
    return {
      mode: "none",
      level: "unknown",
      daysSinceUpdate: null,
      stockDateMissing: false,
      referenceDateIso: null,
      sourceLabel: "Chưa có dữ liệu",
      badgeLabel: "Chưa có dữ liệu",
      ageLabel: "Chưa thêm dữ liệu cửa hàng",
      bannerMessage: null,
      isStaleAlert: false,
    };
  }

  if (store.is_demo_mode) {
    return {
      mode: "demo",
      level: "fresh",
      daysSinceUpdate: 0,
      stockDateMissing: false,
      referenceDateIso: null,
      sourceLabel: "Dữ liệu mẫu (7,5 tháng)",
      badgeLabel: "Đang xem thử",
      ageLabel: "Cửa hàng mẫu minh họa",
      bannerMessage: null,
      isStaleAlert: false,
    };
  }

  const vnNow = new Date(nowMs + VN_OFFSET_MS);
  const todayIdx = Math.floor(
    Date.UTC(vnNow.getUTCFullYear(), vnNow.getUTCMonth(), vnNow.getUTCDate()) / 86_400_000
  );

  const isKiotVietConnected = Boolean(store.pos_sync_summary?.connected);
  const activeDs = store.active_dataset_summary ?? null;

  if (isKiotVietConnected) {
    const refIso = store.pos_sync_summary?.last_synced_at || fallbackLastSyncedAt || activeDs?.created_at || null;
    const refIdx = toVnDayIndex(refIso);
    const days = refIdx !== null ? Math.max(0, todayIdx - refIdx) : null;
    if (days !== null && days >= 2) {
      return {
        mode: "kiotviet_live",
        level: "stale",
        daysSinceUpdate: days,
        stockDateMissing: false,
        referenceDateIso: refIso,
        sourceLabel: "KiotViet (Đồng bộ tự động)",
        badgeLabel: "Cần đồng bộ lại",
        ageLabel: `Đồng bộ gần nhất cách đây ${days} ngày`,
        bannerMessage: `Dữ liệu KiotViet cập nhật cách đây ${days} ngày — nên đồng bộ lại.`,
        isStaleAlert: true,
      };
    }
    return {
      mode: "kiotviet_live",
      level: days !== null ? "fresh" : "unknown",
      daysSinceUpdate: days,
      stockDateMissing: false,
      referenceDateIso: refIso,
      sourceLabel: "KiotViet (Đồng bộ tự động)",
      badgeLabel: "Đồng bộ tự động",
      ageLabel: days === 0 ? "Đã cập nhật hôm nay" : days === 1 ? "Cập nhật hôm qua" : "Chưa rõ thời điểm đồng bộ",
      bannerMessage: null,
      isStaleAlert: false,
    };
  }

  const manualSource = resolveManualSourceDisplay(activeDs?.pos_source || store.pos_source);
  const stockDateMissing = activeDs ? !activeDs.stock_date : false;
  const refIso = activeDs?.stock_date || activeDs?.created_at || fallbackLastSyncedAt || null;
  const refIdx = toVnDayIndex(refIso);
  const days = refIdx !== null ? Math.max(0, todayIdx - refIdx) : null;

  if (days === null) {
    return {
      mode: "manual_file",
      level: stockDateMissing ? "aging" : "unknown",
      daysSinceUpdate: null,
      stockDateMissing,
      referenceDateIso: null,
      sourceLabel: manualSource,
      badgeLabel: stockDateMissing ? "Thiếu ngày chốt tồn" : "Đã tải tệp lên",
      ageLabel: "Chưa rõ ngày chốt tồn kho",
      bannerMessage: stockDateMissing
        ? "Tệp tồn kho chưa có ngày chốt tồn rõ ràng — nên cập nhật tồn kho mới nhất trước khi lên đơn."
        : null,
      isStaleAlert: stockDateMissing,
    };
  }

  if (days >= 5) {
    return {
      mode: "manual_file",
      level: "stale",
      daysSinceUpdate: days,
      stockDateMissing,
      referenceDateIso: refIso,
      sourceLabel: manualSource,
      badgeLabel: "Dữ liệu đã cũ",
      ageLabel: `Cập nhật lần cuối cách đây ${days} ngày`,
      bannerMessage: `Dữ liệu đã ${days} ngày chưa được cập nhật. Số lượng hàng thực tế có thể khác với dữ liệu đang phân tích.`,
      isStaleAlert: true,
    };
  }

  if (days >= 3 || stockDateMissing) {
    const msg = stockDateMissing
      ? "Chưa có ngày chốt tồn kho rõ ràng — bạn nên cập nhật file tồn kho mới nhất trước khi lên đơn."
      : `Dữ liệu đã ${days} ngày chưa được cập nhật. Cân nhắc cập nhật tồn kho mới trước khi nhập hàng.`;
    return {
      mode: "manual_file",
      level: "aging",
      daysSinceUpdate: days,
      stockDateMissing,
      referenceDateIso: refIso,
      sourceLabel: manualSource,
      badgeLabel: stockDateMissing ? "Thiếu ngày chốt tồn" : "Cần sớm cập nhật",
      ageLabel: days === 0 ? "Cập nhật hôm nay (chưa rõ ngày chốt tồn)" : `Cập nhật lần cuối cách đây ${days} ngày`,
      bannerMessage: msg,
      isStaleAlert: true,
    };
  }

  return {
    mode: "manual_file",
    level: "fresh",
    daysSinceUpdate: days,
    stockDateMissing: false,
    referenceDateIso: refIso,
    sourceLabel: manualSource,
    badgeLabel: "Dữ liệu mới",
    ageLabel: days === 0 ? "Cập nhật hôm nay" : `Cập nhật cách đây ${days} ngày`,
    bannerMessage: null,
    isStaleAlert: false,
  };
}

export function formatReadinessBadge(
  readinessStatus: string | null | undefined,
  coverageStatus: string | null | undefined,
  observedSalesDays?: number,
  completeMonths?: number
): ReadinessBadgeInfo {
  const status = (readinessStatus || "insufficient").trim().toLowerCase();
  const cov = (coverageStatus || "insufficient").trim().toLowerCase();
  const days = typeof observedSalesDays === "number" ? observedSalesDays : 0;
  const months = typeof completeMonths === "number" ? completeMonths : 0;

  let coverageLabel = "Chưa đủ kỳ đầy đủ";
  if (cov === "verified_complete") {
    coverageLabel = "Đã xác nhận đủ ngày trong kỳ";
  } else if (cov === "observed_span_complete") {
    coverageLabel = "Ước tính từ ngày bán trong tệp";
  } else if (cov === "partial") {
    coverageLabel = "Kỳ dữ liệu bán phần";
  }

  if (status === "full_model") {
    return {
      status,
      label: "Dự báo đầy đủ đa tháng",
      tone: "success",
      coverageLabel,
      explanation:
        months > 0
          ? `Đã có ${months} tháng hóa đơn đầy đủ để phân tích xu hướng và mùa vụ cho từng mặt hàng.`
          : "Dữ liệu đủ chiều sâu đa tháng để dự báo ổn định theo từng mặt hàng.",
    };
  }
  if (status === "statistical_baseline") {
    return {
      status,
      label: "Dự báo theo trung bình các tháng gần đây",
      tone: "info",
      coverageLabel,
      explanation:
        months > 0
          ? `Đang dựa trên ${months} tháng hóa đơn đầy đủ. Khi tích lũy đủ từ 6 tháng trở lên, dự báo sẽ tính thêm yếu tố mùa vụ.`
          : "Đang dự báo theo trung bình các tháng gần đây.",
    };
  }
  if (status === "short_history") {
    return {
      status,
      label: "Ước tính ngắn ngày",
      tone: "warning",
      coverageLabel,
      explanation:
        days > 0
          ? `Đã ghi nhận ${days} ngày bán hàng nhưng chưa đủ 1 tháng trọn vẹn để phân tích theo tháng.`
          : "Đang ước tính nhanh từ dữ liệu ngắn ngày (chưa đủ 1 tháng hóa đơn đầy đủ).",
    };
  }
  return {
    status: "insufficient",
    label: "Chưa đủ lịch sử bán hàng",
    tone: "neutral",
    coverageLabel,
    explanation:
      days > 0
        ? `Mới có ${days} ngày phát sinh hóa đơn (tối thiểu 14 ngày để ước tính ngắn ngày ổn định).`
        : "Cửa hàng chưa có đủ lịch sử bán hàng tối thiểu 14 ngày để ước tính ổn định.",
  };
}
