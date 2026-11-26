# Plain-Vietnamese UI/UX Polish Spec (Shop-Owner Perspective)

- **Date:** 2026-11-24
- **Scope:** Focused copy, icon, and privacy-disclosure consistency polish across customer-facing UI and Copilot user-facing labels. Zero schema/architecture changes; `src/` and `app.py` untouched.
- **Approved User Decisions:**
  1. Replace technical AI mode names (`"AI đám mây"` / `"Xử lý nội bộ"` + `Cloud` icon) with plain retail language: **`"Trợ lý AI thông minh"`** / **`"Chế độ cơ bản"`** and **`"Ẩn giá vốn"`**.
  2. Full 4-group polish:
     - **Terminology:** Remove `SKU`, `MOQ`, `CSV`, `thực thi hành động`, `bản xem trước`, `API thực tế`, `mô hình cơ sở`, `ẩn theo quyền`, and remove customer-facing `token` / raw model accordion from `AiUsageAndAuditPanel`. (Keep exact KiotViet screen terms `Kết nối API`, `Client ID`, `Mã bảo mật` inside KiotViet setup guides.)
     - **Icons:** Replace `Database` SQL-cylinder icons across customer views (`MessageList`, `WelcomeState`, `ForecastPage`, `PricingPage`) with `Store` / `FileCheck2`; replace `Wifi` in `PosSyncPanel` with `Link2`; reserve `Sparkles` strictly for AI features (remove from `SyncDiagnosticsCard` & `ConnectKiotVietPage` demo buttons).
     - **Truthful Disclosures:** Update outdated `"Chế độ AI đám mây mặc định tắt"` copy in `LandingPage` and `LegalModal` to accurately reflect Copilot v3 defaults (`ai_cloud_enabled=True`) with full owner control over `Ẩn giá vốn` and `Chế độ cơ bản`.
     - **Chat Cleanliness:** Only show KiotViet source attribution & sync timestamp in `MessageList` when the turn actually queried store data (not on casual greetings/identity questions).
