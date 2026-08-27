import { createContext, ReactNode, useContext, useEffect, useState } from "react";

import { api, setApiTravellerScope } from "./api";
import type { TravellerProfile } from "../types";

type ScopeValue = {
  travellers: TravellerProfile[];
  travellerId: string;
  setTravellerId: (id: string) => void;
};

const ScopeContext = createContext<ScopeValue>({
  travellers: [],
  travellerId: "",
  setTravellerId: () => undefined,
});

export function TravellerScopeProvider({ children }: { children: ReactNode }) {
  const [travellers, setTravellers] = useState<TravellerProfile[]>([]);
  const [travellerId, setStoredTravellerId] = useState(
    window.localStorage.getItem("tdc-traveller-scope") ?? "",
  );

  useEffect(() => {
    api.travellers().then((rows) => {
      setTravellers(rows);
      if (travellerId && !rows.some((row) => row.id === travellerId)) {
        setApiTravellerScope("");
        setStoredTravellerId("");
      }
    });
  }, []);

  const setTravellerId = (id: string) => {
    setApiTravellerScope(id);
    setStoredTravellerId(id);
    window.localStorage.setItem("tdc-traveller-scope", id);
  };

  useEffect(() => setApiTravellerScope(travellerId), [travellerId]);

  return (
    <ScopeContext.Provider value={{ travellers, travellerId, setTravellerId }}>
      {children}
    </ScopeContext.Provider>
  );
}

export const useTravellerScope = () => useContext(ScopeContext);

