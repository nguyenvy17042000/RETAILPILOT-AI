import {
  BookOpen,
  Check,
  Lock,
  Pencil,
  ShieldCheck,
  SlidersHorizontal,
  Trash2,
  X,
} from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";

import { formatVnd } from "../../lib/api";
import type { StoreMemoryCategory, StoreMemoryOut } from "./types";

const MEMORY_CATEGORY_LABELS: Record<StoreMemoryCategory, string> = {
  purchasing_rule: "Quy tắc nhập hàng",
  supplier_pref: "Ưu tiên nhà cung cấp",
  budget_pref: "Ngân sách",
  store_note: "Ghi chú cửa hàng",
};

const MEMORY_CATEGORY_OPTIONS: StoreMemoryCategory[] = [
  "purchasing_rule",
  "supplier_pref",
  "budget_pref",
  "store_note",
];

export interface StoreRulesPanelProps {
  open?: boolean;
  onClose?: () => void;
  embedded?: boolean;
  defaultBudgetVnd: number;
  defaultHorizonDays: number;
  memories: StoreMemoryOut[];
  memoriesLoading: boolean;
  activeMemoryCount: number;
  onCreateMemory: (category: StoreMemoryCategory, content: string) => Promise<void>;
  onUpdateMemory: (
    memoryId: number,
    patch: { category?: StoreMemoryCategory; content?: string; is_active?: boolean }
  ) => Promise<void>;
  onDeleteMemory: (memoryId: number) => Promise<void>;
}

