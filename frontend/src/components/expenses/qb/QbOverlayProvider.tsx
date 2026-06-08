import { createContext, type ReactNode, useCallback, useContext, useId, useMemo, useState } from "react";

type OverlayContextValue = {
  openId: string | null;
  requestOpen: (id: string) => void;
  requestClose: (id: string) => void;
};

const OverlayContext = createContext<OverlayContextValue | null>(null);

export function QbOverlayProvider({ children }: { children: ReactNode }) {
  const [openId, setOpenId] = useState<string | null>(null);
  const requestOpen = useCallback((id: string) => setOpenId(id), []);
  const requestClose = useCallback((id: string) => {
    setOpenId((current) => (current === id ? null : current));
  }, []);
  const value = useMemo(() => ({ openId, requestOpen, requestClose }), [openId, requestOpen, requestClose]);
  return <OverlayContext.Provider value={value}>{children}</OverlayContext.Provider>;
}

export function useQbOverlayControl() {
  const ctx = useContext(OverlayContext);
  const id = useId();
  const [localOpen, setLocalOpen] = useState(false);
  const managed = ctx !== null;
  const open = managed ? ctx.openId === id : localOpen;

  const setOpen = useCallback(
    (next: boolean) => {
      if (managed) {
        if (next) ctx.requestOpen(id);
        else ctx.requestClose(id);
      } else {
        setLocalOpen(next);
      }
    },
    [managed, ctx, id],
  );

  return { open, setOpen };
}
