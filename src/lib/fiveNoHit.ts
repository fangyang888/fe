import {labHistoryDigest} from './likely32Lab';
import type {Draw} from './likely32Lab';
import type {Issue} from './likely32Tracker';
import {
  HALF_WAVE_CLASSES,
  halfWaveLabelOf,
  standardColorForNumber,
  type BallColor,
  type HalfWaveLabel,
} from './colorParityObservation';
import {ZODIACS, type Zodiac} from './zodiacLabels';

export const FIVE_NO_HIT_VERSION = 'five-nohit-dualcore-m4-u60-hedge-v1';
export const FIVE_NO_HIT_FOCUS_YEAR = 2026;
export const FIVE_NO_HIT_OOS_START_NO = 255;
export const FIVE_NO_HIT_WARMUP = 290;
export const FIVE_NO_HIT_SNIPER_MIN_HIST = 150;
export const FIVE_NO_HIT_SNIPER_ROLLING_WIN = 250;
export const FIVE_NO_HIT_SNIPER_QUANTILE = 0.8;

export const FIVE_NO_HIT_RAND_2 = (42 * 41) / (49 * 48);
export const FIVE_NO_HIT_RAND_5 = (42 * 41 * 40 * 39 * 38) / (49 * 48 * 47 * 46 * 45);
export const FIVE_NO_HIT_RAND_6 =
  (42 * 41 * 40 * 39 * 38 * 37) / (49 * 48 * 47 * 46 * 45 * 44);
export const FIVE_NO_HIT_RAND_7 =
  (42 * 41 * 40 * 39 * 38 * 37 * 36) / (49 * 48 * 47 * 46 * 45 * 44 * 43);

export type FiveNoHitTabKey = 'hedge' | 'green';
export type FiveNoHitSignalLevel = 'green' | 'neutral' | 'skip';

export type FiveNoHitBandSlot = {
  key: 'band4_6' | 'band7_10' | 'band11p';
  name: string;
  shortName: string;
  lagRangeLabel: string;
  poolSize: number;
  picks: number[];
  details: string;
};

export type FiveNoHitAnchorVoteDetail = {
  name: string;
  group: 'linear' | 'interact' | 'nonlinear';
  number: number;
  ewmaAcc: number;
  ok1: boolean;
  ok2: boolean;
};

export type FiveNoHitBallInfo = {
  number: number;
  u60Score: number;
  lag: number;
  freq20: number;
  zodiac: Zodiac;
  color: BallColor;
  wave: HalfWaveLabel;
  tailDiffHits: number; // how many of the 7 drop positions had tail-diff == tail(x)
  tags: Array<{label: string; tone: 'good' | 'warn' | 'neutral'}>;
};

export type FiveNoHitDropBrief = {
  s1: {year: number; No: number; number: number; color: BallColor; wave: HalfWaveLabel; zodiac: Zodiac};
  s2: {year: number; No: number; number: number; color: BallColor; wave: HalfWaveLabel; zodiac: Zodiac};
  s3: {year: number; No: number; number: number; color: BallColor; wave: HalfWaveLabel; zodiac: Zodiac};
  prevSum7Tail: number;
  tailDiff12: number;
  tailSum12: number;
  hotDropDiffTails: Array<{tail: number; count: number}>; // tails with >=3 drop-order position tail-diff hits
  goldTails: number[];
  reboundWaves: Array<{label: HalfWaveLabel; gap: number}>;
  excludedRecent3Count: number;
  excludedRecent3Numbers: number[];
};

export type FiveNoHitLearnedRule = {
  cellIndex: number;
  category: string;
  label: string;
  weight: number;
  allMissRate: number;
  sampleCount: number;
};

