export function timeIn(iso: string | null | undefined, tz = "UTC"): string {
  if (!iso) return "--:--";
  try {
    return new Intl.DateTimeFormat("en-GB", {
      hour: "2-digit",
      minute: "2-digit",
      hour12: false,
      timeZone: tz,
    }).format(new Date(iso));
  } catch {
    return new Date(iso).toISOString().slice(11, 16);
  }
}

export function dateIn(iso: string | null | undefined, tz = "UTC"): string {
  if (!iso) return "--";
  try {
    return new Intl.DateTimeFormat("en-GB", {
      day: "2-digit",
      month: "short",
      timeZone: tz,
    }).format(new Date(iso));
  } catch {
    return new Date(iso).toISOString().slice(0, 10);
  }
}

export function clock(iso: string | null | undefined): string {
  if (!iso) return "--:--:--";
  return new Date(iso).toLocaleTimeString("en-GB", { hour12: false });
}

export function money(amount: number | undefined, currency = "INR"): string {
  if (amount === undefined || amount === null) return "-";
  return `${currency} ${Math.round(amount).toLocaleString("en-IN")}`;
}

export function duration(minutes: number): string {
  const sign = minutes < 0 ? "-" : "";
  const abs = Math.abs(Math.round(minutes));
  const h = Math.floor(abs / 60);
  const m = abs % 60;
  return h ? `${sign}${h}h ${String(m).padStart(2, "0")}m` : `${sign}${m}m`;
}

export function signed(minutes: number): string {
  return `${minutes > 0 ? "+" : ""}${Math.round(minutes)}`;
}

export function seconds(value: number): string {
  return `${value.toFixed(1)}s`;
}

export function titleise(value: string): string {
  return value
    .replace(/[_.]/g, " ")
    .toLowerCase()
    .replace(/^./, (c) => c.toUpperCase());
}
