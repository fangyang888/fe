import {describe, expect, it, vi} from 'vitest';
import {
  buildLikely32Tracker,
  hitStreaks,
  missStreaks,
  parseTrackerHistory,
  rowHitForPickCount,
  TRACKER_MODELS,
  trackerStats,
} from './likely32Tracker';
import type {TrackerRow} from './likely32Tracker';
import {parseTrackerCache, serializeTrackerCache, trackerFingerprint} from './likely32TrackerCache';
import {buildLikely32Lab, createFeatureTracker, features, parseLabHistory} from './likely32Lab';
import {
  createVectorState,
  deoverlapVectorPrediction,
  DEOVERLAP_VECTOR_RULE,
  dualBlendPrediction,
  mid15DeovPrediction,
  mid20NoSpecPrediction,
  numberContext,
  updateVectorState,
} from './likely32Vector';

const row = (No: number, hit: boolean, warmupReady = true, year = 2026): TrackerRow => ({
  year,
  No,
  special: 1,
  picks: {
    mid20NoSpec: hit ? [1] : [2],
    mid15Deov: hit ? [1] : [2],
    dualBlend: hit ? [1] : [2],
    deoverlapVec: hit ? [1] : [2],
  },
  hits: {mid20NoSpec: hit, mid15Deov: hit, dualBlend: hit, deoverlapVec: hit},
  warmupReady,
});

function fixture(count: number) {
  let seed = 94173;
  return Array.from({length: count}, (_, i) => {
    const numbers: number[] = [];
    while (numbers.length < 7) {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      const n = seed % 49 + 1;
      if (!numbers.includes(n)) numbers.push(n);
    }
    return {year: 2026, No: i + 1, ...Object.fromEntries(numbers.map((n, j) => [`n${j + 1}`, n]))};
  });
}

describe('tracker consecutive misses and hits', () => {
  it('marks closed and ongoing miss runs and resets on a hit', () => {
    const s = missStreaks([row(1, false), row(2, false), row(3, true), row(4, false), row(5, false), row(6, false)], 'deoverlapVec');
    expect(s.current).toBe(3);
    expect(s.longest).toBe(3);
    expect(s.runs.map(r => [r.from.No, r.through.No, r.length, r.ongoing])).toEqual([[1, 2, 2, false], [4, 6, 3, true]]);
    expect(s.byIssue['2026-5']).toBe(2);
    expect(s.byIssue['2026-3']).toBe(0);
    expect(missStreaks([row(1, false), row(2, true)], 'deoverlapVec').runs).toHaveLength(0);
  });

  it('excludes warmup, breaks on missing periods, and handles year boundaries', () => {
    const rows = [row(1, false, false), row(2, false, false), row(3, false), row(4, true), row(6, false), row(7, false)];
    expect(missStreaks(rows, 'dualBlend').runs.map(r => r.from.No)).toEqual([6]);
    expect(trackerStats(rows, 'dualBlend')).toEqual({count: 4, hits: 1});
    expect(missStreaks([row(1, false), row(3, false)], 'deoverlapVec').longest).toBe(1);
    expect(missStreaks([row(365, false, true, 2025), row(1, false)], 'deoverlapVec').current).toBe(2);
  });

  it('tracks hit streaks and supports 23-number truncation cleanly', () => {
    const s = hitStreaks([row(1, true), row(2, true), row(3, false), row(4, true), row(5, true), row(6, true)], 'mid15Deov');
    expect(s.current).toBe(3);
    expect(s.longest).toBe(3);
    expect(s.runs.map(r => [r.from.No, r.through.No, r.length, r.ongoing])).toEqual([[1, 2, 2, false], [4, 6, 3, true]]);

    const rankRow: TrackerRow = {
      year: 2026,
      No: 10,
      special: 25,
      picks: {
        mid20NoSpec: Array.from({length: 32}, (_, i) => i + 1),
        mid15Deov: Array.from({length: 32}, (_, i) => i + 1),
        dualBlend: Array.from({length: 32}, (_, i) => i + 1),
        deoverlapVec: Array.from({length: 32}, (_, i) => i + 1),
      },
      hits: {mid20NoSpec: true, mid15Deov: true, dualBlend: true, deoverlapVec: true},
      warmupReady: true,
    };
    expect(rowHitForPickCount(rankRow, 'mid20NoSpec', 32)).toBe(true);
    expect(rowHitForPickCount(rankRow, 'mid20NoSpec', 23)).toBe(false);
  });
});

