import type { HorizonDays } from "../../lib/workspace";

export type CopilotIntent =
  | "budget_simulation"
  | "overstock"
  | "rationale"
  | "summary"
  | "sku_lookup"
  | "monthly_sales"
  | "order_history"
  | "supplier_lookup"
  | "security_refusal"
  | "user_profile"
  | "store_context"
  | "general_chat"
  | "knowledge_query";

export type CopilotResponseType =
  | "text"
  | "product_insight"
  | "budget_simulation"
  | "revenue_chart"
  | "product_ranking"
  | "purchase_order";

export type CopilotCardType =
  | "product_insight"
  | "budget_simulation"
  | "comparison_table"
  | "revenue_chart"
  | "product_ranking"
  | "purchase_order"
  | "zalo_draft"
  | "action_proposal"
  | "clarification";

export interface CopilotCard {
  card_type: CopilotCardType | string;
  data: Record<string, unknown>;
}

export type CopilotAiMode = "internal" | "cloud_masked" | "cloud_full";

export type CopilotFeedbackValue = "up" | "down" | null;

export interface CopilotAskRequest {
  question: string;
  horizon_days: HorizonDays;
  current_budget_vnd?: number | null;
  session_id?: number | null;
  current_page?: string | null;
  selected_sku?: string | null;
  mentioned_skus?: string[];
  active_upload_id?: number | null;
  regenerate_from_message_id?: number | null;
}

export interface CopilotActionOut {
  type: "apply_budget";
  budget_vnd: number;
  horizon_days: number;
  label: string;
}

export interface CopilotCtaOut {
  type: "apply_budget" | "navigate";
  label: string;
  path: string;
  budget_vnd?: number | null;
  horizon_days?: number | null;
  sku?: string | null;
  variant?: "primary" | "secondary";
}

export interface CopilotToolStepOut {
  label: string;
  status: "done" | "failed";
}

export interface LiveToolStep {
  tool_id: string;
  tool_name: string;
  label: string;
  status: "running" | "done" | "failed";
}

export interface CopilotContextMeta {
  horizon_days?: number;
  budget_vnd?: number;
  conversation_budget_vnd?: number;
  conversation_horizon_days?: number;
  source_kind?: string;
  store_name?: string;
  branch_name?: string;
  last_synced_at?: string | null;
  analyzed_skus?: number;
  total_catalog_skus?: number;
  missing_cost_count?: number;
  current_page?: string;
}

export interface ProductInsightReason {
  title: string;
  detail: string;
  tone: "danger" | "warning" | "primary" | "neutral";
}

export interface ProductInsightData {
  sku: string;
  product_name: string;
  unit: string;
  supplier: string;
  status: "low" | "overstock" | "healthy" | "warning";
  status_label: string;
  horizon_days: number;
  current_stock: number;
  incoming_stock: number;
  days_of_cover: number;
  forecast_demand: number;
  recommended_qty: number;
  estimated_cost_vnd: number | null;
  unit_cost_vnd: number | null;
  ref_price_vnd: number | null;
  unit_profit_vnd: number | null;
  margin_pct: number;
  total_gross_profit_vnd: number | null;
  new_purchase_gross_profit_vnd: number | null;
  sold_from_stock: number;
  sold_from_buy: number;
  profit_scope_note?: string | null;
  reasons: ProductInsightReason[];
  can_view_financials?: boolean;
}

export interface BudgetSimulationItem {
  sku: string;
  product_name: string;
  unit: string;
  supplier: string;
  buy_qty: number;
  purchase_cost_vnd: number | null;
  days_of_cover: number;
  urgent: boolean;
}

export interface BudgetSimulationData {
  horizon_days: number;
  budget_vnd: number;
  total_cost_vnd: number | null;
  remaining_budget_vnd: number | null;
  budget_utilization_pct: number;
  item_count: number;
  fill_rate_pct: number;
  projected_gross_profit_vnd: number | null;
  new_purchase_gross_profit_vnd: number | null;
  profit_scope_note?: string;
  full_need_vnd: number | null;
  unselected_low_count: number;
  presets_vnd: number[];
  items: BudgetSimulationItem[];
  can_view_financials?: boolean;
  is_hypothetical_shock?: boolean;
  shock_summary?: string | null;
  cost_delta_pct?: number;
  price_delta_pct?: number;
  demand_delta_pct?: number;
  item_quantities?: Record<string, number>;
}

