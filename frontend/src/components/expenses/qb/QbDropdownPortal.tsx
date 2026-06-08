import { type ReactNode, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { cn } from "../../../lib/utils";

type QbDropdownPortalProps = {
  open: boolean;
  triggerRef: React.RefObject<HTMLElement | null>;
  children: ReactNode;
  className?: string;
  minWidth?: number;
  align?: "left" | "right";
  panelHeightEstimate?: number;
};

function computeStyle(
  trigger: HTMLElement,
  minWidth: number,
  align: "left" | "right",
  panelHeightEstimate: number,
): React.CSSProperties {
  const rect = trigger.getBoundingClientRect();
  const gap = 4;
  const padding = 8;
  const panelWidth = Math.max(rect.width, minWidth);

  let left = align === "right" ? rect.right - panelWidth : rect.left;
  left = Math.max(padding, Math.min(left, window.innerWidth - panelWidth - padding));

  const spaceBelow = window.innerHeight - rect.bottom;
  const openUp = spaceBelow < panelHeightEstimate && rect.top > panelHeightEstimate;
  const top = openUp ? rect.top - gap : rect.bottom + gap;

  return {
    position: "fixed",
    left,
    top,
    width: panelWidth,
    transform: openUp ? "translateY(-100%)" : undefined,
    zIndex: 60,
  };
}

export function QbDropdownPortal({
  open,
  triggerRef,
  children,
  className,
  minWidth = 240,
  align = "left",
  panelHeightEstimate = 280,
}: QbDropdownPortalProps) {
  const [style, setStyle] = useState<React.CSSProperties | null>(null);

  useEffect(() => {
    if (!open) {
      setStyle(null);
      return;
    }

    const updatePosition = () => {
      const trigger = triggerRef.current;
      if (!trigger) return;
      setStyle(computeStyle(trigger, minWidth, align, panelHeightEstimate));
    };

    updatePosition();
    const frame = requestAnimationFrame(updatePosition);
    window.addEventListener("scroll", updatePosition, true);
    window.addEventListener("resize", updatePosition);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", updatePosition, true);
      window.removeEventListener("resize", updatePosition);
    };
  }, [open, triggerRef, minWidth, align, panelHeightEstimate]);

  if (!open || !style) return null;

  return createPortal(
    <div style={style} className={cn("rounded border border-slate-200 bg-white shadow-lg", className)}>
      {children}
    </div>,
    document.body,
  );
}