export type FiveNoHitRow = {
  year: number;
  No: number;
  actual: number[] | null;
  warmupReady: boolean;

  // Primary: Dual-Core Split Hedge (0.5 A-group + 0.5 disjoint B-group, 10 distinct balls)
  groupAPicks5: number[]; // M4(7) reranked by Unit60 -> top 5 (sorted ascending)
  groupAPicks6: number[]; // sorted ascending
  groupAPicks7: number[]; // sorted ascending
  groupAExtra6: number;
  groupAExtra7: number;
  groupAOrdered7: number[]; // priority order
  groupBPicks5: number[]; // Disjoint Unit60 strict golden-3 (excluding groupAPicks5, sorted ascending)
  groupBBands: [FiveNoHitBandSlot, FiveNoHitBandSlot, FiveNoHitBandSlot];
  m4RawAlgos: Array<{key: string; name: string; picks: number[]; details: string}>;

  // Secondary tab: Pure 0-anchor Unit56 Green-Light Sniper
  sniperReady: boolean;
  greenSignal: FiveNoHitSignalLevel;
  greenResonanceScore: number;
  greenThreshold80: number | null;
  greenPercentile: number | null;
  greenPicks5: number[];
  greenPicks6: number[];
  greenPicks7: number[];
  greenExtra6: number;
  greenExtra7: number;
  greenBands: [FiveNoHitBandSlot, FiveNoHitBandSlot, FiveNoHitBandSlot];

  ballInfos: Record<number, FiveNoHitBallInfo>;
  dropBrief: FiveNoHitDropBrief;
  anchorVotes?: FiveNoHitAnchorVoteDetail[];

  // Settlements against all 7 drawn balls
  hitA5: boolean | null;
  hitA6: boolean | null;
  hitA7: boolean | null;
  hitB5: boolean | null;
  appearedA5: number[];
  appearedB5: number[];
  hedgeWinCount: 0 | 1 | 2 | null; // 2=双中, 1=中1保本微赚, 0=双挂全亏

  greenHit5: boolean | null;
  greenHit6: boolean | null;
  greenHit7: boolean | null;
  greenAppeared5: number[];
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

export type FiveNoHitHedgeStats = {
  count: number;
  bothHit: number;
  oneHit: number;
  bothMiss: number;
  noLossRate: number;
  bothHitRate: number;
  oneHitRate: number;
  fullLossRate: number;
  longestFullLoss: number | null;
  currentFullLoss: number | null;
  longestNoLoss: number | null;
  currentNoLoss: number | null;
  netAtOdds: number;
  roiAtOdds: number;
  maxDDAtOdds: number;
};

export type FiveNoHitDualSummary = {
  hedge: FiveNoHitHedgeStats;
  groupA5: FiveNoHitTierMetric;
  groupA6: FiveNoHitTierMetric;
  groupA7: FiveNoHitTierMetric;
  groupB5: FiveNoHitTierMetric;
  groupASnowball210: FiveNoHitSnowballStats;
};

export type FiveNoHitGreenSummary = {
  k5: FiveNoHitTierMetric;
  k6: FiveNoHitTierMetric;
  k7: FiveNoHitTierMetric;
  snowballAt210: FiveNoHitSnowballStats;
};

export type FiveNoHitWindowRow = {
  key: string;
  label: string;
  dual: FiveNoHitDualSummary;
  green: FiveNoHitGreenSummary;
};

export type FiveNoHitYearRow = {
  year: number;
  dual: FiveNoHitDualSummary;
  green: FiveNoHitGreenSummary;
};

export type FiveNoHitExecutionGuide = {
  recent20Count: number;
  recent20NoLoss: number;
  recent20BothHit: number;
  recent20FullLoss: number;
  recent20HedgeNet210: number;
  recent20AHits5: number;
  currentNoLossStreak: number;
  currentFullLossStreak: number;
  currentAHitStreak: number;
  drawsSinceLastGreen: number;
  greenSignal: FiveNoHitSignalLevel;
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
  topPositiveRules: FiveNoHitLearnedRule[];
  topNegativeRules: FiveNoHitLearnedRule[];
  oosDual: FiveNoHitDualSummary;
  threeYearDual: FiveNoHitDualSummary;
  oosGreen: FiveNoHitGreenSummary;
  threeYearGreen: FiveNoHitGreenSummary;
  windowRows: FiveNoHitWindowRow[];
  yearRows: FiveNoHitYearRow[];
  executionGuide: FiveNoHitExecutionGuide;
  fullLossRuns2026: Array<{from: Issue; through: Issue; length: number; ongoing: boolean}>;
  greenMissRuns2026: Array<{from: Issue; through: Issue; length: number; ongoing: boolean}>;
};

// =========================================================================
// Internal constants & helpers
// =========================================================================

type ParsedDraw = Draw & {zMap: number};
type AnchorDef = {
  name: string;
  group: 'linear' | 'interact' | 'nonlinear';
  uniform: boolean;
  fn: (draws: Draw[], t: number) => number;
};

const ALL49 = Array.from({length: 49}, (_, i) => i + 1);
const BASE_MISS_RATE = 42 / 49;
const BASE_LOG_ODDS = Math.log(42 / 7);
const wrap49 = (v: number) => ((((v - 1) % 49) + 49) % 49) + 1;

// 14 original Unit56 tables (56 cells) + 1 symmetric drop-order 7-position tail-diff collision table (4 cells) = 60 cells
const TABLE_SIZES = [10, 12, 2, 2, 2, 2, 5, 2, 2, 3, 3, 2, 5, 4, 4] as const;
const CELLS_U56 = 56;
const CELLS_U60 = 60;
const OFFSETS: number[] = [];
{
  let o = 0;
  for (const sz of TABLE_SIZES) {
    OFFSETS.push(o);
    o += sz;
  }
}

const WIN_SHORT = 240;
const WIN_MID = 540;

const isLeapYear = (year: number) => new Date(Date.UTC(year, 1, 29)).getUTCMonth() === 1;

export function nextFiveNoHitIssue(issue: Issue): Issue {
  const yearLength = isLeapYear(issue.year) ? 366 : 365;
  return issue.No >= yearLength ? {year: issue.year + 1, No: 1} : {year: issue.year, No: issue.No + 1};
}

const isAdjacent = (prev: Issue, next: Issue) =>
  (next.year === prev.year && next.No === prev.No + 1) ||
  (next.year === prev.year + 1 && next.No === 1);

const colorIdxOf = (n: number): number => {
  const c = standardColorForNumber(n)!;
  return c === '红' ? 0 : c === '蓝' ? 1 : 2;
};
const waveIdxOf = (n: number): number => {
  const label = halfWaveLabelOf(n, standardColorForNumber(n)!);
  return HALF_WAVE_CLASSES.findIndex(c => c.label === label);
};
const tailOf = (n: number): number => n % 10;
const heOf = (n: number): number => Math.floor(n / 10) + (n % 10);
const zIdxOf = (n: number, zMap: number): number => (zMap - ((n - 1) % 12) + 12) % 12;

// All 23 frozen 7-ball anchor formulas (frozen on/before 2026-254)
const ANCHOR_DEFS: AnchorDef[] = [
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
const ALL23_ANCHOR_INDICES = ANCHOR_DEFS.map((_, i) => i);

function fallbackZMapForYear(year: number): number {
  return (((year - 2020) % 12) + 12) % 12;
}

function inferZMap(row: Record<string, unknown>, year: number): number {
  const infos = row.numberInfos;
  if (Array.isArray(infos)) {
    for (const item of infos) {
      if (!item || typeof item !== 'object') continue;
      const num = Number((item as Record<string, unknown>).number);
      const zod = (item as Record<string, unknown>).zodiac;
      if (Number.isInteger(num) && num >= 1 && num <= 49 && typeof zod === 'string') {
        const zi = (ZODIACS as readonly string[]).indexOf(zod);
        if (zi >= 0) return (zi + ((num - 1) % 12)) % 12;
      }
    }
  }
  return fallbackZMapForYear(year);
}

function parseDraws(input: unknown): {draws: ParsedDraw[]; integrity: FiveNoHitIntegrity} {
  if (!Array.isArray(input)) throw new Error('历史接口应返回记录数组');
  const buckets = new Map<string, Array<ParsedDraw | null>>();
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
    list.push({year, No, numbers, zMap: inferZMap(row, year)});
    buckets.set(key, list);
  }

  const valid: ParsedDraw[] = [];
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
    throw new Error(`有效历史开奖不足 ${FIVE_NO_HIT_WARMUP + 2} 期（当前仅 ${valid.length} 期）`);
  }

  let missingPeriods = 0;
  let contiguousEnd = valid.length;
  for (let i = 1; i < valid.length; i++) {
    if (!isAdjacent(valid[i - 1], valid[i])) {
      missingPeriods += 1;
      if (contiguousEnd === valid.length) contiguousEnd = i;
    }
  }
  const used = valid.slice(0, contiguousEnd);
  if (used.length < FIVE_NO_HIT_WARMUP + 2) {
    throw new Error(`连续历史开奖不足 ${FIVE_NO_HIT_WARMUP + 2} 期（当前连续段仅 ${used.length} 期）`);
  }

  return {
    draws: used,
    integrity: {
      rejected,
      duplicatePeriods,
      missingPeriods,
      droppedAfterGap: valid.length - used.length,
      totalValid: valid.length,
      usedCount: used.length,
      latestRaw,
    },
  };
}

function unitNormalizeLen(vec: Float64Array, len: number): Float64Array {
  let sumSq = 0;
  for (let i = 0; i < len; i++) sumSq += vec[i] * vec[i];
  const norm = Math.max(1e-12, Math.sqrt(sumSq));
  const out = new Float64Array(len);
  for (let i = 0; i < len; i++) out[i] = vec[i] / norm;
  return out;
}

function buildTriWinUnitVec(
  shortM: Float64Array,
  shortT: Float64Array,
  midM: Float64Array,
  midT: Float64Array,
  cumM: Float64Array,
  cumT: Float64Array,
  len: number,
): Float64Array {
  const buildOne = (mA: Float64Array, tA: Float64Array, priorN: number) => {
    const raw = new Float64Array(len);
    const pm = priorN * BASE_MISS_RATE;
    for (let i = 0; i < len; i++) {
      const p = (mA[i] + pm) / (tA[i] + priorN);
      raw[i] = Math.log(p / (1 - p)) - BASE_LOG_ODDS;
    }
    return unitNormalizeLen(raw, len);
  };
  const w240 = buildOne(shortM, shortT, 120);
  const w540 = buildOne(midM, midT, 160);
  const wAll = buildOne(cumM, cumT, 180);
  const blend = new Float64Array(len);
  for (let i = 0; i < len; i++) blend[i] = 0.25 * w240[i] + 0.35 * w540[i] + 0.4 * wAll[i];
  return unitNormalizeLen(blend, len);
}

type SpContext = {
  s1: number;
  s2: number;
  s3: number;
  zMap: number;
  z1: number;
  z2: number;
  t1: number;
  t2: number;
  t3: number;
  sum1Tail: number;
  wCnt: number[];
  zCnt: Int32Array;
  lag: Int32Array;
  tailGap: number[];
  waveGap: number[];
  f20: Int32Array;
  tdCnt: Int32Array; // 7 drop-order position tail-diff collision count per tail 0..9
  tailDiff12: number;
  tailDiff23: number;
  tailSum12: number;
  heS1: number;
  heTailSum12: number;
  zSum12: number;
};

