import type { QbSelectOption } from "../components/expenses/qb/QbShell";
import { ACCOUNT_TYPE_GROUPS, accountTypeLabel } from "./bankAccountTypes";
import type { BankAccountRow } from "./bankAccounts";
import {
  type ChartAccountPickerContext,
  getPickerContextConfig,
} from "./chartAccountPickerContext";

const SUB_ACCOUNT_META_MAX = 28;

function isRootAccount(row: BankAccountRow, byId: Map<number, BankAccountRow>): boolean {
  return !row.parent_id || !byId.has(row.parent_id);
}

function truncateMeta(text: string, maxLen = SUB_ACCOUNT_META_MAX): string {
  if (text.length <= maxLen) return text;
  return `${text.slice(0, maxLen - 1).trimEnd()}…`;
}

function accountSubLabel(account: BankAccountRow, byId: Map<number, BankAccountRow>): string {
  if (account.parent_id && byId.has(account.parent_id)) {
    const parent = byId.get(account.parent_id)!;
    const parentName = account.parent_label || `${parent.code} ${parent.name}`;
    return truncateMeta(`Sub-account of ${parentName}`);
  }
  return account.account_type_label || accountTypeLabel(account.account_type);
}

function appendAccountBranch(
  account: BankAccountRow,
  childrenByParent: Map<number, BankAccountRow[]>,
  byId: Map<number, BankAccountRow>,
  options: QbSelectOption[],
  indentLevel: number,
): void {
  options.push({
    value: String(account.id),
    label: `${account.code} ${account.name}`,
    subLabel: accountSubLabel(account, byId),
    kind: "account",
    indentLevel,
  });
  const children = [...(childrenByParent.get(account.id) ?? [])].sort((a, b) => a.code.localeCompare(b.code));
  for (const child of children) {
    appendAccountBranch(child, childrenByParent, byId, options, indentLevel + 1);
  }
}

function sectionGroupByLabel(label: string) {
  return ACCOUNT_TYPE_GROUPS.find((group) => group.label === label);
}

/** Build QuickBooks-style hierarchical chart-of-account dropdown options. */
export function buildChartAccountTreeOptions(
  rows: BankAccountRow[],
  context: ChartAccountPickerContext = "default",
): QbSelectOption[] {
  const config = getPickerContextConfig(context);
  if (!rows.length) return [];

  const byId = new Map(rows.map((row) => [row.id, row]));
  const childrenByParent = new Map<number, BankAccountRow[]>();
  const byType = new Map<string, BankAccountRow[]>();

  for (const row of rows) {
    const typeList = byType.get(row.account_type) ?? [];
    typeList.push(row);
    byType.set(row.account_type, typeList);
    if (row.parent_id && byId.has(row.parent_id)) {
      const siblings = childrenByParent.get(row.parent_id) ?? [];
      siblings.push(row);
      childrenByParent.set(row.parent_id, siblings);
    }
  }

  const options: QbSelectOption[] = [];

  for (const sectionLabel of config.sectionOrder) {
    const section = sectionGroupByLabel(sectionLabel);
    if (!section) continue;

    const typeValues = config.typeOrderBySection[sectionLabel] ?? section.options.map((opt) => opt.value);
    const typeOptions = typeValues
      .map((value) => section.options.find((opt) => opt.value === value))
      .filter((opt): opt is (typeof section.options)[number] => Boolean(opt));

    let sectionStarted = false;

    for (const typeOpt of typeOptions) {
      const accounts = byType.get(typeOpt.value) ?? [];
      const roots = accounts.filter((row) => isRootAccount(row, byId)).sort((a, b) => a.code.localeCompare(b.code));
      if (!roots.length) continue;

      if (!sectionStarted) {
        options.push({
          value: `group:section:${section.label}`,
          label: section.label.replace(/_/g, " "),
          kind: "group",
          indentLevel: 0,
        });
        sectionStarted = true;
      }

      options.push({
        value: `group:type:${typeOpt.value}`,
        label: typeOpt.label,
        kind: "group",
        indentLevel: 1,
      });

      for (const root of roots) {
        appendAccountBranch(root, childrenByParent, byId, options, 2);
      }
    }
  }

  const included = new Set(options.filter((o) => o.kind === "account").map((o) => o.value));
  for (const row of [...rows].sort((a, b) => a.code.localeCompare(b.code))) {
    if (included.has(String(row.id))) continue;
    options.push({
      value: String(row.id),
      label: `${row.code} ${row.name}`,
      subLabel: accountSubLabel(row, byId),
      kind: "account",
      indentLevel: 2,
    });
  }

  return options;
}

export type { ChartAccountPickerContext };
