/** Balance-sheet account type options (mirrors backend bank_constants). */

export type AccountTypeGroup = {
  label: string;
  options: { value: string; label: string }[];
};

export const ACCOUNT_TYPE_GROUPS: AccountTypeGroup[] = [
  {
    label: "ASSET",
    options: [
      { value: "cash_and_equivalents", label: "Cash and cash equivalents" },
      { value: "accounts_receivable", label: "Accounts receivable (A/R)" },
      { value: "current_assets", label: "Current assets" },
      { value: "fixed_assets", label: "Fixed assets" },
      { value: "non_current_assets", label: "Non-current assets" },
    ],
  },
  {
    label: "LIABILITY",
    options: [
      { value: "credit_card", label: "Credit card" },
      { value: "accounts_payable", label: "Accounts payable (A/P)" },
      { value: "current_liabilities", label: "Current liabilities" },
      { value: "non_current_liabilities", label: "Non-current liabilities" },
    ],
  },
  {
    label: "EQUITY",
    options: [
      { value: "equity", label: "Equity" },
    ],
  },
  {
    label: "INCOME",
    options: [
      { value: "income", label: "Income" },
      { value: "other_income", label: "Other income" },
    ],
  },
  {
    label: "EXPENSE",
    options: [
      { value: "expense", label: "Expense" },
      { value: "other_expense", label: "Other expense" },
      { value: "cost_of_goods_sold", label: "Cost of sales" },
    ],
  },
];