function getBallCells60(x: number, c: SpContext): number[] {
  const tx = tailOf(x);
  const zx = zIdxOf(x, c.zMap);
  const hx = heOf(x);
  const wx = waveIdxOf(x);
  return [
    OFFSETS[0] + ((tx - c.t1 + 10) % 10),
    OFFSETS[1] + ((zx - c.z1 + 12) % 12),
    OFFSETS[2] + (tx === c.tailDiff12 ? 1 : 0),
    OFFSETS[3] + (tx === c.tailSum12 ? 1 : 0),
    OFFSETS[4] + (tx === c.tailDiff23 ? 1 : 0),
    OFFSETS[5] + (tx === c.sum1Tail ? 1 : 0),
    OFFSETS[6] + Math.min(4, Math.abs(hx - c.heS1)),
    OFFSETS[7] + (tx === c.heTailSum12 ? 1 : 0),
    OFFSETS[8] + (colorIdxOf(x) === colorIdxOf(c.s1) ? 1 : 0),
    OFFSETS[9] + Math.min(2, c.zCnt[zx]),
    OFFSETS[10] + Math.min(2, c.wCnt[wx]),
    OFFSETS[11] + (zx === c.zSum12 ? 1 : 0),
    OFFSETS[12] + Math.min(4, c.tailGap[tx]),
    OFFSETS[13] + Math.min(3, c.waveGap[wx]),
    OFFSETS[14] + Math.min(3, c.tdCnt[tx]),
  ];
}

function describeCell(cellIdx: number): {category: string; label: string} {
  if (cellIdx < OFFSETS[1]) {
    const k = cellIdx - OFFSETS[0];
    const hint =
      k === 0
        ? '（与S1同尾）'
        : k === 1
          ? '（S1尾+1 邻尾）'
          : k === 9
            ? '（S1尾-1 邻尾）'
            : k === 5
              ? '（S1尾+5 对冲尾）'
              : k === 3 || k === 7
                ? '（S1尾±3）'
                : '';
    return {category: '相对尾数', label: `尾数距S1尾 +${k}${hint}`};
  }
  if (cellIdx < OFFSETS[2]) {
    const k = cellIdx - OFFSETS[1];
    const hint =
      k === 0
        ? '（与S1同肖）'
        : k === 1
          ? '（S1后1位邻肖）'
          : k === 2
            ? '（S1后2位肖）'
            : k === 11
              ? '（S1前1位邻肖）'
              : k === 10
                ? '（S1前2位肖）'
                : k === 9
                  ? '（S1前3位肖）'
                  : '';
    return {category: '相对生肖', label: `生肖距S1肖 +${k}位${hint}`};
  }
  if (cellIdx < OFFSETS[3]) {
    return {category: '特码尾差', label: cellIdx === OFFSETS[2] + 1 ? '尾数 = |S1尾-S2尾|' : '非1-2期尾差'};
  }
  if (cellIdx < OFFSETS[4]) {
    return {category: '特码尾和', label: cellIdx === OFFSETS[3] + 1 ? '尾数 = (S1尾+S2尾)%10' : '非1-2期尾和'};
  }
  if (cellIdx < OFFSETS[5]) {
    return {category: '2-3期尾差', label: cellIdx === OFFSETS[4] + 1 ? '尾数 = |S2尾-S3尾|' : '非2-3期尾差'};
  }
  if (cellIdx < OFFSETS[6]) {
    return {category: '上期总和尾', label: cellIdx === OFFSETS[5] + 1 ? '撞上期7码总和尾' : '避开总和尾'};
  }
  if (cellIdx < OFFSETS[7]) {
    const k = cellIdx - OFFSETS[6];
    return {
      category: '合数关系',
      label: k === 0 ? '与S1同合数' : k === 1 ? '与S1邻合数(±1)' : `与S1合数差${k === 4 ? '≥4' : k}`,
    };
  }
  if (cellIdx < OFFSETS[8]) {
    return {category: '合数尾和', label: cellIdx === OFFSETS[7] + 1 ? '尾数 = (S1合+S2合)%10' : '非合数尾和'};
  }
  if (cellIdx < OFFSETS[9]) {
    return {category: '波色关系', label: cellIdx === OFFSETS[8] + 1 ? '与S1同波色' : '与S1异波色'};
  }
  if (cellIdx < OFFSETS[10]) {
    const k = cellIdx - OFFSETS[9];
    return {category: '3期特肖热度', label: k === 0 ? '非前3期特码肖' : k === 1 ? '前3期特码出1次肖' : '前3期特码热肖(≥2次)'};
  }
  if (cellIdx < OFFSETS[11]) {
    const k = cellIdx - OFFSETS[10];
    return {category: '3期半波热度', label: k === 0 ? '非前3期特码半波' : k === 1 ? '前3期特码出1次半波' : '前3期特码热半波(≥2次)'};
  }
  if (cellIdx < OFFSETS[12]) {
    return {category: '两期肖和', label: cellIdx === OFFSETS[11] + 1 ? '生肖 = (S1肖+S2肖)%12' : '避开肖和'};
  }
  if (cellIdx < OFFSETS[13]) {
    const k = cellIdx - OFFSETS[12];
    return {category: '尾数遗漏', label: k === 3 ? '断3期金尾（连续3期未开）' : k === 4 ? '尾数断≥4期' : `尾数遗漏${k}期`};
  }
  if (cellIdx < OFFSETS[14]) {
    const k = cellIdx - OFFSETS[13];
    return {category: '半波遗漏', label: k === 3 ? '断≥3期反弹半波（高危）' : `半波遗漏${k}期`};
  }
  const k = cellIdx - OFFSETS[14];
  return {
    category: '落球7位尾差',
    label: k === 3 ? '7个落球位尾差撞车≥3次（极硬）' : k === 0 ? '7个落球位尾差撞车0次' : `7个落球位尾差撞车${k}次`,
  };
}

function shortTagForCell(cellIdx: number, x: number, c: SpContext): string | null {
  const tx = tailOf(x);
  const zx = zIdxOf(x, c.zMap);
  if (cellIdx === OFFSETS[14] + 3) return `落球尾差×${c.tdCnt[tx]}`;
  if (cellIdx === OFFSETS[14] + 2) return `落球尾差×2`;
  if (cellIdx >= OFFSETS[0] && cellIdx < OFFSETS[1]) {
    const k = cellIdx - OFFSETS[0];
    if (k === 1 || k === 9) return `邻尾(${tx}尾)`;
    if (k === 5) return `对冲(${tx}尾)`;
    if (k === 3 || k === 7) return `尾±3(${tx}尾)`;
    return null;
  }
  if (cellIdx >= OFFSETS[1] && cellIdx < OFFSETS[2]) {
    const k = cellIdx - OFFSETS[1];
    const zLbl = ZODIACS[zx];
    if (k === 1) return `后1肖(${zLbl})`;
    if (k === 10) return `前2肖(${zLbl})`;
    if (k === 9) return `前3肖(${zLbl})`;
    if (k === 11) return `前1肖(${zLbl})`;
    if (k === 2) return `后2肖雷(${zLbl})`;
    return null;
  }
  if (cellIdx === OFFSETS[2] + 1) return `尾差(${tx}尾)`;
  if (cellIdx === OFFSETS[3] + 1) return `尾和(${tx}尾)`;
  if (cellIdx === OFFSETS[4] + 1) return `2-3尾差`;
  if (cellIdx === OFFSETS[5] + 1) return `总和尾`;
  if (cellIdx === OFFSETS[6]) return `同合(${heOf(x)})`;
  if (cellIdx === OFFSETS[9] + 2) return `3期热肖`;
  if (cellIdx === OFFSETS[10] + 2) return `3期热半波`;
  if (cellIdx === OFFSETS[12] + 3) return `断3金尾`;
  if (cellIdx === OFFSETS[13] + 3) return `反弹半波`;
  return null;
}

