import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { Link, NavLink, Navigate, Route, Routes, useParams } from "react-router-dom";

import MyTrips from "./pages/customer/MyTrips";
import TripView from "./pages/customer/TripView";

import Audit from "./pages/company/Audit";
import OpsBoard from "./pages/company/OpsBoard";
import Overview from "./pages/company/Overview";
import RecoveryView from "./pages/company/RecoveryView";
import Simulator from "./pages/company/Simulator";
import TripDetail from "./pages/company/TripDetail";

import ProfilePanel from "./components/customer/ProfilePanel";
import { api } from "./lib/api";
import { TripProvider, useCurrentTrip } from "./lib/trip-context";
import {
  TravellerScopeProvider,
  useTravellerScope,
} from "./lib/traveller-scope";

function TravellerSelector({ allowAll = false }: { allowAll?: boolean }) {
  const { travellers, travellerId, setTravellerId } = useTravellerScope();
  return (
    <select
      aria-label={allowAll ? "Staff traveller scope" : "Traveller profile"}
      className="field max-w-[15rem] py-2 text-xs"
      value={travellerId}
      onChange={(event) => setTravellerId(event.target.value)}
    >
      {allowAll && <option value="">All travellers</option>}
      {travellers.map((traveller) => (
        <option key={traveller.id} value={traveller.id}>
          {traveller.full_name} · {traveller.loyalty_tier}
        </option>
      ))}
    </select>
  );
}

function TripSync({ children }: { children: ReactNode }) {
  const { code } = useParams();
  const { setCode } = useCurrentTrip();
  useEffect(() => {
    if (code) setCode(code);
  }, [code, setCode]);
  return <>{children}</>;
}

function ScopeTripSync() {
  const { travellerId } = useTravellerScope();
  const { setCode } = useCurrentTrip();

  useEffect(() => {
    let active = true;
    api.trips().then((trips) => {
      if (active && trips[0]) setCode(trips[0].code);
    }).catch(() => {
      // Individual pages already surface API errors; keep navigation usable.
    });
    return () => {
      active = false;
    };
  }, [travellerId, setCode]);

  return null;
}

/* -------------------------------------------------------------------- */
/* Traveller-facing. Warm, roomy, no jargon, one thing to do at a time.  */
/* -------------------------------------------------------------------- */
function CustomerShell({ children }: { children: ReactNode }) {
  const { code } = useCurrentTrip();
  const [profileOpen, setProfileOpen] = useState(false);
  // Saving from the profile changes what the pages below are showing, so force
  // them to refetch by remounting on a key rather than threading callbacks.
  const [revision, setRevision] = useState(0);
  const { travellers, travellerId, setTravellerId } = useTravellerScope();
  useEffect(() => {
    if (!travellerId && travellers[0]) setTravellerId(travellers[0].id);
  }, [travellers, travellerId, setTravellerId]);

  return (
    <div className="min-h-screen bg-sand">
      <ScopeTripSync />
      <header className="border-b border-rule/70">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-5 py-4 sm:px-8">
          <Link to="/" className="flex items-center gap-2.5">
            <span className="flex h-7 w-7 items-center justify-center rounded-full bg-ink font-mono text-[10px] font-semibold text-white">
              TD
            </span>
            <span className="font-display text-base font-semibold tracking-tight">Concierge</span>
          </Link>
          <div className="flex items-center gap-5">
            <TravellerSelector />
            <Link
              to="/company"
              className="font-mono text-[11px] uppercase tracking-[0.16em] text-slate-muted transition-colors hover:text-accent"
            >
              Staff view →
            </Link>
            <button
              type="button"
              onClick={() => setProfileOpen(true)}
              aria-label="Open your profile"
              className="flex h-9 w-9 items-center justify-center rounded-full border border-rule bg-linen transition-colors hover:border-accent"
            >
              <svg viewBox="0 0 24 24" className="h-[18px] w-[18px] fill-none stroke-ink" strokeWidth="1.6">
                <circle cx="12" cy="8.5" r="3.75" />
                <path d="M4.5 20c0-3.6 3.35-6.25 7.5-6.25S19.5 16.4 19.5 20" strokeLinecap="round" />
              </svg>
            </button>
          </div>
        </div>
      </header>

      <main key={`${revision}-${travellerId}`} className="px-5 py-8 sm:px-8 sm:py-12">
        {children}
      </main>

      <ProfilePanel
        tripCode={code}
        open={profileOpen}
        onClose={() => setProfileOpen(false)}
        onSaved={() => setRevision((n) => n + 1)}
      />

      <footer className="mx-auto max-w-5xl px-5 py-10 sm:px-8">
        <p className="border-t border-rule/70 pt-6 text-xs text-slate-muted">
          We watch your flights continuously and act on your rules. Nothing above your limit is
          booked without asking you first.
        </p>
      </footer>
    </div>
  );
}

