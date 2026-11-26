# RetailPilot AI — Emerald & Mint SaaS Design Override

> Overrides `../MASTER.md` color and typography tokens to match the approved RetailPilot AI visual direction (Fresh Emerald & Mint Light SaaS + Data-Dense B2B Dashboard).

## Palette Tokens

| Role | Hex | Usage |
|------|-----|-------|
| Primary Brand / Accent | `#059669` | Active indicators, primary chart emphasis, stepper active badges, check icons |
| Primary CTA Fill | `#06684D` | Primary buttons (`Tải lên file`, `Tải file mẫu XLSX`, `Xuất Đơn đã duyệt`), contrast > 7:1 on `#FFFFFF` |
| Primary CTA Hover | `#04523D` | Button hover state |
| Soft Mint Surface | `#ECFDF5` / `#E8F7F0` | Active nav items, pills, dropzone background (`#F2FAF6`), badge tints |
| Mint Border | `#A7F3D0` / `#BCE8D5` | Active pills, mint callouts, dropzone dashed border (`#9FD5C2`) |
| Canvas Background | `#F4F8F6` | Page background with subtle ambient emerald-mint radial wash |
| Sidebar Surface | `#FFFFFF` | Clean elevated sidebar separated by `#E2ECE7` hairline |
| Card Surface | `#FFFFFF` | Border `#E2ECE7`, radius `16px`, shadow `0 4px 18px rgba(6, 78, 59, 0.045)` |
| Primary Ink | `#0F172A` | Headings, primary metrics, high-contrast body text |
| Secondary Ink | `#475569` | Body copy, subtitles, secondary labels |
| Muted Ink | `#64748B` | Captions, axis ticks, metadata |
| Secondary Chart Slate | `#CBD5E1` / `#94A3B8` | Non-highlighted chart bars / baseline comparisons |
| Warning Amber | `#D97706` (text `#B45309`, bg `#FFFBEB`) | Partial months, fallback notices, data-quality alerts |
| Danger Crimson | `#DC2626` (text `#991B1B`, bg `#FEF2F2`) | Negative-margin guard blocks, budget violations |

## Typography

- **UI & Headings:** `Plus Jakarta Sans` (`400`, `500`, `600`, `700`) — crisp Vietnamese diacritics, modern B2B SaaS geometry.
- **Data & Tabular Numbers:** `JetBrains Mono` (`400`, `500`, `600`) with `font-variant-numeric: tabular-nums`.

## Interaction & Accessibility Rules (`ui-ux-pro-max`)

- Consistent custom inline SVG outline icons (`stroke="currentColor"`, `stroke-width="1.75"`, `aria-hidden="true"`). Zero emojis as UI icons.
- `cursor: pointer` on all interactive buttons, tabs, file dropzone, checkboxes, and chips.
- Smooth `180ms cubic-bezier(0.22, 1, 0.36, 1)` color/border/shadow transitions — zero layout-shifting hover scales.
- Visible emerald keyboard focus ring: `0 0 0 3px rgba(5, 150, 105, 0.28)`.
- Respect `@media (prefers-reduced-motion: reduce)`.