export function simulateFiveNoHitSnowball(hits: boolean[], odds5 = 2.1): FiveNoHitSnowballStats {
  const count = hits.length;
  let flatNet = 0;
  let flatPeak = 0;
  let flatMaxDD = 0;
  let snow2Net = 0;
  let snow2Peak = 0;
  let snow2MaxDD = 0;
  let prevWinStep = false;

  for (const hit of hits) {
    flatNet += hit ? odds5 - 1 : -1;
    if (flatNet > flatPeak) flatPeak = flatNet;
    if (flatPeak - flatNet > flatMaxDD) flatMaxDD = flatPeak - flatNet;

    const stake = prevWinStep ? odds5 : 1;
    snow2Net += hit ? stake * (odds5 - 1) : -stake;
    if (snow2Net > snow2Peak) snow2Peak = snow2Net;
    if (snow2Peak - snow2Net > snow2MaxDD) snow2MaxDD = snow2Peak - snow2Net;
    prevWinStep = prevWinStep ? false : hit;
  }

  return {
    count,
    flatNet,
    flatRoi: count > 0 ? flatNet / count : 0,
    flatMaxDD,
    snow2Net,
    snow2Roi: count > 0 ? snow2Net / count : 0,
    snow2MaxDD,
  };
}

export function simulateSplitHedge(
  pairs: Array<{hitA: boolean; hitB: boolean}>,
  odds5 = 2.1,
): FiveNoHitHedgeStats {
  const count = pairs.length;
  let bothHit = 0;
  let oneHit = 0;
  let bothMiss = 0;
  let net = 0;
  let peak = 0;
  let maxDD = 0;
  let curFullLoss = 0;
  let maxFullLoss = 0;
  let curNoLoss = 0;
  let maxNoLoss = 0;

  for (const p of pairs) {
    const cnt = (p.hitA ? 1 : 0) + (p.hitB ? 1 : 0);
    if (cnt === 2) bothHit += 1;
    else if (cnt === 1) oneHit += 1;
    else bothMiss += 1;

    net += cnt * 0.5 * odds5 - 1;
    if (net > peak) peak = net;
    if (peak - net > maxDD) maxDD = peak - net;

    if (cnt === 0) {
      curFullLoss += 1;
      curNoLoss = 0;
      if (curFullLoss > maxFullLoss) maxFullLoss = curFullLoss;
    } else {
      curNoLoss += 1;
      curFullLoss = 0;
      if (curNoLoss > maxNoLoss) maxNoLoss = curNoLoss;
    }
  }

  return {
    count,
    bothHit,
    oneHit,
    bothMiss,
    noLossRate: count > 0 ? (bothHit + oneHit) / count : 0,
    bothHitRate: count > 0 ? bothHit / count : 0,
    oneHitRate: count > 0 ? oneHit / count : 0,
    fullLossRate: count > 0 ? bothMiss / count : 0,
    longestFullLoss: count > 0 ? maxFullLoss : null,
    currentFullLoss: count > 0 ? curFullLoss : null,
    longestNoLoss: count > 0 ? maxNoLoss : null,
    currentNoLoss: count > 0 ? curNoLoss : null,
    netAtOdds: net,
    roiAtOdds: count > 0 ? net / count : 0,
    maxDDAtOdds: maxDD,
  };
}

function summarizeTier(
  rows: FiveNoHitRow[],
  pickHit: (r: FiveNoHitRow) => boolean | null,
  randBaseline: number,
): FiveNoHitTierMetric {
  const settled = rows.filter(r => pickHit(r) !== null);
  const count = settled.length;
  const hits = settled.filter(r => pickHit(r) === true).length;
  const misses = count - hits;
  const hitRate = count > 0 ? hits / count : 0;
  let curMiss = 0;
  let longestMiss = 0;
  let curHit = 0;
  let longestHit = 0;
  for (const r of settled) {
    if (pickHit(r) === true) {
      curHit += 1;
      curMiss = 0;
      if (curHit > longestHit) longestHit = curHit;
    } else {
      curMiss += 1;
      curHit = 0;
      if (curMiss > longestMiss) longestMiss = curMiss;
    }
  }
  return {
    count,
    hits,
    misses,
    hitRate,
    edge: count > 0 ? hitRate - randBaseline : 0,
    longestMiss: count > 0 ? longestMiss : null,
    longestHit: count > 0 ? longestHit : null,
    currentMiss: count > 0 ? curMiss : null,
    currentHit: count > 0 ? curHit : null,
  };
}

function summarizeDual(rows: FiveNoHitRow[], odds5 = 2.1): FiveNoHitDualSummary {
  const settled = rows.filter(r => r.hitA5 !== null && r.hitB5 !== null);
  const hedge = simulateSplitHedge(
    settled.map(r => ({hitA: r.hitA5 === true, hitB: r.hitB5 === true})),
    odds5,
  );
  return {
    hedge,
    groupA5: summarizeTier(settled, r => r.hitA5, FIVE_NO_HIT_RAND_5),
    groupA6: summarizeTier(settled, r => r.hitA6, FIVE_NO_HIT_RAND_6),
    groupA7: summarizeTier(settled, r => r.hitA7, FIVE_NO_HIT_RAND_7),
    groupB5: summarizeTier(settled, r => r.hitB5, FIVE_NO_HIT_RAND_5),
    groupASnowball210: simulateFiveNoHitSnowball(
      settled.map(r => r.hitA5 === true),
      odds5,
    ),
  };
}

function summarizeGreen(rows: FiveNoHitRow[], odds5 = 2.1): FiveNoHitGreenSummary {
  const settled = rows.filter(r => r.greenHit5 !== null);
  return {
    k5: summarizeTier(settled, r => r.greenHit5, FIVE_NO_HIT_RAND_5),
    k6: summarizeTier(settled, r => r.greenHit6, FIVE_NO_HIT_RAND_6),
    k7: summarizeTier(settled, r => r.greenHit7, FIVE_NO_HIT_RAND_7),
    snowballAt210: simulateFiveNoHitSnowball(
      settled.map(r => r.greenHit5 === true),
      odds5,
    ),
  };
}

function buildRuns(
  rows: FiveNoHitRow[],
  isLoss: (r: FiveNoHitRow) => boolean | null,
): Array<{from: Issue; through: Issue; length: number; ongoing: boolean}> {
  const runs: Array<{from: Issue; through: Issue; length: number; ongoing: boolean}> = [];
  let start: Issue | null = null;
  let last: Issue | null = null;
  let length = 0;
  for (const row of rows) {
    const loss = isLoss(row);
    if (loss === true) {
      if (!start) start = {year: row.year, No: row.No};
      last = {year: row.year, No: row.No};
      length += 1;
    } else if (loss === false) {
      if (start && last && length >= 2) {
        runs.push({from: start, through: last, length, ongoing: false});
      }
      start = null;
      last = null;
      length = 0;
    }
  }
  if (start && last && length >= 2) {
    runs.push({from: start, through: last, length, ongoing: true});
  }
  return runs;
}

