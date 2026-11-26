import pytest

from src.cleaner import ingest_files
from src.planning_inputs import reconcile_planning_inputs, read_planning_file


def csv_file(name, text):
    return name + ".csv", text.encode("utf-8")


def invoices(branch="Kho A"):
    return ingest_files([csv_file("sales", (
        "Mã hóa đơn,Thời gian,Mã hàng,Tên hàng,ĐVT,Số lượng,Đơn giá,Thành tiền,Chi nhánh\n"
        f"HD01,10/11/2026,0007,Vòi,Cái,2,50000,100000,{branch}\n"
        f"HD02,10/11/2026,0008,Kệ,Bộ,1,150000,150000,{branch}\n"
        f"HD03,10/11/2026,,Hàng chưa có mã,Cái,1,20000,20000,{branch}\n"
    ))])


def test_reconcile_distinguishes_zero_stock_and_missing_and_shows_source_row():
    stock = read_planning_file(csv_file("stock", (
        "Mã hàng,ĐVT,Tồn kho,Ngày chốt tồn,Chi nhánh\n"
        "0007,Cái,0,11/11/2026,Kho A\n"
        "0008,Bộ,,11/11/2026,Kho A\n"
    )), "stock")
    terms = read_planning_file(csv_file("terms", (
        "Mã hàng,ĐVT,Giá nhập hiện tại,Số ĐVT mỗi kiện,SL đặt tối thiểu\n"
        "0007,Cái,30000,4,8\n"
        "0008,Bộ,60000,2,3\n"
    )), "terms")
    report = reconcile_planning_inputs(invoices(), stock, terms)
    assert report.stock_values == {"0007": 0}
    assert report.ready_skus == {"0007"}
    assert report.unlinked_sale_rows == 1
    assert report.branch == "Kho A" and report.stock_date == "2026-11-11"
    assert {(issue["Dòng"], issue["Mã hàng"]) for issue in report.issues} >= {(3, "0008")}


@pytest.mark.parametrize(
    "stock_row",
    ["0007,Thùng,3,11/11/2026,Kho A", "0007,Cái,3,09/11/2026,Kho A", "0007,Cái,3,11/11/2026,Kho B"],
)
def test_incompatible_inventory_is_not_applied(stock_row):
    stock = read_planning_file(csv_file("stock", (
        "Mã hàng,ĐVT,Tồn kho,Ngày chốt tồn,Chi nhánh\n" + stock_row + "\n"
    )), "stock")
    report = reconcile_planning_inputs(invoices(), stock, None)
    assert report.stock_values == {}
    assert report.issues
