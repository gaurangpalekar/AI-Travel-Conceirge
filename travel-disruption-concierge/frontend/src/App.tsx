import { useEffect } from "react";
import type { ReactNode } from "react";
import { NavLink, Navigate, Route, Routes, useParams } from "react-router-dom";

import Dashboard from "./pages/Dashboard";
import DemoControls from "./pages/DemoControls";
import Operations from "./pages/Operations";
import PolicySettings from "./pages/PolicySettings";
import RecoveryView from "./pages/RecoveryView";
import TripDetail from "./pages/TripDetail";
import { TripProvider, useCurrentTrip } from "./lib/trip-context";

function TripSync({ children }: { children: ReactNode }) {
  const { code } = useParams();
  const { setCode } = useCurrentTrip();
  useEffect(() => {
    if (code) setCode(code);
  }, [code, setCode]);
  return <>{children}</>;
}

const NAV = [
  { to: () => "/", label: "Dashboard", hint: "All monitored trips", end: true },
  { to: (c: string) => `/trips/${c}`, label: "Trip", hint: "Itinerary and connections", end: true },
  { to: (c: string) => `/trips/${c}/recovery`, label: "Recovery", hint: "Live timeline", end: false },
  { to: (c: string) => `/trips/${c}/policy`, label: "Policy", hint: "Rules and weights", end: false },
  { to: () => "/ops", label: "Operations", hint: "Metrics and audit", end: false },
  { to: () => "/demo", label: "Demo", hint: "Scenarios and failures", end: false },
];

function Shell() {
  const { code } = useCurrentTrip();

  return (
    <div className="min-h-screen lg:flex">
      <aside className="border-b border-rule bg-white lg:min-h-screen lg:w-60 lg:shrink-0 lg:border-b-0 lg:border-r">
        <div className="flex items-center gap-2.5 px-5 py-5">
          <span className="flex h-8 w-8 items-center justify-center rounded bg-ink font-mono text-xs font-semibold text-white">
            TD
          </span>
          <div>
            <p className="font-display text-sm font-semibold leading-tight">Disruption</p>
            <p className="font-display text-sm font-semibold leading-tight">Concierge</p>
          </div>
        </div>

        <nav className="flex gap-1 overflow-x-auto px-3 pb-3 lg:flex-col lg:overflow-visible">
          {NAV.map((item) => (
            <NavLink
              key={item.label}
              to={item.to(code)}
              end={item.end}
              className={({ isActive }) =>
                `shrink-0 rounded-md px-3 py-2 transition-colors ${
                  isActive ? "bg-accent-soft text-accent" : "text-slate hover:bg-strip"
                }`
              }
            >
              <span className="font-display text-sm font-semibold">{item.label}</span>
              <span className="hidden text-[11px] text-slate-muted lg:block">{item.hint}</span>
            </NavLink>
          ))}
        </nav>

        <p className="hidden px-5 pb-6 pt-3 font-mono text-[11px] leading-relaxed text-slate-muted lg:block">
          Timing, policy, scoring and state are deterministic. AI writes the explanations only.
        </p>
      </aside>

      <main className="min-w-0 flex-1 px-5 py-6 lg:px-10 lg:py-8">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route
            path="/trips/:code"
            element={
              <TripSync>
                <TripDetail />
              </TripSync>
            }
          />
          <Route
            path="/trips/:code/recovery"
            element={
              <TripSync>
                <RecoveryView />
              </TripSync>
            }
          />
          <Route
            path="/trips/:code/recovery/:runId"
            element={
              <TripSync>
                <RecoveryView />
              </TripSync>
            }
          />
          <Route
            path="/trips/:code/policy"
            element={
              <TripSync>
                <PolicySettings />
              </TripSync>
            }
          />
          <Route path="/ops" element={<Operations />} />
          <Route path="/demo" element={<DemoControls />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
}

export default function App() {
  return (
    <TripProvider>
      <Shell />
    </TripProvider>
  );
}
