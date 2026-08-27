import { createContext, useContext, useMemo, useState } from "react";
import type { ReactNode } from "react";

export const DEFAULT_TRIP = "TRIP-BOM-LHR-001";

const TripContext = createContext<{ code: string; setCode: (code: string) => void }>({
  code: DEFAULT_TRIP,
  setCode: () => {},
});

/** Remembers whichever trip the operator last opened so the nav stays useful. */
export function TripProvider({ children }: { children: ReactNode }) {
  const [code, setCode] = useState(DEFAULT_TRIP);
  const value = useMemo(() => ({ code, setCode }), [code]);
  return <TripContext.Provider value={value}>{children}</TripContext.Provider>;
}

export const useCurrentTrip = () => useContext(TripContext);
