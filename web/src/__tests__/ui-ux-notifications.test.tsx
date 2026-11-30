import "@testing-library/jest-dom/vitest";
import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AlertBanner } from "../components/AlertBanner";
import { ConfirmModal } from "../components/ConfirmModal";
import { NotificationProvider, useNotify } from "../lib/notifications";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function NotifyDemoHarness() {
  const notify = useNotify();
  return (
    <div>
      <button
        type="button"
        onClick={() =>
          notify.success("Đã lưu đơn nhập", "Phiếu đã sẵn sàng để gửi nhà cung cấp.", {
            dedupeKey: "save-order",
            action: { label: "Xem đơn nhập", to: "/app/orders" },
          })
        }
      >
        Trigger Success
      </button>
      <button
        type="button"
        onClick={() =>
          notify.error("Mất kết nối KiotViet", "Vui lòng kiểm tra lại mạng và thử lại.", {
            dedupeKey: "sync-err",
          })
        }
      >
        Trigger Error
      </button>
    </div>
  );
}

describe("Shared UI/UX Primitives: NotificationProvider, AlertBanner & ConfirmModal", () => {
  it("NotificationProvider stacks floating notifications, deduplicates by key, dismisses, and navigates via action link", async () => {
    const user = userEvent.setup();
    render(
      <MemoryRouter initialEntries={["/app"]}>
        <NotificationProvider>
          <Routes>
            <Route path="/app" element={<NotifyDemoHarness />} />
            <Route path="/app/orders" element={<div>Trang đơn nhập đích</div>} />
          </Routes>
        </NotificationProvider>
      </MemoryRouter>
    );

    await user.click(screen.getByRole("button", { name: "Trigger Success" }));
    await user.click(screen.getByRole("button", { name: "Trigger Success" }));

    // Deduplicated to a single status toast
    expect(screen.getAllByRole("status")).toHaveLength(1);
    expect(screen.getByText("Đã lưu đơn nhập")).toBeInTheDocument();

    // Error toast uses assertive alert role
    await user.click(screen.getByRole("button", { name: "Trigger Error" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Mất kết nối KiotViet");

    // Clicking action link navigates cleanly and dismisses the success toast
    await user.click(screen.getByRole("link", { name: /Xem đơn nhập/i }));
    expect(screen.getByText("Trang đơn nhập đích")).toBeInTheDocument();
    expect(screen.queryByText("Đã lưu đơn nhập")).not.toBeInTheDocument();

    // Dismiss error toast manually
    await user.click(screen.getByRole("button", { name: "Đóng thông báo" }));
    expect(screen.queryByText("Mất kết nối KiotViet")).not.toBeInTheDocument();
  });

  it("AlertBanner renders semantic roles and supports closable dismissal", async () => {
    const onClose = vi.fn();
    const user = userEvent.setup();
    render(
      <div className="space-y-2">
        <AlertBanner
          tone="warning"
          title="Dữ liệu ngắn ngày"
          description="Cửa hàng mới có 2 tuần hóa đơn."
        />
        <AlertBanner
          tone="error"
          title="Không tải được dữ liệu"
          closable
          onClose={onClose}
        />
      </div>
    );

    expect(screen.getByRole("note")).toHaveTextContent("Dữ liệu ngắn ngày");
    expect(screen.getByRole("alert")).toHaveTextContent("Không tải được dữ liệu");

    await user.click(screen.getByRole("button", { name: "Đóng cảnh báo" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("ConfirmModal renders details, closes on Escape when idle, and blocks Escape while loading", async () => {
    const onConfirm = vi.fn();

    function ModalHarness({ loading }: { loading: boolean }) {
      const [open, setOpen] = useState(true);
      return (
        <ConfirmModal
          open={open}
          tone="primary"
          title="Đẩy Phiếu tạm lên KiotViet?"
          description="Kiểm tra nhanh trước khi gửi."
          details={[
            { label: "Nhà cung cấp", value: "NPP Vinamilk" },
            { label: "Tổng tiền dự chi", value: "2.400.000đ" },
          ]}
          note="Chưa cộng tồn kho cho tới khi bấm Hoàn thành trên KiotViet."
          confirmLabel="Xác nhận đẩy Phiếu tạm"
          loading={loading}
          loadingLabel="Đang đẩy phiếu tạm..."
          onConfirm={onConfirm}
          onCancel={() => setOpen(false)}
        />
      );
    }

    const user = userEvent.setup();
    const { rerender } = render(<ModalHarness loading={true} />);

    const dialog = screen.getByRole("dialog", { name: "Đẩy Phiếu tạm lên KiotViet?" });
    expect(within(dialog).getByText("NPP Vinamilk")).toBeInTheDocument();
    expect(within(dialog).getByText("2.400.000đ")).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Đang đẩy phiếu tạm..." })).toBeDisabled();

    // Escape should NOT close while loading
    await user.keyboard("{Escape}");
    expect(screen.getByRole("dialog")).toBeInTheDocument();

    // Once idle, confirm works and Escape closes
    rerender(<ModalHarness loading={false} />);
    await user.click(screen.getByRole("button", { name: "Xác nhận đẩy Phiếu tạm" }));
    expect(onConfirm).toHaveBeenCalledTimes(1);

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
