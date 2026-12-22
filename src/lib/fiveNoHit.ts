import {labHistoryDigest} from './likely32Lab';
import type {Draw} from './likely32Lab';
import {summarizeHitStreaks, summarizeMissStreaks} from './likely32Tracker';
import type {Issue} from './likely32Tracker';
import {
  HALF_WAVE_CLASSES,
  halfWaveLabelOf,
  standardColorForNumber,
  type BallColor,
  type HalfWaveLabel,
} from './colorParityObservation';

export const FIVE_NO_HIT_VERSION = 'five-nohit-m4-a23-a12-mir50-ctshield-v1';
export const FIVE_NO_HIT_FOCUS_YEAR = 2026;
export const FIVE_NO_HIT_OOS_START_NO = 255;
export const FIVE_NO_HIT_WARMUP = 290;

export const FIVE_NO_HIT_RAND_2 = (42 * 41) / (49 * 48);
export const FIVE_NO_HIT_RAND_5 = (42 * 41 * 40 * 39 * 38) / (49 * 48 * 47 * 46 * 45);
export const FIVE_NO_HIT_RAND_6 =
  (42 * 41 * 40 * 39 * 38 * 37) / (49 * 48 * 47 * 46 * 45 * 44);
export const FIVE_NO_HIT_RAND_7 =
  (42 * 41 * 40 * 39 * 38 * 37 * 36) / (49 * 48 * 47 * 46 * 45 * 44 * 43);

export type FiveNoHitModeKey = 'm4' | 'stat3';
export type FiveNoHitResonanceLevel = 'strong' | 'normal' | 'caution';
export type FiveNoHitBallBadge =
  | 'overlap'
  | 'goldTail'
  | 'coldColor'
  | 'coldWave'
  | 'coldGapWave'
  | 'mirror'
  | 'reboundWave'
  | 'prevDraw';

export type FiveNoHitAlgoSlot = {
  key: string;
  name: string;
  shortName: string;
  description: string;
  picks: number[]; // exact 2 numbers
  details: string;
};

export type FiveNoHitColorTailProfile = {
  coldestColor: BallColor;
  hottestColor: BallColor;
  coldestWave: HalfWaveLabel;
  hottestWave: HalfWaveLabel;
  reboundWaves: Array<{label: HalfWaveLabel; gap: number}>;
  coldGapWaves: Array<{label: HalfWaveLabel; gap: number}>;
  goldTails: number[]; // tails with exact 3 consecutive 7-ball misses
  burstTails: number[]; // tails with >= 3 balls in previous draw
  hottestTail20: number;
  coldestTail20: number;
};

export type FiveNoHitModeOutput = {
  algos: [FiveNoHitAlgoSlot, FiveNoHitAlgoSlot, FiveNoHitAlgoSlot];
  overlapNumbers: number[]; // numbers picked by >= 2 of the 3 algos
  picks5: number[]; // sorted ascending (5 numbers)
  picks6: number[]; // sorted ascending (6 numbers, superset of picks5)
  picks7: number[]; // sorted ascending (7 numbers, superset of picks6)
  extra6: number; // the 6th number added when extending 5 -> 6
  extra7: number; // the 7th number added when extending 6 -> 7
  ordered7: number[]; // priority order (index 0..4 = core 5, 5 = extra6, 6 = extra7)
  badgesByBall: Record<number, FiveNoHitBallBadge[]>;
  resonanceLevel: FiveNoHitResonanceLevel;
  resonanceScore: number;
  reboundCountIn5: number;
  goldTailCountIn5: number;
  coldColorCountIn5: number;
};

export type FiveNoHitAnchorVoteDetail = {
  name: string;
  group: 'linear' | 'interact' | 'nonlinear';
  number: number;
  ewmaAcc: number;
  ok1: boolean;
  ok2: boolean;
};

export type FiveNoHitRow = {
  year: number;
  No: number;
  actual: number[] | null;
  prev1Numbers: number[];
  prev2Numbers: number[];
  warmupReady: boolean;
  colorTail: FiveNoHitColorTailProfile;
  modes: Record<FiveNoHitModeKey, FiveNoHitModeOutput>;
  hits: Record<
    FiveNoHitModeKey,
    {
      hit5: boolean | null;
      hit6: boolean | null;
      hit7: boolean | null;
      algoHits: [boolean | null, boolean | null, boolean | null];
      appeared5: number[];
    }
  >;
  anchorVotes?: FiveNoHitAnchorVoteDetail[];
};

export type FiveNoHitTierMetric = {
  count: number;
  hits: number;
  misses: number;
  hitRate: number;
  edge: number;
  longestMiss: number | null;
  longestHit: number | null;
  currentMiss: number | null;
  currentHit: number | null;
};

export type FiveNoHitSnowballStats = {
  count: number;
  flatNet: number;
  flatRoi: number;
  flatMaxDD: number;
  snow2Net: number;
  snow2Roi: number;
  snow2MaxDD: number;
};

export type FiveNoHitModeSummary = {
  k5: FiveNoHitTierMetric;
  k6: FiveNoHitTierMetric;
  k7: FiveNoHitTierMetric;
  algoHitRates: [number, number, number];
  snowballAt210: FiveNoHitSnowballStats;
};

export type FiveNoHitWindowRow = {
  key: string;
  label: string;
  m4: FiveNoHitModeSummary;
  stat3: FiveNoHitModeSummary;
};

export type FiveNoHitYearRow = {
  year: number;
  m4: FiveNoHitModeSummary;
  stat3: FiveNoHitModeSummary;
};

export type FiveNoHitExecutionGuide = {
  resonanceLevel: FiveNoHitResonanceLevel;
  overlapCount: number;
  goldTailCountIn5: number;
  coldColorCountIn5: number;
  reboundCountIn5: number;
  recent20Count: number;
  recent20Hits5: number;
  recent20HitRate5: number;
  recent20Pnl210: number;
  currentHitStreak5: number;
  currentMissStreak5: number;
  snowballStep: 0 | 1; // 0 = base 1x, 1 = roll previous win (odds * 1x)
};

