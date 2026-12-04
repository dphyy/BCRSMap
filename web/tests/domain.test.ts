import { test } from 'node:test';
import assert from 'node:assert/strict';
import { fresh, openThroughout, eligibility, type Machine } from '../lib/bcrs/domain.ts';
import { MemoryStore } from '../lib/bcrs/store.ts';
import { cached, Network, retryDelay } from '../lib/bcrs/network.ts';

const now = Date.parse('2026-12-05T04:00:00Z');
const observation = { status: 'available' as const, fetchedAt: now, sourceUpdatedAt: now, sourceAgeKnown: true };
const machine: Machine = { id: 'test', name: 'Test', address: '', access: '', lat: 1.3, lng: 103.8, hours: 'always', operating: observation, capacity: observation, source: 'demo' };
test('a new fetch cannot freshen old telemetry or unknown source age', () => {
  assert.equal(fresh({ ...observation, sourceUpdatedAt: now - 121000 }, now), false);
  assert.equal(fresh({ ...observation, sourceAgeKnown: false }, now), false);
  assert.equal(fresh({ ...observation, sourceUpdatedAt: now + 60000 }, now), false);
});
test('operating and capacity state have independent freshness', () => {
  assert.match(eligibility({ ...machine, operating: { ...observation, fetchedAt: now - 121000 } }, now, now, 3)!, /stale/);
  assert.ok(eligibility({ ...machine, capacity: { ...observation, status: 'full' } }, now, now, 3));
});
test('opening hours cover the entire return, including overnight hours', () => {
  const overnight = { ...machine, hours: { open: 22 * 60, close: 2 * 60 } };
  assert.equal(openThroughout(overnight, Date.parse('2026-12-05T17:55:00Z'), 3), true);
  assert.equal(openThroughout(overnight, Date.parse('2026-12-05T17:59:00Z'), 3), false);
  assert.equal(openThroughout({ ...machine, hours: 'unknown' }, now, 3), false);
});
test('shared store enforces rate, concurrency, cooldown and daily budget', async () => {
  const s = new MemoryStore();
  assert.equal(await s.acquire('x', 1000, 1, 2, now, now + 11000), true);
  assert.equal(await s.acquire('x', 1000, 1, 2, now + 1001, now + 12000), false);
  await s.release('x', now + 11000);
  assert.equal(await s.acquire('x', 1000, 1, 2, now + 1001, now + 12000), true);
  await s.release('x', now + 12000);
  assert.equal(await s.acquire('x', 1000, 1, 2, now + 3000, now + 14000), false);
  await s.cooldown('y', now + 10000);
  assert.equal(await s.acquire('y', 1000, 1, 2, now, now + 11000), false);
});
test('simultaneous cache misses share one successful request', async () => {
  const s = new MemoryStore(); let calls = 0;
  const loader = async () => { calls++; await new Promise(r => setTimeout(r, 10)); return { result: 1 }; };
  const [a,b] = await Promise.all([cached(s,'same',1000,loader),cached(s,'same',1000,loader)]);
  assert.deepEqual(a,b); assert.equal(calls,1);
});
test('Retry-After supports seconds and dates', () => {
  assert.equal(retryDelay('60', now),60000);
  assert.equal(retryDelay(new Date(now+60000).toUTCString(),now),60000);
});
test('403 is not retried; 429 creates provider-wide cooldown', async () => {
  let calls = 0; const s = new MemoryStore();
  const n = new Network(s, (async () => { calls++; return new Response('',{status:403}); }) as typeof fetch);
  await assert.rejects(n.json('bcrs','https://example.test'), /access/); assert.equal(calls,1);
  const s2 = new MemoryStore(); const n2 = new Network(s2, (async () => new Response('',{status:429,headers:{'retry-after':'60'}})) as typeof fetch);
  await assert.rejects(n2.json('bcrs','https://example.test'), /pause/);
  assert.ok((await s2.state('bcrs'))!.cooldown > Date.now()+59000);
});