export interface ComparisonTableRow {
  metric_label: string;
  values: Array<string | number | null>;
  format?: "text" | "vnd" | "qty" | "days" | "pct";
}

export interface ComparisonTableData {
  title: string;
  horizon_days: number;
  products: Array<{
    sku: string;
    product_name: string;
    unit: string;
    supplier: string;
  }>;
  rows: ComparisonTableRow[];
  can_view_financials?: boolean;
}

export type ActionProposalStatus =
  | "pending"
  | "processing"
  | "confirmed"
  | "cancelled"
  | "expired"
  | "failed";

export type ActionProposalType =
  | "apply_order_draft"
  | "confirm_purchase_order"
  | "update_sku_overrides"
  | "trigger_pos_sync"
  | "save_store_memory"
  | "delete_store_memory";

export interface ActionProposalData {
  proposal_uid: string;
  action_type: ActionProposalType | string;
  title: string;
  summary: string;
  status: ActionProposalStatus;
  expires_at?: string | null;
  preview: Record<string, unknown>;
  result?: Record<string, unknown> | null;
  safety_note?: string | null;
}

export interface ClarificationOption {
  label: string;
  value: string;
}

export interface ClarificationData {
  question: string;
  options: ClarificationOption[];
}

export interface ZaloDraftData {
  supplier: string;
  order_code?: string | null;
  message_text: string;
  item_count?: number;
}

export type StoreMemoryCategory =
  | "purchasing_rule"
  | "supplier_pref"
  | "budget_pref"
  | "store_note";