/* -------------------------------------------------------------------- */
/* Company-facing. Dense, technical, the control-tower strip language.   */
/* -------------------------------------------------------------------- */
const COMPANY_NAV: { to: (code: string) => string; label: string; hint: string; end: boolean }[] = [
  { to: () => "/company", label: "Overview", hint: "Business metrics", end: true },
  { to: () => "/company/operations", label: "Operations", hint: "Live trip board", end: false },
  { to: (c: string) => `/company/trips/${c}`, label: "Trip", hint: "Itinerary detail", end: true },
  {
    to: (c: string) => `/company/trips/${c}/recovery`,
    label: "Recovery",
    hint: "Run timeline",
    end: false,
  },
  { to: () => "/company/audit", label: "Audit", hint: "Log and technical metrics", end: false },
  { to: () => "/company/simulator", label: "Simulator", hint: "Inject scenarios", end: false },
];

function CompanyShell({ children }: { children: ReactNode }) {
  const { code } = useCurrentTrip();
  const { travellerId } = useTravellerScope();

  return (
    <div className="min-h-screen bg-paper lg:flex">
      <ScopeTripSync />
      <aside className="border-b border-rule bg-white lg:min-h-screen lg:w-60 lg:shrink-0 lg:border-b-0 lg:border-r">
        <div className="flex items-center gap-2.5 px-5 py-5">
          <span className="flex h-8 w-8 items-center justify-center rounded bg-ink font-mono text-xs font-semibold text-white">
            TD
          </span>
          <div>
            <p className="font-display text-sm font-semibold leading-tight">Disruption</p>
            <p className="font-display text-sm font-semibold leading-tight">Concierge</p>
            <p className="font-mono text-[10px] uppercase tracking-wider text-slate-muted">
              staff console
            </p>
          </div>
        </div>

        <nav className="flex gap-1 overflow-x-auto px-3 pb-3 lg:flex-col lg:overflow-visible">
          {COMPANY_NAV.map((item) => (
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

        <div className="border-t border-rule px-4 py-4">
          <p className="mb-2 font-mono text-[10px] uppercase tracking-wider text-slate-muted">
            Data scope
          </p>
          <TravellerSelector allowAll />
        </div>

        <div className="hidden px-5 pb-6 pt-3 lg:block">
          <Link
            to="/"
            className="font-mono text-[11px] uppercase tracking-[0.16em] text-slate-muted transition-colors hover:text-accent"
          >
            ← Traveller view
          </Link>
          <p className="mt-4 font-mono text-[11px] leading-relaxed text-slate-muted">
            Timing, policy, scoring and state are deterministic. AI writes the explanations only.
          </p>
        </div>
      </aside>

      <main key={travellerId || "all"} className="min-w-0 flex-1 px-5 py-6 lg:px-10 lg:py-8">
        {children}
      </main>
    </div>
  );
}

export default function App() {
  return (
    <TravellerScopeProvider>
      <TripProvider>
        <Routes>
        {/* traveller */}
        <Route
          path="/"
          element={
            <CustomerShell>
              <MyTrips />
            </CustomerShell>
          }
        />
        <Route
          path="/trip/:code"
          element={
            <CustomerShell>
              <TripSync>
                <TripView />
              </TripSync>
            </CustomerShell>
          }
        />

        {/* staff */}
        <Route
          path="/company"
          element={
            <CompanyShell>
              <Overview />
            </CompanyShell>
          }
        />
        <Route
          path="/company/operations"
          element={
            <CompanyShell>
              <OpsBoard />
            </CompanyShell>
          }
        />
        <Route
          path="/company/trips/:code"
          element={
            <CompanyShell>
              <TripSync>
                <TripDetail />
              </TripSync>
            </CompanyShell>
          }
        />
        <Route
          path="/company/trips/:code/recovery"
          element={
            <CompanyShell>
              <TripSync>
                <RecoveryView />
              </TripSync>
            </CompanyShell>
          }
        />
        <Route
          path="/company/trips/:code/recovery/:runId"
          element={
            <CompanyShell>
              <TripSync>
                <RecoveryView />
              </TripSync>
            </CompanyShell>
          }
        />
        <Route
          path="/company/audit"
          element={
            <CompanyShell>
              <Audit />
            </CompanyShell>
          }
        />
        <Route
          path="/company/simulator"
          element={
            <CompanyShell>
              <Simulator />
            </CompanyShell>
          }
        />

        <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </TripProvider>
    </TravellerScopeProvider>
  );
}
