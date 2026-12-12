import {
  createContext,
  useContext,
  useEffect,
  useMemo,
  useState,
  type Dispatch,
  type ReactNode,
  type SetStateAction,
} from "react";

import { useAuth } from "./auth";

export type HorizonDays = number;

export interface SelectedProductContext {
  sku: string;
  productName: string;
  status?: "low" | "overstock" | "healthy";
}

export interface DraftPlanHandoff {
  budgetVnd: number;
  horizonDays: HorizonDays;
  itemOverrides: Record<string, number>;
  sourceNote?: string | null;
  nonce: string;
}

export interface WorkspaceContextValue {
  horizonDays: HorizonDays;
  setHorizonDays: Dispatch<SetStateAction<HorizonDays>>;
  preselectedSkus: string[];
  setPreselectedSkus: Dispatch<SetStateAction<string[]>>;
  draftOverrides: Record<string, number>;
  setDraftOverrides: Dispatch<SetStateAction<Record<string, number>>>;
  draftBudgetVnd: number | null;
  setDraftBudgetVnd: Dispatch<SetStateAction<number | null>>;
  draftPlanHandoff: DraftPlanHandoff | null;
  setDraftPlanHandoff: Dispatch<SetStateAction<DraftPlanHandoff | null>>;
  /** Live active budget currently shown on Dashboard or Orders (for Copilot ContextBar). */
  activeBudgetVnd: number | null;
  setActiveBudgetVnd: Dispatch<SetStateAction<number | null>>;
  /** Currently inspected product from Inventory / Dashboard / Orders drawer (for Copilot context). */
  selectedProduct: SelectedProductContext | null;
  setSelectedProduct: Dispatch<SetStateAction<SelectedProductContext | null>>;
  copilotOpen: boolean;
  setCopilotOpen: Dispatch<SetStateAction<boolean>>;
  copilotExpanded: boolean;
  setCopilotExpanded: Dispatch<SetStateAction<boolean>>;
}

const WorkspaceContext = createContext<WorkspaceContextValue | null>(null);

function toHorizonDays(value: number | undefined): HorizonDays {
  if (typeof value === "number" && Number.isFinite(value)) {
    const rounded = Math.round(value);
    if (rounded >= 1 && rounded <= 90) {
      return rounded;
    }
  }
  return 7;
}

export function WorkspaceProvider({ children }: { children: ReactNode }) {
  const { store } = useAuth();
  const [horizonDays, setHorizonDays] = useState<HorizonDays>(
    toHorizonDays(store?.default_horizon_days)
  );
  const [preselectedSkus, setPreselectedSkus] = useState<string[]>([]);
  const [draftOverrides, setDraftOverrides] = useState<Record<string, number>>({});
  const [draftBudgetVnd, setDraftBudgetVnd] = useState<number | null>(null);
  const [draftPlanHandoff, setDraftPlanHandoff] = useState<DraftPlanHandoff | null>(null);
  const [activeBudgetVnd, setActiveBudgetVnd] = useState<number | null>(null);
  const [selectedProduct, setSelectedProduct] = useState<SelectedProductContext | null>(null);
  const [copilotOpen, setCopilotOpen] = useState(false);
  const [copilotExpanded, setCopilotExpanded] = useState(false);

  const activeStoreId = store?.id ?? null;
  const storeDefaultHorizon = store?.default_horizon_days;

  useEffect(() => {
    setHorizonDays(toHorizonDays(storeDefaultHorizon));
    setPreselectedSkus([]);
    setDraftOverrides({});
    setDraftBudgetVnd(null);
    setDraftPlanHandoff(null);
    setActiveBudgetVnd(null);
    setSelectedProduct(null);
    setCopilotOpen(false);
    setCopilotExpanded(false);
  }, [activeStoreId, storeDefaultHorizon]);

  const value = useMemo<WorkspaceContextValue>(
    () => ({
      horizonDays,
      setHorizonDays,
      preselectedSkus,
      setPreselectedSkus,
      draftOverrides,
      setDraftOverrides,
      draftBudgetVnd,
      setDraftBudgetVnd,
      draftPlanHandoff,
      setDraftPlanHandoff,
      activeBudgetVnd,
      setActiveBudgetVnd,
      selectedProduct,
      setSelectedProduct,
      copilotOpen,
      setCopilotOpen,
      copilotExpanded,
      setCopilotExpanded,
    }),
    [
      horizonDays,
      preselectedSkus,
      draftOverrides,
      draftBudgetVnd,
      draftPlanHandoff,
      activeBudgetVnd,
      selectedProduct,
      copilotOpen,
      copilotExpanded,
    ]
  );

  return (
    <WorkspaceContext.Provider value={value}>
      {children}
    </WorkspaceContext.Provider>
  );
}

export function useWorkspace(): WorkspaceContextValue {
  const ctx = useContext(WorkspaceContext);
  if (!ctx) {
    throw new Error("useWorkspace must be used within a WorkspaceProvider.");
  }
  return ctx;
}
