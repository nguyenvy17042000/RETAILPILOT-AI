import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, Cloud, Play, RefreshCw, ShieldCheck } from "lucide-react";
import { useState } from "react";

import { ApiError } from "../../lib/api";
import { useNotify } from "../../lib/notifications";
import { adminFetch } from "./adminApi";
import {
  formatAuditActionLabel,
  formatDateTimeVn,
  type AdminAuditLogsResponse,
  type CloudflareHealthOut,
} from "./types";

export interface AdminOpsAndAuditTabProps {
  adminKey: string;
  onActionError: (msg: string | null) => void;
}

export function AdminOpsAndAuditTab({ adminKey, onActionError }: AdminOpsAndAuditTabProps) {
  const notify = useNotify();
  const queryClient = useQueryClient();

  const [actionFilter, setActionFilter] = useState("all");
  const [forcePosSync, setForcePosSync] = useState(true);
  const [edgeHealth, setEdgeHealth] = useState<CloudflareHealthOut | null>(null);
  const [posRunResult, setPosRunResult] = useState<Record<string, unknown> | null>(null);

  const auditQuery = useQuery<AdminAuditLogsResponse, ApiError>({
    queryKey: ["admin-audit-logs", adminKey, actionFilter],
    queryFn: () =>
      adminFetch<AdminAuditLogsResponse>(
        `/api/v1/admin/audit-logs?limit=100&action=${encodeURIComponent(actionFilter)}`,
        adminKey
      ),
  });

  const edgeMutation = useMutation<CloudflareHealthOut, ApiError>({
    mutationFn: () => adminFetch<CloudflareHealthOut>("/api/v1/admin/cloudflare/health", adminKey),
    onSuccess: (res) => {
      onActionError(null);
      setEdgeHealth(res);
      if (res.ok) {
        notify.success("Hạ tầng đám mây (Cloudflare) đang hoạt động bình thường.");
      } else {
        notify.info(res.message || "Hạ tầng đám mây chưa cấu hình hoặc chưa phản hồi.");
      }
    },
    onError: (err) => {
      const msg = err.detail || "Không kiểm tra được hạ tầng đám mây.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  const posRunMutation = useMutation<Record<string, unknown>, ApiError, boolean>({
    mutationFn: (forceAll) =>
      adminFetch<Record<string, unknown>>(
        `/api/v1/admin/pos-sync/run-scheduled?force_all_enabled=${forceAll ? "true" : "false"}`,
        adminKey,
        "POST"
      ),
    onSuccess: (res) => {
      onActionError(null);
      setPosRunResult(res);
      notify.success("Đã chạy tiến trình đồng bộ KiotViet toàn hệ thống.");
      void queryClient.invalidateQueries({ queryKey: ["admin-audit-logs"] });
    },
    onError: (err) => {
      const msg = err.detail || "Không kích hoạt được đồng bộ KiotViet.";
      onActionError(msg);
      notify.error(msg);
    },
  });

  return (
    <div className="space-y-6">
      {/* Live Operational Controls */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-4">
          <div className="flex items-start gap-3">
            <span className="w-9 h-9 rounded-[9px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
              <Cloud className="w-4.5 h-4.5" strokeWidth={1.7} aria-hidden="true" />
            </span>
            <div className="space-y-0.5">
              <h2 className="text-sm sm:text-base font-semibold text-[#111C16]">
                Kiểm tra hạ tầng đám mây (Cloudflare)
              </h2>
              <p className="text-xs text-[#526058]">
                Kiểm tra kết nối trực tiếp tới dịch vụ lưu trữ tệp, bộ nhớ đệm và Trợ lý AI.
              </p>
            </div>
          </div>

          <button
            type="button"
            disabled={edgeMutation.isPending}
            onClick={() => edgeMutation.mutate()}
            className="min-h-[38px] px-4 rounded-[9px] border border-[#C6DFD2] bg-[#EBF4EF] hover:bg-[#DCEEE4] disabled:opacity-60 text-[#0F7B4F] text-xs sm:text-sm font-semibold inline-flex items-center gap-2 cursor-pointer"
          >
            <Activity className="w-4 h-4" strokeWidth={1.7} aria-hidden="true" />
            <span>{edgeMutation.isPending ? "Đang kiểm tra..." : "Kiểm tra kết nối"}</span>
          </button>

          {edgeHealth && (
            <div
              className={`rounded-[9px] border px-3.5 py-2.5 text-xs space-y-1 ${
                edgeHealth.ok
                  ? "bg-[#EBF4EF] border-[#C6DFD2] text-[#0F7B4F]"
                  : "bg-[#FFFBF2] border-[#EFE0C4] text-[#9A4A0B]"
              }`}
            >
              <p className="font-semibold">
                {edgeHealth.ok
                  ? `Kết nối thành công${edgeHealth.edge_url ? ` (${edgeHealth.edge_url})` : ""}`
                  : edgeHealth.message || "Chưa kết nối hạ tầng đám mây"}
              </p>
              {edgeHealth.services && Object.keys(edgeHealth.services).length > 0 && (
                <p className="font-mono text-[11px] opacity-90">
                  {JSON.stringify(edgeHealth.services)}
                </p>
              )}
            </div>
          )}
        </section>

        <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] p-5 space-y-4">
          <div className="flex items-start gap-3">
            <span className="w-9 h-9 rounded-[9px] bg-[#EBF4EF] text-[#0F7B4F] inline-flex items-center justify-center shrink-0">
              <Play className="w-4.5 h-4.5" strokeWidth={1.7} aria-hidden="true" />
            </span>
            <div className="space-y-0.5">
              <h2 className="text-sm sm:text-base font-semibold text-[#111C16]">
                Đồng bộ KiotViet toàn hệ thống
              </h2>
              <p className="text-xs text-[#526058]">
                Kích hoạt thủ công tác vụ đồng bộ dữ liệu KiotViet cho các cửa hàng đang bật tự động.
              </p>
            </div>
          </div>

          <label className="inline-flex items-center gap-2 text-xs text-[#526058] cursor-pointer">
            <input
              type="checkbox"
              checked={forcePosSync}
              onChange={(e) => setForcePosSync(e.target.checked)}
              className="w-4 h-4 accent-[#0F7B4F]"
            />
            <span>Chạy ngay cho tất cả cửa hàng đang bật tự động (bỏ qua kiểm tra khung giờ)</span>
          </label>

          <div>
            <button
              type="button"
              disabled={posRunMutation.isPending}
              onClick={() => posRunMutation.mutate(forcePosSync)}
              className="min-h-[38px] px-4 rounded-[9px] bg-[#0F7B4F] hover:bg-[#0B613E] disabled:opacity-60 text-[#FFFFFF] text-xs sm:text-sm font-semibold inline-flex items-center gap-2 cursor-pointer"
            >
              <RefreshCw
                className={`w-4 h-4 ${posRunMutation.isPending ? "animate-spin" : ""}`}
                strokeWidth={1.7}
                aria-hidden="true"
              />
              <span>{posRunMutation.isPending ? "Đang đồng bộ..." : "Chạy đồng bộ KiotViet ngay"}</span>
            </button>
          </div>

          {posRunResult && (
            <div className="rounded-[9px] border border-[#E3E7E4] bg-[#F6F7F6] px-3.5 py-2.5 text-xs text-[#111C16] font-mono">
              {JSON.stringify(posRunResult)}
            </div>
          )}
        </section>
      </div>

      {/* Immutable Admin Audit Log */}
      <section className="bg-[#FFFFFF] border border-[#E3E7E4] rounded-[12px] overflow-hidden">
        <div className="px-5 sm:px-6 py-4 border-b border-[#E3E7E4] flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <ShieldCheck className="w-4.5 h-4.5 text-[#0F7B4F]" strokeWidth={1.7} aria-hidden="true" />
            <div>
              <h2 className="text-base font-semibold text-[#111C16]">Nhật ký thao tác quản trị</h2>
              <p className="text-xs text-[#526058]">
                Ghi nhận tự động mọi thao tác cấp VIP, kích hoạt/thu hồi gói, khóa/xóa tài khoản.
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <select
              aria-label="Lọc loại hành động quản trị"
              value={actionFilter}
              onChange={(e) => setActionFilter(e.target.value)}
              className="min-h-[34px] px-2.5 rounded-[8px] border border-[#E3E7E4] bg-[#FFFFFF] text-xs"
            >
              <option value="all">Tất cả hành động</option>
              <option value="subscription.vip_grant">Cấp VIP</option>
              <option value="subscription.activate">Kích hoạt / Gia hạn gói</option>
              <option value="subscription.upgrade_rejected">Từ chối yêu cầu nâng cấp</option>
              <option value="subscription.revoke">Thu hồi / Hạ gói</option>
              <option value="subscription.quota_update">Đổi hạn mức AI</option>
              <option value="user.create">Tạo tài khoản</option>
              <option value="user.update">Sửa tài khoản</option>
              <option value="user.status_change">Khóa / Mở khóa TK</option>
              <option value="user.reset_password">Cấp lại mật khẩu</option>
              <option value="user.delete">Xóa tài khoản</option>
              <option value="store.delete">Xóa cửa hàng</option>
              <option value="vietqr.simulate">Mô phỏng VietQR</option>
              <option value="pos_sync.run_scheduled">Đồng bộ KiotViet</option>
            </select>
            <button
              type="button"
              onClick={() => void auditQuery.refetch()}
              className="min-h-[34px] px-3 rounded-[8px] border border-[#E3E7E4] hover:bg-[#F1F3F1] text-xs font-medium text-[#526058] inline-flex items-center gap-1.5 cursor-pointer"
            >
              <RefreshCw className="w-3.5 h-3.5" strokeWidth={1.6} aria-hidden="true" />
              <span>Làm mới</span>
            </button>
          </div>
        </div>

        {auditQuery.isLoading ? (
          <div className="p-6 text-sm text-[#526058]">Đang tải nhật ký quản trị...</div>
        ) : !auditQuery.data || auditQuery.data.logs.length === 0 ? (
          <div className="p-8 text-center text-sm text-[#526058]">
            Chưa có thao tác quản trị nào được ghi nhận.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs sm:text-sm border-collapse">
              <thead>
                <tr className="bg-[#F6F7F6] border-b border-[#E3E7E4] text-[#526058]">
                  <th className="py-3 px-4 font-semibold whitespace-nowrap">Thời gian</th>
                  <th className="py-3 px-4 font-semibold whitespace-nowrap">Người thực hiện</th>
                  <th className="py-3 px-4 font-semibold whitespace-nowrap">Hành động</th>
                  <th className="py-3 px-4 font-semibold">Đối tượng</th>
                  <th className="py-3 px-4 font-semibold">Chi tiết</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E3E7E4] text-[#111C16]">
                {auditQuery.data.logs.map((log) => (
                  <tr key={log.id} className="hover:bg-[#F6F7F6]/60">
                    <td className="py-3 px-4 whitespace-nowrap tnum text-[#526058]">
                      {formatDateTimeVn(log.created_at)}
                    </td>
                    <td className="py-3 px-4 whitespace-nowrap font-medium">
                      {log.actor_identifier}
                    </td>
                    <td className="py-3 px-4 whitespace-nowrap">
                      <span className="px-2 py-0.5 rounded-[6px] bg-[#F1F3F1] text-[#111C16] text-xs font-semibold">
                        {formatAuditActionLabel(log.action)}
                      </span>
                      <span className="block text-[11px] text-[#6E7B73] font-mono mt-0.5">
                        {log.action}
                      </span>
                    </td>
                    <td className="py-3 px-4 font-medium">{log.target_label}</td>
                    <td className="py-3 px-4 text-xs text-[#526058] font-mono max-w-[300px] truncate">
                      {Object.keys(log.details_json || {}).length > 0
                        ? JSON.stringify(log.details_json)
                        : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
