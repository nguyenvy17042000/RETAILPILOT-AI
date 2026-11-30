import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  AlertCircle,
  ArrowDown,
  ArrowRight,
  ArrowUp,
  ArrowUpDown,
  Check,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Lock,
  Package,
  Search,
  Truck,
  Wallet,
  X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { AlertBanner } from "../components/AlertBanner";
import { HorizonSwitcher } from "../components/HorizonSwitcher";
import { NoDatasetCard } from "../components/NoDatasetCard";
import { InventorySkeleton } from "../components/PageSkeleton";
import { ProductDetailDrawer } from "../components/ProductDetailDrawer";
import { Select } from "../components/Select";
import { apiRequest, formatVnd } from "../lib/api";
import { useAuth } from "../lib/auth";
import { useNotify } from "../lib/notifications";
import { useWorkspace } from "../lib/workspace";

export type InventoryStatus = "all" | "low" | "overstock" | "healthy" | "incoming";

export interface InventoryCountsOut {
  all: number;
  low: number;
  overstock: number;
  healthy: number;
  incoming?: number;
}

export interface InventoryPendingPoOut {
  po_code: string;
  order_id?: number | null;
  supplier_name: string;
  qty: number;
  status: "draft" | "pending";
  created_at?: string | null;
}

export interface InventoryCoverageOut {
  total_catalog_skus: number;
  analyzed_skus: number;
  missing_cost_count: number;
  unsold_count: number;
  needs_review_count: number;
  is_demo_mode: boolean;
}

export interface InventoryItemOut {
  sku: string;
  product_name: string;
  unit: string;
  supplier: string;
  status: "low" | "overstock" | "healthy";
  opening_stock: number;
  incoming_stock: number;
  days_of_cover: number;
  capital_vnd: number;
  purchase_unit_cost: number;
  ref_price: number;
  pack_size: number;
  minimum_order_qty: number;
  scaled_demand: number;
  reason: string;
  is_negative_margin?: boolean;
  suggested_order_qty?: number;
  suggested_order_cost_vnd?: number;
  pending_pos?: InventoryPendingPoOut[];
}

export interface InventoryOut {
  horizon_days: number;
  counts: InventoryCountsOut;
  overstock_capital_vnd?: number;
  total_capital_vnd?: number;
  coverage?: InventoryCoverageOut;
  suppliers: string[];
  items: InventoryItemOut[];
}

type SortKey =
  | "days_asc"
  | "demand_desc"
  | "demand_asc"
  | "capital_desc"
  | "capital_asc"
  | "days_desc"
  | "stock_desc"
  | "name_asc";

function parseInitialStatus(raw: string | null): InventoryStatus {
  if (
    raw === "low" ||
    raw === "overstock" ||
    raw === "healthy" ||
    raw === "incoming"
  ) {
    return raw;
  }
  return "all";
}

function formatQty(value: number): string {
  if (!Number.isFinite(value)) {
    return "0";
  }
  if (Math.abs(value - Math.round(value)) < 1e-6) {
    return String(Math.round(value));
  }
  return value.toFixed(1).replace(".", ",");
}

function formatDaysCover(days: number): string {
  if (!Number.isFinite(days) || days >= 999) {
    return "99+ ngày";
  }
  if (days >= 90) {
    return "> 90 ngày";
  }
  if (Math.abs(days - Math.round(days)) < 1e-6) {
    return `${Math.round(days)} ngày`;
  }
  return `${days.toFixed(1).replace(".", ",")} ngày`;
}

function formatCompactMillions(value: number): string {
  if (!Number.isFinite(value)) {
    return "0đ";
  }
  const abs = Math.abs(value);
  if (abs >= 1_000_000_000) {
    return `${(value / 1_000_000_000).toFixed(2).replace(/\.?0+$/, "").replace(".", ",")} tỷ`;
  }
  if (abs >= 1_000_000) {
    return `${(value / 1_000_000).toFixed(2).replace(/\.?0+$/, "").replace(".", ",")} triệu`;
  }
  return formatVnd(value);
}

const STATUS_BADGE: Record<
  InventoryItemOut["status"],
  { label: string; className: string; daysClassName: string }
> = {
  low: {
    label: "Sắp hết",
    className: "bg-[#FEF2F2] text-[#C0362C] border border-[#FECACA]",
    daysClassName: "text-[#C0362C] font-semibold",
  },
  overstock: {
    label: "Tồn nhiều",
    className: "bg-[#FFFBF2] text-[#B45309] border border-[#EFE0C4]",
    daysClassName: "text-[#B45309] font-semibold",
  },
  healthy: {
    label: "Ổn định",
    className: "bg-[#EBF4EF] text-[#0F7B4F] border border-[#C6DFD2]",
    daysClassName: "text-[#526058] font-medium",
  },
};

