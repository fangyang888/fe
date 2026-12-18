import {createFeatureTracker, labHistoryDigest} from './likely32Lab';
import type {Draw} from './likely32Lab';
import {
  DEOVERLAP_VECTOR_RULE,
  dualBlendPrediction,
  mid15DeovPrediction,
  mid20NoSpecPrediction,
  numberContext,
  rankFromVectorScores,
  scoreNeighborsFromSimilarities,
  VECTOR_NEIGHBOR_SPACING,
  VECTOR_NEIGHBOR_WARMUP,
  VECTOR_SWAP_WARMUP,
  VECTOR_WEIGHT_TEMPERATURE,
} from './likely32Vector';

export type TrackerModel = 'mid20NoSpec' | 'mid15Deov' | 'dualBlend' | 'deoverlapVec';
export const TRACKER_MODELS: TrackerModel[] = ['mid20NoSpec', 'mid15Deov', 'dualBlend', 'deoverlapVec'];
export type TrackerPickCount = 32 | 23;
export type Issue = {year: number; No: number};

export type TrackerIntegrity = {
  rejected: number;
  duplicatePeriods: number;
  missingPeriods: number;
  droppedAfterGap: number;
  totalValid: number;
  usedCount: number;
  latestRaw: Issue | null;
};

export type TrackerRow = Issue & {
  special: number;
  picks: Record<TrackerModel, number[]>;
  hits: Record<TrackerModel, boolean>;
  warmupReady: boolean;
};

export type TrackerResult = {
  latest: Issue;
  historyDigest: string;
  computeMs: number;
  integrity: TrackerIntegrity;
  rows: TrackerRow[];
  current: {
    picks: Record<TrackerModel, number[]>;
    warmupReady: boolean;
    warmupCount: number;
  };
};

export const issueKey = (r: Issue) => `${r.year}-${r.No}`;
const issue = (r: Issue): Issue => ({year: r.year, No: r.No});
const isAdjacent = (prev: Issue, next: Issue) =>
  (next.year === prev.year && next.No === prev.No + 1) || (next.year === prev.year + 1 && next.No === 1);

export function parseTrackerHistory(input: unknown): {draws: Draw[]; integrity: TrackerIntegrity} {
  if (!Array.isArray(input)) throw new Error('历史接口应返回记录数组');
  const buckets = new Map<string, Array<Draw | null>>();
  let rejected = 0;
  let latestRaw: Issue | null = null;

  for (const value of input) {
    if (!value || typeof value !== 'object') {
      rejected++;
      continue;
    }
    const row = value as Record<string, unknown>;
    const year = Number(row.year);
    const No = Number(row.No);
    const numbers = Array.from({length: 7}, (_, i) => Number(row[`n${i + 1}`]));
    const validKey = Number.isInteger(year) && year >= 2000 && Number.isInteger(No) && No >= 1;
    if (!validKey) {
      rejected++;
      continue;
    }
    if (!latestRaw || year > latestRaw.year || (year === latestRaw.year && No > latestRaw.No)) {
      latestRaw = {year, No};
    }
    const key = `${year}-${No}`;
    const list = buckets.get(key) ?? [];
    const validNumbers = numbers.every(n => Number.isInteger(n) && n >= 1 && n <= 49) && new Set(numbers).size === 7;
    if (!validNumbers) {
      rejected++;
      list.push(null);
    } else {
      list.push({year, No, numbers});
    }
    buckets.set(key, list);
  }

  const valid: Draw[] = [];
  let duplicatePeriods = 0;
  for (const entries of buckets.values()) {
    if (entries.length !== 1) {
      duplicatePeriods++;
      continue;
    }
    if (entries[0]) valid.push(entries[0]);
  }
  valid.sort((a, b) => a.year - b.year || a.No - b.No);
  if (valid.length < 11) throw new Error('至少需要11期连续历史才能开始计算');

  const segments: Draw[][] = [];
  let currentSegment: Draw[] = [valid[0]];
  let missingPeriods = 0;
  for (let i = 1; i < valid.length; i++) {
    const prev = valid[i - 1];
    const next = valid[i];
    if (isAdjacent(prev, next)) {
      currentSegment.push(next);
    } else {
      if (next.year === prev.year && next.No > prev.No + 1) {
        missingPeriods += next.No - prev.No - 1;
      } else {
        missingPeriods += 1;
      }
      segments.push(currentSegment);
      currentSegment = [next];
    }
  }
  segments.push(currentSegment);

  // Pick the longest contiguous block (preferring the latest segment on ties).
  let best = segments[0];
  for (let i = 1; i < segments.length; i++) {
    if (segments[i].length >= best.length) best = segments[i];
  }
  if (best.length < 11) throw new Error('连续历史不足11期，请先补齐缺失期号');

  const bestEnd = best[best.length - 1];
  const droppedAfterGap = valid.filter(
    d => d.year > bestEnd.year || (d.year === bestEnd.year && d.No > bestEnd.No),
  ).length;

  return {
    draws: best,
    integrity: {
      rejected,
      duplicatePeriods,
      missingPeriods,
      droppedAfterGap,
      totalValid: valid.length,
      usedCount: best.length,
      latestRaw,
    },
  };
}

