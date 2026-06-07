import { useEffect, useState } from "react";

import { formatAmountWhileTyping, parseAmountInput } from "../lib/numberFormat";
import { Input } from "./ui";

type Props = {
  value: string;
  onChange: (parsed: string) => void;
  placeholder?: string;
  disabled?: boolean;
  className?: string;
  id?: string;
  "aria-invalid"?: boolean;
};

export function AmountInput({ value, onChange, placeholder = "0.00", disabled, className, id, "aria-invalid": ariaInvalid }: Props) {
  const [display, setDisplay] = useState(() => (value ? formatAmountWhileTyping(value) : ""));

  useEffect(() => {
    setDisplay((prev) => {
      const fromProp = value ? formatAmountWhileTyping(value) : "";
      return parseAmountInput(prev) === parseAmountInput(fromProp) ? prev : fromProp;
    });
  }, [value]);

  return (
    <Input
      id={id}
      inputMode="decimal"
      placeholder={placeholder}
      disabled={disabled}
      className={className}
      aria-invalid={ariaInvalid}
      value={display}
      onChange={(event) => {
        const next = formatAmountWhileTyping(event.target.value);
        setDisplay(next);
        onChange(parseAmountInput(next));
      }}
      onBlur={() => {
        const parsed = parseAmountInput(display);
        if (parsed) {
          const formatted = formatAmountWhileTyping(parsed.includes(".") ? parsed : `${parsed}.00`);
          setDisplay(formatted.endsWith(".") ? `${formatted}00` : formatted);
          onChange(parsed);
        }
      }}
    />
  );
}
