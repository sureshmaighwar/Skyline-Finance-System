/** Page context for chart-of-account dropdown ordering (QuickBooks-style). */

export type ChartAccountPickerContext =
  | "expense_line"
  | "expense_payment"
  | "bill_line"
  | "register_line"
  | "journal_line"
  | "filter_expense"
  | "default";

export type PickerContextConfig = {
  sectionOrder: string[];
  typeOrderBySection: Record<string, string[]>;
};

const EXPENSE_TYPES = ["expense", "cost_of_goods_sold", "other_expense"] as const;

const DEFAULT_SECTION_ORDER = ["ASSET", "LIABILITY", "EQUITY", "INCOME", "EXPENSE"] as const;

const DEFAULT_TYPE_ORDER: Record<string, string[]> = {
  ASSET: ["cash_and_equivalents", "accounts_receivable", "current_assets", "fixed_assets", "non_current_assets"],
  LIABILITY: ["credit_card", "accounts_payable", "current_liabilities", "non_current_liabilities"],
  EQUITY: ["equity", "retained_earnings"],
  INCOME: ["income", "other_income"],
  EXPENSE: [...EXPENSE_TYPES],
};

const EXPENSE_FIRST_SECTION_ORDER = ["EXPENSE", "INCOME", "ASSET", "LIABILITY", "EQUITY"] as const;

const REGISTER_SECTION_ORDER = ["EXPENSE", "INCOME", "ASSET", "LIABILITY", "EQUITY"] as const;

export const PICKER_CONTEXT_CONFIG: Record<ChartAccountPickerContext, PickerContextConfig> = {
  expense_line: {
    sectionOrder: [...EXPENSE_FIRST_SECTION_ORDER],
    typeOrderBySection: DEFAULT_TYPE_ORDER,
  },
  bill_line: {
    sectionOrder: [...EXPENSE_FIRST_SECTION_ORDER],
    typeOrderBySection: DEFAULT_TYPE_ORDER,
  },
  filter_expense: {
    sectionOrder: [...EXPENSE_FIRST_SECTION_ORDER],
    typeOrderBySection: DEFAULT_TYPE_ORDER,
  },
  expense_payment: {
    sectionOrder: ["ASSET", "LIABILITY", "EQUITY", "INCOME", "EXPENSE"],
    typeOrderBySection: DEFAULT_TYPE_ORDER,
  },
  register_line: {
    sectionOrder: [...REGISTER_SECTION_ORDER],
    typeOrderBySection: DEFAULT_TYPE_ORDER,
  },
  journal_line: {
    sectionOrder: [...DEFAULT_SECTION_ORDER],
    typeOrderBySection: DEFAULT_TYPE_ORDER,
  },
  default: {
    sectionOrder: [...DEFAULT_SECTION_ORDER],
    typeOrderBySection: DEFAULT_TYPE_ORDER,
  },
};

export function getPickerContextConfig(context: ChartAccountPickerContext = "default"): PickerContextConfig {
  return PICKER_CONTEXT_CONFIG[context] ?? PICKER_CONTEXT_CONFIG.default;
}