describe('upgraded tracker engine, causality, and gap tolerance', () => {
  it('matches incremental FeatureTracker bit-for-bit against reference features()', () => {
    const history = parseLabHistory(fixture(80));
    const tracker = createFeatureTracker();
    for (let t = 0; t < history.length; t++) {
      tracker.push(history[t]);
      if (t >= 9) {
        const fast = tracker.snapshot();
        const ref = features(history.slice(0, t + 1));
        for (let i = 0; i < 49; i++) {
          expect(fast[i].n).toBe(ref[i].n);
          expect(fast[i].miss).toBe(ref[i].miss);
          expect(fast[i].overdue).toBe(ref[i].overdue);
          expect(fast[i].group).toBe(ref[i].group);
          expect(fast[i].bucket).toBe(ref[i].bucket);
          expect(fast[i].ratio).toBeCloseTo(ref[i].ratio, 12);
          expect(fast[i].score).toBeCloseTo(ref[i].score, 12);
        }
      }
    }
  });

  it('matches Lab mid20NoSpec bit-for-bit and preserves strict causality when future draws are appended', () => {
    const raw = fixture(160);
    const prefix = buildLikely32Tracker(raw.slice(0, 145));
    const full = buildLikely32Tracker(raw);
    const lab = buildLikely32Lab(raw);

    expect(full.rows.slice(0, prefix.rows.length)).toEqual(prefix.rows);
    expect(full.rows[prefix.rows.length].picks).toEqual(prefix.current.picks);
    expect(full.current.picks.mid20NoSpec).toEqual(lab.current.picks.mid20NoSpec);
    expect(full.rows.map(r => r.picks.mid20NoSpec)).toEqual(lab.rows.map(r => r.picks.mid20NoSpec));

    for (const r of full.rows) {
      for (const m of TRACKER_MODELS) {
        expect(r.picks[m]).toHaveLength(32);
        expect(new Set(r.picks[m]).size).toBe(32);
        expect(r.hits[m]).toBe(r.picks[m].includes(r.special));
      }
    }
  });

  it('gracefully degrades on missing periods by selecting the longest continuous block', () => {
    const raw = fixture(140);
    // Remove periods 136..138 leaving a 135-draw continuous prefix + 2-draw tail after gap
    const gapped = raw.filter(r => r.No < 136 || r.No > 138);
    const parsed = parseTrackerHistory(gapped);
    expect(parsed.draws).toHaveLength(135);
    expect(parsed.draws.at(-1)?.No).toBe(135);
    expect(parsed.integrity.missingPeriods).toBe(3);
    expect(parsed.integrity.droppedAfterGap).toBe(2);
    expect(parsed.integrity.latestRaw).toEqual({year: 2026, No: 140});

    const tracker = buildLikely32Tracker(gapped);
    expect(tracker.latest).toEqual({year: 2026, No: 135});
    expect(tracker.rows).toHaveLength(125);
  });
});

