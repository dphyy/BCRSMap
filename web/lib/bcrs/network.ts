import { ProviderError } from './domain.ts';
import type { Store } from './store.ts';

export const wait = (ms: number, signal?: AbortSignal) => new Promise<void>((resolve, reject) => {
  if (signal?.aborted) return reject(new ProviderError('cancelled', 'Search cancelled.'));
  const abort = () => { clearTimeout(timer); reject(new ProviderError('cancelled', 'Search cancelled.')); };
  const timer = setTimeout(() => { signal?.removeEventListener('abort', abort); resolve(); }, ms);
  signal?.addEventListener('abort', abort, { once: true });
});
export function retryDelay(value: string | null, now: number): number {
  if (!value) return 30000;
  const numeric = Number(value);
  if (Number.isFinite(numeric) && numeric >= 0) return Math.max(1000, numeric * 1000);
  const date = Date.parse(value);
  return Number.isFinite(date) ? Math.max(1000, date - now) : 30000;
}

export class Network {
  store: Store;
  fetcher: typeof fetch;
  constructor(store: Store, fetcher: typeof fetch = fetch) { this.store = store; this.fetcher = fetcher; }
  async json<T>(provider: 'bcrs' | 'onemap', url: string, init: RequestInit = {}, deadline = Date.now() + 20000): Promise<T> {
    const config = provider === 'bcrs' ? { interval: 1000, concurrency: 1, budget: 500 } : { interval: 500, concurrency: 2, budget: 300 };
    for (let attempt = 0; attempt < 3; attempt++) {
      let lease = 0;
      while (true) {
        const now = Date.now();
        if (now >= deadline || init.signal?.aborted) throw new ProviderError('deadline', 'The provider took too long. Please try again.');
        const state = await this.store.state(provider);
        if (state && state.cooldown > now) throw new ProviderError('rate_limited', 'This provider is cooling down. Please try again later.', state.cooldown - now);
        if (state && state.day === new Date(now).toISOString().slice(0, 10) && state.count >= config.budget) throw new ProviderError('budget', 'The personal daily request budget has been reached.');
        lease = now + 11000 + Math.random();
        if (await this.store.acquire(provider, config.interval, config.concurrency, config.budget, now, lease)) break;
        await wait(150, init.signal ?? undefined);
      }
      let retry = false;
      try {
        const timeout = AbortSignal.timeout(Math.max(1, Math.min(10000, deadline - Date.now())));
        const response = await this.fetcher(url, { ...init, signal: init.signal ? AbortSignal.any([init.signal, timeout]) : timeout });
        if (response.status === 429) {
          const delay = retryDelay(response.headers.get('retry-after'), Date.now());
          await this.store.cooldown(provider, Date.now() + delay);
          throw new ProviderError('rate_limited', 'The provider requested a pause. Your previous status has not been refreshed.', delay);
        }
        if (response.status === 401 || response.status === 403) throw new ProviderError('unauthorized', `${provider === 'bcrs' ? 'BCRS' : 'OneMap'} access is unavailable. Check the provider configuration.`);
        if (response.status >= 500) retry = true;
        else if (!response.ok) throw new ProviderError('invalid_request', `The provider could not process this request (${response.status}).`);
        else {
          if (!(response.headers.get('content-type') ?? '').includes('json')) throw new ProviderError('invalid_response', 'The provider returned an unexpected response.');
          const body = await response.text();
          if (body.length > 5000000) throw new ProviderError('invalid_response', 'The provider response exceeded the size limit.');
          try { return JSON.parse(body) as T; } catch { throw new ProviderError('invalid_response', 'The provider response was not valid JSON.'); }
        }
      } catch (error) {
        if (error instanceof ProviderError) throw error;
        if (init.signal?.aborted) throw new ProviderError('cancelled', 'Search cancelled.');
        retry = true;
      } finally { await this.store.release(provider, lease); }
      if (retry && attempt < 2) await wait(500 * 2 ** attempt + Math.random() * 250, init.signal ?? undefined);
    }
    throw new ProviderError('unavailable', 'The provider is temporarily unavailable. Please try again later.');
  }
}

export async function cached<T>(store: Store, key: string, ttl: number, loader: () => Promise<T>, deadline = Date.now() + 20000): Promise<T> {
  const hit = await store.get<T>(key);
  if (hit !== undefined) return hit;
  const owner = crypto.randomUUID();
  while (Date.now() < deadline) {
    if (await store.claim(key, owner, deadline + 1000, Date.now())) {
      try {
        const second = await store.get<T>(key);
        if (second !== undefined) return second;
        const value = await loader();
        await store.set(key, value, Date.now() + ttl);
        return value;
      } finally { await store.unclaim(key, owner); }
    }
    await wait(150);
    const value = await store.get<T>(key);
    if (value !== undefined) return value;
  }
  throw new ProviderError('deadline', 'Another refresh is still in progress. Please try again.');
}