export const DETAIL_TYPES: Record<string, { value: string; label: string }[]> = {
  cash_and_equivalents: [
    { value: "bank", label: "Bank" },
    { value: "cash_on_hand", label: "Cash on hand" },
    { value: "checking", label: "Checking" },
    { value: "savings", label: "Savings" },
    { value: "money_market", label: "Money market" },
    { value: "client_trust_account", label: "Client trust account" },
    { value: "rents_held_in_trust", label: "Rents held in trust" },
    { value: "cash_and_cash_equivalents", label: "Cash and cash equivalents" },
    { value: "petty_cash", label: "Petty cash" },
  ],
  accounts_receivable: [{ value: "accounts_receivable", label: "Accounts receivable" }],
  current_assets: [
    { value: "allowance_for_bad_debts", label: "Allowance for bad debts" },
    { value: "development_costs", label: "Development costs" },
    { value: "employee_cash_advances", label: "Employee cash advances" },
    { value: "inventory", label: "Inventory" },
    { value: "investment_tax_exempt", label: "Investment - tax exempt" },
    { value: "investment_other", label: "Investment - other" },
    { value: "loans_to_officers", label: "Loans to officers" },
    { value: "loans_to_others", label: "Loans to others" },
    { value: "loans_to_stockholders", label: "Loans to stockholders" },
    { value: "other_current_assets", label: "Other current assets" },
    { value: "prepaid_expenses", label: "Prepaid expenses" },
    { value: "retainage", label: "Retainage" },
    { value: "undeposited_funds", label: "Undeposited funds" },
  ],
  fixed_assets: [
    { value: "accumulated_depletion", label: "Accumulated depletion" },
    { value: "accumulated_depreciation", label: "Accumulated depreciation" },
    { value: "buildings", label: "Buildings" },
    { value: "depletable_assets", label: "Depletable assets" },
    { value: "furniture_and_fixtures", label: "Furniture and fixtures" },
    { value: "land", label: "Land" },
    { value: "leasehold_improvements", label: "Leasehold improvements" },
    { value: "machinery_and_equipment", label: "Machinery and equipment" },
    { value: "other_fixed_assets", label: "Other fixed assets" },
    { value: "vehicles", label: "Vehicles" },
  ],
  non_current_assets: [
    { value: "accumulated_amortization", label: "Accumulated amortization" },
    { value: "goodwill", label: "Goodwill" },
    { value: "intangible_assets", label: "Intangible assets" },
    { value: "lease_buyout", label: "Lease buyout" },
    { value: "licenses", label: "Licenses" },
    { value: "organizational_costs", label: "Organizational costs" },
    { value: "other_non_current_assets", label: "Other non-current assets" },
    { value: "security_deposits", label: "Security deposits" },
  ],
  credit_card: [{ value: "credit_card", label: "Credit card" }],
  accounts_payable: [
    { value: "accounts_payable", label: "Accounts payable" },
    { value: "accounts_payable_a_p", label: "Accounts payable (A/P)" },
  ],
  current_liabilities: [
    { value: "accrued_liabilities", label: "Accrued liabilities" },
    { value: "credit_card", label: "Credit card" },
    { value: "current_tax_liability", label: "Current tax liability" },
    { value: "current_portion_of_obligations", label: "Current portion of obligations" },
    { value: "dividends_payable", label: "Dividends payable" },
    { value: "income_tax_payable", label: "Income tax payable" },
    { value: "insurance_payable", label: "Insurance payable" },
    { value: "line_of_credit", label: "Line of credit" },
    { value: "loan_payable", label: "Loan payable" },
    { value: "other_current_liabilities", label: "Other current liabilities" },
    { value: "payroll_clearing", label: "Payroll clearing" },
    { value: "payroll_tax_payable", label: "Payroll tax payable" },
    { value: "prepaid_expenses_payable", label: "Prepaid expenses payable" },
    { value: "rents_in_trust_liability", label: "Rents in trust liability" },
    { value: "sales_tax_payable", label: "Sales tax payable" },
    { value: "trust_accounts_liabilities", label: "Trust accounts liabilities" },
  ],
  non_current_liabilities: [
    { value: "long_term_liabilities", label: "Long-term liabilities" },
    { value: "notes_payable", label: "Notes payable" },
    { value: "other_non_current_liabilities", label: "Other non-current liabilities" },
    { value: "shareholder_notes_payable", label: "Shareholder notes payable" },
  ],
  equity: [
    { value: "owners_equity", label: "Owner's equity" },
    { value: "partners_equity", label: "Partner's equity" },
    { value: "accumulated_adjustment", label: "Accumulated adjustment" },
    { value: "common_stock", label: "Common stock" },
    { value: "preferred_stock", label: "Preferred stock" },
    { value: "paid_in_capital", label: "Paid-in capital" },
    { value: "treasury_stock", label: "Treasury stock" },
    { value: "opening_balance_equity", label: "Opening balance equity" },
    { value: "dividend_disbursed", label: "Dividend disbursed" },
    { value: "equity_in_earnings_of_subsidiaries", label: "Equity in earnings of subsidiaries" },
    { value: "ordinary_shares", label: "Ordinary shares" },
    { value: "other_comprehensive_income", label: "Other comprehensive income" },
    { value: "partner_contributions", label: "Partner Contributions" },
    { value: "partner_distributions", label: "Partner Distributions" },
    { value: "retained_earnings", label: "Retained earnings" },
  ],
  income: [
    { value: "service_fee_income", label: "Service/Fee Income" },
    { value: "sales_of_product_income", label: "Sales of Product Income" },
    { value: "rental_income", label: "Rental Income" },
    { value: "discounts_refunds_given", label: "Discounts/Refunds Given" },
    { value: "non_profit_income", label: "Non-Profit Income" },
    { value: "other_primary_income", label: "Other Primary Income" },
    { value: "revenue_general", label: "Revenue - General" },
    { value: "sales_retail", label: "Sales - retail" },
    { value: "sales_wholesale", label: "Sales - wholesale" },
    { value: "unapplied_cash_payment_income", label: "Unapplied Cash Payment Income" },
  ],
  other_income: [
    { value: "dividend_income", label: "Dividend income" },
    { value: "interest_earned", label: "Interest earned" },
    { value: "other_investment_income", label: "Other investment income" },
    { value: "other_miscellaneous_income", label: "Other miscellaneous income" },
    { value: "tax_exempt_interest", label: "Tax-exempt interest" },
  ],
  expense: [
    { value: "advertising_promotional", label: "Advertising/promotional" },
    { value: "amortization_expense", label: "Amortization expense" },
    { value: "auto", label: "Auto" },
    { value: "bad_debts", label: "Bad debts" },
    { value: "bank_charges", label: "Bank charges" },
    { value: "charitable_contributions", label: "Charitable contributions" },
    { value: "commissions_and_fees", label: "Commissions and fees" },
    { value: "cost_of_labor", label: "Cost of labor" },
    { value: "dues_and_subscriptions", label: "Dues and subscriptions" },
    { value: "equipment_rental", label: "Equipment rental" },
    { value: "insurance", label: "Insurance" },
    { value: "interest_paid", label: "Interest paid" },
    { value: "legal_professional_fees", label: "Legal and professional fees" },
    { value: "office_general_administrative", label: "Office/general administrative" },
    { value: "other_business_expenses", label: "Other business expenses" },
    { value: "payroll_expenses", label: "Payroll expenses" },
    { value: "promotional_meals", label: "Promotional meals" },
    { value: "rent_or_lease_of_buildings", label: "Rent or lease of buildings" },
    { value: "repair_and_maintenance", label: "Repair and maintenance" },
    { value: "shipping_freight_delivery", label: "Shipping, freight and delivery" },
    { value: "supplies_and_materials", label: "Supplies and materials" },
    { value: "taxes_paid", label: "Taxes paid" },
    { value: "travel", label: "Travel" },
    { value: "travel_meals", label: "Travel meals" },
    { value: "utilities", label: "Utilities" },
    { value: "unapplied_cash_bill_payment_expense", label: "Unapplied cash bill payment expense" },
  ],
  other_expense: [
    { value: "amortization", label: "Amortization" },
    { value: "depreciation", label: "Depreciation" },
    { value: "exchange_gain_or_loss", label: "Exchange gain or loss" },
    { value: "other_miscellaneous_expense", label: "Other miscellaneous expense" },
    { value: "penalties_and_settlements", label: "Penalties and settlements" },
  ],
  cost_of_goods_sold: [
    { value: "cost_of_labor_cos", label: "Cost of labor - COS" },
    { value: "equipment_rental_cos", label: "Equipment rental - COS" },
    { value: "other_costs_of_service_cos", label: "Other costs of service - COS" },
    { value: "shipping_freight_delivery_cos", label: "Shipping, freight and delivery - COS" },
    { value: "supplies_and_materials_cos", label: "Supplies and materials - COS" },
  ],
};

export function accountTypeLabel(value: string): string {
  for (const group of ACCOUNT_TYPE_GROUPS) {
    const opts = group?.options;
    if (!opts) continue;
    const hit = opts.find((o) => o.value === value);
    if (hit) return hit.label;
  }
  return value;
}
