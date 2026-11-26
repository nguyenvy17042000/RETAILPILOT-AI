"""Headless Streamlit AppTest smoke test strictly verifying all 4 screens."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from streamlit.testing.v1 import AppTest

from src.cleaner import ingest_files
from src.config import DEFAULT_CUSTOMER_INPUT_XLSX
from src.planning_inputs import read_planning_file, reconcile_planning_inputs

APP_PATH = Path(__file__).resolve().parent.parent / "app.py"


def test_streamlit_starts_blank_without_preloaded_data():
    at = AppTest.from_file(str(APP_PATH), default_timeout=60)
    at.run()
    assert not at.exception, f"Blank startup exception: {at.exception}"
    assert len(at.button_group) == 0, "Expected blank onboarding state without 4-screen nav"


def test_partial_month_with_valid_cost_explains_planning_block():
    at = AppTest.from_file(str(APP_PATH), default_timeout=60)
    csv = (
        "Mã hóa đơn,Thời gian,Mã hàng,Tên hàng,ĐVT,Số lượng,Đơn giá,Thành tiền,Giá vốn\n"
        "HD1,2026-11-05,A,Hàng A,Cái,5,200,1000,100\n"
        "HD2,2026-11-10,B,Hàng B,Cái,4,150,600,90\n"
    )
    at.session_state["rp_uploaded_file"] = ("partial.csv", csv.encode("utf-8-sig"))
    at.run()
    for target in ("3. Kế hoạch Nhập hàng", "4. Mô phỏng Kịch bản"):
        at.button_group[0].set_value(target).run()
        assert not at.exception
        assert any("Chưa đủ lịch sử" in node.value for node in at.warning)


def test_short_history_only_offers_available_planning_scopes():
    at = AppTest.from_file(str(APP_PATH), default_timeout=60)
    csv = (
        "Mã hóa đơn,Thời gian,Mã hàng,Tên hàng,ĐVT,Số lượng,Đơn giá,Thành tiền,Giá vốn\n"
        "HD1,2026-09-29,A,Hàng A,Cái,5,200,1000,100\n"
        "HD2,2026-10-31,A,Hàng A,Cái,4,200,800,100\n"
    )
    at.session_state["rp_uploaded_file"] = ("short.csv", csv.encode("utf-8-sig"))
    at.run()
    assert not at.exception
    scope = next(node for node in at.sidebar.radio if node.label == "Phạm vi lập kế hoạch")
    assert scope.options == ["Top 1 mã bán chạy chủ lực"]


def test_wrong_branch_upload_blocks_even_an_existing_approved_plan():
    sales = ("sales.csv", (
        "Mã hóa đơn,Thời gian,Mã hàng,Tên hàng,ĐVT,Số lượng,Đơn giá,Thành tiền,Giá vốn,Chi nhánh\n"
        "HD1,2026-09-29,A,Hàng A,Cái,5,200,1000,100,Hồ Chí Minh\n"
        "HD2,2026-10-31,A,Hàng A,Cái,4,200,800,100,Hồ Chí Minh\n"
    ).encode("utf-8-sig"))
    stock = read_planning_file(("stock.csv", (
        "Mã hàng,ĐVT,Tồn kho,Ngày chốt tồn,Chi nhánh\nA,Cái,1,2026-11-01,Hồ Chí Minh\n"
    ).encode("utf-8-sig")), "stock")
    terms = read_planning_file(("terms.csv", (
        "Mã hàng,ĐVT,Giá nhập hiện tại,Số ĐVT mỗi kiện,SL đặt tối thiểu\nA,Cái,100,1,1\n"
    ).encode("utf-8-sig")), "terms")
    dataset = ingest_files(sales)
    report = reconcile_planning_inputs(dataset, stock, terms)
    assert report.ready_skus == {"A"}

    at = AppTest.from_file(str(APP_PATH), default_timeout=60)
    at.session_state["rp_uploaded_file"] = sales
    at.session_state["rp_input_applied"] = {
        "sales": sales, "sales_rows": 2, "sales_total": 1800, "data_sha256": dataset.data_sha256,
        "stock": stock, "terms": terms, "report": report, "actual_stock": True, "source_context": ("", None),
    }
    at.run()
    at.button_group[0].set_value("3. Kế hoạch Nhập hàng").run()
    purchase_terms_label = "Đã xác nhận giá nhập, MOQ & điều kiện nhà cung cấp"
    approval_label = "Phê duyệt phát hành đơn đề xuất nhập hàng này"
    next(node for node in at.checkbox if node.label == purchase_terms_label).check().run()
    next(node for node in at.checkbox if node.label == approval_label).check().run()
    assert any("ĐÃ PHÊ DUYỆT" in node.value for node in at.markdown)

    wrong_stock = "Mã hàng,Tồn kho,Chi nhánh\nA,50,Hà Nội\n".encode("utf-8-sig")
    at.file_uploader(key="inv_upload_tab3").upload("wrong.csv", wrong_stock, "text/csv").run()
    assert not at.exception
    assert any("Hà Nội" in node.value and "Hồ Chí Minh" in node.value for node in at.error)
    assert at.session_state["rp_stock_map"] == {"A": 1.0}
    assert next(node for node in at.checkbox if node.label == approval_label).disabled
    assert any("BẢN MÔ PHỎNG" in node.value for node in at.markdown)

    at.file_uploader(key="inv_upload_tab3").clear().run()
    assert not at.error
    next(node for node in at.checkbox if node.label == purchase_terms_label).check().run()
    assert not next(node for node in at.checkbox if node.label == approval_label).disabled


def test_upload_form_applies_declared_sales_coverage_to_forecast():
    at = AppTest.from_file(str(APP_PATH), default_timeout=60).run()
    sales = (
        "Mã hóa đơn,Thời gian,Mã hàng,Tên hàng,ĐVT,Số lượng,Đơn giá,Thành tiền,Giá vốn\n"
        "HD1,2026-10-31,A,Hàng A,Cái,5,100,500,60\n"
        "HD2,2026-11-25,A,Hàng A,Cái,1,100,100,60\n"
    ).encode("utf-8-sig")
    at.file_uploader[0].upload("sales.csv", sales, "text/csv")
    next(node for node in at.date_input if node.label == "Dữ liệu bán hàng đến ngày").set_value(date(2026, 11, 30))
    next(node for node in at.button if node.label == "Kiểm tra dữ liệu").click().run()
    at.button(key="rp_apply_input_bundle").click().run()
    assert at.session_state["rp_sales_coverage_end"] == "2026-11-30"
    at.button_group[0].set_value("2. Dự báo Nhu cầu AI").run()
    assert not at.exception
    assert any("Tháng 12/2026" in node.value for node in at.markdown)


def test_streamlit_all_four_screens_render_without_error():
    at = AppTest.from_file(str(APP_PATH), default_timeout=60)
    at.session_state["rp_uploaded_file"] = (
        DEFAULT_CUSTOMER_INPUT_XLSX.name,
        DEFAULT_CUSTOMER_INPUT_XLSX.read_bytes(),
    )
    at.run()
    assert not at.exception, f"Screen 1 exception: {at.exception}"
    assert len(at.button_group) >= 1, "Navigation segmented_control not found"

    for target in (
        "2. Dự báo Nhu cầu AI",
        "3. Kế hoạch Nhập hàng",
        "4. Mô phỏng Kịch bản",
        "5. Cố vấn AI Copilot",
    ):
        at.button_group[0].set_value(target)
        at.run()
        assert not at.exception, f"Exception on {target}: {at.exception}"

    # Verify clicking a 1-click Copilot simulation question on Screen 5 runs OR-Tools cleanly
    at.button(key="btn_copilot_q_0").click().run()
    assert not at.exception, f"Copilot preset question exception: {at.exception}"

    at.sidebar.button(key="btn_retrain_ai").click().run()
    assert not at.exception, f"Retrain exception: {at.exception}"
    assert len(at.button_group) >= 1

    at.sidebar.button(key="btn_clear_dataset").click().run()
    assert not at.exception, f"Reset dataset exception: {at.exception}"
    assert len(at.button_group) == 0, "Expected reset to return to blank onboarding state"