export function StoreRulesPanel({
  open = true,
  onClose,
  embedded = false,
  defaultBudgetVnd,
  defaultHorizonDays,
  memories,
  memoriesLoading,
  activeMemoryCount,
  onCreateMemory,
  onUpdateMemory,
  onDeleteMemory,
}: StoreRulesPanelProps) {
  const [newCategory, setNewCategory] = useState<StoreMemoryCategory>("purchasing_rule");
  const [newContent, setNewContent] = useState("");
  const [savingNew, setSavingNew] = useState(false);

  const [editingId, setEditingId] = useState<number | null>(null);
  const [editingCategory, setEditingCategory] = useState<StoreMemoryCategory>("purchasing_rule");
  const [editingContent, setEditingContent] = useState("");
  const [busyId, setBusyId] = useState<number | null>(null);

  useEffect(() => {
    if (embedded || !open || !onClose) {
      return;
    }
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [embedded, open, onClose]);

  if (!embedded && !open) {
    return null;
  }

  const handleSubmitNew = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const trimmed = newContent.trim();
    if (!trimmed || savingNew) {
      return;
    }
    setSavingNew(true);
    try {
      await onCreateMemory(newCategory, trimmed);
      setNewContent("");
    } finally {
      setSavingNew(false);
    }
  };

  const handleStartEdit = (mem: StoreMemoryOut) => {
    setEditingId(mem.id);
    setEditingCategory(mem.category);
    setEditingContent(mem.content);
  };

  const handleSaveEdit = async (memoryId: number) => {
    const trimmed = editingContent.trim();
    if (!trimmed || busyId !== null) {
      return;
    }
    setBusyId(memoryId);
    try {
      await onUpdateMemory(memoryId, {
        category: editingCategory,
        content: trimmed,
      });
      setEditingId(null);
    } finally {
      setBusyId(null);
    }
  };

  const handleToggleActive = async (mem: StoreMemoryOut) => {
    if (busyId !== null) {
      return;
    }
    setBusyId(mem.id);
    try {
      await onUpdateMemory(mem.id, { is_active: !mem.is_active });
    } finally {
      setBusyId(null);
    }
  };

  const handleRemove = async (memoryId: number) => {
    if (busyId !== null) {
      return;
    }
    setBusyId(memoryId);
    try {
      await onDeleteMemory(memoryId);
      if (editingId === memoryId) {
        setEditingId(null);
      }
    } finally {
      setBusyId(null);
    }
  };

  const panelInner = (
    <>
      {/* Section 1: Code-Enforced Business Guardrails (Read-only) */}
      <section className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-[#526058] flex items-center gap-1.5">
            <ShieldCheck className="w-3.5 h-3.5 text-[#0F7B4F]" strokeWidth={1.9} aria-hidden="true" />
            <span>Nguyên tắc bảo vệ tự động</span>
          </h3>
          <Link
            to="/app/settings?section=store"
            onClick={() => onClose?.()}
            className="text-xs font-semibold text-[#0F7B4F] hover:underline"
          >
            Chỉnh mặc định →
          </Link>
        </div>

        <div className="rounded-[12px] border border-[#E3E7E4] divide-y divide-[#ECEFED] bg-[#FAFBF9]">
          <div className="px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs">
            <span className="text-[#526058]">Ngân sách mặc định</span>
            <span className="font-semibold text-[#111C16] tnum">
              {formatVnd(defaultBudgetVnd)}
            </span>
          </div>
          <div className="px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs">
            <span className="text-[#526058]">Chu kỳ nhập hàng</span>
            <span className="font-semibold text-[#111C16] tnum">
              {defaultHorizonDays} ngày
            </span>
          </div>
          <div className="px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs">
            <span className="text-[#526058]">Hạn chế nhập hàng có nguy cơ bán lỗ</span>
            <span className="px-2 py-0.5 rounded-[6px] bg-[#EBF4EF] text-[#0F7B4F] font-semibold text-[11px]">
              Bật
            </span>
          </div>
          <div className="px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs">
            <span className="text-[#526058]">Tính hàng chờ nhận khi lập kế hoạch</span>
            <span className="px-2 py-0.5 rounded-[6px] bg-[#EBF4EF] text-[#0F7B4F] font-semibold text-[11px]">
              Bật, có điều kiện
            </span>
          </div>
          <div className="px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs">
            <span className="text-[#526058]">Tạo phiếu KiotViet cần xác nhận</span>
            <span className="px-2 py-0.5 rounded-[6px] bg-[#EBF4EF] text-[#0F7B4F] font-semibold text-[11px] inline-flex items-center gap-1">
              <Lock className="w-2.5 h-2.5" aria-hidden="true" />
              <span>Luôn yêu cầu</span>
            </span>
          </div>
        </div>

        <p className="text-[11px] text-[#6E7B73] leading-relaxed">
          Các nguyên tắc trên luôn được hệ thống thực thi tự động và không thể bị thay đổi bởi
          hướng dẫn bổ sung bên dưới.
        </p>
      </section>

      {/* Section 2: Owner-Editable Custom AI Instructions (StoreMemory CRUD) */}
      <section className="space-y-3">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-[#526058] flex items-center gap-1.5">
            <SlidersHorizontal className="w-3.5 h-3.5 text-[#0F7B4F]" strokeWidth={1.9} aria-hidden="true" />
            <span>Hướng dẫn bổ sung cho Trợ lý AI</span>
          </h3>
          <span className="text-[11px] text-[#6E7B73] tnum">
            Đang bật {activeMemoryCount}/30
          </span>
        </div>

        <form
          onSubmit={(e) => void handleSubmitNew(e)}
          className="rounded-[12px] border border-[#E3E7E4] bg-[#FFFFFF] p-3.5 space-y-2.5"
        >
          <select
            value={newCategory}
            onChange={(e) => setNewCategory(e.target.value as StoreMemoryCategory)}
            aria-label="Nhóm quy tắc cửa hàng"
            className="w-full h-9 px-2.5 rounded-[8px] border border-[#DCE2DE] bg-[#FAFBF9] text-xs font-medium text-[#111C16] focus:border-[#0F7B4F] focus:bg-[#FFFFFF] focus:outline-none"
          >
            {MEMORY_CATEGORY_OPTIONS.map((cat) => (
              <option key={cat} value={cat}>
                {MEMORY_CATEGORY_LABELS[cat]}
              </option>
            ))}
          </select>

          <textarea
            rows={3}
            value={newContent}
            onChange={(e) => setNewContent(e.target.value)}
            aria-label="Nội dung quy tắc cửa hàng"
            placeholder="Ví dụ: Ưu tiên hàng thiết yếu. Giải thích ngắn gọn, dễ hiểu. Hạn chế nhập thêm hàng đang tồn nhiều."
            className="w-full px-3 py-2 rounded-[8px] border border-[#DCE2DE] bg-[#FAFBF9] focus:bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-xs text-[#111C16] leading-relaxed resize-none"
          />

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={!newContent.trim() || savingNew}
              className="h-8 px-3.5 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 text-[#FFFFFF] text-xs font-semibold cursor-pointer"
            >
              {savingNew ? "Đang lưu..." : "Lưu quy tắc"}
            </button>
          </div>
        </form>

        {memoriesLoading && memories.length === 0 ? (
          <p className="text-xs text-[#6E7B73] text-center py-4">Đang tải quy tắc cửa hàng...</p>
        ) : memories.length === 0 ? (
          <div className="rounded-[11px] border border-dashed border-[#DCE2DE] px-4 py-5 text-center space-y-1">
            <p className="text-xs font-medium text-[#526058]">Chưa có hướng dẫn bổ sung nào</p>
            <p className="text-[11px] text-[#6E7B73]">
              Thêm thói quen nhập hàng hoặc ưu tiên nhà cung cấp để Trợ lý AI tư vấn sát hơn với cửa hàng.
            </p>
          </div>
        ) : (
          <div className="space-y-2">
            {memories.map((memory) => {
              const isEditing = editingId === memory.id;
              const isBusy = busyId === memory.id;
              return (
                <div
                  key={memory.id}
                  className={`rounded-[11px] border p-3 space-y-2 transition-colors ${
                    memory.is_active
                      ? "border-[#E3E7E4] bg-[#FFFFFF]"
                      : "border-[#ECEFED] bg-[#F8FAF9] opacity-75"
                  }`}
                >
                  {isEditing ? (
                    <div className="space-y-2">
                      <select
                        value={editingCategory}
                        onChange={(e) =>
                          setEditingCategory(e.target.value as StoreMemoryCategory)
                        }
                        aria-label="Sửa nhóm quy tắc"
                        className="w-full h-8 px-2 rounded-[7px] border border-[#DCE2DE] bg-[#FFFFFF] text-xs text-[#111C16]"
                      >
                        {MEMORY_CATEGORY_OPTIONS.map((cat) => (
                          <option key={cat} value={cat}>
                            {MEMORY_CATEGORY_LABELS[cat]}
                          </option>
                        ))}
                      </select>
                      <textarea
                        rows={2}
                        value={editingContent}
                        onChange={(e) => setEditingContent(e.target.value)}
                        aria-label="Sửa nội dung quy tắc"
                        className="w-full px-2.5 py-1.5 rounded-[7px] border border-[#0F7B4F] bg-[#FFFFFF] text-xs text-[#111C16] focus:outline-none resize-none"
                      />
                      <div className="flex items-center justify-end gap-1.5">
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => setEditingId(null)}
                          className="h-7 px-2.5 rounded-[6px] border border-[#E3E7E4] text-xs text-[#526058] hover:bg-[#F6F7F6] cursor-pointer"
                        >
                          Hủy
                        </button>
                        <button
                          type="button"
                          disabled={isBusy || !editingContent.trim()}
                          onClick={() => void handleSaveEdit(memory.id)}
                          className="h-7 px-2.5 rounded-[6px] bg-[#0F7B4F] text-[#FFFFFF] text-xs font-semibold inline-flex items-center gap-1 cursor-pointer"
                        >
                          <Check className="w-3 h-3" aria-hidden="true" />
                          <span>Lưu</span>
                        </button>
                      </div>
                    </div>
                  ) : (
                    <>
                      <div className="flex items-center justify-between gap-2">
                        <span className="px-2 py-0.5 rounded-[6px] bg-[#EBF4EF] text-[#0F7B4F] text-[10.5px] font-semibold">
                          {MEMORY_CATEGORY_LABELS[memory.category] || "Quy tắc"}
                        </span>
                        <div className="flex items-center gap-1">
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => void handleToggleActive(memory)}
                            aria-label={
                              memory.is_active ? "Tạm tắt quy tắc" : "Bật lại quy tắc"
                            }
                            className={`h-6 px-2 rounded-[6px] text-[10.5px] font-semibold cursor-pointer transition-colors ${
                              memory.is_active
                                ? "bg-[#EBF4EF] text-[#0F7B4F] hover:bg-[#DCEEE4]"
                                : "bg-[#ECEFED] text-[#526058] hover:bg-[#E3E7E4]"
                            }`}
                          >
                            {memory.is_active ? "Đang bật" : "Đã tắt"}
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleStartEdit(memory)}
                            aria-label="Sửa quy tắc"
                            title="Sửa quy tắc"
                            className="w-6 h-6 rounded-[6px] inline-flex items-center justify-center text-[#6E7B73] hover:text-[#111C16] hover:bg-[#F6F7F6] cursor-pointer"
                          >
                            <Pencil className="w-3 h-3" strokeWidth={1.7} aria-hidden="true" />
                          </button>
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => void handleRemove(memory.id)}
                            aria-label="Xóa quy tắc"
                            title="Xóa quy tắc"
                            className="w-6 h-6 rounded-[6px] inline-flex items-center justify-center text-[#6E7B73] hover:text-[#C0362C] hover:bg-[#FEF2F2] cursor-pointer"
                          >
                            <Trash2 className="w-3 h-3" strokeWidth={1.7} aria-hidden="true" />
                          </button>
                        </div>
                      </div>
                      <p className="text-xs text-[#111C16] leading-relaxed whitespace-pre-wrap break-words">
                        {memory.content}
                      </p>
                    </>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>
    </>
  );

  if (embedded) {
    return (
      <section
        id="store-rules"
        aria-label="Quy tắc cửa hàng"
        className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 sm:p-6 space-y-5 scroll-mt-20"
      >
        <div className="space-y-0.5">
          <div className="flex items-center gap-2">
            <span className="w-7 h-7 rounded-[8px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
              <BookOpen className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
            </span>
            <h2 className="text-base sm:text-lg font-semibold text-[#111C16]">Quy tắc cửa hàng</h2>
          </div>
          <p className="text-xs sm:text-sm text-[#526058]">
            Những nguyên tắc được áp dụng khi Trợ lý AI phân tích và hỗ trợ lập kế hoạch nhập hàng.
          </p>
        </div>

        <div className="space-y-6">{panelInner}</div>
      </section>
    );
  }

  return (
    <div className="fixed inset-0 z-50 flex justify-end">
      <div
        className="fixed inset-0 bg-[#111C16]/35 backdrop-blur-[1px]"
        onClick={() => onClose?.()}
        aria-hidden="true"
      />
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Quy tắc cửa hàng"
        className="relative z-10 w-full max-w-[460px] h-full bg-[#FFFFFF] border-l border-[#E3E7E4] shadow-[0_18px_48px_rgba(17,28,22,0.18)] flex flex-col"
      >
        {/* Header */}
        <div className="px-5 py-4 border-b border-[#E3E7E4] flex items-start justify-between gap-3 shrink-0">
          <div className="space-y-0.5">
            <div className="flex items-center gap-2">
              <span className="w-7 h-7 rounded-[8px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
                <BookOpen className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
              </span>
              <h2 className="text-base font-semibold text-[#111C16]">Quy tắc cửa hàng</h2>
            </div>
            <p className="text-xs text-[#526058]">
              Những nguyên tắc được áp dụng khi Trợ lý AI hỗ trợ lập kế hoạch nhập hàng.
            </p>
          </div>
          <button
            type="button"
            onClick={() => onClose?.()}
            aria-label="Đóng quy tắc cửa hàng"
            className="w-8 h-8 rounded-[8px] text-[#526058] hover:bg-[#F6F7F6] hover:text-[#111C16] inline-flex items-center justify-center cursor-pointer shrink-0"
          >
            <X className="w-4 h-4" strokeWidth={1.8} aria-hidden="true" />
          </button>
        </div>

        {/* Scrollable Body */}
        <div className="flex-1 overflow-y-auto px-5 py-4 space-y-6">{panelInner}</div>
      </div>
    </div>
  );
}