export function buildLikely32Tracker(input: unknown): TrackerResult {
  const startedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();
  const {draws: history, integrity} = parseTrackerHistory(input);
  const totalSteps = history.length - 10;
  const DIM = 343;
  const flatVectors = new Float64Array((totalSteps + 1) * DIM);
  const specials = new Uint8Array(totalSteps);
  const similarities = new Float64Array(totalSteps);

  const featureTracker = createFeatureTracker();
  for (let t = 0; t < 10; t++) featureTracker.push(history[t]);

  const rows: TrackerRow[] = new Array(totalSteps);
  const computeStep = (t: number, stepIndex: number) => {
    const items = featureTracker.snapshot();
    const order = [...items].sort((a, b) => b.score - a.score || a.n - b.n).map(x => x.n);
    const recent40 = history.slice(Math.max(0, t - 40), t);
    const ctx = numberContext(recent40, items, order);

    // Compute cosine similarities once for all eligible prior vectors [40 .. stepIndex - 5],
    // then sort once to pick both short-lag (K=40) and de-overlapped (minLag=40, K=80) neighbors.
    const maxShort = stepIndex - VECTOR_NEIGHBOR_SPACING;
    const maxDeov = stepIndex - DEOVERLAP_VECTOR_RULE.minLag;
    const eligible: number[] = [];
    for (let j = VECTOR_NEIGHBOR_WARMUP; j <= maxShort; j++) {
      const offset = j * DIM;
      let dot = 0;
      for (let d = 0; d < DIM; d++) dot += flatVectors[offset + d] * ctx[d];
      similarities[j] = dot;
      eligible.push(j);
    }
    eligible.sort((a, b) => similarities[b] - similarities[a] || b - a);
    const deovEligible = eligible.filter(j => j <= maxDeov);

    const shortScored = scoreNeighborsFromSimilarities(
      eligible,
      similarities,
      specials,
      40,
      VECTOR_NEIGHBOR_SPACING,
      VECTOR_WEIGHT_TEMPERATURE,
      true,
    );
    const deovScored = scoreNeighborsFromSimilarities(
      deovEligible,
      similarities,
      specials,
      DEOVERLAP_VECTOR_RULE.neighbors,
      DEOVERLAP_VECTOR_RULE.spacing,
      DEOVERLAP_VECTOR_RULE.temperature,
      true,
    );

    const warmupReady = stepIndex >= VECTOR_SWAP_WARMUP;
    const deovOrder = rankFromVectorScores(deovScored.scores, items);
    const picks: Record<TrackerModel, number[]> = {
      mid20NoSpec: mid20NoSpecPrediction(recent40, items, shortScored.scores, warmupReady),
      mid15Deov: mid15DeovPrediction(recent40, items, deovScored.scores, warmupReady),
      dualBlend: dualBlendPrediction(recent40, items, deovOrder, deovScored.scores, warmupReady),
      deoverlapVec: deovOrder.slice(0, 32),
    };
    return {ctx, picks, warmupReady};
  };

  for (let t = 10; t < history.length; t++) {
    const stepIndex = t - 10;
    const {ctx, picks, warmupReady} = computeStep(t, stepIndex);
    const actual = history[t];
    const special = actual.numbers[6];
    rows[stepIndex] = {
      year: actual.year,
      No: actual.No,
      special,
      picks,
      hits: {
        mid20NoSpec: picks.mid20NoSpec.includes(special),
        mid15Deov: picks.mid15Deov.includes(special),
        dualBlend: picks.dualBlend.includes(special),
        deoverlapVec: picks.deoverlapVec.includes(special),
      },
      warmupReady,
    };

    // Update state ONLY after generating predictions for draw t.
    flatVectors.set(ctx, stepIndex * DIM);
    specials[stepIndex] = special;
    featureTracker.push(actual);
  }

  const currentStep = computeStep(history.length, totalSteps);
  const endedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();

  return {
    latest: issue(history[history.length - 1]),
    historyDigest: labHistoryDigest(history),
    computeMs: Math.max(1, Math.round(endedAt - startedAt)),
    integrity,
    rows,
    current: {
      picks: currentStep.picks,
      warmupReady: currentStep.warmupReady,
      warmupCount: Math.min(totalSteps, VECTOR_SWAP_WARMUP),
    },
  };
}

