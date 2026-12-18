import {LAB_VERSION} from './likely32Lab';
import {
  DEOVERLAP_VECTOR_RULE,
  DUAL_BLEND_RULE,
  MID15_DEOV_RULE,
  MID20_NO_SPEC_RULE,
  VECTOR_SWAP_WARMUP,
  VECTOR_VERSION,
} from './likely32Vector';
import {parseTrackerHistory, TRACKER_MODELS} from './likely32Tracker';
import type {TrackerResult} from './likely32Tracker';

export const TRACKER_CACHE_KEY = 'likely32-vector-tracker:cache:v2';
const SCHEMA = 4;

export async function trackerFingerprint(input: unknown, engineUrl: string) {
  const {draws: history, integrity} = parseTrackerHistory(input);
  const text = JSON.stringify([
    SCHEMA,
    LAB_VERSION,
    VECTOR_VERSION,
    MID20_NO_SPEC_RULE.version,
    MID15_DEOV_RULE.version,
    DUAL_BLEND_RULE.version,
    DEOVERLAP_VECTOR_RULE.version,
    engineUrl,
    integrity,
    history,
  ]);
  if (globalThis.crypto?.subtle) {
    const digest = await globalThis.crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
    return {
      fingerprint: Array.from(new Uint8Array(digest), b => b.toString(16).padStart(2, '0')).join(''),
      history,
      integrity,
    };
  }
  // HTTP deployments may lack Web Crypto. This is a cache identity, not an authentication signature.
  let hash = 14695981039346656037n;
  for (const char of text) hash = BigInt.asUintN(64, (hash ^ BigInt(char.codePointAt(0)!)) * 1099511628211n);
  return {fingerprint: `fnv64:${text.length}:${hash.toString(16)}`, history, integrity};
}

export function serializeTrackerCache(fingerprint: string, result: TrackerResult) {
  return JSON.stringify({schema: SCHEMA, fingerprint, savedAt: new Date().toISOString(), result});
}

export function parseTrackerCache(
  text: string | null,
  fingerprint: string,
  history: ReturnType<typeof parseTrackerHistory>['draws'],
): TrackerResult | null {
  try {
    if (!text) return null;
    const cache = JSON.parse(text);
    if (cache.schema !== SCHEMA || cache.fingerprint !== fingerprint || !Number.isFinite(Date.parse(cache.savedAt))) return null;
    const r = cache.result as TrackerResult;
    const last = history.at(-1)!;
    if (!r || !/^[a-f0-9]{1,16}$/.test(r.historyDigest) || r.latest.year !== last.year || r.latest.No !== last.No ||
      !Array.isArray(r.rows) || r.rows.length !== history.length - 10 || !r.integrity || typeof r.computeMs !== 'number') return null;
    const validPicks = (picks: number[]) =>
      Array.isArray(picks) && picks.length === 32 && new Set(picks).size === 32 &&
      picks.every(n => Number.isInteger(n) && n >= 1 && n <= 49);
    if (!TRACKER_MODELS.every(m => validPicks(r.current.picks[m])) ||
      r.current.warmupCount !== Math.min(history.length - 10, VECTOR_SWAP_WARMUP) ||
      r.current.warmupReady !== (history.length - 10 >= VECTOR_SWAP_WARMUP)) return null;
    for (let i = 0; i < r.rows.length; i++) {
      const row = r.rows[i], actual = history[i + 10];
      if (row.year !== actual.year || row.No !== actual.No || row.special !== actual.numbers[6] ||
        row.warmupReady !== (i >= VECTOR_SWAP_WARMUP)) return null;
      for (const m of TRACKER_MODELS) {
        if (!validPicks(row.picks[m]) || row.hits[m] !== row.picks[m].includes(row.special)) return null;
      }
    }
    return r;
  } catch {return null;}
}
