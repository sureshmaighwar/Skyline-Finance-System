"""Balance-sheet account type constants for bank / chart-of-accounts."""

from __future__ import annotations

ACCOUNT_TYPE_GROUPS: dict[str, list[tuple[str, str]]] = {
    "ASSET": [
        ("cash_and_equivalents", "Cash and cash equivalents"),
        ("accounts_receivable", "Accounts receivable (A/R)"),
        ("current_assets", "Current assets"),
        ("fixed_assets", "Fixed assets"),
        ("non_current_assets", "Non-current assets"),
    ],
    "LIABILITY": [
        ("credit_card", "Credit card"),
        ("accounts_payable", "Accounts payable (A/P)"),
        ("current_liabilities", "Current liabilities"),
        ("non_current_liabilities", "Non-current liabilities"),
    ],
    "EQUITY": [
        ("equity", "Equity"),
    ],
    "INCOME": [
        ("income", "Income"),
        ("other_income", "Other income"),
    ],
    "EXPENSE": [
        ("expense", "Expense"),
        ("other_expense", "Other expense"),
        ("cost_of_goods_sold", "Cost of sales"),
    ],
}

ACCOUNT_TYPE_CHOICES: list[tuple[str, str]] = [
    (code, label) for _group, items in ACCOUNT_TYPE_GROUPS.items() for code, label in items
]

ACCOUNT_TYPE_CODES = {code for code, _ in ACCOUNT_TYPE_CHOICES}

