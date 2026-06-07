/** Strip grouping separators and whitespace for API / math (keeps leading minus). */
export function parseAmountInput(value: string): string {
  const trimmed = value.replace(/,/g, "").trim();
  if (!trimmed) return "";
  const negative = trimmed.startsWith("-");
  const body = (negative ? trimmed.slice(1) : trimmed).trim();
  if (!body || body === ".") return negative ? "-" : "";
  return negative ? `-${body}` : body;
}

/** Format a numeric value for display with thousands separators and 2 decimals. */
export function formatAmountDisplay(value: string | number | null | undefined): string {
  const numeric = Number(parseAmountInput(String(value ?? "")));
  if (!Number.isFinite(numeric)) {
    return String(value ?? "");
  }
  return new Intl.NumberFormat("en-US", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(numeric);
}

/** Format partial user input safely while typing (allows trailing decimal and minus). */
export function formatAmountWhileTyping(raw: string): string {
  const trimmed = raw.trimStart();
  const negative = trimmed.startsWith("-");
  const stripped = trimmed.replace(/^-/, "").replace(/,/g, "");
  if (!stripped) return negative ? "-" : "";
  if (stripped === ".") return negative ? "-0." : "0.";
  if (stripped.endsWith(".")) {
    const intPart = stripped.slice(0, -1);
    if (!intPart) return negative ? "-0." : "0.";
    const intNum = Number(intPart);
    if (!Number.isFinite(intNum)) return raw;
    const formatted = `${new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 }).format(intNum)}.`;
    return negative ? `-${formatted}` : formatted;
  }
  const parts = stripped.split(".");
  const intPart = parts[0] ?? "";
  const decPart = parts[1];
  if (!intPart && decPart === undefined) return negative ? "-" : "";
  const intNum = Number(intPart || "0");
  if (!Number.isFinite(intNum)) return raw;
  const formattedInt = new Intl.NumberFormat("en-US", { maximumFractionDigits: 0 }).format(intNum);
  const formatted =
    decPart === undefined ? formattedInt : `${formattedInt}.${decPart.slice(0, 2)}`;
  return negative ? `-${formatted}` : formatted;
}
