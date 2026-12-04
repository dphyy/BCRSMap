export type Point = { lat: number; lng: number; name: string };
export type Mode = "mixed" | "rail" | "bus" | "walk";
export type Source = "demo" | "live";
export type Observation = {
  status: "available" | "full" | "filling_fast" | "faulty" | "unknown";
  fillPercent?: number;
  fetchedAt: number;
  sourceUpdatedAt?: number;
};
export type Machine = Point & {
  id: string;
  address: string;
  access: string;
  hours: "always" | "unknown" | { open: number; close: number };
  operating: Observation;
  capacity: Observation;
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
  baseline: Option;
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
  maxExtra: number;
  dwell: number;
  detours: "endpoints" | "rail" | "any";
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
  return [m.operating, m.capacity].every(
    (s) =>
      s.sourceUpdatedAt != null &&
      [s.sourceUpdatedAt, s.fetchedAt].every(
        (t) => now - t >= -10000 && now - t <= 120000,
      ),
  );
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
