export type Point = { lat: number; lng: number; name: string };
export type Mode = 'mixed' | 'rail' | 'bus' | 'walk';
export type Travel = 'WALK' | 'BUS' | 'RAIL';
export type Source = 'demo' | 'live';
export type Observation = {
  status: 'available' | 'filling_fast' | 'full' | 'faulty' | 'unknown';
  fillPercent?: number;
  fetchedAt: number;
  sourceUpdatedAt?: number;
  sourceAgeKnown: boolean;
};
export type Machine = Point & {
  id: string;
  address: string;
  access: string;
  hours: { open: number; close: number } | 'always' | 'unknown';
  operating: Observation;
  capacity: Observation;
  source: Source;
};
export type Leg = {
  mode: Travel | 'RETURN';
  from: Point;
  to: Point;
  departure: number;
  arrival: number;
  distance: number;
  line?: string;
  instruction: string;
  path: [number, number][];
};
export type Journey = { legs: Leg[]; departure: number; arrival: number; source: Source };
export type RequestInput = {
  origin: Point;
  destination: Point;
  mode: Mode;
  returns: boolean;
  maxExtra: number;
  dwell: number;
  detours: 'endpoints' | 'rail' | 'any';
  departure: number;
  source: Source;
  excluded: string[];
};
export type Option = Journey & {
  id: string;
  machine?: Machine;
  extraMinutes: number;
  walkMinutes: number;
  extraBoardings: number;
  score: number;
  reason: string;
};
export type Plan = {
  baseline: Option;
  options: Option[];
  machines: Machine[];
  notices: string[];
  checkedAt: number;
  source: Source;
  rejected: Record<string, number>;
};

export class ProviderError extends Error {
  code: string;
  retryAfter?: number;
  constructor(code: string, message: string, retryAfter?: number) {
    super(message);
    this.name = 'ProviderError';
    this.code = code;
    this.retryAfter = retryAfter;
  }
}

export function distance(a: Point, b: Point): number {
  const rad = Math.PI / 180;
  const x = Math.sin((b.lat - a.lat) * rad / 2) ** 2 + Math.cos(a.lat * rad) * Math.cos(b.lat * rad) * Math.sin((b.lng - a.lng) * rad / 2) ** 2;
  return 6371000 * 2 * Math.atan2(Math.sqrt(x), Math.sqrt(1 - x));
}
export function isSingapore(p: Point): boolean {
  return Number.isFinite(p.lat) && Number.isFinite(p.lng) && p.lat >= 1.15 && p.lat <= 1.48 && p.lng >= 103.59 && p.lng <= 104.1;
}
export function boardings(j: Journey): number { return j.legs.filter(l => l.mode === 'BUS' || l.mode === 'RAIL').length; }
export function walking(j: Journey): number { return j.legs.filter(l => l.mode === 'WALK').reduce((n, l) => n + (l.arrival - l.departure) / 60000, 0); }
export function fresh(o: Observation, now: number): boolean {
  const times = [o.fetchedAt, ...(o.sourceUpdatedAt === undefined ? [] : [o.sourceUpdatedAt])];
  return o.sourceAgeKnown && times.every(t => Number.isFinite(t) && t <= now + 10000 && now - t <= 120000);
}
export function openThroughout(machine: Machine, arrival: number, dwell: number): boolean {
  if (machine.hours === 'always') return true;
  if (machine.hours === 'unknown') return false;
  const { open, close } = machine.hours;
  const localMinute = (time: number) => ((time / 60000 + 480) % 1440 + 1440) % 1440;
  const length = (close - open + 1440) % 1440;
  const elapsed = (localMinute(arrival) - open + 1440) % 1440;
  return length > 0 && elapsed < length && elapsed + dwell <= length;
}
export function eligibility(m: Machine, now: number, arrival: number, dwell: number): string | undefined {
  if (!fresh(m.operating, now) || !fresh(m.capacity, now)) return 'Status is stale or source age is unknown';
  if (m.operating.status !== 'available') return 'Machine is not reported operational';
  if (m.capacity.status !== 'available' || (m.capacity.fillPercent !== undefined && m.capacity.fillPercent >= 70)) return 'Machine is full, filling fast or capacity is unknown';
  if (!openThroughout(m, arrival, dwell)) return 'Access hours do not cover your return';
}
export function allowed(j: Journey, mode: Mode): boolean {
  return j.legs.every(l => l.mode === 'WALK' || l.mode === 'RETURN' || mode === 'mixed' || (mode === 'rail' && l.mode === 'RAIL') || (mode === 'bus' && l.mode === 'BUS'));
}
