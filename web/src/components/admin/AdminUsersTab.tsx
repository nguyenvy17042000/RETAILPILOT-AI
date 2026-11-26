import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BadgeCheck,
  KeyRound,
  Lock,
  LogOut,
  MailWarning,
  MonitorSmartphone,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  Unlock,
  X,
} from "lucide-react";
import { useMemo, useState, type FormEvent } from "react";

import { ApiError } from "../../lib/api";
import { useNotify } from "../../lib/notifications";
import { PASSWORD_POLICY_HINT, validateNewPassword } from "../../lib/passwordPolicy";
import { ConfirmModal } from "../ConfirmModal";
import { PasswordStrengthChecklist } from "../PasswordStrengthChecklist";
import { adminFetch } from "./adminApi";
import {
  formatAdminPlanLabel,
  formatDateTimeVn,
  formatRoleLabel,
  type AdminRevokeSessionsResponse,
  type AdminStoreRowOut,
  type AdminUserRowOut,
  type AdminUsersListResponse,
} from "./types";

export interface AdminUsersTabProps {
  adminKey: string;
  currentAdminUserId: number | null;
  stores: AdminStoreRowOut[];
  onActionError: (msg: string | null) => void;
}

export function AdminUsersTab({
  adminKey,
  currentAdminUserId,
  stores,
  onActionError,
}: AdminUsersTabProps) {
  const notify = useNotify();
  const queryClient = useQueryClient();

  const [search, setSearch] = useState("");
  const [roleFilter, setRoleFilter] = useState<"all" | "owner" | "staff" | "admin">("all");
  const [statusFilter, setStatusFilter] = useState<"all" | "active" | "locked">("all");

  // Create modal state
  const [createOpen, setCreateOpen] = useState(false);
  const [newFullName, setNewFullName] = useState("");
  const [newIdentifier, setNewIdentifier] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [newRole, setNewRole] = useState<"owner" | "staff" | "admin">("owner");
  const [newStoreName, setNewStoreName] = useState("");
  const [newStoreId, setNewStoreId] = useState<string>(stores[0] ? String(stores[0].store_id) : "");
  const [newPlanCode, setNewPlanCode] = useState<"trial" | "starter_monthly" | "starter_yearly" | "vip">("trial");
  const [newAdminNote, setNewAdminNote] = useState("");

  // Edit modal state
  const [editUser, setEditUser] = useState<AdminUserRowOut | null>(null);
  const [editFullName, setEditFullName] = useState("");
  const [editIdentifier, setEditIdentifier] = useState("");
  const [editRole, setEditRole] = useState<"owner" | "staff" | "admin">("owner");
  const [editStoreId, setEditStoreId] = useState<string>("");

  // Reset password, Revoke sessions & Delete state
  const [resetUserId, setResetUserId] = useState<number | null>(null);
  const [resetPassword, setResetPassword] = useState("");
  const [revokeTarget, setRevokeTarget] = useState<AdminUserRowOut | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<AdminUserRowOut | null>(null);

  const usersQuery = useQuery<AdminUsersListResponse, ApiError>({
    queryKey: ["admin-users", adminKey],
    queryFn: () => adminFetch<AdminUsersListResponse>("/api/v1/admin/users", adminKey),
  });

  const invalidateAll = () => {
    void queryClient.invalidateQueries({ queryKey: ["admin-users"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-overview"] });
    void queryClient.invalidateQueries({ queryKey: ["admin-audit-logs"] });
  };

  const createMutation = useMutation<AdminUserRowOut, ApiError, Record<string, unknown>>({
    mutationFn: (payload) =>
      adminFetch<AdminUserRowOut>("/api/v1/admin/users", adminKey, "POST", payload),
    onSuccess: (created) => {
      onActionError(null);
      notify.success(`Đã tạo tài khoản ${created.identifier} (${formatRoleLabel(created.role)}).`);
      setCreateOpen(false);
      setNewFullName("");
      setNewIdentifier("");
      setNewPassword("");
      setNewStoreName("");
      setNewAdminNote("");
      invalidateAll();
    },
    onError: (err) => {
      const msg = err.detail || "Không tạo được tài khoản mới.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  const updateMutation = useMutation<
    AdminUserRowOut,
    ApiError,
    { userId: number; payload: Record<string, unknown> }
  >({
    mutationFn: ({ userId, payload }) =>
      adminFetch<AdminUserRowOut>(`/api/v1/admin/users/${userId}`, adminKey, "PATCH", payload),
    onSuccess: (updated) => {
      onActionError(null);
      notify.success(`Đã cập nhật tài khoản ${updated.identifier}.`);
      setEditUser(null);
      invalidateAll();
    },
    onError: (err) => {
      const msg = err.detail || "Chưa cập nhật được tài khoản.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  const toggleStatusMutation = useMutation<
    { identifier: string; is_active: boolean },
    ApiError,
    { userId: number; isActive: boolean }
  >({
    mutationFn: ({ userId, isActive }) =>
      adminFetch<{ identifier: string; is_active: boolean }>(
        `/api/v1/admin/users/${userId}/status`,
        adminKey,
        "PATCH",
        { is_active: isActive }
      ),
    onSuccess: (res) => {
      onActionError(null);
      notify.success(
        res.is_active
          ? `Đã mở khóa tài khoản ${res.identifier}.`
          : `Đã tạm khóa tài khoản ${res.identifier}.`
      );
      invalidateAll();
    },
    onError: (err) => {
      const msg = err.detail || "Chưa cập nhật được trạng thái tài khoản.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  const resetPwdMutation = useMutation<
    { identifier: string },
    ApiError,
    { userId: number; newPassword: string }
  >({
    mutationFn: ({ userId, newPassword }) =>
      adminFetch<{ identifier: string }>(
        `/api/v1/admin/users/${userId}/reset-password`,
        adminKey,
        "POST",
        { new_password: newPassword }
      ),
    onSuccess: (res) => {
      onActionError(null);
      notify.success(`Đã đặt lại mật khẩu tạm cho ${res.identifier}.`);
      setResetUserId(null);
      setResetPassword("");
      invalidateAll();
    },
    onError: (err) => {
      const msg = err.detail || "Chưa đặt lại được mật khẩu.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  const deleteMutation = useMutation<
    { message: string },
    ApiError,
    { userId: number; cascadeStore: boolean }
  >({
    mutationFn: ({ userId, cascadeStore }) =>
      adminFetch<{ message: string }>(
        `/api/v1/admin/users/${userId}?cascade_store=${cascadeStore ? "true" : "false"}`,
        adminKey,
        "DELETE"
      ),
    onSuccess: (res) => {
      onActionError(null);
      notify.success(res.message);
      setDeleteTarget(null);
      invalidateAll();
    },
    onError: (err) => {
      const msg = err.detail || "Chưa xóa được tài khoản.";
      onActionError(msg);
      notify.error(msg);
      setDeleteTarget(null);
    },
  });

  const revokeSessionsMutation = useMutation<
    AdminRevokeSessionsResponse,
    ApiError,
    { userId: number }
  >({
    mutationFn: ({ userId }) =>
      adminFetch<AdminRevokeSessionsResponse>(
        `/api/v1/admin/users/${userId}/revoke-sessions`,
        adminKey,
        "POST"
      ),
    onSuccess: (res) => {
      onActionError(null);
      notify.success(
        res.message ||
          `Đã thu hồi ${res.revoked_count} phiên đăng nhập của ${res.identifier}.`
      );
      setRevokeTarget(null);
      void queryClient.invalidateQueries({ queryKey: ["admin-users"] });
      void queryClient.invalidateQueries({ queryKey: ["admin-audit-logs"] });
    },
    onError: (err) => {
      const msg = err.detail || "Chưa thu hồi được phiên đăng nhập.";
      onActionError(msg);
      notify.error(msg);
      setRevokeTarget(null);
    },
  });

  const filteredUsers = useMemo(() => {
    const list = usersQuery.data?.users ?? [];
    const q = search.trim().toLowerCase();
    return list.filter((u) => {
      const r = (u.role || "owner").toLowerCase();
      if (roleFilter !== "all" && r !== roleFilter) return false;
      if (statusFilter === "active" && !u.is_active) return false;
      if (statusFilter === "locked" && u.is_active) return false;
      if (q) {
        const hay = `${u.id} ${u.full_name} ${u.identifier} ${u.store_name || ""} ${r}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [usersQuery.data?.users, search, roleFilter, statusFilter]);

  const handleCreateSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!newFullName.trim() || !newIdentifier.trim()) {
      onActionError("Vui lòng nhập đầy đủ họ tên và email.");
      return;
    }
    const pwdError = validateNewPassword(newPassword, {
      identifier: newIdentifier.trim(),
      fieldLabel: "Mật khẩu",
    });
    if (pwdError) {
      onActionError(pwdError);
      return;
    }
    const payload: Record<string, unknown> = {
      full_name: newFullName.trim(),
      identifier: newIdentifier.trim(),
      password: newPassword,
      role: newRole,
    };
    if (newRole === "owner") {
      if (newStoreName.trim()) payload.store_name = newStoreName.trim();
      payload.initial_plan_code = newPlanCode;
      if (newAdminNote.trim()) payload.admin_note = newAdminNote.trim();
    } else if (newRole === "staff") {
      payload.store_id = Number(newStoreId);
    }
    createMutation.mutate(payload);
  };

  const openEdit = (u: AdminUserRowOut) => {
    setEditUser(u);
    setEditFullName(u.full_name);
    setEditIdentifier(u.identifier);
    setEditRole((u.role === "admin" || u.role === "staff" ? u.role : "owner") as "owner" | "staff" | "admin");
    setEditStoreId(u.store_id ? String(u.store_id) : stores[0] ? String(stores[0].store_id) : "");
  };

  const handleEditSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (!editUser) return;
    const payload: Record<string, unknown> = {
      full_name: editFullName.trim(),
      identifier: editIdentifier.trim(),
      role: editRole,
    };
    if (editRole === "staff" && editStoreId) {
      payload.store_id = Number(editStoreId);
    }
    updateMutation.mutate({ userId: editUser.id, payload });
  };

  return (
    <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden">
      <div className="px-5 sm:px-6 py-4 border-b border-[#E3E7E4] space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-base font-semibold text-[#111C16]">
              Quản lý toàn bộ người dùng ({usersQuery.data?.total ?? 0})
            </h2>
            <p className="text-xs text-[#526058]">
              Quản trị đầy đủ tài khoản chủ cửa hàng, nhân viên và quản trị viên hệ thống.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => void usersQuery.refetch()}
              className="min-h-[36px] px-3 rounded-[8px] border border-[#E3E7E4] hover:bg-[#F1F3F1] text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
            >
              <RefreshCw className="w-3.5 h-3.5" strokeWidth={1.6} aria-hidden="true" />
              <span>Làm mới</span>
            </button>
            <button
              type="button"
              onClick={() => {
                setNewStoreId(stores[0] ? String(stores[0].store_id) : "");
                setCreateOpen(true);
              }}
              className="min-h-[36px] px-3.5 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] text-[#FFFFFF] text-xs font-semibold inline-flex items-center gap-1.5 cursor-pointer"
            >
              <Plus className="w-3.5 h-3.5" strokeWidth={2} aria-hidden="true" />
              <span>Tạo tài khoản</span>
            </button>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="relative flex-1 min-w-[220px] max-w-[360px]">
            <Search
              className="w-4 h-4 text-[#6E7B73] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none"
              strokeWidth={1.6}
              aria-hidden="true"
            />
            <input
              type="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Tìm họ tên, email hoặc tên cửa hàng..."
              className="w-full min-h-[38px] pl-9 pr-3 rounded-[9px] border border-[#E3E7E4] bg-[#F6F7F6] focus:bg-[#FFFFFF] focus:border-[#0F7B4F] focus:outline-none text-sm"
            />
          </div>
          <select
            aria-label="Lọc theo vai trò"
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value as "all" | "owner" | "staff" | "admin")}
            className="min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs sm:text-sm"
          >
            <option value="all">Tất cả vai trò</option>
            <option value="owner">Chủ cửa hàng</option>
            <option value="staff">Nhân viên</option>
            <option value="admin">Quản trị viên</option>
          </select>
          <select
            aria-label="Lọc theo trạng thái tài khoản"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value as "all" | "active" | "locked")}
            className="min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs sm:text-sm"
          >
            <option value="all">Mọi trạng thái</option>
            <option value="active">Đang hoạt động</option>
            <option value="locked">Đang tạm khóa</option>
          </select>
        </div>
      </div>

      {usersQuery.isLoading ? (
        <div className="p-6 text-sm text-[#526058]">Đang tải danh sách người dùng...</div>
      ) : filteredUsers.length === 0 ? (
        <div className="p-8 text-center text-sm text-[#526058]">
          Không có tài khoản nào khớp bộ lọc.
        </div>
      ) : (
        <div className="divide-y divide-[#E3E7E4]">
          {filteredUsers.map((u) => {
            const isSelf = currentAdminUserId !== null && u.id === currentAdminUserId;
            const isAdminRow = (u.role || "").toLowerCase() === "admin";
            const lockedUntilMs = u.locked_until ? new Date(u.locked_until).getTime() : NaN;
            const isTempLocked = Number.isFinite(lockedUntilMs) && lockedUntilMs > Date.now();
            const activeSessionsCount = u.active_sessions_count ?? 0;
            return (
              <div key={u.id} className="px-5 sm:px-6 py-3.5 space-y-2.5">
                <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-3">
                  <div className="space-y-1 min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-semibold text-[#111C16]">
                        {u.full_name}
                      </span>
                      <span className="text-xs text-[#526058]">{u.identifier}</span>
                      <span
                        className={`px-2 py-0.5 rounded-[6px] text-[11px] font-semibold ${
                          isAdminRow
                            ? "bg-[#111C16] text-[#FFFFFF]"
                            : u.role === "staff"
                              ? "bg-[#F1F3F1] text-[#526058]"
                              : "bg-[#EBF4EF] text-[#0F7B4F]"
                        }`}
                      >
                        {formatRoleLabel(u.role)}
                      </span>
                      {u.email_verified === true && (
                        <span className="px-2 py-0.5 rounded-[6px] bg-[#EBF4EF] border border-[#C6DFD2] text-[#0F7B4F] text-[11px] font-medium inline-flex items-center gap-1">
                          <BadgeCheck className="w-3 h-3" strokeWidth={1.8} aria-hidden="true" />
                          <span>Đã xác minh</span>
                        </span>
                      )}
                      {u.email_verified === false && (
                        <span className="px-2 py-0.5 rounded-[6px] bg-[#FFFBF2] border border-[#EFE0C4] text-[#B45309] text-[11px] font-medium inline-flex items-center gap-1">
                          <MailWarning className="w-3 h-3" strokeWidth={1.8} aria-hidden="true" />
                          <span>Chưa xác minh email</span>
                        </span>
                      )}
                      {u.plan_code && (
                        <span className="px-2 py-0.5 rounded-[6px] bg-[#FFFBF2] border border-[#EFE0C4] text-[#9A4A0B] text-[11px] font-medium">
                          {formatAdminPlanLabel(u.plan_code)}
                          {u.is_lifetime ? " · Vĩnh viễn" : ""}
                        </span>
                      )}
                      {typeof u.active_sessions_count === "number" && (
                        <span
                          className={`px-2 py-0.5 rounded-[6px] border text-[11px] font-medium tnum inline-flex items-center gap-1 ${
                            activeSessionsCount > 0
                              ? "bg-[#F6FAF8] border-[#D4E6DC] text-[#0F7B4F]"
                              : "bg-[#F6F7F6] border-[#E3E7E4] text-[#6E7B73]"
                          }`}
                        >
                          <MonitorSmartphone className="w-3 h-3" strokeWidth={1.7} aria-hidden="true" />
                          <span>{activeSessionsCount} phiên mở</span>
                        </span>
                      )}
                      {isTempLocked && (
                        <span className="px-2 py-0.5 rounded-[6px] bg-[#FEF2F2] border border-[#FECACA] text-[#C0362C] text-[11px] font-medium tnum">
                          Khóa tạm đến {formatDateTimeVn(u.locked_until)}
                        </span>
                      )}
                      {!u.is_active && (
                        <span className="px-2 py-0.5 rounded-[6px] bg-[#FEF2F2] text-[#C0362C] text-[11px] font-medium">
                          Đang tạm khóa
                        </span>
                      )}
                    </div>
                    <p className="text-xs text-[#6E7B73] tnum">
                      ID #{u.id}
                      {u.store_name ? ` · Cửa hàng: ${u.store_name}` : ""} · Tạo lúc{" "}
                      {formatDateTimeVn(u.created_at)}
                    </p>
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5 shrink-0">
                    <button
                      type="button"
                      onClick={() => openEdit(u)}
                      className="min-h-[34px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-xs font-medium text-[#111C16] inline-flex items-center gap-1 cursor-pointer"
                    >
                      <Pencil className="w-3.5 h-3.5 text-[#526058]" strokeWidth={1.6} aria-hidden="true" />
                      <span>Sửa</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setResetUserId(resetUserId === u.id ? null : u.id);
                        setResetPassword("");
                      }}
                      className="min-h-[34px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#F1F3F1] text-xs font-medium text-[#526058] inline-flex items-center gap-1 cursor-pointer"
                    >
                      <KeyRound className="w-3.5 h-3.5" strokeWidth={1.6} aria-hidden="true" />
                      <span>Đổi MK</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setRevokeTarget(u)}
                      className="min-h-[34px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#FFFBF2] hover:border-[#EFE0C4] text-xs font-medium text-[#526058] hover:text-[#B45309] inline-flex items-center gap-1 cursor-pointer"
                    >
                      <LogOut className="w-3.5 h-3.5" strokeWidth={1.6} aria-hidden="true" />
                      <span>Thu hồi phiên</span>
                    </button>
                    {!isAdminRow && (
                      <button
                        type="button"
                        disabled={toggleStatusMutation.isPending}
                        onClick={() =>
                          toggleStatusMutation.mutate({ userId: u.id, isActive: !u.is_active })
                        }
                        className="min-h-[34px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#FEF2F2] text-xs font-medium text-[#526058] inline-flex items-center gap-1 cursor-pointer"
                      >
                        {u.is_active ? (
                          <>
                            <Lock className="w-3.5 h-3.5" strokeWidth={1.6} aria-hidden="true" />
                            <span>Khóa</span>
                          </>
                        ) : (
                          <>
                            <Unlock className="w-3.5 h-3.5 text-[#0F7B4F]" strokeWidth={1.6} aria-hidden="true" />
                            <span>Mở</span>
                          </>
                        )}
                      </button>
                    )}
                    <button
                      type="button"
                      disabled={isSelf}
                      title={isSelf ? "Không thể tự xóa tài khoản đang đăng nhập" : "Xóa tài khoản"}
                      onClick={() => setDeleteTarget(u)}
                      className="min-h-[34px] px-2 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] hover:bg-[#FEF2F2] hover:border-[#FECACA] disabled:opacity-40 text-[#6E7B73] hover:text-[#C0362C] inline-flex items-center justify-center cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" strokeWidth={1.6} aria-hidden="true" />
                    </button>
                  </div>
                </div>

                {resetUserId === u.id && (
                  <form
                    onSubmit={(e) => {
                      e.preventDefault();
                      const pwdErr = validateNewPassword(resetPassword, {
                        identifier: u.identifier,
                        fieldLabel: "Mật khẩu mới",
                      });
                      if (pwdErr) {
                        onActionError(pwdErr);
                        return;
                      }
                      resetPwdMutation.mutate({ userId: u.id, newPassword: resetPassword });
                    }}
                    className="pt-2.5 border-t border-[#E3E7E4] space-y-2"
                  >
                    <div className="flex flex-col sm:flex-row items-stretch sm:items-center gap-2">
                      <input
                        type="text"
                        value={resetPassword}
                        onChange={(e) => setResetPassword(e.target.value)}
                        placeholder={PASSWORD_POLICY_HINT}
                        className="flex-1 min-h-[38px] px-3 rounded-[8px] border border-[#E3E7E4] text-sm"
                      />
                      <button
                        type="submit"
                        disabled={
                          resetPwdMutation.isPending ||
                          Boolean(validateNewPassword(resetPassword, { identifier: u.identifier }))
                        }
                        className="min-h-[38px] px-4 rounded-[8px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-50 text-[#FFFFFF] text-xs font-semibold cursor-pointer"
                      >
                        Lưu mật khẩu
                      </button>
                    </div>
                    {resetPassword.length > 0 && (() => {
                      const inlineErr = validateNewPassword(resetPassword, {
                        identifier: u.identifier,
                        fieldLabel: "Mật khẩu mới",
                      });
                      return inlineErr ? (
                        <p className="text-xs text-[#C0362C]">{inlineErr}</p>
                      ) : null;
                    })()}
                  </form>
                )}
              </div>
            );
          })}
        </div>
      )}

      {/* Create User Modal */}
      {createOpen && (
        <div
          className="fixed inset-0 z-50 bg-[#111C16]/45 backdrop-blur-[2px] flex items-center justify-center p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget) setCreateOpen(false);
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Tạo tài khoản mới"
            className="w-full max-w-[480px] bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] shadow-[0_20px_48px_rgba(17,28,22,0.18)] overflow-hidden"
          >
            <div className="px-5 py-4 border-b border-[#E3E7E4] flex items-center justify-between">
              <h3 className="text-base font-semibold text-[#111C16]">Tạo tài khoản mới</h3>
              <button
                type="button"
                onClick={() => setCreateOpen(false)}
                aria-label="Đóng tạo tài khoản"
                className="w-8 h-8 rounded-[8px] inline-flex items-center justify-center text-[#526058] hover:bg-[#F1F3F1] cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleCreateSubmit} className="p-5 space-y-3.5">
              <div className="space-y-1">
                <label htmlFor="create-user-name" className="block text-xs font-semibold text-[#111C16]">
                  Họ và tên
                </label>
                <input
                  id="create-user-name"
                  type="text"
                  required
                  value={newFullName}
                  onChange={(e) => setNewFullName(e.target.value)}
                  placeholder="Nguyễn Thị Hoa"
                  className="w-full min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] text-sm"
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="create-user-email" className="block text-xs font-semibold text-[#111C16]">
                  Email đăng nhập
                </label>
                <input
                  id="create-user-email"
                  type="text"
                  required
                  value={newIdentifier}
                  onChange={(e) => setNewIdentifier(e.target.value)}
                  placeholder="khachhang@example.com"
                  className="w-full min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] text-sm"
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="create-user-pwd" className="block text-xs font-semibold text-[#111C16]">
                  Mật khẩu
                </label>
                <input
                  id="create-user-pwd"
                  type="password"
                  required
                  minLength={8}
                  value={newPassword}
                  onChange={(e) => setNewPassword(e.target.value)}
                  placeholder={PASSWORD_POLICY_HINT}
                  className="w-full min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] text-sm"
                />
                {newPassword.length > 0 && (
                  <PasswordStrengthChecklist
                    password={newPassword}
                    identifier={newIdentifier}
                    compact
                  />
                )}
              </div>
              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1">
                  <label htmlFor="create-user-role" className="block text-xs font-semibold text-[#111C16]">
                    Vai trò
                  </label>
                  <select
                    id="create-user-role"
                    value={newRole}
                    onChange={(e) => setNewRole(e.target.value as "owner" | "staff" | "admin")}
                    className="w-full min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm"
                  >
                    <option value="owner">Chủ cửa hàng</option>
                    <option value="staff">Nhân viên</option>
                    <option value="admin">Quản trị viên</option>
                  </select>
                </div>

                {newRole === "owner" && (
                  <div className="space-y-1">
                    <label htmlFor="create-user-plan" className="block text-xs font-semibold text-[#111C16]">
                      Gói khởi tạo
                    </label>
                    <select
                      id="create-user-plan"
                      value={newPlanCode}
                      onChange={(e) =>
                        setNewPlanCode(
                          e.target.value as "trial" | "starter_monthly" | "starter_yearly" | "vip"
                        )
                      }
                      className="w-full min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm"
                    >
                      <option value="trial">Dùng thử 14 ngày</option>
                      <option value="starter_monthly">Gói Tháng (30 ngày)</option>
                      <option value="starter_yearly">Gói Năm (365 ngày)</option>
                      <option value="vip">Gói VIP (Vĩnh viễn)</option>
                    </select>
                  </div>
                )}

                {newRole === "staff" && (
                  <div className="space-y-1">
                    <label htmlFor="create-user-store" className="block text-xs font-semibold text-[#111C16]">
                      Cửa hàng gắn kèm
                    </label>
                    <select
                      id="create-user-store"
                      value={newStoreId}
                      onChange={(e) => setNewStoreId(e.target.value)}
                      className="w-full min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm"
                    >
                      {stores.map((st) => (
                        <option key={st.store_id} value={st.store_id}>
                          #{st.store_id} · {st.store_name}
                        </option>
                      ))}
                    </select>
                  </div>
                )}
              </div>

              {newRole === "owner" && (
                <>
                  <div className="space-y-1">
                    <label htmlFor="create-store-name" className="block text-xs font-semibold text-[#111C16]">
                      Tên cửa hàng (tùy chọn)
                    </label>
                    <input
                      id="create-store-name"
                      type="text"
                      value={newStoreName}
                      onChange={(e) => setNewStoreName(e.target.value)}
                      placeholder="Để trống sẽ đặt mặc định 'Cửa hàng của bạn'"
                      className="w-full min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] text-sm"
                    />
                  </div>
                  <div className="space-y-1">
                    <label htmlFor="create-admin-note" className="block text-xs font-semibold text-[#111C16]">
                      Ghi chú quản trị (tùy chọn)
                    </label>
                    <input
                      id="create-admin-note"
                      type="text"
                      value={newAdminNote}
                      onChange={(e) => setNewAdminNote(e.target.value)}
                      placeholder="Ví dụ: Cấp VIP cho đối tác"
                      className="w-full min-h-[38px] px-3 rounded-[9px] border border-[#E3E7E4] text-sm"
                    />
                  </div>
                </>
              )}

              <div className="pt-2 flex items-center justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setCreateOpen(false)}
                  className="min-h-[40px] px-4 rounded-[9px] border border-[#E3E7E4] text-sm text-[#526058] cursor-pointer"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={createMutation.isPending}
                  className="min-h-[40px] px-5 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-sm font-semibold cursor-pointer"
                >
                  {createMutation.isPending ? "Đang tạo..." : "Tạo ngay"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Edit User Modal */}
      {editUser && (
        <div
          className="fixed inset-0 z-50 bg-[#111C16]/45 backdrop-blur-[2px] flex items-center justify-center p-4"
          onClick={(e) => {
            if (e.target === e.currentTarget) setEditUser(null);
          }}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="Chỉnh sửa tài khoản"
            className="w-full max-w-[440px] bg-[#FFFFFF] border border-[#E3E7E4] rounded-[16px] shadow-[0_20px_48px_rgba(17,28,22,0.18)] overflow-hidden"
          >
            <div className="px-5 py-4 border-b border-[#E3E7E4] flex items-center justify-between">
              <h3 className="text-base font-semibold text-[#111C16]">Chỉnh sửa tài khoản #{editUser.id}</h3>
              <button
                type="button"
                onClick={() => setEditUser(null)}
                aria-label="Đóng chỉnh sửa tài khoản"
                className="w-8 h-8 rounded-[8px] inline-flex items-center justify-center text-[#526058] hover:bg-[#F1F3F1] cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <form onSubmit={handleEditSubmit} className="p-5 space-y-3.5">
              <div className="space-y-1">
                <label htmlFor="edit-user-name" className="block text-xs font-semibold text-[#111C16]">
                  Họ và tên
                </label>
                <input
                  id="edit-user-name"
                  type="text"
                  required
                  value={editFullName}
                  onChange={(e) => setEditFullName(e.target.value)}
                  className="w-full min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] text-sm"
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="edit-user-email" className="block text-xs font-semibold text-[#111C16]">
                  Email / SĐT đăng nhập
                </label>
                <input
                  id="edit-user-email"
                  type="text"
                  required
                  value={editIdentifier}
                  onChange={(e) => setEditIdentifier(e.target.value)}
                  className="w-full min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] text-sm"
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="edit-user-role" className="block text-xs font-semibold text-[#111C16]">
                  Vai trò
                </label>
                <select
                  id="edit-user-role"
                  value={editRole}
                  disabled={currentAdminUserId !== null && editUser.id === currentAdminUserId}
                  onChange={(e) => setEditRole(e.target.value as "owner" | "staff" | "admin")}
                  className="w-full min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] disabled:bg-[#F6F7F6] text-sm"
                >
                  <option value="owner">Chủ cửa hàng</option>
                  <option value="staff">Nhân viên</option>
                  <option value="admin">Quản trị viên</option>
                </select>
              </div>
              {editRole === "staff" && (
                <div className="space-y-1">
                  <label htmlFor="edit-user-store" className="block text-xs font-semibold text-[#111C16]">
                    Cửa hàng gắn kèm
                  </label>
                  <select
                    id="edit-user-store"
                    value={editStoreId}
                    onChange={(e) => setEditStoreId(e.target.value)}
                    className="w-full min-h-[40px] px-3 rounded-[9px] border border-[#E3E7E4] bg-[#FFFFFF] text-sm"
                  >
                    {stores.map((st) => (
                      <option key={st.store_id} value={st.store_id}>
                        #{st.store_id} · {st.store_name}
                      </option>
                    ))}
                  </select>
                </div>
              )}
              <div className="pt-2 flex items-center justify-end gap-2">
                <button
                  type="button"
                  onClick={() => setEditUser(null)}
                  className="min-h-[40px] px-4 rounded-[9px] border border-[#E3E7E4] text-sm text-[#526058] cursor-pointer"
                >
                  Hủy
                </button>
                <button
                  type="submit"
                  disabled={updateMutation.isPending}
                  className="min-h-[40px] px-5 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-sm font-semibold cursor-pointer"
                >
                  {updateMutation.isPending ? "Đang lưu..." : "Lưu thay đổi"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Confirm Revoke User Sessions */}
      <ConfirmModal
        open={revokeTarget !== null}
        tone="warning"
        title="Thu hồi toàn bộ phiên đăng nhập?"
        description={
          revokeTarget && currentAdminUserId !== null && revokeTarget.id === currentAdminUserId
            ? "Tất cả phiên đăng nhập đang mở của tài khoản này sẽ bị vô hiệu hóa ngay lập tức (bao gồm phiên bạn đang đăng nhập)."
            : "Tất cả thiết bị đang đăng nhập bằng tài khoản này sẽ bị đăng xuất ngay lập tức và cần đăng nhập lại."
        }
        details={
          revokeTarget
            ? [
                { label: "Tài khoản", value: `${revokeTarget.full_name} (${revokeTarget.identifier})` },
                { label: "Vai trò", value: formatRoleLabel(revokeTarget.role) },
                {
                  label: "Phiên đang mở",
                  value: `${revokeTarget.active_sessions_count ?? 0} phiên`,
                },
              ]
            : undefined
        }
        confirmLabel="Thu hồi phiên"
        loadingLabel="Đang thu hồi..."
        loading={revokeSessionsMutation.isPending}
        onConfirm={() => {
          if (!revokeTarget) return;
          revokeSessionsMutation.mutate({ userId: revokeTarget.id });
        }}
        onCancel={() => {
          if (!revokeSessionsMutation.isPending) setRevokeTarget(null);
        }}
      />

      {/* Confirm Delete User */}
      <ConfirmModal
        open={deleteTarget !== null}
        tone="danger"
        title="Xóa vĩnh viễn tài khoản?"
        description={
          deleteTarget?.role === "owner" && deleteTarget.store_id
            ? "Tài khoản này là Chủ cửa hàng. Xóa tài khoản sẽ đồng thời xóa toàn bộ dữ liệu cửa hàng gắn kèm."
            : "Tài khoản này sẽ bị xóa vĩnh viễn và không thể khôi phục."
        }
        details={
          deleteTarget
            ? [
                { label: "Tài khoản", value: `${deleteTarget.full_name} (${deleteTarget.identifier})` },
                { label: "Vai trò", value: formatRoleLabel(deleteTarget.role) },
                ...(deleteTarget.store_name
                  ? [{ label: "Cửa hàng", value: deleteTarget.store_name }]
                  : []),
              ]
            : undefined
        }
        confirmLabel="Xác nhận xóa"
        loadingLabel="Đang xóa..."
        loading={deleteMutation.isPending}
        onConfirm={() => {
          if (!deleteTarget) return;
          deleteMutation.mutate({
            userId: deleteTarget.id,
            cascadeStore: deleteTarget.role === "owner" && Boolean(deleteTarget.store_id),
          });
        }}
        onCancel={() => {
          if (!deleteMutation.isPending) setDeleteTarget(null);
        }}
      />
    </section>
  );
}