export function rowHitForPickCount(row: TrackerRow, model: TrackerModel, pickCount: TrackerPickCount = 32) {
  if (pickCount === 32) return row.hits[model];
  const picks = row.picks[model];
  for (let i = 0; i < pickCount && i < picks.length; i++) {
    if (picks[i] === row.special) return true;
  }
  return false;
}

export function trackerStats(
  rows: TrackerRow[],
  model: TrackerModel,
  pickCount: TrackerPickCount = 32,
  onlyWarmupReady = true,
) {
  const eligible = onlyWarmupReady ? rows.filter(r => r.warmupReady) : rows;
  let hits = 0;
  for (let i = 0; i < eligible.length; i++) {
    if (rowHitForPickCount(eligible[i], model, pickCount)) hits++;
  }
  return {count: eligible.length, hits};
}

export function missStreaks(rows: TrackerRow[], model: TrackerModel, pickCount: TrackerPickCount = 32) {
  return summarizeMissStreaks(
    rows,
    row => rowHitForPickCount(row, model, pickCount),
    row => row.warmupReady,
  );
}

export function hitStreaks(rows: TrackerRow[], model: TrackerModel, pickCount: TrackerPickCount = 32) {
  return summarizeHitStreaks(
    rows,
    row => rowHitForPickCount(row, model, pickCount),
    row => row.warmupReady,
  );
}

function summarizeStreaks<T extends Issue>(rows: T[], matches: (row: T) => boolean, eligible: (row: T) => boolean) {
  const runs: {from: Issue; through: Issue; length: number; ongoing: boolean}[] = [];
  const byIssue: Record<string, number> = {};
  let current = 0, longest = 0, eligibleCount = 0, from: Issue | null = null, previous: T | null = null;
  const finish = (ongoing: boolean) => {
    if (current >= 2 && from && previous) runs.push({from, through: issue(previous), length: current, ongoing});
  };
  for (const row of rows) {
    const adjacent = !previous || isAdjacent(previous, row);
    const rowEligible = eligible(row);
    if (!adjacent || !rowEligible) {
      finish(false); current = 0; from = null;
    }
    if (rowEligible) {
      eligibleCount++;
      if (matches(row)) {if (!current) from = issue(row); current++; longest = Math.max(longest, current);}
      else {finish(false); current = 0; from = null;}
    }
    byIssue[issueKey(row)] = current;
    previous = row;
  }
  finish(true);
  return {current, longest, eligibleCount, runs, byIssue};
}

export function summarizeMissStreaks<T extends Issue>(rows: T[], hit: (row: T) => boolean, eligible: (row: T) => boolean = () => true) {
  return summarizeStreaks(rows, row => !hit(row), eligible);
}

export function summarizeHitStreaks<T extends Issue>(rows: T[], hit: (row: T) => boolean, eligible: (row: T) => boolean = () => true) {
  return summarizeStreaks(rows, hit, eligible);
}