export type FiveNoHitIntegrity = {
  rejected: number;
  duplicatePeriods: number;
  missingPeriods: number;
  droppedAfterGap: number;
  totalValid: number;
  usedCount: number;
  latestRaw: Issue | null;
};

export type FiveNoHitResult = {
  version: string;
  focusYear: number;
  oosStartNo: number;
  latest: Issue;
  target: Issue;
  historyDigest: string;
  computeMs: number;
  integrity: FiveNoHitIntegrity;
  canRecordForward: boolean;
  rows: FiveNoHitRow[];
  current: FiveNoHitRow;
  oosSummary: Record<FiveNoHitModeKey, FiveNoHitModeSummary>;
  oosFirstHalfSummary: Record<FiveNoHitModeKey, FiveNoHitModeSummary>;
  oosSecondHalfSummary: Record<FiveNoHitModeKey, FiveNoHitModeSummary>;
  threeYearSummary: Record<FiveNoHitModeKey, FiveNoHitModeSummary>;
  windowRows: FiveNoHitWindowRow[];
  yearRows: FiveNoHitYearRow[];
  executionGuide: Record<FiveNoHitModeKey, FiveNoHitExecutionGuide>;
  missRuns2026: Record<
    FiveNoHitModeKey,
    Array<{from: Issue; through: Issue; length: number; ongoing: boolean}>
  >;
};

type AnchorDef = {
  name: string;
  group: 'linear' | 'interact' | 'nonlinear';
  uniform: boolean;
  fn: (draws: Draw[], t: number) => number;
};

const wrap49 = (v: number) => ((((v - 1) % 49) + 49) % 49) + 1;
const isLeapYear = (year: number) => new Date(Date.UTC(year, 1, 29)).getUTCMonth() === 1;

export function nextFiveNoHitIssue(issue: Issue): Issue {
  const yearLength = isLeapYear(issue.year) ? 366 : 365;
  return issue.No >= yearLength ? {year: issue.year + 1, No: 1} : {year: issue.year, No: issue.No + 1};
}

const isAdjacent = (prev: Issue, next: Issue) =>
  (next.year === prev.year && next.No === prev.No + 1) ||
  (next.year === prev.year + 1 && next.No === 1);

const COLOR_ORDER: BallColor[] = ['红', '蓝', '绿'];
const colorIdxOf = (n: number): number => {
  const c = standardColorForNumber(n)!;
  return c === '红' ? 0 : c === '蓝' ? 1 : 2;
};
const waveIdxOf = (n: number): number => {
  const label = halfWaveLabelOf(n, standardColorForNumber(n)!);
  return HALF_WAVE_CLASSES.findIndex(c => c.label === label);
};
const tailOf = (n: number): number => n % 10;

const COLOR_POOL_SIZE = [17, 16, 16] as const;
const WAVE_POOL_SIZE = HALF_WAVE_CLASSES.map(c => c.numbers.length);
const TAIL_POOL_SIZE = Array.from({length: 10}, (_, tl) => (tl === 0 ? 4 : 5));

