export interface Store {
  get<T>(key: string, now?: number): Promise<T | undefined>;
  set(key: string, value: unknown, expires: number): Promise<void>;
  claim(key: string, owner: string, expires: number, now: number): Promise<boolean>;
  unclaim(key: string, owner: string): Promise<void>;
  acquire(key: string, interval: number, concurrency: number, budget: number, now: number, lease: number): Promise<boolean>;
  release(key: string, lease: number): Promise<void>;
  cooldown(key: string, until: number): Promise<void>;
  state(key: string): Promise<{ cooldown: number; count: number; day: string } | undefined>;
}

export class D1Store implements Store {
  db: D1Database;
  constructor(db: D1Database) { this.db = db; }
  async get<T>(key: string, now = Date.now()): Promise<T | undefined> {
    const row = await this.db.prepare('SELECT value FROM cache WHERE key = ? AND expires > ?').bind(key, now).first<{ value: string }>();
    return row ? JSON.parse(row.value) as T : undefined;
  }
  async set(key: string, value: unknown, expires: number) {
    await this.db.prepare('INSERT INTO cache(key,value,expires) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,expires=excluded.expires').bind(key, JSON.stringify(value), expires).run();
  }
  async claim(key: string, owner: string, expires: number, now: number) {
    const row = await this.db.prepare('INSERT INTO leases(key,owner,expires) VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET owner=excluded.owner,expires=excluded.expires WHERE leases.expires <= ? RETURNING owner').bind(key, owner, expires, now).first();
    return !!row;
  }
  async unclaim(key: string, owner: string) { await this.db.prepare('DELETE FROM leases WHERE key=? AND owner=?').bind(key, owner).run(); }
  async acquire(key: string, interval: number, concurrency: number, budget: number, now: number, lease: number) {
    await this.db.prepare('INSERT OR IGNORE INTO provider_control(key) VALUES(?)').bind(key).run();
    const day = new Date(now).toISOString().slice(0, 10);
    const row = await this.db.prepare(`UPDATE provider_control SET next_at=?, day=?, count=CASE WHEN day=? THEN count+1 ELSE 1 END,
      slot0=CASE WHEN slot0<=? THEN ? ELSE slot0 END,
      slot1=CASE WHEN slot0>? THEN ? ELSE slot1 END
      WHERE key=? AND next_at<=? AND cooldown<=? AND (day!=? OR count<?)
      AND (slot0<=? OR (?=2 AND slot1<=?)) RETURNING key`).bind(now + interval, day, day, now, lease, now, lease, key, now, now, day, budget, now, concurrency, now).first();
    return !!row;
  }
  async release(key: string, lease: number) {
    await this.db.prepare('UPDATE provider_control SET slot0=CASE WHEN slot0=? THEN 0 ELSE slot0 END,slot1=CASE WHEN slot1=? THEN 0 ELSE slot1 END WHERE key=?').bind(lease, lease, key).run();
  }
  async cooldown(key: string, until: number) {
    await this.db.prepare('INSERT INTO provider_control(key,cooldown) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET cooldown=MAX(cooldown,excluded.cooldown)').bind(key, until).run();
  }
  async state(key: string) { return await this.db.prepare('SELECT cooldown,count,day FROM provider_control WHERE key=?').bind(key).first<{ cooldown: number; count: number; day: string }>() ?? undefined; }
}

// Deterministic in-memory implementation for tests and isolated demo requests only.
export class MemoryStore implements Store {
  values = new Map<string, { value: unknown; expires: number }>();
  leases = new Map<string, { owner: string; expires: number }>();
  controls = new Map<string, { next: number; cooldown: number; day: string; count: number; slots: number[] }>();
  async get<T>(key: string, now = Date.now()) { const v = this.values.get(key); return v && v.expires > now ? v.value as T : undefined; }
  async set(key: string, value: unknown, expires: number) { this.values.set(key, { value, expires }); }
  async claim(key: string, owner: string, expires: number, now: number) { const old = this.leases.get(key); if (old && old.expires > now) return false; this.leases.set(key, { owner, expires }); return true; }
  async unclaim(key: string, owner: string) { if (this.leases.get(key)?.owner === owner) this.leases.delete(key); }
  async acquire(key: string, interval: number, concurrency: number, budget: number, now: number, lease: number) {
    const day = new Date(now).toISOString().slice(0, 10);
    const c = this.controls.get(key) ?? { next: 0, cooldown: 0, day, count: 0, slots: [0, 0] };
    this.controls.set(key, c);
    if (c.day !== day) { c.day = day; c.count = 0; }
    const slot = c.slots.slice(0, concurrency).findIndex(t => t <= now);
    if (c.next > now || c.cooldown > now || c.count >= budget || slot < 0) return false;
    c.next = now + interval; c.count++; c.slots[slot] = lease; return true;
  }
  async release(key: string, lease: number) { const c = this.controls.get(key); if (c) c.slots = c.slots.map(t => t === lease ? 0 : t); }
  async cooldown(key: string, until: number) { const c = this.controls.get(key) ?? { next: 0, cooldown: 0, day: '', count: 0, slots: [0, 0] }; c.cooldown = Math.max(c.cooldown, until); this.controls.set(key, c); }
  async state(key: string) { return this.controls.get(key); }
}