function pickGolden3FromScores(
  c: SpContext,
  scores: Float64Array,
  banned: Set<number>,
): {
  bands: [FiveNoHitBandSlot, FiveNoHitBandSlot, FiveNoHitBandSlot];
  picks5: number[];
  picks6: number[];
  picks7: number[];
  extra6: number;
  extra7: number;
  ordered7: number[];
} {
  const cmp = (a: number, b: number) => scores[b] - scores[a] || c.f20[a] - c.f20[b] || a - b;
  const specs: Array<{
    key: 'band4_6' | 'band7_10' | 'band11p';
    name: string;
    shortName: string;
    lagRangeLabel: string;
    lo: number;
    hi: number;
  }> = [
    {key: 'band4_6', name: '筐 ① · 中近冷区（4~6 期）', shortName: '4~6期筐', lagRangeLabel: '距今 4~6 期', lo: 4, hi: 6},
    {key: 'band7_10', name: '筐 ② · 黄金冷区（7~10 期）', shortName: '7~10期筐', lagRangeLabel: '距今 7~10 期', lo: 7, hi: 10},
    {key: 'band11p', name: '筐 ③ · 深冷区（11+ 期外）', shortName: '11+期筐', lagRangeLabel: '连续 ≥11 期未开', lo: 11, hi: 999},
  ];

  const used = new Set<number>(banned);
  const picked6: number[] = [];
  const bandPicks: [number[], number[], number[]] = [[], [], []];
  const bandPoolSizes: [number, number, number] = [0, 0, 0];

  for (let i = 0; i < 3; i++) {
    const {lo, hi} = specs[i];
    const cand = ALL49.filter(x => c.lag[x] >= lo && c.lag[x] <= hi && !used.has(x)).sort(cmp);
    bandPoolSizes[i] = cand.length;
    for (const x of cand.slice(0, 2)) {
      used.add(x);
      bandPicks[i].push(x);
      picked6.push(x);
    }
  }

  const fallbackLag4 = ALL49.filter(x => c.lag[x] >= 4 && !used.has(x)).sort(cmp);
  const fallbackAll = ALL49.filter(x => !used.has(x)).sort(cmp);
  for (let i = 0; i < 3; i++) {
    while (bandPicks[i].length < 2) {
      const nextBall = fallbackLag4.find(x => !used.has(x)) ?? fallbackAll.find(x => !used.has(x));
      if (nextBall === undefined) break;
      used.add(nextBall);
      bandPicks[i].push(nextBall);
      picked6.push(nextBall);
    }
  }

  picked6.sort(cmp);
  const core5 = picked6.slice(0, 5);
  const extra6 = picked6[5];
  const extra7 =
    ALL49.filter(x => c.lag[x] >= 4 && !used.has(x)).sort(cmp)[0] ??
    ALL49.filter(x => !used.has(x)).sort(cmp)[0];
  const ordered7 = [...core5, extra6, extra7];

  const bands = [0, 1, 2].map(i => {
    const bp = bandPicks[i];
    return {
      key: specs[i].key,
      name: specs[i].name,
      shortName: specs[i].shortName,
      lagRangeLabel: specs[i].lagRangeLabel,
      poolSize: bandPoolSizes[i],
      picks: bp,
      details: bp.map(n => `${String(n).padStart(2, '0')}(${(scores[n] * 10).toFixed(1)}分·遗${c.lag[n]}期)`).join('、'),
    };
  }) as [FiveNoHitBandSlot, FiveNoHitBandSlot, FiveNoHitBandSlot];

  return {
    bands,
    picks5: [...core5].sort((a, b) => a - b),
    picks6: [...core5, extra6].sort((a, b) => a - b),
    picks7: [...ordered7].sort((a, b) => a - b),
    extra6,
    extra7,
    ordered7,
  };
}

