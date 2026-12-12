"""Calendar-aware Vietnamese retail seasonality advisory for Home (Forecast) and Orders pages.

Uses the current Vietnam local date (UTC+7) to detect upcoming retail peak events
(Tet Nguyen Dan, Tet Duong lich, Summer beverage surge, Back-to-school, Mid-Autumn,
or Weekend peak) and matches them against the store's actual catalog SKUs.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import unicodedata
from typing import Any

_VN_TZ = timezone(timedelta(hours=7))

# Lunar New Year (Mung 1 Tet Nguyen Dan) Gregorian dates for 2025-2030
_LUNAR_TET_DATES: dict[int, date] = {
    2025: date(2025, 1, 29),
    2026: date(2026, 2, 17),
    2027: date(2027, 2, 6),
    2028: date(2028, 1, 26),
    2029: date(2029, 2, 13),
    2030: date(2030, 2, 3),
}

_SEASON_PROFILES: dict[str, dict[str, Any]] = {
    "tet_peak": {
        "event_name": "Cao điểm cận Tết",
        "badge_label": "Gần Tết · Dự kiến tăng bán",
        "cta_label": "Nhập hàng mùa Tết →",
        "cta_url": "/app/orders?seasonal=tet_peak",
        "keywords": (
            "bia",
            "tiger",
            "heineken",
            "saigon",
            "nuoc ngot",
            "coca",
            "pepsi",
            "sting",
            "7up",
            "tra xanh",
            "dau an",
            "neptune",
            "simply",
            "gao",
            "st25",
            "duong",
            "sua",
            "vinamilk",
            "milo",
            "ca phe",
            "g7",
            "banh",
            "keo",
            "mut",
            "nuoc mam",
            "nam ngu",
            "mi ",
            "hao hao",
        ),
        "reason_template": (
            "Gần dịp Tết (hôm nay {today_vn}), nhóm hàng thiết yếu/biếu tặng thường tăng mạnh "
            "— nên nhập sớm tránh đứt hàng và tăng giá cận lễ."
        ),
        "ticker_prefix": "Gần Tết rồi! Hãy nhập ngay các mặt hàng dự kiến tăng mạnh dịp lễ",
    },
    "summer_peak": {
        "event_name": "Cao điểm mùa nắng nóng",
        "badge_label": "Mùa hè · Dự kiến tăng bán",
        "cta_label": "Nhập hàng mùa hè →",
        "cta_url": "/app/orders?seasonal=summer_peak",
        "keywords": (
            "bia",
            "tiger",
            "nuoc ngot",
            "coca",
            "pepsi",
            "sting",
            "7up",
            "nuoc khoang",
            "lavie",
            "aquafina",
            "tra ",
            "sua",
        ),
        "reason_template": (
            "Đang vào mùa nắng nóng (hôm nay {today_vn}), nhóm giải khát thường tăng mạnh "
            "— nên ưu tiên bổ sung sớm."
        ),
        "ticker_prefix": "Đang vào cao điểm nắng nóng! Nên nhập sớm nhóm giải khát dự kiến tăng mạnh",
    },
    "back_to_school": {
        "event_name": "Mùa tựu trường",
        "badge_label": "Tựu trường · Dự kiến tăng bán",
        "cta_label": "Nhập hàng tựu trường →",
        "cta_url": "/app/orders?seasonal=back_to_school",
        "keywords": (
            "sua",
            "vinamilk",
            "milo",
            "banh",
            "trung",
            "mi ",
            "hao hao",
            "nuoc ngot",
        ),
        "reason_template": (
            "Gần mùa tựu trường (hôm nay {today_vn}), nhóm sữa hộp & đồ ăn sáng thường tăng "
            "— nên chuẩn bị đủ tồn kho."
        ),
        "ticker_prefix": "Sắp vào mùa tựu trường! Hãy nhập sẵn các mặt hàng ăn sáng & sữa hộp bán chạy",
    },
    "mid_autumn": {
        "event_name": "Dịp Trung Thu",
        "badge_label": "Trung Thu · Dự kiến tăng bán",
        "cta_label": "Nhập hàng Trung Thu →",
        "cta_url": "/app/orders?seasonal=mid_autumn",
        "keywords": (
            "banh",
            "keo",
            "tra ",
            "ca phe",
            "sua",
            "nuoc ngot",
            "bia",
        ),
        "reason_template": (
            "Gần dịp Trung Thu (hôm nay {today_vn}), nhóm bánh kẹo, trà và nước giải khát "
            "thường tăng — nên ưu tiên nhập sớm."
        ),
        "ticker_prefix": "Gần Trung Thu rồi! Hãy nhập sớm nhóm bánh kẹo, trà và đồ uống bán chạy",
    },
    "weekend_peak": {
        "event_name": "Cao điểm cuối tuần",
        "badge_label": "Cuối tuần · Dự kiến tăng bán",
        "cta_label": "Nhập hàng cuối tuần →",
        "cta_url": "/app/orders?seasonal=weekend_peak",
        "keywords": (
            "bia",
            "nuoc ngot",
            "coca",
            "sting",
            "mi ",
            "trung",
            "sua",
            "dau an",
        ),
        "reason_template": (
            "Sức bán cuối tuần thường tăng ở nhóm đồ uống và thực phẩm nhanh (hôm nay {today_vn}) "
            "— nên kiểm tra tồn kho trước thứ 6."
        ),
        "ticker_prefix": "Chuẩn bị cao điểm cuối tuần! Kiểm tra và nhập ngay nhóm hàng bán chạy",
    },
}


def _fold_vi(text: str) -> str:
    raw = unicodedata.normalize("NFKD", str(text or "")).replace("đ", "d").replace("Đ", "D")
    stripped = "".join(ch for ch in raw if not unicodedata.combining(ch))
    return " ".join(stripped.lower().split())


def _resolve_active_season(today: date) -> tuple[str, int | None, str]:
    """Resolve the active Vietnamese retail seasonal event from today's date."""
    # Check upcoming Lunar New Year within 65 days (covers Dec + Jan + early Feb)
    for yr in (today.year, today.year + 1):
        tet_dt = _LUNAR_TET_DATES.get(yr)
        if tet_dt is not None:
            days_left = (tet_dt - today).days
            if -3 <= days_left <= 65:
                countdown = (
                    f"Còn {days_left} ngày nữa đến Tết Nguyên Đán"
                    if days_left > 0
                    else "Đang trong kỳ nghỉ Tết Nguyên Đán"
                )
                return "tet_peak", max(0, days_left), countdown

    if today.month == 12:
        return "tet_peak", None, "Đang vào mùa mua sắm cận Tết Dương lịch & Tết Nguyên Đán"
    if today.month in (5, 6, 7):
        return "summer_peak", None, "Cao điểm nắng nóng mùa hè"
    if today.month == 8 or (today.month == 9 and today.day <= 10):
        return "back_to_school", None, "Cao điểm mùa tựu trường"
    if today.month == 9 and today.day > 10 or (today.month == 10 and today.day <= 5):
        return "mid_autumn", None, "Cao điểm dịp Tết Trung Thu"
    return "weekend_peak", None, "Nhịp mua sắm cao điểm cuối tuần"


