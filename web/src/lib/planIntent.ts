import { formatVnd } from "./api";

export type PaidPlanCode = "starter_monthly" | "starter_yearly";

const STORAGE_KEY = "retailpilot_preferred_plan_v1";

export function parsePlanCode(raw: string | null | undefined): PaidPlanCode | null {
  if (raw === "starter_monthly" || raw === "starter_yearly") {
    return raw;
  }
  return null;
}

export function getPreferredPlan(): PaidPlanCode | null {
  if (typeof window === "undefined") {
    return null;
  }
  try {
    return parsePlanCode(window.sessionStorage.getItem(STORAGE_KEY));
  } catch {
    return null;
  }
}

export function setPreferredPlan(plan: PaidPlanCode): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    window.sessionStorage.setItem(STORAGE_KEY, plan);
  } catch {
    // Ignore storage quota or privacy-mode errors.
  }
}

export function clearPreferredPlan(): void {
  if (typeof window === "undefined") {
    return;
  }
  try {
    window.sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // Ignore storage errors.
  }
}

export function formatPlanLabel(plan: PaidPlanCode, priceVnd?: number | null): string {
  const baseLabel = plan === "starter_yearly" ? "Gói năm" : "Gói tháng";
  if (typeof priceVnd === "number" && Number.isFinite(priceVnd) && priceVnd > 0) {
    const cycle = plan === "starter_yearly" ? "năm" : "tháng";
    return `${baseLabel} (${formatVnd(priceVnd)}/${cycle})`;
  }
  return baseLabel;
}

export const formatPreferredPlanLabel = formatPlanLabel;