export function buildFiveNoHit(input: unknown): FiveNoHitResult {
  const startedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();
  const {draws, integrity} = parseDraws(input);
  const totalDraws = draws.length;
  const latest = {year: draws[totalDraws - 1].year, No: draws[totalDraws - 1].No};
  const target = nextFiveNoHitIssue(latest);
  const historyDigest = labHistoryDigest(draws);

  // Precompute strictly causal 23-anchor historical hit matrix (t >= 225)
  const anchorHitMatrix = ANCHOR_DEFS.map(() => new Uint8Array(totalDraws));
  for (let a = 0; a < ANCHOR_DEFS.length; a++) {
    const def = ANCHOR_DEFS[a];
    const arr = anchorHitMatrix[a];
    for (let t = 225; t < totalDraws; t++) {
      const pred = def.fn(draws, t);
      arr[t] = draws[t].numbers.includes(pred) ? 0 : 1;
    }
  }

  // Strictly causal rolling accumulators
  const ballTot = new Int32Array(50);
  const lastSeen = new Int32Array(50).fill(-1);
  const lastWave = new Int32Array(6).fill(-1);
  const lastTail = new Int32Array(10).fill(-1);
  const freq20 = new Int32Array(50);
  const freq100 = new Int32Array(50);

  const histM: Array<Float64Array | null> = new Array(totalDraws).fill(null);
  const histT: Array<Float64Array | null> = new Array(totalDraws).fill(null);
  const cumM = new Float64Array(CELLS_U60);
  const cumT = new Float64Array(CELLS_U60);
  const winShortM = new Float64Array(CELLS_U60);
  const winShortT = new Float64Array(CELLS_U60);
  const winMidM = new Float64Array(CELLS_U60);
  const winMidT = new Float64Array(CELLS_U60);

  const pastGreenResonance: number[] = [];
  const rows: FiveNoHitRow[] = [];
  let currentRow: FiveNoHitRow | null = null;
  let currentTriWeights60: ArrayLike<number> = new Float64Array(CELLS_U60);
  let currentCumM = new Float64Array(CELLS_U60);
  let currentCumT = new Float64Array(CELLS_U60);

  for (let t = 0; t <= totalDraws; t++) {
    let cellsAtT: number[][] | null = null;

    if (t >= 15) {
      const d1 = draws[t - 1];
      const d2 = draws[t - 2];
      const d3 = draws[t - 3];
      const s1 = d1.numbers[6];
      const s2 = d2.numbers[6];
      const s3 = d3.numbers[6];
      const zMap = d1.zMap;
      const z1 = zIdxOf(s1, zMap);
      const z2 = zIdxOf(s2, zMap);
      const t1 = tailOf(s1);
      const t2 = tailOf(s2);
      const t3 = tailOf(s3);
      const sum1Tail = d1.numbers.reduce((a, b) => a + b, 0) % 10;

      const wCnt = [0, 0, 0, 0, 0, 0];
      const zCnt = new Int32Array(12);
      for (const sp of [s1, s2, s3]) {
        wCnt[waveIdxOf(sp)] += 1;
        zCnt[zIdxOf(sp, zMap)] += 1;
      }

      const lag = new Int32Array(50);
      for (let x = 1; x <= 49; x++) lag[x] = lastSeen[x] < 0 ? 99 : t - lastSeen[x];
      const tailGap = Array.from({length: 10}, (_, k) => (lastTail[k] < 0 ? 99 : t - 1 - lastTail[k]));
      const waveGap = Array.from({length: 6}, (_, k) => (lastWave[k] < 0 ? 99 : t - 1 - lastWave[k]));

      // Symmetric 7-position drop-order two-draw tail difference collision counts
      const tdCnt = new Int32Array(10);
      for (let p = 0; p < 7; p++) {
        tdCnt[Math.abs(tailOf(d1.numbers[p]) - tailOf(d2.numbers[p]))] += 1;
      }

      const ctx: SpContext = {
        s1,
        s2,
        s3,
        zMap,
        z1,
        z2,
        t1,
        t2,
        t3,
        sum1Tail,
        wCnt,
        zCnt,
        lag,
        tailGap,
        waveGap,
        f20: new Int32Array(freq20),
        tdCnt,
        tailDiff12: Math.abs(t1 - t2),
        tailDiff23: Math.abs(t2 - t3),
        tailSum12: (t1 + t2) % 10,
        heS1: heOf(s1),
        heTailSum12: (heOf(s1) + heOf(s2)) % 10,
        zSum12: (z1 + z2) % 12,
      };

      cellsAtT = new Array(50);
      for (let x = 1; x <= 49; x++) {
        cellsAtT[x] = getBallCells60(x, ctx);
      }

      if (t >= FIVE_NO_HIT_WARMUP) {
        const isUpcoming = t === totalDraws;

        // 1. Unit60 (60-dim with drop-order 7-pos tail-diff) & Unit56 (56-dim for pure green-light tab)
        const wTri60 = buildTriWinUnitVec(winShortM, winShortT, winMidM, winMidT, cumM, cumT, CELLS_U60);
        const wTri56 = buildTriWinUnitVec(winShortM, winShortT, winMidM, winMidT, cumM, cumT, CELLS_U56);

        const u60Score = new Float64Array(50);
        const u56Score = new Float64Array(50);
        for (let x = 1; x <= 49; x++) {
          const cells = cellsAtT[x];
          let s56 = 0;
          for (let i = 0; i < 14; i++) s56 += wTri56[cells[i]];
          u56Score[x] = s56;
          let s60 = 0;
          for (let i = 0; i < 15; i++) s60 += wTri60[cells[i]];
          u60Score[x] = s60;
        }

        // 2. Exact M4 candidate pool (m4Ordered7) strictly causal
        const prev1Set = new Set(d1.numbers);
        const union2 = [...new Set([...d1.numbers, ...d2.numbers])];
        const reboundWaveSet = new Set<number>();
        for (let w = 0; w < 6; w++) {
          if (waveGap[w] >= 3) reboundWaveSet.add(w);
        }
        const isReboundWave = (n: number) => reboundWaveSet.has(waveIdxOf(n));

        const scoreAnchors = (indices: number[], decay: number, power: number, collectDetails: boolean) => {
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
            for (let lg = 1; lg <= 60; lg++) {
              numW += hitArr[t - lg] * mult;
              denW += mult;
              mult *= decay;
            }
            const ewmaAcc = numW / denW;
            const sc = Math.max(0.05, ewmaAcc - 0.7) ** power + 0.35 * (ok1 * 0.5 + ok2 * 1);
            const pred = def.fn(draws, t);
            w[pred] += sc;
            vc[pred] += 1;
            if (collectDetails) {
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
          const order = [...ALL49].sort(
            (a, b) =>
              w[b] - w[a] ||
              vc[b] - vc[a] ||
              (prev1Set.has(a) ? 1 : 0) - (prev1Set.has(b) ? 1 : 0) ||
              freq100[a] - freq100[b] ||
              a - b,
          );
          return {order, w, vc, voteDetails};
        };

        const a23 = scoreAnchors(ALL23_ANCHOR_INDICES, 0.97, 1.5, isUpcoming);
        const a12 = scoreAnchors(UNIFORM_ANCHOR_INDICES, 0.98, 1.0, false);
        const mirrorPool = [...new Set(union2.map(n => 50 - n))].filter(n => !prev1Set.has(n));
        const mirrorSorted = [...mirrorPool].sort(
          (a, b) => ballTot[a] - ballTot[b] || freq100[a] - freq100[b] || a - b,
        );
        const mirrorTop2 = mirrorSorted.slice(0, 2);

        const m4Algos = [
          {
            key: 'a23',
            name: '23 锚点重票精英',
            picks: a23.order.slice(0, 2),
            details: a23.order
              .slice(0, 2)
              .map(n => `${String(n).padStart(2, '0')}(${a23.vc[n]}票)`)
              .join('、'),
          },
          {
            key: 'a12',
            name: '12 满值域锚点',
            picks: a12.order.slice(0, 2),
            details: a12.order
              .slice(0, 2)
              .map(n => `${String(n).padStart(2, '0')}(${a12.vc[n]}票)`)
              .join('、'),
          },
          {
            key: 'mirror50',
            name: '前 2 期对称镜像 (50-x)',
            picks: mirrorTop2,
            details: mirrorTop2
              .map(n => `50-${String(50 - n).padStart(2, '0')}→${String(n).padStart(2, '0')}`)
              .join('、'),
          },
        ];

        const votes = new Int32Array(50);
        const uniq = new Set<number>();
        for (const slot of m4Algos) {
          for (const n of slot.picks) {
            votes[n] += 1;
            uniq.add(n);
          }
        }
        const refPos = new Int32Array(50).fill(49);
        a23.order.forEach((n, i) => {
          refPos[n] = i;
        });
        const rankScore = (n: number) =>
          refPos[n] + (prev1Set.has(n) ? 10 : 0) + freq100[n] * 0.35 + (isReboundWave(n) ? 60 : 0);
        const orderedUniq = [...uniq].sort(
          (a, b) =>
            (isReboundWave(a) ? 1 : 0) - (isReboundWave(b) ? 1 : 0) ||
            votes[b] - votes[a] ||
            rankScore(a) - rankScore(b) ||
            a - b,
        );
        const rest = a23.order
          .filter(n => !uniq.has(n))
          .sort(
            (a, b) =>
              (isReboundWave(a) ? 1 : 0) - (isReboundWave(b) ? 1 : 0) ||
              rankScore(a) - rankScore(b) ||
              a - b,
          );
        const m4Ordered7 = [...orderedUniq, ...rest].slice(0, 7);

        // 3. Dual-Core A-Group: Rerank M4's 7 candidates with Unit60 auto-learned score!
        const groupAOrdered7 = m4Ordered7
          .map((n, idx) => ({n, sc: (7 - idx) * 0.22 + u60Score[n]}))
          .sort((a, b) => b.sc - a.sc)
          .map(o => o.n);
        const groupAPicks5 = groupAOrdered7.slice(0, 5).sort((a, b) => a - b);
        const groupAPicks6 = groupAOrdered7.slice(0, 6).sort((a, b) => a - b);
        const groupAPicks7 = [...groupAOrdered7].sort((a, b) => a - b);
        const groupAExtra6 = groupAOrdered7[5];
        const groupAExtra7 = groupAOrdered7[6];

        // 4. Disjoint Golden-3 B-Group: Pick 5 balls from Unit60 strict golden-3 excluding groupAPicks5
        const groupBRes = pickGolden3FromScores(ctx, u60Score, new Set(groupAPicks5));

        // 5. Preserved Pure 0-Anchor Unit56 Green-Light Sniper
        const greenRes = pickGolden3FromScores(ctx, u56Score, new Set());
        const greenResonanceScore = greenRes.picks5.reduce((acc, x) => acc + u56Score[x], 0);
        let sniperReady = false;
        let greenThreshold80: number | null = null;
        let greenPercentile: number | null = null;
        let greenSignal: FiveNoHitSignalLevel = 'neutral';

        if (pastGreenResonance.length >= FIVE_NO_HIT_SNIPER_MIN_HIST) {
          sniperReady = true;
          const win = pastGreenResonance.slice(-FIVE_NO_HIT_SNIPER_ROLLING_WIN).sort((a, b) => a - b);
          greenThreshold80 = win[Math.floor(win.length * FIVE_NO_HIT_SNIPER_QUANTILE)];
          const threshold33 = win[Math.floor(win.length * 0.33)];
          let below = 0;
          for (const v of win) if (v <= greenResonanceScore) below += 1;
          greenPercentile = Math.round((below / win.length) * 100);
          if (greenResonanceScore >= greenThreshold80) greenSignal = 'green';
          else if (greenResonanceScore < threshold33) greenSignal = 'skip';
          else greenSignal = 'neutral';
        }

        // Build plain-Chinese ball infos for all shown balls
        const relevantBalls = new Set<number>([
          ...groupAOrdered7,
          ...groupBRes.picks5,
          ...greenRes.ordered7,
        ]);
        const ballInfos: Record<number, FiveNoHitBallInfo> = {};
        for (const x of relevantBalls) {
          const contribs = cellsAtT[x]
            .map(cell => ({cell, weight: wTri60[cell], label: shortTagForCell(cell, x, ctx)}))
            .filter((item): item is {cell: number; weight: number; label: string} => item.label !== null)
            .sort((a, b) => Math.abs(b.weight) - Math.abs(a.weight));

          const posTags = contribs
            .filter(item => item.weight >= 0.04)
            .slice(0, 2)
            .map(item => ({label: item.label, tone: 'good' as const}));
          const negTags = contribs
            .filter(item => item.weight <= -0.05)
            .slice(0, 1)
            .map(item => ({label: `防${item.label}`, tone: 'warn' as const}));
          const tags: Array<{label: string; tone: 'good' | 'warn' | 'neutral'}> = [...posTags, ...negTags];
          if (votes[x] >= 2) tags.unshift({label: '锚点共振', tone: 'good'});
          if (tags.length === 0) tags.push({label: `遗${ctx.lag[x]}期`, tone: 'neutral'});

          const col = standardColorForNumber(x)!;
          ballInfos[x] = {
            number: x,
            u60Score: u60Score[x],
            lag: ctx.lag[x],
            freq20: ctx.f20[x],
            zodiac: ZODIACS[zIdxOf(x, zMap)],
            color: col,
            wave: halfWaveLabelOf(x, col),
            tailDiffHits: tdCnt[tailOf(x)],
            tags: tags.slice(0, 3),
          };
        }

        const makeSpItem = (d: ParsedDraw) => {
          const num = d.numbers[6];
          const col = standardColorForNumber(num)!;
          return {
            year: d.year,
            No: d.No,
            number: num,
            color: col,
            wave: halfWaveLabelOf(num, col),
            zodiac: ZODIACS[zIdxOf(num, zMap)],
          };
        };

        const excludedRecent3Numbers = ALL49.filter(x => ctx.lag[x] <= 3);
        const dropBrief: FiveNoHitDropBrief = {
          s1: makeSpItem(d1),
          s2: makeSpItem(d2),
          s3: makeSpItem(d3),
          prevSum7Tail: sum1Tail,
          tailDiff12: ctx.tailDiff12,
          tailSum12: ctx.tailSum12,
          hotDropDiffTails: Array.from({length: 10}, (_, tl) => ({tail: tl, count: tdCnt[tl]}))
            .filter(item => item.count >= 3)
            .sort((a, b) => b.count - a.count || a.tail - b.tail),
          goldTails: Array.from({length: 10}, (_, tl) => tl).filter(tl => ctx.tailGap[tl] === 3),
          reboundWaves: HALF_WAVE_CLASSES.map((cls, wi) => ({label: cls.label, gap: ctx.waveGap[wi]})).filter(
            w => w.gap >= 3,
          ),
          excludedRecent3Count: excludedRecent3Numbers.length,
          excludedRecent3Numbers,
        };

        const actual = isUpcoming ? null : draws[t].numbers;
        const actSet = actual ? new Set(actual) : null;
        const appearedA5 = actSet ? groupAPicks5.filter(n => actSet.has(n)) : [];
        const appearedB5 = actSet ? groupBRes.picks5.filter(n => actSet.has(n)) : [];
        const hitA5 = actSet ? appearedA5.length === 0 : null;
        const hitA6 = actSet ? groupAPicks6.every(n => !actSet.has(n)) : null;
        const hitA7 = actSet ? groupAPicks7.every(n => !actSet.has(n)) : null;
        const hitB5 = actSet ? appearedB5.length === 0 : null;
        const hedgeWinCount: 0 | 1 | 2 | null =
          hitA5 !== null && hitB5 !== null ? (((hitA5 ? 1 : 0) + (hitB5 ? 1 : 0)) as 0 | 1 | 2) : null;

        const greenAppeared5 = actSet ? greenRes.picks5.filter(n => actSet.has(n)) : [];
        const greenHit5 = actSet ? greenAppeared5.length === 0 : null;
        const greenHit6 = actSet ? greenRes.picks6.every(n => !actSet.has(n)) : null;
        const greenHit7 = actSet ? greenRes.picks7.every(n => !actSet.has(n)) : null;

        const row: FiveNoHitRow = {
          year: isUpcoming ? target.year : draws[t].year,
          No: isUpcoming ? target.No : draws[t].No,
          actual,
          warmupReady: true,
          groupAPicks5,
          groupAPicks6,
          groupAPicks7,
          groupAExtra6,
          groupAExtra7,
          groupAOrdered7,
          groupBPicks5: groupBRes.picks5,
          groupBBands: groupBRes.bands,
          m4RawAlgos: m4Algos,
          sniperReady,
          greenSignal,
          greenResonanceScore,
          greenThreshold80,
          greenPercentile,
          greenPicks5: greenRes.picks5,
          greenPicks6: greenRes.picks6,
          greenPicks7: greenRes.picks7,
          greenExtra6: greenRes.extra6,
          greenExtra7: greenRes.extra7,
          greenBands: greenRes.bands,
          ballInfos,
          dropBrief,
          ...(isUpcoming ? {anchorVotes: a23.voteDetails} : {}),
          hitA5,
          hitA6,
          hitA7,
          hitB5,
          appearedA5,
          appearedB5,
          hedgeWinCount,
          greenHit5,
          greenHit6,
          greenHit7,
          greenAppeared5,
        };

        if (isUpcoming) {
          currentRow = row;
          currentTriWeights60 = wTri60;
          currentCumM = new Float64Array(cumM);
          currentCumT = new Float64Array(cumT);
        } else {
          rows.push(row);
          pastGreenResonance.push(greenResonanceScore);
        }
      }
    }

    // Strictly causal post-draw updates AFTER evaluating draw t
    if (t < totalDraws) {
      const draw = draws[t];
      const actSet = new Set(draw.numbers);

      if (t >= 15 && cellsAtT) {
        const cm = new Float64Array(CELLS_U60);
        const ct = new Float64Array(CELLS_U60);
        for (let x = 1; x <= 49; x++) {
          const miss = actSet.has(x) ? 0 : 1;
          for (const cell of cellsAtT[x]) {
            cm[cell] += miss;
            ct[cell] += 1;
          }
        }
        histM[t] = cm;
        histT[t] = ct;

        const dropSM = t - WIN_SHORT >= 15 ? histM[t - WIN_SHORT] : null;
        const dropST = t - WIN_SHORT >= 15 ? histT[t - WIN_SHORT] : null;
        const dropMM = t - WIN_MID >= 15 ? histM[t - WIN_MID] : null;
        const dropMT = t - WIN_MID >= 15 ? histT[t - WIN_MID] : null;

        for (let k = 0; k < CELLS_U60; k++) {
          cumM[k] += cm[k];
          cumT[k] += ct[k];
          winShortM[k] += cm[k] - (dropSM ? dropSM[k] : 0);
          winShortT[k] += ct[k] - (dropST ? dropST[k] : 0);
          winMidM[k] += cm[k] - (dropMM ? dropMM[k] : 0);
          winMidT[k] += ct[k] - (dropMT ? dropMT[k] : 0);
        }
      }

      for (const n of draw.numbers) {
        ballTot[n] += 1;
        lastSeen[n] = t;
        lastWave[waveIdxOf(n)] = t;
        lastTail[tailOf(n)] = t;
        freq20[n] += 1;
        freq100[n] += 1;
      }
      if (t >= 20) {
        for (const oldN of draws[t - 20].numbers) freq20[oldN] -= 1;
      }
      if (t >= 100) {
        for (const oldN of draws[t - 100].numbers) freq100[oldN] -= 1;
      }
    }
  }

  if (!currentRow) throw new Error('未能生成下一期五不中预测');

  const settledAll = rows.filter(r => r.actual !== null && r.warmupReady);
  const settledGreen = settledAll.filter(r => r.sniperReady && r.greenSignal === 'green');

  const oosAllRows = settledAll.filter(r => r.year === FIVE_NO_HIT_FOCUS_YEAR && r.No >= FIVE_NO_HIT_OOS_START_NO);
  const oosGreenRows = settledGreen.filter(r => r.year === FIVE_NO_HIT_FOCUS_YEAR && r.No >= FIVE_NO_HIT_OOS_START_NO);
  const y3AllRows = settledAll.filter(r => r.year >= 2024);
  const y3GreenRows = settledGreen.filter(r => r.year >= 2024);

  const oosDual = summarizeDual(oosAllRows, 2.1);
  const threeYearDual = summarizeDual(y3AllRows, 2.1);
  const oosGreen = summarizeGreen(oosGreenRows, 2.1);
  const threeYearGreen = summarizeGreen(y3GreenRows, 2.1);

  const windowRows: FiveNoHitWindowRow[] = [
    {
      key: 'recent20',
      label: '近 20 期 / 近 20 次绿灯',
      dual: summarizeDual(settledAll.slice(-20), 2.1),
      green: summarizeGreen(settledGreen.slice(-20), 2.1),
    },
    {
      key: 'recent50',
      label: '近 50 期 / 近 50 次绿灯',
      dual: summarizeDual(settledAll.slice(-50), 2.1),
      green: summarizeGreen(settledGreen.slice(-50), 2.1),
    },
    {
      key: 'oos255',
      label: `近 100 期真样本外 (${FIVE_NO_HIT_FOCUS_YEAR}-${FIVE_NO_HIT_OOS_START_NO}起)`,
      dual: oosDual,
      green: oosGreen,
    },
    {
      key: 'year2026',
      label: `${FIVE_NO_HIT_FOCUS_YEAR} 全年`,
      dual: summarizeDual(settledAll.filter(r => r.year === FIVE_NO_HIT_FOCUS_YEAR), 2.1),
      green: summarizeGreen(settledGreen.filter(r => r.year === FIVE_NO_HIT_FOCUS_YEAR), 2.1),
    },
    {
      key: 'threeYear',
      label: `跨年三年 (2024–${FIVE_NO_HIT_FOCUS_YEAR})`,
      dual: threeYearDual,
      green: threeYearGreen,
    },
  ];

  const years = [...new Set(settledAll.map(r => r.year))].filter(y => y >= 2024).sort((a, b) => a - b);
  const yearRows: FiveNoHitYearRow[] = years.map(year => ({
    year,
    dual: summarizeDual(settledAll.filter(r => r.year === year), 2.1),
    green: summarizeGreen(settledGreen.filter(r => r.year === year), 2.1),
  }));

  const fullLossRuns2026 = buildRuns(
    settledAll.filter(r => r.year === FIVE_NO_HIT_FOCUS_YEAR),
    r => (r.hedgeWinCount === null ? null : r.hedgeWinCount === 0),
  );
  const greenMissRuns2026 = buildRuns(
    settledGreen.filter(r => r.year === FIVE_NO_HIT_FOCUS_YEAR),
    r => (r.greenHit5 === null ? null : r.greenHit5 === false),
  );

  // Learned rules from Unit60
  const learnedRules: FiveNoHitLearnedRule[] = [];
  for (let i = 0; i < CELLS_U60; i++) {
    const desc = describeCell(i);
    learnedRules.push({
      cellIndex: i,
      category: desc.category,
      label: desc.label,
      weight: currentTriWeights60[i],
      allMissRate: currentCumT[i] > 0 ? currentCumM[i] / currentCumT[i] : BASE_MISS_RATE,
      sampleCount: Math.round(currentCumT[i]),
    });
  }
  const topPositiveRules = [...learnedRules]
    .filter(r => r.weight > 0)
    .sort((a, b) => b.weight - a.weight)
    .slice(0, 10);
  const topNegativeRules = [...learnedRules]
    .filter(r => r.weight < 0)
    .sort((a, b) => a.weight - b.weight)
    .slice(0, 8);

  const recent20 = settledAll.slice(-20);
  const recent20Hedge = simulateSplitHedge(
    recent20.map(r => ({hitA: r.hitA5 === true, hitB: r.hitB5 === true})),
    2.1,
  );
  let drawsSinceLastGreen = 0;
  for (let i = settledAll.length - 1; i >= 0; i--) {
    if (settledAll[i].sniperReady && settledAll[i].greenSignal === 'green') break;
    drawsSinceLastGreen += 1;
  }

  const executionGuide: FiveNoHitExecutionGuide = {
    recent20Count: recent20.length,
    recent20NoLoss: recent20Hedge.bothHit + recent20Hedge.oneHit,
    recent20BothHit: recent20Hedge.bothHit,
    recent20FullLoss: recent20Hedge.bothMiss,
    recent20HedgeNet210: recent20Hedge.netAtOdds,
    recent20AHits5: recent20.filter(r => r.hitA5 === true).length,
    currentNoLossStreak: threeYearDual.hedge.currentNoLoss ?? 0,
    currentFullLossStreak: threeYearDual.hedge.currentFullLoss ?? 0,
    currentAHitStreak: threeYearDual.groupA5.currentHit ?? 0,
    drawsSinceLastGreen,
    greenSignal: currentRow.greenSignal,
  };

  const canRecordForward =
    integrity.missingPeriods === 0 &&
    integrity.duplicatePeriods === 0 &&
    integrity.droppedAfterGap === 0 &&
    integrity.rejected === 0;

  const computeMs = Math.max(
    1,
    Math.round((typeof performance !== 'undefined' ? performance.now() : Date.now()) - startedAt),
  );

  return {
    version: FIVE_NO_HIT_VERSION,
    focusYear: FIVE_NO_HIT_FOCUS_YEAR,
    oosStartNo: FIVE_NO_HIT_OOS_START_NO,
    latest,
    target,
    historyDigest,
    computeMs,
    integrity,
    canRecordForward,
    rows,
    current: currentRow,
    topPositiveRules,
    topNegativeRules,
    oosDual,
    threeYearDual,
    oosGreen,
    threeYearGreen,
    windowRows,
    yearRows,
    executionGuide,
    fullLossRuns2026,
    greenMissRuns2026,
  };
}