describe('compact versioned tracker cache', () => {
  it('round trips full history and detects old-period correction or algorithm changes', async () => {
    const raw = fixture(145), compact = buildLikely32Tracker(raw);
    const {fingerprint, history} = await trackerFingerprint(raw, 'worker-v2');
    const serialized = serializeTrackerCache(fingerprint, compact);
    expect(parseTrackerCache(serialized, fingerprint, history)).toEqual(compact);
    expect((await trackerFingerprint([...raw].reverse(), 'worker-v2')).fingerprint).toBe(fingerprint);
    const correction = raw.map((r, i) => i === 0 ? {...r, n1: r.n7, n7: r.n1} : r);
    const corrected = await trackerFingerprint(correction, 'worker-v2');
    expect(corrected.fingerprint).not.toBe(fingerprint);
    expect(parseTrackerCache(serialized, corrected.fingerprint, corrected.history)).toBeNull();
    const updated = await trackerFingerprint(raw, 'worker-v3');
    expect(parseTrackerCache(serialized, updated.fingerprint, history)).toBeNull();
    const damaged = JSON.parse(serialized);
    damaged.result.rows[0].picks.deoverlapVec[0] = damaged.result.rows[0].picks.deoverlapVec[1];
    expect(parseTrackerCache(JSON.stringify(damaged), fingerprint, history)).toBeNull();
    expect(parseTrackerCache('{broken', fingerprint, history)).toBeNull();
    expect(parseTrackerCache(null, fingerprint, history)).toBeNull();
  });

  it('also fingerprints on plain HTTP where Web Crypto is unavailable', async () => {
    vi.stubGlobal('crypto', undefined);
    try {
      const raw = fixture(12), first = await trackerFingerprint(raw, 'engine');
      expect(first.fingerprint).toMatch(/^fnv64:/);
      expect((await trackerFingerprint(raw, 'engine')).fingerprint).toBe(first.fingerprint);
      await expect(trackerFingerprint([], 'engine')).rejects.toThrow('至少需要11期');
    } finally {
      vi.unstubAllGlobals();
    }
  });
});

describe('upgraded vector and mid-freq predictors', () => {
  it('penalizes recent special appearances by 0.5 and breaks boundary ties with vector then miss', () => {
    const history = Array.from({length: 20}, (_, i) => ({
      year: 2026,
      No: i + 1,
      numbers: i < 3 ? [1, 2, 3, 4, 5, 6, i === 0 ? 10 : 11] : [20, 21, 22, 23, 24, 25, 49],
    }));
    const items = Array.from({length: 49}, (_, i) => ({n: i + 1, miss: i + 1}));
    const vecScores = Array<number>(49).fill(1 / 89);
    vecScores[30 - 1] = 5 / 89;
    const picks = mid20NoSpecPrediction(history, items, vecScores, true);
    expect(picks).toHaveLength(32);
    expect(new Set(picks).size).toBe(32);
    for (const n of [1, 2, 3, 4, 5, 6]) expect(picks).toContain(n);
    expect(picks).toContain(30);
    expect(picks).toContain(48);
    expect(picks).not.toContain(7);

    const picks15 = mid15DeovPrediction(history, items, vecScores, true);
    expect(picks15).toHaveLength(32);
    expect(new Set(picks15).size).toBe(32);

    const picksBlend = dualBlendPrediction(history, items, Array.from({length: 49}, (_, i) => i + 1), vecScores, true);
    expect(picksBlend).toHaveLength(32);
    expect(new Set(picksBlend).size).toBe(32);
  });

  it('enforces minimum lag 40 and selects up to 80 separated neighbors in deoverlapVectorPrediction', () => {
    const history = parseLabHistory(fixture(180));
    const state = createVectorState();
    const order = Array.from({length: 49}, (_, i) => i + 1);
    const items = order.map(n => ({n, miss: n % 10, ratio: 1}));
    for (let t = 10; t < history.length; t++) {
      const ctx = numberContext(history.slice(Math.max(0, t - 40), t), items, order);
      updateVectorState(state, ctx, history[t], order.slice(0, 32), order.slice(0, 32));
    }
    const ctxNow = numberContext(history.slice(-40), items, order);
    const pred = deoverlapVectorPrediction(ctxNow, items, state);
    expect(pred.ready).toBe(true);
    expect(pred.picks).toHaveLength(32);
    expect(new Set(pred.picks).size).toBe(32);
    expect(pred.neighborCount).toBeLessThanOrEqual(DEOVERLAP_VECTOR_RULE.neighbors);
    expect(pred.neighborCount).toBeGreaterThan(0);
  });
});