export function InventoryPage() {
  const { store } = useAuth();
  const {
    horizonDays,
    preselectedSkus,
    draftOverrides,
    setPreselectedSkus,
    setDraftOverrides,
    setSelectedProduct,
    setCopilotOpen,
  } = useWorkspace();
  const notify = useNotify();
  const keepingProductForCopilotRef = useRef(false);
  const [searchParams] = useSearchParams();
  const urlStatus = searchParams.get("status");
  const urlQuery = searchParams.get("q") || "";

  const [statusFilter, setStatusFilter] = useState<InventoryStatus>(() =>
    parseInitialStatus(urlStatus)
  );
  const [sortBy, setSortBy] = useState<SortKey>(() =>
    parseInitialStatus(urlStatus) === "overstock" ? "capital_desc" : "days_asc"
  );
  const [searchQuery, setSearchQuery] = useState(urlQuery);
  const [supplierFilter, setSupplierFilter] = useState("");
  const [pageSize, setPageSize] = useState<25 | 50>(25);
  const [currentPage, setCurrentPage] = useState(1);
  const [drawerState, setDrawerState] = useState<{
    item: InventoryItemOut;
    focus: "default" | "incoming";
  } | null>(null);

  useEffect(() => {
    if (urlQuery) {
      setSearchQuery(urlQuery);
    }
  }, [urlQuery]);

  useEffect(() => {
    if (drawerState?.item) {
      keepingProductForCopilotRef.current = false;
      setSelectedProduct({
        sku: drawerState.item.sku,
        productName: drawerState.item.product_name,
        status: drawerState.item.status,
      });
    } else if (!keepingProductForCopilotRef.current) {
      setSelectedProduct(null);
    }
  }, [drawerState, setSelectedProduct]);

  useEffect(() => {
    return () => setSelectedProduct(null);
  }, [setSelectedProduct]);

  useEffect(() => {
    const parsed = parseInitialStatus(urlStatus);
    setStatusFilter(parsed);
    setSortBy(parsed === "overstock" ? "capital_desc" : "days_asc");
  }, [urlStatus]);

  useEffect(() => {
    setCurrentPage(1);
  }, [statusFilter, searchQuery, supplierFilter, sortBy, pageSize, horizonDays]);

  const hasDataset = store ? store.active_upload_id !== null : true;
  const trimmedQuery = searchQuery.trim();

  const inventoryQuery = useQuery<InventoryOut>({
    queryKey: ["inventory", horizonDays, statusFilter, trimmedQuery, supplierFilter],
    queryFn: () => {
      const params = new URLSearchParams({
        horizon_days: String(horizonDays),
        status: statusFilter,
      });
      if (trimmedQuery) {
        params.set("q", trimmedQuery);
      }
      if (supplierFilter) {
        params.set("supplier", supplierFilter);
      }
      return apiRequest<InventoryOut>(`/api/v1/inventory?${params.toString()}`, {
        method: "GET",
      });
    },
    enabled: hasDataset,
    placeholderData: keepPreviousData,
  });

  const handleSelectStatus = (nextStatus: InventoryStatus) => {
    setStatusFilter(nextStatus);
    if (nextStatus === "overstock") {
      setSortBy("capital_desc");
    } else if (nextStatus === "low" || nextStatus === "incoming") {
      setSortBy("days_asc");
    }
  };

  const handleToggleColumnSort = (column: "days" | "demand" | "capital") => {
    if (column === "days") {
      setSortBy((prev) => (prev === "days_asc" ? "days_desc" : "days_asc"));
    } else if (column === "demand") {
      setSortBy((prev) => (prev === "demand_desc" ? "demand_asc" : "demand_desc"));
    } else {
      setSortBy((prev) => (prev === "capital_desc" ? "capital_asc" : "capital_desc"));
    }
  };

  const handleAskAiAboutProduct = (item: InventoryItemOut) => {
    keepingProductForCopilotRef.current = true;
    setSelectedProduct({
      sku: item.sku,
      productName: item.product_name,
      status: item.status,
    });
    setDrawerState(null);
    setCopilotOpen(true);
  };

  const handleAddToOrder = (item: InventoryItemOut) => {
    const isNeg =
      Boolean(item.is_negative_margin) ||
      (item.purchase_unit_cost > 0 && item.ref_price > 0 && item.purchase_unit_cost >= item.ref_price);
    if (isNeg) {
      notify.warning(
        "Không thể thêm mặt hàng bán lỗ",
        `${item.product_name} đang có giá nhập cao hơn hoặc bằng giá bán.`
      );
      return;
    }

    const minQty = Math.max(1, item.pack_size || 1, item.minimum_order_qty || 1);
    const targetQty =
      item.suggested_order_qty && item.suggested_order_qty >= minQty
        ? item.suggested_order_qty
        : minQty;

    setPreselectedSkus((prev) => (prev.includes(item.sku) ? prev : [...prev, item.sku]));
    setDraftOverrides((prev) => {
      const existing = prev[item.sku];
      if (existing !== undefined && existing >= targetQty) {
        return prev;
      }
      return { ...prev, [item.sku]: targetQty };
    });

    notify.success(
      `Đã thêm ${item.product_name} (${targetQty} ${item.unit}) vào đơn nhập`,
      "Mặt hàng đã sẵn sàng trong kế hoạch nhập hàng.",
      {
        action: { label: "Mở trang Nhập hàng", to: "/app/orders" },
        dedupeKey: `inventory-add-${item.sku}`,
      }
    );
  };

  const data = inventoryQuery.data;
  const counts = data?.counts ?? { all: 0, low: 0, overstock: 0, healthy: 0, incoming: 0 };
  const incomingCount = counts.incoming ?? 0;
  const suppliers = data?.suppliers ?? [];
  const rawItems = data?.items ?? [];

  const overstockCapitalVnd = useMemo(() => {
    if (typeof data?.overstock_capital_vnd === "number") {
      return data.overstock_capital_vnd;
    }
    return rawItems
      .filter((it) => it.status === "overstock")
      .reduce((sum, it) => sum + it.capital_vnd, 0);
  }, [data?.overstock_capital_vnd, rawItems]);

  const topOverstockItems = useMemo(() => {
    if (statusFilter !== "overstock") {
      return [];
    }
    return [...rawItems]
      .filter((it) => it.status === "overstock" && it.capital_vnd > 0)
      .sort((a, b) => b.capital_vnd - a.capital_vnd)
      .slice(0, 2);
  }, [rawItems, statusFilter]);

  const coverage = data?.coverage;
  const showCoverageBanner = Boolean(
    coverage && coverage.needs_review_count > 0 && !coverage.is_demo_mode
  );
  const coveragePct =
    coverage && coverage.total_catalog_skus > 0
      ? Math.min(100, Math.round((coverage.analyzed_skus / coverage.total_catalog_skus) * 100))
      : 100;

  const sortedItems = useMemo(() => {
    const list = [...rawItems];
    list.sort((a, b) => {
      switch (sortBy) {
        case "days_asc":
          return a.days_of_cover - b.days_of_cover || b.capital_vnd - a.capital_vnd;
        case "demand_desc":
          return b.scaled_demand - a.scaled_demand || a.days_of_cover - b.days_of_cover;
        case "demand_asc":
          return a.scaled_demand - b.scaled_demand || a.days_of_cover - b.days_of_cover;
        case "days_desc":
          return b.days_of_cover - a.days_of_cover || b.capital_vnd - a.capital_vnd;
        case "capital_desc":
          return b.capital_vnd - a.capital_vnd || b.days_of_cover - a.days_of_cover;
        case "capital_asc":
          return a.capital_vnd - b.capital_vnd || a.days_of_cover - b.days_of_cover;
        case "stock_desc":
          return b.opening_stock - a.opening_stock || b.capital_vnd - a.capital_vnd;
        case "name_asc":
          return a.product_name.localeCompare(b.product_name, "vi");
      }
    });
    return list;
  }, [rawItems, sortBy]);

  const totalPages = Math.max(1, Math.ceil(sortedItems.length / pageSize));
  const safePage = Math.min(currentPage, totalPages);
  const startIndex = (safePage - 1) * pageSize;
  const paginatedItems = useMemo(
    () => sortedItems.slice(startIndex, startIndex + pageSize),
    [sortedItems, startIndex, pageSize]
  );

  const renderStatusAction = (item: InventoryItemOut, compact = false) => {
    const isNeg =
      Boolean(item.is_negative_margin) ||
      (item.purchase_unit_cost > 0 && item.ref_price > 0 && item.purchase_unit_cost >= item.ref_price);
    const isMissingCost = item.purchase_unit_cost <= 0;
    const isOutOfStock = item.opening_stock <= 0;
    const minQty = Math.max(1, item.pack_size || 1, item.minimum_order_qty || 1);
    const isQueued = preselectedSkus.includes(item.sku);
    const queuedQty = draftOverrides[item.sku] ?? item.suggested_order_qty ?? minQty;
    const hClass = compact ? "min-h-[34px] px-3 text-xs" : "min-h-[36px] px-3 text-xs sm:text-[13px]";

    // Thiếu thông tin / giá nhập >= giá bán -> Bổ sung dữ liệu
    if (isNeg || isMissingCost) {
      return (
        <button
          type="button"
          onClick={() => setDrawerState({ item, focus: "default" })}
          title={
            isNeg
              ? "Giá nhập đang cao hơn hoặc bằng giá bán — bấm để kiểm tra"
              : "Mặt hàng đang thiếu giá nhập — bấm để xem chi tiết"
          }
          className={`${hClass} rounded-[8px] border border-[#EFE0C4] bg-[#FFFBF2] hover:bg-[#FEF3DC] text-[#9A4A0B] font-semibold inline-flex items-center justify-center gap-1.5 whitespace-nowrap transition-colors cursor-pointer`}
        >
          <Lock className="w-3.5 h-3.5 text-[#B45309] shrink-0" strokeWidth={1.7} aria-hidden="true" />
          <span>Bổ sung dữ liệu</span>
        </button>
      );
    }

    if (isQueued) {
      return (
        <Link
          to="/app/orders"
          className={`${hClass} rounded-[8px] bg-[#EBF4EF] hover:bg-[#DCEEE4] text-[#0F7B4F] border border-[#C6DFD2] font-semibold inline-flex items-center justify-center gap-1 whitespace-nowrap transition-colors tnum`}
        >
          <Check className="w-3.5 h-3.5 shrink-0" strokeWidth={1.9} aria-hidden="true" />
          <span>Đã thêm ({formatQty(queuedQty)})</span>
        </Link>
      );
    }

    // Hàng đang về -> Theo dõi đơn nhập
    if (item.incoming_stock > 0) {
      return (
        <button
          type="button"
          onClick={() => setDrawerState({ item, focus: "incoming" })}
          className={`${hClass} rounded-[8px] border border-[#C6DFD2] bg-[#FFFFFF] hover:bg-[#EBF4EF] text-[#0F7B4F] font-semibold whitespace-nowrap transition-colors cursor-pointer`}
        >
          Theo dõi đơn nhập
        </button>
      );
    }

    // Tồn nhiều -> Xử lý hàng tồn (mở chi tiết + tính giá xả hàng)
    if (item.status === "overstock") {
      return (
        <button
          type="button"
          onClick={() => setDrawerState({ item, focus: "default" })}
          className={`${hClass} rounded-[8px] border border-[#EFE0C4] bg-[#FFFBF2] hover:bg-[#FEF3DC] text-[#9A4A0B] font-semibold whitespace-nowrap transition-colors cursor-pointer`}
        >
          Xử lý hàng tồn
        </button>
      );
    }

    // Sắp hết / Đã hết -> Nhập thêm / Ưu tiên nhập
    if (item.status === "low" || isOutOfStock) {
      return (
        <button
          type="button"
          onClick={() => handleAddToOrder(item)}
          className={`${hClass} rounded-[8px] bg-[#EBF4EF] hover:bg-[#0F7B4F] text-[#0F7B4F] hover:text-[#FFFFFF] border border-[#C6DFD2] hover:border-[#0F7B4F] font-semibold whitespace-nowrap transition-colors cursor-pointer`}
        >
          {isOutOfStock ? "Ưu tiên nhập" : "Nhập thêm"}
        </button>
      );
    }

    // Ổn định -> Chi tiết (không hiện nút thêm vào đơn nhập)
    return (
      <button
        type="button"
        onClick={() => setDrawerState({ item, focus: "default" })}
        className={`${hClass} rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F6F7F6] text-[#526058] hover:text-[#111C16] font-medium whitespace-nowrap transition-colors cursor-pointer`}
      >
        Chi tiết
      </button>
    );
  };

  const showIncomingFilter = incomingCount > 0 || statusFilter === "incoming";

  return (
    <div className="space-y-4">
      {/* Clean Action-Oriented Workspace Header */}
      <section className="flex flex-col md:flex-row md:items-center md:justify-between gap-3">
        <div className="space-y-0.5">
          <h1 className="text-2xl sm:text-[26px] font-semibold tracking-[-0.01em] text-[#111C16] leading-tight">
            Hàng hóa
          </h1>
          <p className="text-sm text-[#526058]">
            Biết mặt hàng nào cần nhập thêm hoặc giảm nhập trong {horizonDays} ngày tới.
          </p>
        </div>
        {hasDataset && (
          <div className="flex items-center gap-2.5 shrink-0">
            <HorizonSwitcher variant="light" />
          </div>
        )}
      </section>

      {!hasDataset ? (
        <NoDatasetCard
          title="Chưa có danh sách hàng hóa"
          description="Kết nối KiotViet hoặc tải tệp Excel / CSV bán hàng để theo dõi hàng sắp hết, hàng tồn nhiều và số ngày đủ bán cho từng mặt hàng."
        />
      ) : inventoryQuery.isLoading && !data ? (
        <InventorySkeleton />
      ) : (
        <>
          {/* Focused Status Filter Strip (4 cards by default; 5th "Chờ nhập" shown when relevant) */}
          <section
            aria-label="Lọc trạng thái hàng hóa"
            className={`grid grid-cols-2 gap-2.5 ${
              showIncomingFilter ? "sm:grid-cols-3 lg:grid-cols-5" : "lg:grid-cols-4"
            }`}
          >
            <button
              type="button"
              aria-pressed={statusFilter === "all"}
              onClick={() => handleSelectStatus("all")}
              className={`bg-[#FFFFFF] border rounded-[12px] px-3.5 py-3 text-left transition-colors cursor-pointer space-y-1 ${
                statusFilter === "all"
                  ? "border-[#0F7B4F] bg-[#F5FAF7] ring-1 ring-[#0F7B4F]/20"
                  : "border-[#E3E7E4] hover:border-[#B7C9BE]"
              }`}
            >
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#526058]">
                <Package className="w-3.5 h-3.5 text-[#526058] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                <span>Tất cả</span>
              </span>
              <p className="text-lg sm:text-xl font-bold text-[#111C16] tnum leading-tight">
                {counts.all} <span className="text-xs sm:text-sm font-medium text-[#526058]">mặt hàng</span>
              </p>
              <p className="text-[11px] text-[#6E7B73] tnum">
                {coverage && coverage.total_catalog_skus > coverage.analyzed_skus
                  ? `Trên ${coverage.total_catalog_skus} mã danh mục`
                  : "Đang phân tích"}
              </p>
            </button>

            <button
              type="button"
              aria-pressed={statusFilter === "low"}
              onClick={() => handleSelectStatus("low")}
              className={`bg-[#FFFFFF] border rounded-[12px] px-3.5 py-3 text-left transition-colors cursor-pointer space-y-1 ${
                statusFilter === "low"
                  ? "border-[#C0362C] bg-[#FEF7F7] ring-1 ring-[#C0362C]/20"
                  : "border-[#E3E7E4] hover:border-[#FECACA]"
              }`}
            >
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#526058]">
                <AlertCircle
                  className="w-3.5 h-3.5 text-[#C0362C] shrink-0"
                  strokeWidth={1.7}
                  aria-hidden="true"
                />
                <span>Sắp hết</span>
              </span>
              <p className="text-lg sm:text-xl font-bold text-[#C0362C] tnum leading-tight">
                {counts.low} <span className="text-xs sm:text-sm font-medium">mặt hàng</span>
              </p>
              <p className="text-[11px] text-[#6E7B73]">Cần nhập bổ sung</p>
            </button>

            <button
              type="button"
              aria-pressed={statusFilter === "overstock"}
              onClick={() => handleSelectStatus("overstock")}
              title={formatVnd(overstockCapitalVnd)}
              className={`bg-[#FFFFFF] border rounded-[12px] px-3.5 py-3 text-left transition-colors cursor-pointer space-y-1 ${
                statusFilter === "overstock"
                  ? "border-[#B45309] bg-[#FFFBF2] ring-1 ring-[#B45309]/20"
                  : "border-[#E3E7E4] hover:border-[#EFE0C4]"
              }`}
            >
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#526058]">
                <Wallet className="w-3.5 h-3.5 text-[#B45309] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                <span>Tồn nhiều</span>
              </span>
              <p className="text-lg sm:text-xl font-bold text-[#B45309] tnum leading-tight">
                {counts.overstock} <span className="text-xs sm:text-sm font-medium">mặt hàng</span>
              </p>
              <p className="text-[11px] text-[#6E7B73] tnum">
                Vốn {formatCompactMillions(overstockCapitalVnd)}
              </p>
            </button>

            <button
              type="button"
              aria-pressed={statusFilter === "healthy"}
              onClick={() => handleSelectStatus("healthy")}
              className={`bg-[#FFFFFF] border rounded-[12px] px-3.5 py-3 text-left transition-colors cursor-pointer space-y-1 ${
                statusFilter === "healthy"
                  ? "border-[#0F7B4F] bg-[#F5FAF7] ring-1 ring-[#0F7B4F]/20"
                  : "border-[#E3E7E4] hover:border-[#C6DFD2]"
              }`}
            >
              <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#526058]">
                <CheckCircle2
                  className="w-3.5 h-3.5 text-[#0F7B4F] shrink-0"
                  strokeWidth={1.7}
                  aria-hidden="true"
                />
                <span>Ổn định</span>
              </span>
              <p className="text-lg sm:text-xl font-bold text-[#111C16] tnum leading-tight">
                {counts.healthy} <span className="text-xs sm:text-sm font-medium text-[#526058]">mặt hàng</span>
              </p>
              <p className="text-[11px] text-[#6E7B73]">Đủ bán theo kế hoạch</p>
            </button>

            {showIncomingFilter && (
              <button
                type="button"
                aria-pressed={statusFilter === "incoming"}
                onClick={() => handleSelectStatus("incoming")}
                className={`col-span-2 sm:col-span-1 bg-[#FFFFFF] border rounded-[12px] px-3.5 py-3 text-left transition-colors cursor-pointer space-y-1 ${
                  statusFilter === "incoming"
                    ? "border-[#0F7B4F] bg-[#F5FAF7] ring-1 ring-[#0F7B4F]/20"
                    : "border-[#E3E7E4] hover:border-[#C6DFD2]"
                }`}
              >
                <span className="inline-flex items-center gap-1.5 text-xs font-medium text-[#526058]">
                  <Truck className="w-3.5 h-3.5 text-[#0F7B4F] shrink-0" strokeWidth={1.7} aria-hidden="true" />
                  <span>Hàng đang về</span>
                </span>
                <p className="text-lg sm:text-xl font-bold text-[#0F7B4F] tnum leading-tight">
                  {incomingCount} <span className="text-xs sm:text-sm font-medium">mặt hàng</span>
                </p>
                <p className="text-[11px] text-[#6E7B73]">Đơn nhập chờ nhận</p>
              </button>
            )}
          </section>

          {/* P0 Transparent Data Scope Strip (18/38 SKUs — Wireframe #2 & #8) */}
          {showCoverageBanner && coverage && (
            <section
              aria-label="Phạm vi dữ liệu tồn kho"
              className="rounded-[10px] bg-[#FFFFFF] border border-[#E3E7E4] border-l-[3px] border-l-[#D97706] px-4 py-3 space-y-2"
            >
              <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-2 text-xs sm:text-[13px]">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[#111C16]">
                  <span className="w-2 h-2 rounded-full bg-[#D97706] shrink-0" aria-hidden="true" />
                  <strong className="tnum">
                    {coverage.analyzed_skus}/{coverage.total_catalog_skus} mặt hàng
                  </strong>
                  <span className="text-[#526058]">đủ điều kiện phân tích</span>
                  <span className="text-[#C6CEC9]" aria-hidden="true">
                    ·
                  </span>
                  <span className="text-[#526058] tnum">
                    <strong className="text-[#B45309]">
                      {coverage.needs_review_count} mặt hàng cần kiểm tra dữ liệu
                    </strong>
                    {coverage.missing_cost_count > 0
                      ? ` (${coverage.missing_cost_count} thiếu giá vốn trên KiotViet)`
                      : ""}
                  </span>
                </div>

                <Link
                  to="/app/settings?section=quality"
                  className="inline-flex items-center gap-1 font-semibold text-[#0F7B4F] hover:text-[#0B613E] whitespace-nowrap shrink-0"
                >
                  <span>Xem báo cáo chất lượng dữ liệu</span>
                  <ArrowRight className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                </Link>
              </div>

              <div className="h-1.5 w-full rounded-full bg-[#ECEFED] overflow-hidden" aria-hidden="true">
                <div
                  className="h-full rounded-full bg-[#0F7B4F]"
                  style={{ width: `${coveragePct}%` }}
                />
              </div>
            </section>
          )}

          {/* Unified Inventory Health Workspace Card */}
          <section
            aria-label="Danh sách sức khỏe tồn kho"
            className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden"
          >
            {/* Filter, Search, Supplier Select & Sort Toolbar */}
            <div className="p-4 border-b border-[#E3E7E4] space-y-3">
              <div className="flex flex-col lg:flex-row lg:items-center gap-2.5">
                <div className="relative flex-1">
                  <Search
                    className="w-4 h-4 text-[#6E7B73] absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none"
                    strokeWidth={1.6}
                    aria-hidden="true"
                  />
                  <input
                    type="search"
                    value={searchQuery}
                    onChange={(event) => setSearchQuery(event.target.value)}
                    aria-label="Tìm tên hàng hoặc mã hàng"
                    placeholder="Tìm tên hàng hoặc mã hàng..."
                    className="w-full h-[38px] pl-10 pr-9 rounded-[9px] bg-[#FAFBF9] focus:bg-[#FFFFFF] text-[13px] text-[#111C16] placeholder:text-[#6E7B73] border border-[#E3E7E4] focus:border-[#0F7B4F] focus:ring-2 focus:ring-[#0F7B4F]/15 focus:outline-none transition-colors"
                  />
                  {searchQuery && (
                    <button
                      type="button"
                      onClick={() => setSearchQuery("")}
                      aria-label="Xóa từ khóa tìm kiếm"
                      className="w-8 h-8 absolute right-0.5 top-1/2 -translate-y-1/2 inline-flex items-center justify-center text-[#6E7B73] hover:text-[#111C16] cursor-pointer"
                    >
                      <X className="w-3.5 h-3.5" strokeWidth={1.7} aria-hidden="true" />
                    </button>
                  )}
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-2 lg:flex items-center gap-2 shrink-0">
                  <Select
                    id="inventory-supplier-filter"
                    aria-label="Lọc theo nhà cung cấp"
                    value={supplierFilter}
                    onChange={(event) => setSupplierFilter(event.target.value)}
                    wrapperClassName="w-full lg:w-[195px]"
                  >
                    <option value="">Tất cả nhà cung cấp</option>
                    {suppliers.map((sup) => (
                      <option key={sup} value={sup}>
                        {sup}
                      </option>
                    ))}
                  </Select>

                  <Select
                    id="inventory-sort-select"
                    aria-label="Sắp xếp danh sách hàng hóa"
                    value={sortBy}
                    onChange={(event) => setSortBy(event.target.value as SortKey)}
                    wrapperClassName="w-full lg:w-[205px]"
                  >
                    <option value="days_asc">Sắp hết trước</option>
                    <option value="demand_desc">Bán chạy nhất (nhu cầu cao)</option>
                    <option value="capital_desc">Vốn tồn cao nhất</option>
                    <option value="capital_asc">Vốn tồn thấp nhất</option>
                    <option value="days_desc">Đủ bán lâu nhất</option>
                    <option value="stock_desc">Tồn kho nhiều nhất</option>
                    <option value="name_asc">Tên hàng A → Z</option>
                  </Select>
                </div>
              </div>
            </div>

            {topOverstockItems.length > 0 && (
              <div
                role="status"
                className="px-4 py-2.5 bg-[#FFFBF2] border-b border-[#EFE0C4] text-xs sm:text-[13px] text-[#7C3F0E] flex flex-wrap items-center gap-1.5 tnum"
              >
                <Wallet className="w-3.5 h-3.5 text-[#B45309] shrink-0" strokeWidth={1.8} aria-hidden="true" />
                <span>
                  <strong className="font-semibold text-[#92400E]">Ưu tiên đẩy:</strong>{" "}
                  {topOverstockItems
                    .map((it) => `${it.product_name} (${formatCompactMillions(it.capital_vnd)})`)
                    .join(" và ")}
                </span>
              </div>
            )}

            {/* Error / Empty / Data Table + Mobile Cards */}
            {inventoryQuery.isError ? (
              <div className="p-5">
                <AlertBanner
                  tone="error"
                  title="Không tải được danh sách tồn kho"
                  description="Vui lòng thử lại sau giây lát."
                  action={
                    <button
                      type="button"
                      onClick={() => void inventoryQuery.refetch()}
                      className="min-h-[38px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-sm font-medium cursor-pointer shrink-0"
                    >
                      Thử lại
                    </button>
                  }
                />
              </div>
            ) : sortedItems.length === 0 ? (
              <div className="p-8 text-center space-y-3">
                <span className="w-10 h-10 rounded-[10px] bg-[#F1F3F1] text-[#6E7B73] inline-flex items-center justify-center mx-auto">
                  <Package className="w-5 h-5" strokeWidth={1.5} aria-hidden="true" />
                </span>
                <p className="text-base font-semibold text-[#111C16]">
                  Không tìm thấy mặt hàng phù hợp
                </p>
                <p className="text-sm text-[#526058]">
                  Thử đổi bộ lọc trạng thái, chọn lại nhà cung cấp hoặc xóa từ khóa tìm kiếm.
                </p>
                {(statusFilter !== "all" || trimmedQuery || supplierFilter) && (
                  <button
                    type="button"
                    onClick={() => {
                      handleSelectStatus("all");
                      setSearchQuery("");
                      setSupplierFilter("");
                    }}
                    className="min-h-[38px] px-4 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-sm font-medium text-[#0F7B4F] cursor-pointer"
                  >
                    Xem toàn bộ mặt hàng đang phân tích
                  </button>
                )}
              </div>
            ) : (
              <>
                {/* Desktop Data Table (Clean single-scroll page + Clickable Sort + Status-Aware Actions) */}
                <div className="hidden lg:block overflow-x-auto">
                  <table className="w-full text-sm border-collapse">
                    <thead className="sticky top-0 z-10 bg-[#FAFBF9] border-b border-[#E3E7E4] text-xs text-[#6E7B73]">
                      <tr>
                        <th className="py-2.5 pl-5 pr-3 text-left font-medium">Sản phẩm</th>
                        <th className="py-2.5 px-3 text-right font-medium whitespace-nowrap">
                          Tồn kho
                        </th>
                        <th
                          className="py-2.5 px-3 text-right font-medium whitespace-nowrap"
                          title="Số lượng đang nằm trong đơn nhập chờ nhận hàng"
                        >
                          Đang về
                        </th>
                        <th
                          className="py-2.5 px-3 text-right font-medium whitespace-nowrap"
                          title={`Số lượng dự kiến bán trong ${horizonDays} ngày tới`}
                        >
                          <button
                            type="button"
                            onClick={() => handleToggleColumnSort("demand")}
                            className="inline-flex items-center gap-1 hover:text-[#111C16] cursor-pointer font-medium"
                          >
                            <span>Dự kiến bán</span>
                            {sortBy === "demand_desc" ? (
                              <ArrowDown className="w-3.5 h-3.5 text-[#0F7B4F]" />
                            ) : sortBy === "demand_asc" ? (
                              <ArrowUp className="w-3.5 h-3.5 text-[#0F7B4F]" />
                            ) : (
                              <ArrowUpDown className="w-3.5 h-3.5 opacity-55" />
                            )}
                          </button>
                        </th>
                        <th className="py-2.5 px-3 text-right font-medium whitespace-nowrap">
                          <button
                            type="button"
                            onClick={() => handleToggleColumnSort("days")}
                            className="inline-flex items-center gap-1 hover:text-[#111C16] cursor-pointer font-medium"
                          >
                            <span>Đủ bán</span>
                            {sortBy === "days_asc" ? (
                              <ArrowUp className="w-3.5 h-3.5 text-[#0F7B4F]" />
                            ) : sortBy === "days_desc" ? (
                              <ArrowDown className="w-3.5 h-3.5 text-[#0F7B4F]" />
                            ) : (
                              <ArrowUpDown className="w-3.5 h-3.5 opacity-55" />
                            )}
                          </button>
                        </th>
                        <th className="py-2.5 px-3 text-right font-medium whitespace-nowrap">
                          <button
                            type="button"
                            onClick={() => handleToggleColumnSort("capital")}
                            className="inline-flex items-center gap-1 hover:text-[#111C16] cursor-pointer font-medium"
                          >
                            <span>Vốn tồn</span>
                            {sortBy === "capital_desc" ? (
                              <ArrowDown className="w-3.5 h-3.5 text-[#0F7B4F]" />
                            ) : sortBy === "capital_asc" ? (
                              <ArrowUp className="w-3.5 h-3.5 text-[#0F7B4F]" />
                            ) : (
                              <ArrowUpDown className="w-3.5 h-3.5 opacity-55" />
                            )}
                          </button>
                        </th>
                        <th className="py-2.5 pl-3 pr-5 text-right font-medium whitespace-nowrap">
                          Hành động
                        </th>
                      </tr>
                    </thead>

                    <tbody className="divide-y divide-[#EEF1EF]">
                      {paginatedItems.map((item) => {
                        const badge = STATUS_BADGE[item.status];
                        const isNeg =
                          Boolean(item.is_negative_margin) ||
                          (item.purchase_unit_cost > 0 &&
                            item.ref_price > 0 &&
                            item.purchase_unit_cost >= item.ref_price);

                        return (
                          <tr
                            key={item.sku}
                            className="hover:bg-[#FAFBF9] transition-colors duration-100"
                          >
                            <td className="py-3 pl-5 pr-3 align-middle">
                              <div className="space-y-1 max-w-[320px]">
                                <button
                                  type="button"
                                  onClick={() =>
                                    setDrawerState({ item, focus: "default" })
                                  }
                                  className="text-left text-sm font-medium text-[#111C16] hover:text-[#0F7B4F] transition-colors leading-snug cursor-pointer"
                                >
                                  {item.product_name}
                                </button>
                                <div className="flex flex-wrap items-center gap-1.5">
                                  <span
                                    className={`inline-block px-2 py-0.5 rounded-[5px] text-[11px] font-medium ${badge.className}`}
                                  >
                                    {badge.label}
                                  </span>
                                  {isNeg && (
                                    <span className="text-[11px] font-medium text-[#B45309]">
                                      Giá nhập &ge; giá bán
                                    </span>
                                  )}
                                  <span className="text-xs text-[#6E7B73] truncate tnum">
                                    {item.sku} · {item.supplier}
                                  </span>
                                </div>
                              </div>
                            </td>

                            <td className="py-3 px-3 text-right align-middle text-[13px] font-medium text-[#111C16] tnum whitespace-nowrap">
                              {formatQty(item.opening_stock)} {item.unit}
                            </td>

                            <td className="py-3 px-3 text-right align-middle text-[13px] tnum whitespace-nowrap">
                              {item.incoming_stock > 0 ? (
                                <button
                                  type="button"
                                  onClick={() =>
                                    setDrawerState({ item, focus: "incoming" })
                                  }
                                  title="Phiếu nhập tạm chưa hoàn tất trên KiotViet — bấm để kiểm tra"
                                  className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[6px] bg-[#EBF4EF] hover:bg-[#DCEEE4] text-[#0F7B4F] font-semibold transition-colors cursor-pointer"
                                >
                                  <span>+{item.incoming_stock}</span>
                                </button>
                              ) : (
                                <span className="text-[#94A199]">—</span>
                              )}
                            </td>

                            <td className="py-3 px-3 text-right align-middle text-[13px] font-medium text-[#111C16] tnum whitespace-nowrap">
                              {formatQty(item.scaled_demand)} {item.unit}
                            </td>

                            <td
                              className={`py-3 px-3 text-right align-middle text-[13px] tnum whitespace-nowrap ${badge.daysClassName}`}
                            >
                              {formatDaysCover(item.days_of_cover)}
                            </td>

                            <td className="py-3 px-3 text-right align-middle text-[13px] font-semibold text-[#111C16] tnum whitespace-nowrap">
                              {item.capital_vnd > 0 ? formatVnd(item.capital_vnd) : "—"}
                            </td>

                            <td className="py-3 pl-3 pr-5 text-right align-middle whitespace-nowrap">
                              {renderStatusAction(item, true)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>

                {/* Mobile List Cards */}
                <div className="lg:hidden divide-y divide-[#E3E7E4]">
                  {paginatedItems.map((item) => {
                    const badge = STATUS_BADGE[item.status];
                    const isNeg =
                      Boolean(item.is_negative_margin) ||
                      (item.purchase_unit_cost > 0 &&
                        item.ref_price > 0 &&
                        item.purchase_unit_cost >= item.ref_price);

                    return (
                      <article key={item.sku} className="p-4 space-y-3">
                        <div className="flex items-start justify-between gap-3">
                          <div className="min-w-0 space-y-1">
                            <button
                              type="button"
                              onClick={() =>
                                setDrawerState({ item, focus: "default" })
                              }
                              className="text-left text-sm font-semibold text-[#111C16] hover:text-[#0F7B4F] leading-snug cursor-pointer"
                            >
                              {item.product_name}
                            </button>
                            <p className="text-xs text-[#6E7B73] tnum">
                              {item.sku} · {item.supplier}
                            </p>
                          </div>
                          <span
                            className={`px-2 py-0.5 rounded-[6px] text-xs font-medium shrink-0 ${badge.className}`}
                          >
                            {badge.label}
                          </span>
                        </div>

                        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-[#526058] tnum">
                          <span>
                            Tồn{" "}
                            <strong className="text-[#111C16]">
                              {formatQty(item.opening_stock)} {item.unit}
                            </strong>
                          </span>
                          <span>
                            Dự kiến bán{" "}
                            <strong className="text-[#111C16]">
                              {formatQty(item.scaled_demand)} {item.unit}
                            </strong>
                          </span>
                          <span className={badge.daysClassName}>
                            Đủ bán {formatDaysCover(item.days_of_cover)}
                          </span>
                          {item.capital_vnd > 0 && (
                            <span>
                              Vốn{" "}
                              <strong className="text-[#111C16]">
                                {formatVnd(item.capital_vnd)}
                              </strong>
                            </span>
                          )}
                          {item.incoming_stock > 0 && (
                            <button
                              type="button"
                              onClick={() =>
                                setDrawerState({ item, focus: "incoming" })
                              }
                              className="inline-flex items-center gap-1 px-2 py-0.5 rounded-[6px] bg-[#EBF4EF] text-[#0F7B4F] font-semibold cursor-pointer"
                            >
                              <Truck className="w-3 h-3" strokeWidth={1.7} aria-hidden="true" />
                              <span>Chờ nhập +{item.incoming_stock}</span>
                            </button>
                          )}
                        </div>

                        {isNeg && (
                          <p className="text-xs font-medium text-[#B45309]">
                            Giá nhập cao hơn hoặc bằng giá bán
                          </p>
                        )}

                        <div className="flex items-center justify-end gap-2 pt-1">
                          {renderStatusAction(item, false)}
                        </div>
                      </article>
                    );
                  })}
                </div>

                {/* Pagination & Scope Footer */}
                <div className="px-5 py-3 border-t border-[#E3E7E4] bg-[#FAFBF9] flex flex-col sm:flex-row sm:items-center sm:justify-between gap-2.5 text-xs text-[#526058]">
                  <span className="tnum">
                    Hiển thị {startIndex + 1}–
                    {Math.min(startIndex + pageSize, sortedItems.length)} / {sortedItems.length} mặt
                    hàng đang phân tích
                  </span>

                  <div className="flex items-center gap-3 self-end sm:self-auto">
                    {sortedItems.length > 25 && (
                      <div className="inline-flex items-center gap-1.5">
                        <span className="text-[#6E7B73]">Mỗi trang:</span>
                        <button
                          type="button"
                          onClick={() => setPageSize(25)}
                          className={`px-2 py-0.5 rounded text-xs font-semibold cursor-pointer ${
                            pageSize === 25
                              ? "bg-[#0F7B4F] text-[#FFFFFF]"
                              : "text-[#526058] hover:bg-[#ECEFED]"
                          }`}
                        >
                          25
                        </button>
                        <button
                          type="button"
                          onClick={() => setPageSize(50)}
                          className={`px-2 py-0.5 rounded text-xs font-semibold cursor-pointer ${
                            pageSize === 50
                              ? "bg-[#0F7B4F] text-[#FFFFFF]"
                              : "text-[#526058] hover:bg-[#ECEFED]"
                          }`}
                        >
                          50
                        </button>
                      </div>
                    )}

                    <div className="inline-flex items-center gap-1.5 tnum">
                      <button
                        type="button"
                        disabled={safePage <= 1}
                        onClick={() => setCurrentPage((p) => Math.max(1, p - 1))}
                        aria-label="Trang trước"
                        className="w-7 h-7 rounded-[7px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] disabled:opacity-40 disabled:cursor-not-allowed inline-flex items-center justify-center cursor-pointer"
                      >
                        <ChevronLeft className="w-3.5 h-3.5" strokeWidth={1.7} />
                      </button>
                      <span className="px-1.5 font-medium text-[#111C16]">
                        {safePage} / {totalPages}
                      </span>
                      <button
                        type="button"
                        disabled={safePage >= totalPages}
                        onClick={() => setCurrentPage((p) => Math.min(totalPages, p + 1))}
                        aria-label="Trang sau"
                        className="w-7 h-7 rounded-[7px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] disabled:opacity-40 disabled:cursor-not-allowed inline-flex items-center justify-center cursor-pointer"
                      >
                        <ChevronRight className="w-3.5 h-3.5" strokeWidth={1.7} />
                      </button>
                    </div>
                  </div>
                </div>
              </>
            )}
          </section>

          {/* Upgraded Product Health Detail Drawer */}
          <ProductDetailDrawer
            item={drawerState?.item ?? null}
            horizonDays={horizonDays}
            focusSection={drawerState?.focus ?? "default"}
            onClose={() => setDrawerState(null)}
            onAddToOrder={handleAddToOrder}
            onAskAi={handleAskAiAboutProduct}
          />
        </>
      )}
    </div>
  );
}