// All 23 frozen 7-ball anchor formulas (frozen on/before 2026-254)
const ANCHOR_DEFS: AnchorDef[] = [
  // 7 Single-lag uniform anchors
  {name: 'L14(2x+15)', group: 'linear', uniform: true, fn: (d, t) => wrap49(2 * d[t - 14].numbers[0] + 15)},
  {name: 'L100(48x)', group: 'linear', uniform: true, fn: (d, t) => wrap49(48 * d[t - 100].numbers[6])},
  {
    name: 'A14Phase(-3x+2q-19)',
    group: 'linear',
    uniform: true,
    fn: (d, t) => wrap49(-3 * d[t - 14].numbers[3] + 2 * d[t - 1].No - 19),
  },
  {name: 'Prev7Quad(4x-2)', group: 'linear', uniform: true, fn: (d, t) => wrap49(4 * d[t - 1].numbers[6] - 2)},
  {name: 'L63(3x+38)', group: 'linear', uniform: true, fn: (d, t) => wrap49(3 * d[t - 63].numbers[0] + 38)},
  {name: 'H(48x+26)', group: 'linear', uniform: true, fn: (d, t) => wrap49(48 * d[t - 207].numbers[4] + 26)},
  {name: 'Prev4(上期第4位)', group: 'linear', uniform: true, fn: (d, t) => d[t - 1].numbers[3]},
  // 5 Multi-lag interaction uniform anchors
  {
    name: 'Dual49_63(-2x-y+10)',
    group: 'interact',
    uniform: true,
    fn: (d, t) => wrap49(-2 * d[t - 49].numbers[3] - d[t - 63].numbers[0] + 10),
  },
  {
    name: 'DualTime22_34(x+2y+47)',
    group: 'interact',
    uniform: true,
    fn: (d, t) => wrap49(d[t - 22].numbers[5] + 2 * d[t - 34].numbers[5] + 47),
  },
  {
    name: 'Triple53_52_95',
    group: 'interact',
    uniform: true,
    fn: (d, t) =>
      wrap49(-3 * d[t - 53].numbers[3] - 6 * d[t - 52].numbers[1] - 4 * d[t - 95].numbers[5] + 17),
  },
  {
    name: 'Int3_XOR(+17)',
    group: 'interact',
    uniform: true,
    fn: (d, t) => {
      const a = d[t - 67].numbers[2];
      const b = d[t - 70].numbers[5];
      const c = d[t - 105].numbers[1];
      const e = d[t - 36].numbers[1];
      return wrap49(((7 * a) ^ (6 * b) ^ (5 * c) ^ (6 * e)) + 17);
    },
  },
  {
    name: 'Int4(-4xy-yz-5zx+30)',
    group: 'interact',
    uniform: true,
    fn: (d, t) => {
      const x = d[t - 27].numbers[0];
      const y = d[t - 110].numbers[4];
      const z = d[t - 57].numbers[5];
      return wrap49(-4 * x * y - y * z - 5 * z * x + 30);
    },
  },
  // 11 Nonlinear / modular anchors
  {
    name: 'Q53(2x²+3x-7)',
    group: 'nonlinear',
    uniform: false,
    fn: (d, t) => {
      const x = d[t - 53].numbers[1];
      return wrap49(2 * x * x + 3 * x - 7);
    },
  },
  {
    name: 'Q49_7(-4x²+x+20)',
    group: 'nonlinear',
    uniform: false,
    fn: (d, t) => {
      const x = d[t - 49].numbers[6];
      return wrap49(-4 * x * x + x + 20);
    },
  },
  {
    name: 'Q17_1(8x²-7x+18)',
    group: 'nonlinear',
    uniform: false,
    fn: (d, t) => {
      const x = d[t - 17].numbers[0];
      return wrap49(8 * x * x - 7 * x + 18);
    },
  },
  {
    name: 'Int1(4x²+2y²+1)',
    group: 'nonlinear',
    uniform: false,
    fn: (d, t) => {
      const x = d[t - 17].numbers[2];
      const y = d[t - 52].numbers[0];
      return wrap49(4 * x * x + 2 * y * y + 1);
    },
  },
  {
    name: 'Int2(四锚差分)',
    group: 'nonlinear',
    uniform: false,
    fn: (d, t) => {
      const a = d[t - 126].numbers[5];
      const b = d[t - 137].numbers[5];
      const c = d[t - 28].numbers[3];
      const e = d[t - 23].numbers[2];
      return wrap49(4 * (a - b) * (c - e) + (a + c) + (b + e) + 32);
    },
  },
  {name: 'G(28x+34)', group: 'nonlinear', uniform: false, fn: (d, t) => wrap49(28 * d[t - 221].numbers[0] + 34)},
  {
    name: 'I(-2x²+4x+42)',
    group: 'nonlinear',
    uniform: false,
    fn: (d, t) => {
      const x = d[t - 84].numbers[4];
      return wrap49(-2 * x * x + 4 * x + 42);
    },
  },
  {
    name: 'J(-2x²+37)',
    group: 'nonlinear',
    uniform: false,
    fn: (d, t) => {
      const x = d[t - 96].numbers[2];
      return wrap49(-2 * x * x + 37);
    },
  },
  {name: 'K(21x+6)', group: 'nonlinear', uniform: false, fn: (d, t) => wrap49(21 * d[t - 186].numbers[0] + 6)},
  {
    name: 'Q191(2x²-4x+7)',
    group: 'nonlinear',
    uniform: false,
    fn: (d, t) => {
      const x = d[t - 191].numbers[1];
      return wrap49(2 * x * x - 4 * x + 7);
    },
  },
  {
    name: 'C176(-21x³-..)',
    group: 'nonlinear',
    uniform: false,
    fn: (d, t) => {
      const x = d[t - 176].numbers[2];
      return wrap49(-21 * x * x * x - 20 * x * x - 3 * x - 15);
    },
  },
];

const UNIFORM_ANCHOR_INDICES = ANCHOR_DEFS.map((d, i) => (d.uniform ? i : -1)).filter(i => i >= 0);