DETAIL_TYPES_BY_ACCOUNT: dict[str, list[tuple[str, str]]] = {
    "cash_and_equivalents": [
        ("bank", "Bank"),
        ("cash_on_hand", "Cash on hand"),
        ("checking", "Checking"),
        ("savings", "Savings"),
        ("money_market", "Money market"),
        ("client_trust_account", "Client trust account"),
        ("rents_held_in_trust", "Rents held in trust"),
        ("cash_and_cash_equivalents", "Cash and cash equivalents"),
        ("petty_cash", "Petty cash"),
    ],
    "accounts_receivable": [
        ("accounts_receivable", "Accounts receivable"),
    ],
    "current_assets": [
        ("allowance_for_bad_debts", "Allowance for bad debts"),
        ("development_costs", "Development costs"),
        ("employee_cash_advances", "Employee cash advances"),
        ("inventory", "Inventory"),
        ("investment_tax_exempt", "Investment - tax exempt"),
        ("investment_other", "Investment - other"),
        ("loans_to_officers", "Loans to officers"),
        ("loans_to_others", "Loans to others"),
        ("loans_to_stockholders", "Loans to stockholders"),
        ("other_current_assets", "Other current assets"),
        ("prepaid_expenses", "Prepaid expenses"),
        ("retainage", "Retainage"),
        ("undeposited_funds", "Undeposited funds"),
    ],
    "fixed_assets": [
        ("accumulated_depletion", "Accumulated depletion"),
        ("accumulated_depreciation", "Accumulated depreciation"),
        ("buildings", "Buildings"),
        ("depletable_assets", "Depletable assets"),
        ("furniture_and_fixtures", "Furniture and fixtures"),
        ("land", "Land"),
        ("leasehold_improvements", "Leasehold improvements"),
        ("machinery_and_equipment", "Machinery and equipment"),
        ("other_fixed_assets", "Other fixed assets"),
        ("vehicles", "Vehicles"),
    ],
    "non_current_assets": [
        ("accumulated_amortization", "Accumulated amortization"),
        ("goodwill", "Goodwill"),
        ("intangible_assets", "Intangible assets"),
        ("lease_buyout", "Lease buyout"),
        ("licenses", "Licenses"),
        ("organizational_costs", "Organizational costs"),
        ("other_non_current_assets", "Other non-current assets"),
        ("security_deposits", "Security deposits"),
    ],
    "credit_card": [
        ("credit_card", "Credit card"),
    ],
    "accounts_payable": [
        ("accounts_payable", "Accounts payable"),
        ("accounts_payable_a_p", "Accounts payable (A/P)"),
    ],
    "current_liabilities": [
        ("accrued_liabilities", "Accrued liabilities"),
        ("credit_card", "Credit card"),
        ("current_tax_liability", "Current tax liability"),
        ("current_portion_of_obligations", "Current portion of obligations"),
        ("dividends_payable", "Dividends payable"),
        ("income_tax_payable", "Income tax payable"),
        ("insurance_payable", "Insurance payable"),
        ("line_of_credit", "Line of credit"),
        ("loan_payable", "Loan payable"),
        ("other_current_liabilities", "Other current liabilities"),
        ("payroll_clearing", "Payroll clearing"),
        ("payroll_tax_payable", "Payroll tax payable"),
        ("prepaid_expenses_payable", "Prepaid expenses payable"),
        ("rents_in_trust_liability", "Rents in trust liability"),
        ("sales_tax_payable", "Sales tax payable"),
        ("trust_accounts_liabilities", "Trust accounts liabilities"),
    ],
    "non_current_liabilities": [
        ("long_term_liabilities", "Long-term liabilities"),
        ("notes_payable", "Notes payable"),
        ("other_non_current_liabilities", "Other non-current liabilities"),
        ("shareholder_notes_payable", "Shareholder notes payable"),
    ],
    "equity": [
        ("owners_equity", "Owner's equity"),
        ("partners_equity", "Partner's equity"),
        ("accumulated_adjustment", "Accumulated adjustment"),
        ("common_stock", "Common stock"),
        ("preferred_stock", "Preferred stock"),
        ("paid_in_capital", "Paid-in capital"),
        ("treasury_stock", "Treasury stock"),
        ("opening_balance_equity", "Opening balance equity"),
        ("dividend_disbursed", "Dividend disbursed"),
        ("equity_in_earnings_of_subsidiaries", "Equity in earnings of subsidiaries"),
        ("ordinary_shares", "Ordinary shares"),
        ("other_comprehensive_income", "Other comprehensive income"),
        ("partner_contributions", "Partner Contributions"),
        ("partner_distributions", "Partner Distributions"),
        ("retained_earnings", "Retained earnings"),
    ],
    "income": [
        ("service_fee_income", "Service/Fee Income"),
        ("sales_of_product_income", "Sales of Product Income"),
        ("rental_income", "Rental Income"),
        ("discounts_refunds_given", "Discounts/Refunds Given"),
        ("non_profit_income", "Non-Profit Income"),
        ("other_primary_income", "Other Primary Income"),
        ("revenue_general", "Revenue - General"),
        ("sales_retail", "Sales - retail"),
        ("sales_wholesale", "Sales - wholesale"),
        ("unapplied_cash_payment_income", "Unapplied Cash Payment Income"),
    ],
    "other_income": [
        ("dividend_income", "Dividend income"),
        ("interest_earned", "Interest earned"),
        ("other_investment_income", "Other investment income"),
        ("other_miscellaneous_income", "Other miscellaneous income"),
        ("tax_exempt_interest", "Tax-exempt interest"),
    ],
    "expense": [
        ("advertising_promotional", "Advertising/promotional"),
        ("amortization_expense", "Amortization expense"),
        ("auto", "Auto"),
        ("bad_debts", "Bad debts"),
        ("bank_charges", "Bank charges"),
        ("charitable_contributions", "Charitable contributions"),
        ("commissions_and_fees", "Commissions and fees"),
        ("cost_of_labor", "Cost of labor"),
        ("dues_and_subscriptions", "Dues and subscriptions"),
        ("equipment_rental", "Equipment rental"),
        ("insurance", "Insurance"),
        ("interest_paid", "Interest paid"),
        ("legal_professional_fees", "Legal and professional fees"),
        ("office_general_administrative", "Office/general administrative"),
        ("other_business_expenses", "Other business expenses"),
        ("payroll_expenses", "Payroll expenses"),
        ("promotional_meals", "Promotional meals"),
        ("rent_or_lease_of_buildings", "Rent or lease of buildings"),
        ("repair_and_maintenance", "Repair and maintenance"),
        ("shipping_freight_delivery", "Shipping, freight and delivery"),
        ("supplies_and_materials", "Supplies and materials"),
        ("taxes_paid", "Taxes paid"),
        ("travel", "Travel"),
        ("travel_meals", "Travel meals"),
        ("utilities", "Utilities"),
        ("unapplied_cash_bill_payment_expense", "Unapplied cash bill payment expense"),
    ],
    "other_expense": [
        ("amortization", "Amortization"),
        ("depreciation", "Depreciation"),
        ("exchange_gain_or_loss", "Exchange gain or loss"),
        ("other_miscellaneous_expense", "Other miscellaneous expense"),
        ("penalties_and_settlements", "Penalties and settlements"),
    ],
    "cost_of_goods_sold": [
        ("cost_of_labor_cos", "Cost of labor - COS"),
        ("equipment_rental_cos", "Equipment rental - COS"),
        ("other_costs_of_service_cos", "Other costs of service - COS"),
        ("shipping_freight_delivery_cos", "Shipping, freight and delivery - COS"),
        ("supplies_and_materials_cos", "Supplies and materials - COS"),
    ],
}

TRANSACTION_KIND_PAYMENT = "payment"
TRANSACTION_KIND_EXPENSE = "expense"
TRANSACTION_KIND_OTHER = "other"

TRANSACTION_KIND_CHOICES = (
    (TRANSACTION_KIND_PAYMENT, "Payment"),
    (TRANSACTION_KIND_EXPENSE, "Expense"),
    (TRANSACTION_KIND_OTHER, "Other"),
)

SIDE_DEBIT = "debit"
SIDE_CREDIT = "credit"

SIDE_CHOICES = (
    (SIDE_DEBIT, "Debit"),
    (SIDE_CREDIT, "Credit"),
)