def _estimate_seasonal_lift_label(event_code: str, folded_name: str) -> str:
    """Return a realistic, transparent Vietnamese retail uplift range by product category."""
    if event_code == "tet_peak":
        if any(k in folded_name for k in ("bia", "tiger", "heineken", "saigon", "nuoc ngot", "coca", "pepsi", "sting", "7up")):
            return "+25–35%"
        if any(k in folded_name for k in ("banh", "keo", "mut", "ca phe", "g7", "tra ")):
            return "+25–40%"
        if any(k in folded_name for k in ("dau an", "neptune", "simply", "nuoc mam", "nam ngu", "duong")):
            return "+20–30%"
        if any(k in folded_name for k in ("gao", "st25", "sua", "vinamilk", "milo")):
            return "+15–25%"
        return "+15–20%"
    if event_code == "summer_peak":
        if any(k in folded_name for k in ("bia", "nuoc ngot", "coca", "pepsi", "sting", "nuoc khoang", "lavie")):
            return "+20–35%"
        return "+10–20%"
    if event_code == "back_to_school":
        if any(k in folded_name for k in ("sua", "vinamilk", "milo", "banh")):
            return "+15–25%"
        return "+10–15%"
    if event_code == "mid_autumn":
        if any(k in folded_name for k in ("banh", "keo", "tra ")):
            return "+20–35%"
        return "+10–20%"
    return "+10–18%"


def build_seasonal_advisory(
    catalog_meta: dict[str, dict[str, Any]] | list[dict[str, Any]],
    *,
    today_vn: date | None = None,
) -> dict[str, Any]:
    """Build current-date seasonal advisory matched against the store's actual SKUs."""
    now_date = today_vn or datetime.now(_VN_TZ).date()
    today_label = now_date.strftime("%d/%m/%Y")
    today_short = now_date.strftime("%d/%m")

    event_code, days_to_event, countdown_label = _resolve_active_season(now_date)
    profile = _SEASON_PROFILES[event_code]
    keywords: tuple[str, ...] = profile["keywords"]

    if isinstance(catalog_meta, dict):
        rows = [
            {"sku": str(k), **v}
            for k, v in catalog_meta.items()
            if isinstance(v, dict)
        ]
    else:
        rows = [r for r in catalog_meta if isinstance(r, dict)]

    matched: list[dict[str, Any]] = []
    for row in rows:
        sku = str(row.get("sku") or "").strip()
        name = str(row.get("product_name") or sku).strip()
        if not sku:
            continue
        folded = _fold_vi(name)
        if any(kw in folded for kw in keywords):
            doc = float(row.get("days_of_cover") or 999.0)
            demand = float(row.get("forecast_demand") or row.get("demand_expected") or 0.0)
            lift_label = _estimate_seasonal_lift_label(event_code, folded)
            matched.append(
                {
                    "sku": sku,
                    "product_name": name,
                    "days_of_cover": round(doc, 1) if doc < 999 else None,
                    "demand": demand,
                    "expected_lift_label": lift_label,
                    "badge_label": profile["badge_label"],
                    "reason": profile["reason_template"].format(today_vn=today_short),
                }
            )

    # Prioritize low-cover and high-demand SKUs first
    matched.sort(
        key=lambda x: (
            x["days_of_cover"] if x["days_of_cover"] is not None else 999.0,
            -float(x["demand"]),
        )
    )
    top_names = [m["product_name"] for m in matched[:4]]
    if top_names:
        ticker_text = (
            f"{profile['ticker_prefix']}: {', '.join(top_names)} — "
            f"Bấm Lên đơn nhập để ưu tiên hàng mùa vụ!"
        )
    else:
        ticker_text = (
            f"{profile['ticker_prefix']} — Kiểm tra tồn kho và chuẩn bị nhập sớm tránh đứt hàng!"
        )

    return {
        "today_vn": today_label,
        "today_short": today_short,
        "event_code": event_code,
        "event_name": profile["event_name"],
        "countdown_label": countdown_label,
        "days_to_event": days_to_event,
        "badge_label": profile["badge_label"],
        "ticker_text": ticker_text,
        "cta_label": profile["cta_label"],
        "cta_url": profile["cta_url"],
        "matched_skus": [m["sku"] for m in matched],
        "suggested_items": matched[:6],
    }