function parseDraws(input: unknown): {draws: Draw[]; integrity: FiveNoHitIntegrity} {
  if (!Array.isArray(input)) throw new Error('历史接口应返回记录数组');
  const buckets = new Map<string, Array<Draw | null>>();
  let rejected = 0;
  let latestRaw: Issue | null = null;

  for (const value of input) {
    if (!value || typeof value !== 'object') {
      rejected += 1;
      continue;
    }
    const row = value as Record<string, unknown>;
    const year = Number(row.year);
    const No = Number(row.No);
    if (!Number.isInteger(year) || year < 2000 || !Number.isInteger(No) || No < 1) {
      rejected += 1;
      continue;
    }
    if (!latestRaw || year > latestRaw.year || (year === latestRaw.year && No > latestRaw.No)) {
      latestRaw = {year, No};
    }
    const key = `${year}-${No}`;
    const list = buckets.get(key) ?? [];
    const numbers = Array.from({length: 7}, (_, i) => Number(row[`n${i + 1}`]));
    const validNumbers =
      numbers.every(n => Number.isInteger(n) && n >= 1 && n <= 49) && new Set(numbers).size === 7;
    if (!validNumbers) {
      rejected += 1;
      list.push(null);
      buckets.set(key, list);
      continue;
    }
    list.push({year, No, numbers});
    buckets.set(key, list);
  }

  const valid: Draw[] = [];
  let duplicatePeriods = 0;
  for (const entries of buckets.values()) {
    if (entries.length !== 1) {
      duplicatePeriods += 1;
      continue;
    }
    if (entries[0]) valid.push(entries[0]);
  }
  valid.sort((a, b) => a.year - b.year || a.No - b.No);
  if (valid.length < FIVE_NO_HIT_WARMUP + 2) {
    throw new Error(`至少需要 ${FIVE_NO_HIT_WARMUP + 2} 期连续历史数据才能完成五不中多路回测`);
  }

  const segments: Draw[][] = [];
  let currentSegment: Draw[] = [valid[0]];
  let missingPeriods = 0;
  for (let i = 1; i < valid.length; i++) {
    const prev = valid[i - 1];
    const next = valid[i];
    if (isAdjacent(prev, next)) {
      currentSegment.push(next);
    } else {
      missingPeriods += next.year === prev.year && next.No > prev.No + 1 ? next.No - prev.No - 1 : 1;
      segments.push(currentSegment);
      currentSegment = [next];
    }
  }
  segments.push(currentSegment);

  let best = segments[0];
  for (let i = 1; i < segments.length; i++) {
    if (segments[i].length >= best.length) best = segments[i];
  }
  if (best.length < FIVE_NO_HIT_WARMUP + 2) {
    throw new Error(`最长连续历史不足 ${FIVE_NO_HIT_WARMUP + 2} 期，请先补齐缺失期号`);
  }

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

export function simulateFiveNoHitSnowball(
  hitsChronological: boolean[],
  odds: number,
  options?: {enableBrake?: boolean; brakeWindow?: number},
): FiveNoHitSnowballStats {
  const enableBrake = options?.enableBrake ?? false;
  const brakeWindow = options?.brakeWindow ?? 20;
  const count = hitsChronological.length;
  let flatNet = 0;
  let flatPeak = 0;
  let flatMaxDD = 0;
  let flatStake = 0;

  let snow2Net = 0;
  let snow2Peak = 0;
  let snow2MaxDD = 0;
  let snow2Stake = 0;
  let step: 0 | 1 = 0;
  const recentFlatPnl: number[] = [];

  for (const ok of hitsChronological) {
    const sumRecent = recentFlatPnl.slice(-brakeWindow).reduce((a, b) => a + b, 0);
    const inBrake = enableBrake && recentFlatPnl.length >= brakeWindow && sumRecent < 0;
    const mult = inBrake ? 0.5 : 1.0;

    const fStake = mult;
    const fPnl = ok ? fStake * (odds - 1) : -fStake;
    flatStake += fStake;
    flatNet += fPnl;
    if (flatNet > flatPeak) flatPeak = flatNet;
    if (flatPeak - flatNet > flatMaxDD) flatMaxDD = flatPeak - flatNet;

    const sStake = inBrake ? 0.5 : step === 0 ? 1.0 : odds;
    const sPnl = ok ? sStake * (odds - 1) : -sStake;
    snow2Stake += sStake;
    snow2Net += sPnl;
    if (snow2Net > snow2Peak) snow2Peak = snow2Net;
    if (snow2Peak - snow2Net > snow2MaxDD) snow2MaxDD = snow2Peak - snow2Net;

    if (inBrake) {
      step = 0;
    } else if (ok) {
      step = step === 0 ? 1 : 0;
    } else {
      step = 0;
    }

    recentFlatPnl.push(ok ? odds - 1 : -1);
  }

  return {
    count,
    flatNet,
    flatRoi: flatStake > 0 ? flatNet / flatStake : 0,
    flatMaxDD,
    snow2Net,
    snow2Roi: snow2Stake > 0 ? snow2Net / snow2Stake : 0,
    snow2MaxDD,
  };
}

function summarizeTier(
  rows: FiveNoHitRow[],
  mode: FiveNoHitModeKey,
  tier: 'hit5' | 'hit6' | 'hit7',
  randomBase: number,
): FiveNoHitTierMetric {
  const settled = rows.filter(r => r.actual !== null && r.warmupReady && r.hits[mode][tier] !== null);
  const count = settled.length;
  const hits = settled.filter(r => r.hits[mode][tier] === true).length;
  const hitRate = count > 0 ? hits / count : 0;
  const miss = summarizeMissStreaks(
    settled,
    r => r.hits[mode][tier] === true,
    r => r.warmupReady && r.hits[mode][tier] !== null,
  );
  const hit = summarizeHitStreaks(
    settled,
    r => r.hits[mode][tier] === true,
    r => r.warmupReady && r.hits[mode][tier] !== null,
  );
  return {
    count,
    hits,
    misses: count - hits,
    hitRate,
    edge: count > 0 ? hitRate - randomBase : 0,
    longestMiss: miss.eligibleCount ? miss.longest : null,
    longestHit: hit.eligibleCount ? hit.longest : null,
    currentMiss: miss.eligibleCount ? miss.current : null,
    currentHit: hit.eligibleCount ? hit.current : null,
  };
}

function summarizeMode(rows: FiveNoHitRow[], mode: FiveNoHitModeKey): FiveNoHitModeSummary {
  const settled = rows.filter(r => r.actual !== null && r.warmupReady && r.hits[mode].hit5 !== null);
  const algoHitRates: [number, number, number] = [0, 1, 2].map(idx => {
    const valid = settled.filter(r => r.hits[mode].algoHits[idx] !== null);
    if (valid.length === 0) return 0;
    return valid.filter(r => r.hits[mode].algoHits[idx] === true).length / valid.length;
  }) as [number, number, number];

  const hits5 = settled.map(r => r.hits[mode].hit5 === true);

  return {
    k5: summarizeTier(settled, mode, 'hit5', FIVE_NO_HIT_RAND_5),
    k6: summarizeTier(settled, mode, 'hit6', FIVE_NO_HIT_RAND_6),
    k7: summarizeTier(settled, mode, 'hit7', FIVE_NO_HIT_RAND_7),
    algoHitRates,
    snowballAt210: simulateFiveNoHitSnowball(hits5, 2.1),
  };
}

export function buildFiveNoHit(input: unknown): FiveNoHitResult {
  const startedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();
  const {draws, integrity} = parseDraws(input);
  const latest = {year: draws[draws.length - 1].year, No: draws[draws.length - 1].No};
  const target = nextFiveNoHitIssue(latest);
  const totalDraws = draws.length;

  // Precompute per-anchor hit matrix strictly for historical draws (t < totalDraws)
  const anchorHitMatrix: Uint8Array[] = ANCHOR_DEFS.map(() => new Uint8Array(totalDraws));
  for (let a = 0; a < ANCHOR_DEFS.length; a++) {
    const def = ANCHOR_DEFS[a];
    const arr = anchorHitMatrix[a];
    for (let t = 225; t < totalDraws; t++) {
      const pred = def.fn(draws, t);
      arr[t] = draws[t].numbers.includes(pred) ? 0 : 1;
    }
  }

  // Strictly causal streaming trackers
  const ballTot = new Int32Array(50);
  const bothMiss = Array.from({length: 50}, () => new Int32Array(50));
  const lastWaveSeen = new Int32Array(6).fill(-1);
  const lastTailSeen = new Int32Array(10).fill(-1);

  const computeRowAt = (t: number, includeAnchorVotes: boolean): FiveNoHitRow => {
    const actualDraw = t < totalDraws ? draws[t] : null;
    const issue = actualDraw ? {year: actualDraw.year, No: actualDraw.No} : target;
    const p1 = draws[t - 1].numbers;
    const p2 = draws[t - 2].numbers;
    const s1 = new Set(p1);
    const union2 = [...new Set([...p1, ...p2])];

    // Causal recent counts
    const f100 = new Int32Array(50);
    const c10 = [0, 0, 0];
    const w10 = new Int32Array(6);
    const tl1 = new Int32Array(10);
    const tl20 = new Int32Array(10);
    for (let j = Math.max(0, t - 100); j < t; j++) {
      const nums = draws[j].numbers;
      for (const n of nums) {
        f100[n] += 1;
        if (j >= t - 20) tl20[tailOf(n)] += 1;
        if (j >= t - 10) {
          c10[colorIdxOf(n)] += 1;
          w10[waveIdxOf(n)] += 1;
        }
        if (j === t - 1) tl1[tailOf(n)] += 1;
      }
    }

    // Color / Half-Wave / Tail causal radar
    const c10Rate = c10.map((v, i) => v / COLOR_POOL_SIZE[i]);
    const coldestColorIdx = [0, 1, 2].sort((a, b) => c10Rate[a] - c10Rate[b] || a - b)[0];
    const hottestColorIdx = [0, 1, 2].sort((a, b) => c10Rate[b] - c10Rate[a] || a - b)[0];

    const w10Rate = Array.from(w10, (v, i) => v / WAVE_POOL_SIZE[i]);
    const coldestWaveIdx = [0, 1, 2, 3, 4, 5].sort((a, b) => w10Rate[a] - w10Rate[b] || a - b)[0];
    const hottestWaveIdx = [0, 1, 2, 3, 4, 5].sort((a, b) => w10Rate[b] - w10Rate[a] || a - b)[0];

    const tl20Rate = Array.from(tl20, (v, i) => v / TAIL_POOL_SIZE[i]);
    const hottestTail20 = Array.from({length: 10}, (_, i) => i).sort(
      (a, b) => tl20Rate[b] - tl20Rate[a] || a - b,
    )[0];
    const coldestTail20 = Array.from({length: 10}, (_, i) => i).sort(
      (a, b) => tl20Rate[a] - tl20Rate[b] || a - b,
    )[0];

    const reboundWaveSet = new Set<number>();
    const reboundWaves: Array<{label: HalfWaveLabel; gap: number}> = [];
    const coldGapWaveSet = new Set<number>();
    const coldGapWaves: Array<{label: HalfWaveLabel; gap: number}> = [];
    for (let w = 0; w < 6; w++) {
      const gap = lastWaveSeen[w] >= 0 ? t - 1 - lastWaveSeen[w] : 0;
      if (gap >= 3) {
        reboundWaveSet.add(w);
        reboundWaves.push({label: HALF_WAVE_CLASSES[w].label, gap});
      } else if (gap === 1 || gap === 2) {
        coldGapWaveSet.add(w);
        coldGapWaves.push({label: HALF_WAVE_CLASSES[w].label, gap});
      }
    }

    const goldTailSet = new Set<number>();
    const goldTails: number[] = [];
    const burstTails: number[] = [];
    for (let tl = 0; tl < 10; tl++) {
      const gap = lastTailSeen[tl] >= 0 ? t - 1 - lastTailSeen[tl] : 0;
      if (gap === 3) {
        goldTailSet.add(tl);
        goldTails.push(tl);
      }
      if (tl1[tl] >= 3) burstTails.push(tl);
    }

    const colorTail: FiveNoHitColorTailProfile = {
      coldestColor: COLOR_ORDER[coldestColorIdx],
      hottestColor: COLOR_ORDER[hottestColorIdx],
      coldestWave: HALF_WAVE_CLASSES[coldestWaveIdx].label,
      hottestWave: HALF_WAVE_CLASSES[hottestWaveIdx].label,
      reboundWaves,
      coldGapWaves,
      goldTails,
      burstTails,
      hottestTail20,
      coldestTail20,
    };

    const isReboundWave = (n: number) => reboundWaveSet.has(waveIdxOf(n));
    const isGoldTail = (n: number) => goldTailSet.has(tailOf(n));
    const isColdColor = (n: number) => colorIdxOf(n) === coldestColorIdx;
    const isColdWave = (n: number) => waveIdxOf(n) === coldestWaveIdx;
    const isColdGapWave = (n: number) => coldGapWaveSet.has(waveIdxOf(n));

    // Score anchor pools strictly causally using t-60..t-1
    const scoreAnchorIndices = (indices: number[], decay: number, power: number) => {
      const w = new Float64Array(50);
      const vc = new Int32Array(50);
      const voteDetails: FiveNoHitAnchorVoteDetail[] = [];

      for (const idx of indices) {
        const def = ANCHOR_DEFS[idx];
        const hitArr = anchorHitMatrix[idx];
        const ok1 = hitArr[t - 1];
        const ok2 = hitArr[t - 2];
        let numW = 0;
        let denW = 0;
        let mult = 1;
        for (let lag = 1; lag <= 60; lag++) {
          numW += hitArr[t - lag] * mult;
          denW += mult;
          mult *= decay;
        }
        const ewmaAcc = numW / denW;
        const sc = Math.max(0.05, ewmaAcc - 0.7) ** power + 0.35 * (ok1 * 0.5 + ok2 * 1.0);
        const pred = def.fn(draws, t);
        w[pred] += sc;
        vc[pred] += 1;
        if (includeAnchorVotes) {
          voteDetails.push({
            name: def.name,
            group: def.group,
            number: pred,
            ewmaAcc,
            ok1: ok1 === 1,
            ok2: ok2 === 1,
          });
        }
      }
      const order = Array.from({length: 49}, (_, i) => i + 1).sort(
        (a, b) =>
          w[b] - w[a] ||
          vc[b] - vc[a] ||
          (s1.has(a) ? 1 : 0) - (s1.has(b) ? 1 : 0) ||
          f100[a] - f100[b] ||
          a - b,
      );
      return {order, w, vc, voteDetails};
    };

    const all23Indices = ANCHOR_DEFS.map((_, i) => i);
    const a23 = scoreAnchorIndices(all23Indices, 0.97, 1.5);
    const a12 = scoreAnchorIndices(UNIFORM_ANCHOR_INDICES, 0.98, 1.0);

    // Algorithm 3 for M4 (and Algorithm 1 for Stat3): Previous 2 draws mirror (50 - x), avoiding prev draw, coldest 2
    const mirrorPool = [...new Set(union2.map(n => 50 - n))].filter(n => !s1.has(n));
    const mirrorSorted = [...mirrorPool].sort(
      (a, b) => ballTot[a] - ballTot[b] || f100[a] - f100[b] || a - b,
    );
    const mirrorTop2 = mirrorSorted.slice(0, 2);
    const mirrorSet = new Set(mirrorPool);

    // Pure statistical Algorithm 2 (Stat3): Global best both-miss pair (avoiding prev draw)
    const candsNoPrev = Array.from({length: 49}, (_, i) => i + 1).filter(n => !s1.has(n));
    let bestA = candsNoPrev[0];
    let bestB = candsNoPrev[1];
    let bestBoth = -1;
    for (let i = 0; i < candsNoPrev.length; i++) {
      for (let j = i + 1; j < candsNoPrev.length; j++) {
        const a = candsNoPrev[i];
        const b = candsNoPrev[j];
        const val = bothMiss[a][b];
        if (
          val > bestBoth ||
          (val === bestBoth && f100[a] + f100[b] < f100[bestA] + f100[bestB])
        ) {
          bestBoth = val;
          bestA = a;
          bestB = b;
        }
      }
    }
    const globalPairTop2 = [bestA, bestB];

    // Pure statistical Algorithm 3 (Stat3): Color & Tail cold-shield Top 2 (0 anchors)
    const ctStatOrder = Array.from({length: 49}, (_, i) => i + 1)
      .map(n => {
        let s = 0;
        if (isColdColor(n)) s += 1.0;
        if (colorIdxOf(n) === hottestColorIdx) s -= 1.0;
        if (isColdGapWave(n)) s += 1.2;
        if (isReboundWave(n)) s -= 3.0;
        if (isColdWave(n)) s += 0.8;
        if (waveIdxOf(n) === hottestWaveIdx) s -= 1.0;
        if (isGoldTail(n)) s += 2.5;
        if (tl1[tailOf(n)] >= 3) s += 1.5;
        if (tailOf(n) === hottestTail20) s += 0.8;
        if (tailOf(n) === coldestTail20) s += 0.6;
        if (s1.has(n)) s -= 2.0;
        s -= (ballTot[n] / Math.max(1, t)) * 18 + f100[n] * 0.12;
        return {n, s};
      })
      .sort((a, b) => b.s - a.s || a.n - b.n)
      .map(x => x.n);
    const ctStatTop2 = ctStatOrder.slice(0, 2);

    const buildModeOutput = (
      algos: [FiveNoHitAlgoSlot, FiveNoHitAlgoSlot, FiveNoHitAlgoSlot],
      refOrder: number[],
      applyReboundShield: boolean,
    ): FiveNoHitModeOutput => {
      const votes = new Int32Array(50);
      const uniq = new Set<number>();
      for (const slot of algos) {
        for (const n of slot.picks) {
          votes[n] += 1;
          uniq.add(n);
        }
      }
      const overlapNumbers = [...uniq].filter(n => votes[n] >= 2).sort((a, b) => a - b);
      const refPos = new Int32Array(50).fill(49);
      refOrder.forEach((n, i) => {
        refPos[n] = i;
      });
      const rankScore = (n: number) =>
        refPos[n] +
        (s1.has(n) ? 10 : 0) +
        f100[n] * 0.35 +
        (applyReboundShield && isReboundWave(n) ? 60 : 0);

      const orderedUniq = [...uniq].sort(
        (a, b) =>
          (applyReboundShield ? (isReboundWave(a) ? 1 : 0) - (isReboundWave(b) ? 1 : 0) : 0) ||
          votes[b] - votes[a] ||
          rankScore(a) - rankScore(b) ||
          a - b,
      );
      const rest = refOrder
        .filter(n => !uniq.has(n))
        .sort(
          (a, b) =>
            (applyReboundShield ? (isReboundWave(a) ? 1 : 0) - (isReboundWave(b) ? 1 : 0) : 0) ||
            rankScore(a) - rankScore(b) ||
            a - b,
        );
      const ordered7 = [...orderedUniq, ...rest].slice(0, 7);
      const picks5 = ordered7.slice(0, 5).sort((a, b) => a - b);
      const picks6 = ordered7.slice(0, 6).sort((a, b) => a - b);
      const picks7 = [...ordered7].sort((a, b) => a - b);
      const extra6 = ordered7[5];
      const extra7 = ordered7[6];

      const badgesByBall: Record<number, FiveNoHitBallBadge[]> = {};
      for (const n of ordered7) {
        const b: FiveNoHitBallBadge[] = [];
        if (votes[n] >= 2) b.push('overlap');
        if (isGoldTail(n)) b.push('goldTail');
        if (isColdColor(n)) b.push('coldColor');
        if (isColdWave(n)) b.push('coldWave');
        else if (isColdGapWave(n)) b.push('coldGapWave');
        if (mirrorSet.has(n) && algos.some(slot => slot.key === 'mirror50' && slot.picks.includes(n))) {
          b.push('mirror');
        }
        if (isReboundWave(n)) b.push('reboundWave');
        if (s1.has(n)) b.push('prevDraw');
        badgesByBall[n] = b;
      }

      const reboundCountIn5 = picks5.filter(isReboundWave).length;
      const goldTailCountIn5 = picks5.filter(isGoldTail).length;
      const coldColorCountIn5 = picks5.filter(isColdColor).length;
      const resonanceScore =
        overlapNumbers.length * 2 + goldTailCountIn5 * 2 + coldColorCountIn5 - reboundCountIn5 * 3;
      const resonanceLevel: FiveNoHitResonanceLevel =
        reboundCountIn5 > 0
          ? 'caution'
          : overlapNumbers.length >= 1 || goldTailCountIn5 >= 1 || coldColorCountIn5 >= 2
            ? 'strong'
            : 'normal';

      return {
        algos,
        overlapNumbers,
        picks5,
        picks6,
        picks7,
        extra6,
        extra7,
        ordered7,
        badgesByBall,
        resonanceLevel,
        resonanceScore,
        reboundCountIn5,
        goldTailCountIn5,
        coldColorCountIn5,
      };
    };

    const m4Algo1: FiveNoHitAlgoSlot = {
      key: 'a23',
      name: '算法 ① · 23 锚点重票精英',
      shortName: '23 锚点精英',
      description: '全 23 个冻结 7 码锚点按近 60 期指数加权 + 前 2 期全对加分投票，只拿最硬前 2 名。',
      picks: a23.order.slice(0, 2),
      details: a23.order
        .slice(0, 2)
        .map(n => `${String(n).padStart(2, '0')}(${a23.vc[n]}票)`)
        .join('、'),
    };
    const m4Algo2: FiveNoHitAlgoSlot = {
      key: 'a12',
      name: '算法 ② · 12 满值域锚点',
      shortName: '12 满值域',
      description: '均匀覆盖全部 49 码的 12 个冻结线性/交互锚点，按前 2 期表现 + 近 60 期加权挑前 2 名。',
      picks: a12.order.slice(0, 2),
      details: a12.order
        .slice(0, 2)
        .map(n => `${String(n).padStart(2, '0')}(${a12.vc[n]}票)`)
        .join('、'),
    };
    const mirrorSlot: FiveNoHitAlgoSlot = {
      key: 'mirror50',
      name: '算法 ③ · 前 2 期对称镜像 (50-x)',
      shortName: '前2期镜像',
      description: '取前 2 期全部开奖号做 50-x 对称镜像，避开上期刚开号，挑历史累计最冷的 2 个。',
      picks: mirrorTop2,
      details: mirrorTop2
        .map(n => `50-${String(50 - n).padStart(2, '0')}→${String(n).padStart(2, '0')}`)
        .join('、'),
    };

    const statAlgo2: FiveNoHitAlgoSlot = {
      key: 'pairCold',
      name: '算法 ② · 全局双不中冷配对',
      shortName: '双不中配对',
      description: '避开上期 7 码，从剩下 42 码里找历史上“两个一起都不开”次数最高的一对。',
      picks: globalPairTop2,
      details: `历史同不中 ${bestBoth}/${t} 期 (${((bestBoth / Math.max(1, t)) * 100).toFixed(1)}%)`,
    };
    const statAlgo3: FiveNoHitAlgoSlot = {
      key: 'colorTail',
      name: '算法 ③ · 波色尾数冷势',
      shortName: '色尾冷势',
      description: '避开断 3+ 期反弹半波与上期号，优先断 3 期金尾、最冷波色/半波与历史冷号。',
      picks: ctStatTop2,
      details: `最冷${colorTail.coldestColor}波 · ${colorTail.coldestWave}${
        colorTail.goldTails.length > 0 ? ` · 金尾 ${colorTail.goldTails.join('/')}尾` : ''
      }`,
    };

    const m4Out = buildModeOutput([m4Algo1, m4Algo2, mirrorSlot], a23.order, true);
    const stat3Out = buildModeOutput([mirrorSlot, statAlgo2, statAlgo3], ctStatOrder, true);

    const evalModeHit = (out: FiveNoHitModeOutput) => {
      if (!actualDraw) {
        return {
          hit5: null,
          hit6: null,
          hit7: null,
          algoHits: [null, null, null] as [boolean | null, boolean | null, boolean | null],
          appeared5: [] as number[],
        };
      }
      const actSet = new Set(actualDraw.numbers);
      const appeared5 = out.picks5.filter(n => actSet.has(n));
      return {
        hit5: appeared5.length === 0,
        hit6: out.picks6.every(n => !actSet.has(n)),
        hit7: out.picks7.every(n => !actSet.has(n)),
        algoHits: [
          out.algos[0].picks.every(n => !actSet.has(n)),
          out.algos[1].picks.every(n => !actSet.has(n)),
          out.algos[2].picks.every(n => !actSet.has(n)),
        ] as [boolean | null, boolean | null, boolean | null],
        appeared5,
      };
    };

    return {
      year: issue.year,
      No: issue.No,
      actual: actualDraw ? [...actualDraw.numbers] : null,
      prev1Numbers: [...p1],
      prev2Numbers: [...p2],
      warmupReady: t >= FIVE_NO_HIT_WARMUP,
      colorTail,
      modes: {m4: m4Out, stat3: stat3Out},
      hits: {
        m4: evalModeHit(m4Out),
        stat3: evalModeHit(stat3Out),
      },
      ...(includeAnchorVotes ? {anchorVotes: a23.voteDetails} : {}),
    };
  };

  const rows: FiveNoHitRow[] = [];
  for (let t = 0; t < totalDraws; t++) {
    if (t >= FIVE_NO_HIT_WARMUP) {
      rows.push(computeRowAt(t, false));
    }
    // Update causal state STRICTLY AFTER predicting draw t
    const nums = draws[t].numbers;
    const actSet = new Set(nums);
    for (const n of nums) {
      ballTot[n] += 1;
      lastWaveSeen[waveIdxOf(n)] = t;
      lastTailSeen[tailOf(n)] = t;
    }
    for (let a = 1; a <= 49; a++) {
      if (actSet.has(a)) continue;
      for (let b = a + 1; b <= 49; b++) {
        if (!actSet.has(b)) {
          bothMiss[a][b] += 1;
          bothMiss[b][a] += 1;
        }
      }
    }
  }

  const current = computeRowAt(totalDraws, true);

  const settledAll = rows.filter(r => r.actual !== null && r.warmupReady);
  const focusYearRows = settledAll.filter(r => r.year === FIVE_NO_HIT_FOCUS_YEAR);
  const oosRows = focusYearRows.filter(r => r.No >= FIVE_NO_HIT_OOS_START_NO);
  const oosFirstHalf = oosRows.filter(r => r.No <= 304);
  const oosSecondHalf = oosRows.filter(r => r.No >= 305);
  const threeYearRows = settledAll.filter(r => r.year >= 2024);

  const summarizeBoth = (sample: FiveNoHitRow[]): Record<FiveNoHitModeKey, FiveNoHitModeSummary> => ({
    m4: summarizeMode(sample, 'm4'),
    stat3: summarizeMode(sample, 'stat3'),
  });

  const windowRows: FiveNoHitWindowRow[] = [
    {key: 'recent20', label: '最近 20 期', ...summarizeBoth(settledAll.slice(-20))},
    {key: 'recent50', label: '最近 50 期', ...summarizeBoth(settledAll.slice(-50))},
    {
      key: 'oos255',
      label: `${FIVE_NO_HIT_FOCUS_YEAR} 写死后真样本外 (${FIVE_NO_HIT_OOS_START_NO}期起)`,
      ...summarizeBoth(oosRows),
    },
    {key: 'year2026', label: `${FIVE_NO_HIT_FOCUS_YEAR} 全年`, ...summarizeBoth(focusYearRows)},
    {
      key: 'threeYear',
      label: `跨年三年 (2024–${FIVE_NO_HIT_FOCUS_YEAR})`,
      ...summarizeBoth(threeYearRows.length > 0 ? threeYearRows : settledAll),
    },
  ];

  const years = [...new Set(settledAll.map(r => r.year))].sort((a, b) => a - b);
  const yearRows: FiveNoHitYearRow[] = years.map(yr => ({
    year: yr,
    ...summarizeBoth(settledAll.filter(r => r.year === yr)),
  }));

  const buildExecutionGuide = (mode: FiveNoHitModeKey): FiveNoHitExecutionGuide => {
    const rec20 = settledAll.slice(-20);
    const recent20Hits5 = rec20.filter(r => r.hits[mode].hit5 === true).length;
    const recent20Count = rec20.length;
    const recent20Pnl210 = recent20Hits5 * 2.1 - recent20Count;

    const hitStreak = summarizeHitStreaks(
      settledAll,
      r => r.hits[mode].hit5 === true,
      r => r.hits[mode].hit5 !== null,
    );
    const missStreak = summarizeMissStreaks(
      settledAll,
      r => r.hits[mode].hit5 === true,
      r => r.hits[mode].hit5 !== null,
    );
    const currentHitStreak5 = hitStreak.eligibleCount ? hitStreak.current : 0;
    const currentMissStreak5 = missStreak.eligibleCount ? missStreak.current : 0;
    const inBrake = recent20Count >= 20 && recent20Pnl210 < 0;
    const snowballStep: 0 | 1 = !inBrake && currentHitStreak5 % 2 === 1 ? 1 : 0;

    const curOut = current.modes[mode];
    return {
      resonanceLevel: curOut.resonanceLevel,
      overlapCount: curOut.overlapNumbers.length,
      goldTailCountIn5: curOut.goldTailCountIn5,
      coldColorCountIn5: curOut.coldColorCountIn5,
      reboundCountIn5: curOut.reboundCountIn5,
      recent20Count,
      recent20Hits5,
      recent20HitRate5: recent20Count > 0 ? recent20Hits5 / recent20Count : 0,
      recent20Pnl210,
      currentHitStreak5,
      currentMissStreak5,
      snowballStep,
    };
  };

  const missRunsForMode = (mode: FiveNoHitModeKey) =>
    summarizeMissStreaks(
      focusYearRows,
      r => r.hits[mode].hit5 === true,
      r => r.hits[mode].hit5 !== null,
    ).runs;

  const canRecordForward =
    current.warmupReady &&
    integrity.missingPeriods === 0 &&
    integrity.duplicatePeriods === 0 &&
    integrity.droppedAfterGap === 0 &&
    integrity.rejected === 0;

  const endedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();

  return {
    version: FIVE_NO_HIT_VERSION,
    focusYear: FIVE_NO_HIT_FOCUS_YEAR,
    oosStartNo: FIVE_NO_HIT_OOS_START_NO,
    latest,
    target,
    historyDigest: labHistoryDigest(draws),
    computeMs: Math.max(1, Math.round(endedAt - startedAt)),
    integrity,
    canRecordForward,
    rows,
    current,
    oosSummary: summarizeBoth(oosRows),
    oosFirstHalfSummary: summarizeBoth(oosFirstHalf),
    oosSecondHalfSummary: summarizeBoth(oosSecondHalf),
    threeYearSummary: summarizeBoth(threeYearRows.length > 0 ? threeYearRows : settledAll),
    windowRows,
    yearRows,
    executionGuide: {
      m4: buildExecutionGuide('m4'),
      stat3: buildExecutionGuide('stat3'),
    },
    missRuns2026: {
      m4: missRunsForMode('m4'),
      stat3: missRunsForMode('stat3'),
    },
  };
}
