# Offline EMVCo VietQR, Manual Approval Revenue & Upgrade Rejection Design

**Date:** 2026-11-25
**Status:** Approved (User selected: auto-record revenue on monthly/yearly manual approval with VIP excluded & free toggle; self-contained offline EMVCo/NAPAS 247 VietQR QR generation)

## Scope

1. **Self-Contained EMVCo / NAPAS 247 VietQR QR Code**
   - `api/services/vietqr_service.py`: resolves 6-digit NAPAS bank BIN from `VIETQR_BANK_BIN` or `VIETQR_BANK_NAME`, builds valid EMVCo QR payload (Tags 00, 01, 38[NAPAS A000000727 + BIN + Account + QRIBFTTA], 53=704, 54=amount, 58=VN, 62[08=transfer content], 63=CRC-16/CCITT-FALSE), and renders an ISO-compliant SVG data URI using `reportlab.graphics.barcode.qrencoder.QRCode` (zero external network calls).
   - `GET /api/v1/subscription/vietqr?plan_code=starter_monthly|starter_yearly`: returns `VietQRPaymentIntentOut` with bank info, exact plan price, personalized transfer memo, EMVCo string, and inline SVG data URI.
   - `PaywallModal.tsx`: renders the crisp scannable QR image alongside copyable bank details.

2. **Manual Approval Records PaymentTransaction, Revenue & Customer Email**
   - `POST /api/v1/admin/subscriptions/{store_id}/activate`: adds `record_payment: bool | None = None` (default `True` for `starter_monthly`/`starter_yearly`, `False` for `vip`) and `payment_amount_vnd: int | None = None`.
   - When recording payment (`amount_vnd > 0`), creates `PaymentTransaction(provider="manual_admin", status="applied", ...)` so Admin revenue totals, Admin Transactions tab, and Customer Payment History all stay in sync, and sends confirmation email via `send_transactional_email`.
   - `AdminStoresTab.tsx`: adds revenue toggle & editable amount in the Plan/AI modal.

3. **Reject Pending Upgrade Request**
   - Additive columns on `subscriptions`: `upgrade_rejected_reason` (TEXT), `upgrade_rejected_at` (TZDateTime).
   - `POST /api/v1/admin/subscriptions/{store_id}/reject-upgrade`: clears `upgrade_request_note`, saves rejection reason & timestamp, logs `AdminAuditLog(action="subscription.upgrade_rejected")`, and emails the owner.
   - Submitting a new upgrade request or approving clears rejection fields.
   - `AdminStoresTab.tsx`: adds **Từ chối YC** button & modal with quick reason presets on rows with pending upgrade requests.
   - `AccountPage.tsx`: surfaces rejection reason cleanly with a quick CTA to resubmit payment confirmation.