export interface StoreMemoryOut {
  id: number;
  store_id: number;
  category: StoreMemoryCategory;
  content: string;
  source: "user" | "copilot";
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface MentionItem {
  kind: "sku" | "supplier";
  id: string;
  label: string;
  sublabel?: string;
}

export interface CopilotDraftPlanHandoffOut {
  budget_vnd: number;
  horizon_days: number;
  item_overrides: Record<string, number>;
  source_note?: string | null;
}

export interface CopilotActionConfirmResponse {
  ok: boolean;
  proposal: ActionProposalData;
  message: string;
  result?: Record<string, unknown> | null;
  draft_plan_handoff?: CopilotDraftPlanHandoffOut | null;
}

export interface RevenueChartPoint {
  label: string;
  revenue_vnd: number | null;
  units_sold: number;
  invoice_count: number;
  is_forecast?: boolean;
}

export interface RevenueChartData {
  horizon_days: number;
  total_revenue_vnd: number | null;
  months_count: number;
  sales_through: string;
  projected_revenue_vnd: number | null;
  points: RevenueChartPoint[];
  trend_note?: string | null;
  can_view_financials?: boolean;
}

export interface ProductRankingRow {
  sku: string;
  product_name: string;
  unit: string;
  supplier: string;
  current_stock?: number;
  incoming_stock?: number;
  days_of_cover?: number;
  forecast_demand?: number;
  value_vnd?: number | null;
  badge?: string;
  note?: string;
}

export interface ProductRankingData {
  title: string;
  subtitle?: string;
  ranking_kind: "overstock" | "low_stock" | "high_demand" | "missing_cost" | "suppliers";
  total_metric_label?: string | null;
  total_metric_vnd?: number | null;
  rows: ProductRankingRow[];
  can_view_financials?: boolean;
}

export interface PurchaseOrderCardItem {
  order_id: number;
  order_code: string;
  created_at: string;
  horizon_days: number;
  item_count: number;
  total_cost_vnd: number | null;
  budget_vnd: number | null;
  status_label: string;
  status_tone: "success" | "warning" | "danger" | "neutral";
  suppliers: Array<{
    supplier: string;
    item_count: number;
    total_vnd: number | null;
    po_code?: string | null;
    po_status: string;
  }>;
}

export interface PurchaseOrderCardData {
  orders: PurchaseOrderCardItem[];
  can_view_financials?: boolean;
}

export interface CopilotAskResponse {
  intent: CopilotIntent;
  answer_text: string;
  highlights: string[];
  action: CopilotActionOut | null;
  used_cloud_llm: boolean;
  session_id?: number | null;
  message_id?: number | null;
  tools_used?: string[];
  security_blocked?: boolean;
  response_type?: CopilotResponseType;
  mode?: CopilotAiMode;
  masked_financials?: boolean;
  context?: CopilotContextMeta;
  data?: Record<string, unknown> | null;
  cards?: CopilotCard[];
  actions?: CopilotCtaOut[];
  follow_ups?: string[];
  tool_steps?: CopilotToolStepOut[];
  data_scope_note?: string | null;
  feedback?: CopilotFeedbackValue;
  feedback_note?: string | null;
}

export interface CopilotSimulateBudgetResponse {
  data: BudgetSimulationData;
  action: CopilotActionOut;
  actions: CopilotCtaOut[];
  data_scope_note?: string | null;
}

export interface PersistedChatSessionOut {
  id: number;
  store_id: number;
  title: string;
  is_pinned?: boolean;
  summary_text?: string | null;
  created_at: string;
  updated_at: string;
}

export interface PersistedChatMessageOut {
  id: number;
  session_id: number;
  role: "user" | "assistant";
  content: string;
  intent?: string | null;
  tools_used?: string[];
  highlights?: string[];
  action?: CopilotActionOut | null;
  used_cloud_llm?: boolean;
  security_blocked?: boolean;
  created_at: string;
  response_type?: CopilotResponseType;
  mode?: CopilotAiMode;
  masked_financials?: boolean;
  context?: CopilotContextMeta;
  data?: Record<string, unknown> | null;
  cards?: CopilotCard[];
  actions?: CopilotCtaOut[];
  follow_ups?: string[];
  tool_steps?: CopilotToolStepOut[];
  data_scope_note?: string | null;
  feedback?: CopilotFeedbackValue;
  feedback_note?: string | null;
}

export interface CopilotChatMessage {
  id: string;
  messageId?: number | null;
  role: "user" | "assistant";
  text: string;
  intent?: string | null;
  highlights?: string[];
  action?: CopilotActionOut | null;
  usedCloudLlm?: boolean;
  toolsUsed?: string[];
  securityBlocked?: boolean;
  isError?: boolean;
  retryQuestion?: string;
  responseType?: CopilotResponseType;
  mode?: CopilotAiMode;
  maskedFinancials?: boolean;
  context?: CopilotContextMeta;
  data?: Record<string, unknown> | null;
  cards?: CopilotCard[];
  actions?: CopilotCtaOut[];
  followUps?: string[];
  toolSteps?: CopilotToolStepOut[];
  dataScopeNote?: string | null;
  feedback?: CopilotFeedbackValue;
  feedbackNote?: string | null;
  createdAt?: string;
}

export interface CopilotStreamMetaData {
  message_id?: number | null;
  intent?: string | null;
  mode?: CopilotAiMode;
  used_cloud_llm?: boolean;
  masked_financials?: boolean;
  security_blocked?: boolean;
  response_type?: CopilotResponseType;
  highlights?: string[];
  action?: CopilotActionOut | null;
  actions?: CopilotCtaOut[];
  follow_ups?: string[];
  data_scope_note?: string | null;
  tools_used?: string[];
  tool_steps?: CopilotToolStepOut[];
  context?: CopilotContextMeta;
  data?: Record<string, unknown> | null;
}

export type CopilotStreamEvent =
  | { event: "session"; data: { session_id: number; title?: string } }
  | {
      event: "tool_start";
      data: { tool_id: string; tool_name: string; label: string };
    }
  | {
      event: "tool_done";
      data: {
        tool_id: string;
        tool_name: string;
        label: string;
        status: "done" | "failed";
      };
    }
  | { event: "card"; data: CopilotCard }
  | { event: "text_delta"; data: { delta: string } }
  | { event: "meta"; data: CopilotStreamMetaData }
  | { event: "done"; data: { ok?: boolean } }
  | { event: "error"; data: { detail?: string; retryable?: boolean } };
