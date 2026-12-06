export type Point = { lat: number; lng: number; name: string };
export type Mode = "mixed" | "rail" | "bus" | "walk";
export type Source = "demo" | "live";
export type Observation = {
  status: "available" | "full" | "filling_fast" | "faulty" | "unknown";
  fillPercent?: number;
  fetchedAt: number;
  sourceUpdatedAt?: number;
  basis?: "telemetry" | "website";
  websiteCheckedAt?: number;
};
type DailyHours = { open: number; close: number };
export type Machine = Point & {
  id: string;
  address: string;
  access: string;
  hours:
    | "always"
    | "unlisted"
    | "unknown"
    | DailyHours
    | {
        days: (DailyHours | "always" | null)[];
        holiday: DailyHours | "always" | null;
      };
  operating: Observation;
  capacity: Observation;
  statusLabel?: string;
  locationBasis?: "machine" | "address";
  source: Source;
};
export type Leg = {
  mode: "WALK" | "BUS" | "RAIL" | "RETURN";
  origin: Point;
  destination: Point;
  departure: number;
  arrival: number;
  distance: number;
  instruction: string;
  path: [number, number][];
  line?: string;
};
export type Option = {
  id: string;
  departure: number;
  arrival: number;
  legs: Leg[];
  source: Source;
  machine?: Machine;
  extraMinutes: number;
  walkMinutes: number;
  extraBoardings: number;
  reason: string;
};
export type Plan = {
  availabilityError?: boolean;
  baseline: Option | null;
  nearbyDetails?: {
    machine: Machine;
    reason: "directions_unavailable" | "outside_hours" | "hours_unknown";
  }[];
  options: Option[];
  machines: Machine[];
  notices: string[];
  rejected: Record<string, number>;
  checkedAt: number;
  source: Source;
};
export type Input = {
  origin: Point;
  destination: Point;
  source: Source;
  mode: Mode;
  returns: boolean;
  nearest: boolean;
  dwell: number | null;
  detours: "endpoints" | "transfers" | "rail" | "any";
  excluded: string[];
};
export const initialOrigin: Point = {
  name: "Orchard MRT",
  lat: 1.3048,
  lng: 103.8318,
};
export const initialDestination: Point = {
  name: "Raffles Place MRT",
  lat: 1.2839,
  lng: 103.8515,
};
export const duration = (o: Option) =>
  Math.ceil((o.arrival - o.departure) / 60000);
export const time = (ms: number) =>
  new Date(ms).toLocaleTimeString("en-SG", {
    hour: "numeric",
    minute: "2-digit",
    timeZone: "Asia/Singapore",
  });
export function isFresh(m: Machine, now: number) {
  return [m.operating, m.capacity].every((s) => {
    const checked =
      s.basis === "website" ? s.websiteCheckedAt : s.sourceUpdatedAt;
    if (checked == null) return false;
    const times = [checked, s.fetchedAt];
    if (s.sourceUpdatedAt != null) times.push(s.sourceUpdatedAt);
    return times.every((t) => now - t >= -10000 && now - t <= 120000);
  });
}
export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init);
  let body;
  try {
    body = await response.json();
  } catch {
    throw new Error(
      "The server could not be reached. Check that BCRSMap is running.",
    );
  }
  if (!response.ok)
    throw new Error(body.message || "Something went wrong. Please try again.");
  return body;
}

export async function searchPlan(
  input: Input,
  signal: AbortSignal,
  onPreview: (option: Option | null) => void,
): Promise<Plan> {
  const response = await fetch("/api/plan", {
    method: "POST",
    signal,
    headers: {
      "Content-Type": "application/json",
      Accept: "application/x-ndjson",
    },
    body: JSON.stringify(input),
  });
  if (!response.headers.get("content-type")?.includes("application/x-ndjson")) {
    const body = await response.json();
    if (!response.ok)
      throw new Error(body.message || "Unable to plan this journey.");
    return body;
  }
  const reader = response
    .body!.pipeThrough(new TextDecoderStream())
    .getReader();
  let buffer = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      buffer += value;
      let newline;
      while ((newline = buffer.indexOf("\n")) >= 0) {
        const event = JSON.parse(buffer.slice(0, newline));
        buffer = buffer.slice(newline + 1);
        if (event.error) throw new Error(event.error);
        if (event.plan) return event.plan;
        if (event.previewWithdrawn) onPreview(null);
        else if (event.preview) onPreview(event.preview);
      }
    }
  } finally {
    reader.releaseLock();
  }
  throw new Error("The search was interrupted. Please try again.");
}
