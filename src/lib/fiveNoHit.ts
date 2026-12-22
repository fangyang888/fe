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

export const FIVE_NO_HIT_VERSION = 'five-nohit-unit56-triwin-golden3-v1';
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

export type FiveNoHitViewKey = 'green' | 'all';
export type FiveNoHitSignalLevel = 'green' | 'neutral' | 'skip';

export type FiveNoHitBandSlot = {
  key: 'band4_6' | 'band7_10' | 'band11p';
  name: string;
  shortName: string;
  lagRangeLabel: string;
  poolSize: number;
  picks: number[]; // 2 numbers picked from this golden band
  scores: number[];
  details: string;
};

export type FiveNoHitSpecialBrief = {
  s1: {No: number; year: number; number: number; color: BallColor; wave: HalfWaveLabel; zodiac: Zodiac; he: number};
  s2: {No: number; year: number; number: number; color: BallColor; wave: HalfWaveLabel; zodiac: Zodiac; he: number};
  s3: {No: number; year: number; number: number; color: BallColor; wave: HalfWaveLabel; zodiac: Zodiac; he: number};
  prevSum7: number;
  prevSum7Tail: number;
  tailDiff12: number;
  tailSum12: number;
  tailDiff23: number;
  goldTails: number[];
  reboundWaves: Array<{label: HalfWaveLabel; gap: number}>;
  excludedRecent3Count: number;
  excludedRecent3Numbers: number[];
};

export type FiveNoHitBallInfo = {
  number: number;
  score: number;
  lag: number;
  freq20: number;
  bandKey: 'band4_6' | 'band7_10' | 'band11p';
  bandLabel: string;
  zodiac: Zodiac;
  color: BallColor;
  wave: HalfWaveLabel;
  tags: Array<{label: string; tone: 'good' | 'warn' | 'neutral'}>;
};

export type FiveNoHitLearnedRule = {
  cellIndex: number;
  category: string;
  label: string;
  weight: number; // unit-normalized three-window weight
  allMissRate: number;
  sampleCount: number;
};

export type FiveNoHitRow = {
  year: number;
  No: number;
  actual: number[] | null;
  warmupReady: boolean;
  sniperReady: boolean;
  signal: FiveNoHitSignalLevel;
  resonanceScore: number;
  threshold80: number | null;
  threshold33: number | null;
  percentile: number | null; // 0..100 within rolling 250 window
  bands: [FiveNoHitBandSlot, FiveNoHitBandSlot, FiveNoHitBandSlot];
  picks5: number[]; // sorted ascending
  picks6: number[]; // sorted ascending (exact 2+2+2 from 3 golden bands)
  picks7: number[]; // sorted ascending
  extra6: number; // 6th number dropped when 6 -> 5
  extra7: number; // 7th number extended from lag>=4
  ordered7: number[]; // priority order (0..4 core5, 5 extra6, 6 extra7)
  splitB5: number[]; // disjoint 5-number B-group for optional 0.5+0.5 split hedge
  ballInfos: Record<number, FiveNoHitBallInfo>;
  specialBrief: FiveNoHitSpecialBrief;
  hit5: boolean | null;
  hit6: boolean | null;
  hit7: boolean | null;
  bandHits: [boolean | null, boolean | null, boolean | null];
  appeared5: number[];
  splitHitB5: boolean | null;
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

export type FiveNoHitSplitHedgeStats = {
  count: number;
  bothHit: number;
  oneHit: number;
  bothMiss: number;
  noLossRate: number;
  longestFullLoss: number | null;
  netAt210: number;
  maxDDAt210: number;
};

export type FiveNoHitSummary = {
  k5: FiveNoHitTierMetric;
  k6: FiveNoHitTierMetric;
  k7: FiveNoHitTierMetric;
  bandHitRates: [number, number, number];
  snowballAt210: FiveNoHitSnowballStats;
  splitHedge: FiveNoHitSplitHedgeStats;
};

export type FiveNoHitWindowRow = {
  key: string;
  label: string;
  green: FiveNoHitSummary;
  all: FiveNoHitSummary;
};

export type FiveNoHitYearRow = {
  year: number;
  green: FiveNoHitSummary;
  all: FiveNoHitSummary;
};

export type FiveNoHitExecutionGuide = {
  signal: FiveNoHitSignalLevel;
  resonanceScore: number;
  threshold80: number | null;
  percentile: number | null;
  recent20GreenCount: number;
  recent20GreenHits5: number;
  recent20AllCount: number;
  recent20AllHits5: number;
  currentGreenHitStreak: number;
  currentGreenMissStreak: number;
  currentAllHitStreak: number;
  currentAllMissStreak: number;
  drawsSinceLastGreen: number;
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
  oosSummary: Record<FiveNoHitViewKey, FiveNoHitSummary>;
  threeYearSummary: Record<FiveNoHitViewKey, FiveNoHitSummary>;
  windowRows: FiveNoHitWindowRow[];
  yearRows: FiveNoHitYearRow[];
  executionGuide: FiveNoHitExecutionGuide;
  missRuns2026: Record<
    FiveNoHitViewKey,
    Array<{from: Issue; through: Issue; length: number; ongoing: boolean}>
  >;
};

// =========================================================================
// Internal constants & helpers (56-cell relative pattern space, 0 hand weights)
// =========================================================================

type ParsedDraw = Draw & {
  zMap: number; // zodiac index of number 01 on that draw
};

const ALL49 = Array.from({length: 49}, (_, i) => i + 1);
const BASE_MISS_RATE = 42 / 49;
const BASE_LOG_ODDS = Math.log(42 / 7);

// 14 dense tables = 56 cells total
const TABLE_SIZES = [10, 12, 2, 2, 2, 2, 5, 2, 2, 3, 3, 2, 5, 4] as const;
const TOTAL_CELLS = 56;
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

function fallbackZMapForYear(year: number): number {
  // 2020 = 鼠(0), 2021 = 牛(1), 2022 = 虎(2), 2023 = 兔(3), 2024 = 龙(4), 2025 = 蛇(5), 2026 = 马(6)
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
        if (zi >= 0) {
          return (zi + ((num - 1) % 12)) % 12;
        }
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

  // Keep longest contiguous prefix from start; count gaps cleanly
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

function unitNormalize(vec: Float64Array): Float64Array {
  let sumSq = 0;
  for (let i = 0; i < vec.length; i++) sumSq += vec[i] * vec[i];
  const norm = Math.max(1e-12, Math.sqrt(sumSq));
  const out = new Float64Array(vec.length);
  for (let i = 0; i < vec.length; i++) out[i] = vec[i] / norm;
  return out;
}

function buildUnitLogOddsVec(missArr: Float64Array, totArr: Float64Array, priorN: number): Float64Array {
  const w = new Float64Array(TOTAL_CELLS);
  const priorMiss = priorN * BASE_MISS_RATE;
  for (let i = 0; i < TOTAL_CELLS; i++) {
    const p = (missArr[i] + priorMiss) / (totArr[i] + priorN);
    w[i] = Math.log(p / (1 - p)) - BASE_LOG_ODDS;
  }
  return unitNormalize(w);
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
  sum1: number;
  sum1Tail: number;
  wCnt: number[];
  zCnt: Int32Array;
  lag: Int32Array;
  tailGap: number[];
  waveGap: number[];
  f20: Int32Array;
  tailDiff12: number;
  tailDiff23: number;
  tailSum12: number;
  heS1: number;
  heTailSum12: number;
  zSum12: number;
};

function getBallCells(x: number, c: SpContext): number[] {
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
  const k = cellIdx - OFFSETS[13];
  return {category: '半波遗漏', label: k === 3 ? '断≥3期反弹半波（高危）' : `半波遗漏${k}期`};
}

function shortTagForCell(cellIdx: number, x: number, c: SpContext): string | null {
  const tx = tailOf(x);
  const zx = zIdxOf(x, c.zMap);
  if (cellIdx >= OFFSETS[0] && cellIdx < OFFSETS[1]) {
    const k = cellIdx - OFFSETS[0];
    if (k === 1 || k === 9) return `邻尾(${tx}尾)`;
    if (k === 5) return `对冲(${tx}尾)`;
    if (k === 3 || k === 7) return `尾±3(${tx}尾)`;
    return `尾+${k}(${tx}尾)`;
  }
  if (cellIdx >= OFFSETS[1] && cellIdx < OFFSETS[2]) {
    const k = cellIdx - OFFSETS[1];
    const zLbl = ZODIACS[zx];
    if (k === 1) return `后1肖(${zLbl})`;
    if (k === 10) return `前2肖(${zLbl})`;
    if (k === 9) return `前3肖(${zLbl})`;
    if (k === 11) return `前1肖(${zLbl})`;
    if (k === 2) return `后2肖雷(${zLbl})`;
    if (k === 0) return `同肖(${zLbl})`;
    return `肖+${k}(${zLbl})`;
  }
  if (cellIdx === OFFSETS[2] + 1) return `尾差(${tx}尾)`;
  if (cellIdx === OFFSETS[3] + 1) return `尾和(${tx}尾)`;
  if (cellIdx === OFFSETS[4] + 1) return `2-3尾差(${tx}尾)`;
  if (cellIdx === OFFSETS[5] + 1) return `总和尾(${tx}尾)`;
  if (cellIdx === OFFSETS[6]) return `同合(${heOf(x)})`;
  if (cellIdx === OFFSETS[6] + 1) return `邻合(${heOf(x)})`;
  if (cellIdx === OFFSETS[7] + 1) return `合尾和(${tx}尾)`;
  if (cellIdx === OFFSETS[9] + 2) return `3期热肖`;
  if (cellIdx === OFFSETS[10] + 2) return `3期热半波`;
  if (cellIdx === OFFSETS[11] + 1) return `两期肖和`;
  if (cellIdx === OFFSETS[12] + 3) return `断3金尾`;
  if (cellIdx === OFFSETS[13] + 3) return `反弹半波`;
  return null;
}

export function simulateFiveNoHitSnowball(
  hits: boolean[],
  odds5 = 2.1,
): FiveNoHitSnowballStats {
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

function summarizeSplitHedge(rows: FiveNoHitRow[], odds5 = 2.1): FiveNoHitSplitHedgeStats {
  const settled = rows.filter(r => r.hit5 !== null && r.splitHitB5 !== null);
  const count = settled.length;
  let bothHit = 0;
  let oneHit = 0;
  let bothMiss = 0;
  let net = 0;
  let peak = 0;
  let maxDD = 0;
  let curLoss = 0;
  let maxLoss = 0;
  for (const r of settled) {
    const cnt = (r.hit5 ? 1 : 0) + (r.splitHitB5 ? 1 : 0);
    if (cnt === 2) bothHit += 1;
    else if (cnt === 1) oneHit += 1;
    else bothMiss += 1;
    const pnl = cnt * 0.5 * odds5 - 1;
    net += pnl;
    if (net > peak) peak = net;
    if (peak - net > maxDD) maxDD = peak - net;
    if (cnt === 0) {
      curLoss += 1;
      if (curLoss > maxLoss) maxLoss = curLoss;
    } else {
      curLoss = 0;
    }
  }
  return {
    count,
    bothHit,
    oneHit,
    bothMiss,
    noLossRate: count > 0 ? (bothHit + oneHit) / count : 0,
    longestFullLoss: count > 0 ? maxLoss : null,
    netAt210: net,
    maxDDAt210: maxDD,
  };
}

function summarizeRows(rows: FiveNoHitRow[]): FiveNoHitSummary {
  const settled = rows.filter(r => r.hit5 !== null);
  const bandHitRates: [number, number, number] = [0, 1, 2].map(idx => {
    const valid = settled.filter(r => r.bandHits[idx] !== null);
    if (valid.length === 0) return 0;
    return valid.filter(r => r.bandHits[idx] === true).length / valid.length;
  }) as [number, number, number];
  const hits5 = settled.map(r => r.hit5 === true);
  return {
    k5: summarizeTier(settled, r => r.hit5, FIVE_NO_HIT_RAND_5),
    k6: summarizeTier(settled, r => r.hit6, FIVE_NO_HIT_RAND_6),
    k7: summarizeTier(settled, r => r.hit7, FIVE_NO_HIT_RAND_7),
    bandHitRates,
    snowballAt210: simulateFiveNoHitSnowball(hits5, 2.1),
    splitHedge: summarizeSplitHedge(settled, 2.1),
  };
}

function buildMissRuns(
  rows: FiveNoHitRow[],
): Array<{from: Issue; through: Issue; length: number; ongoing: boolean}> {
  const runs: Array<{from: Issue; through: Issue; length: number; ongoing: boolean}> = [];
  let start: Issue | null = null;
  let last: Issue | null = null;
  let length = 0;
  for (const row of rows) {
    if (row.hit5 === false) {
      if (!start) start = {year: row.year, No: row.No};
      last = {year: row.year, No: row.No};
      length += 1;
    } else if (row.hit5 === true) {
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
  bandPicks: [number[], number[], number[]];
  bandPoolSizes: [number, number, number];
  picks5: number[];
  picks6: number[];
  picks7: number[];
  extra6: number;
  extra7: number;
  ordered7: number[];
  bandOfBall: Record<number, 'band4_6' | 'band7_10' | 'band11p'>;
} {
  const cmp = (a: number, b: number) => scores[b] - scores[a] || c.f20[a] - c.f20[b] || a - b;
  const bandRanges: Array<{key: 'band4_6' | 'band7_10' | 'band11p'; lo: number; hi: number}> = [
    {key: 'band4_6', lo: 4, hi: 6},
    {key: 'band7_10', lo: 7, hi: 10},
    {key: 'band11p', lo: 11, hi: 999},
  ];
  const used = new Set<number>(banned);
  const picked6: number[] = [];
  const bandPicks: [number[], number[], number[]] = [[], [], []];
  const bandPoolSizes: [number, number, number] = [0, 0, 0];
  const bandOfBall: Record<number, 'band4_6' | 'band7_10' | 'band11p'> = {};

  for (let i = 0; i < 3; i++) {
    const {key, lo, hi} = bandRanges[i];
    const cand = ALL49.filter(x => c.lag[x] >= lo && c.lag[x] <= hi && !used.has(x)).sort(cmp);
    bandPoolSizes[i] = cand.length;
    for (const x of cand.slice(0, 2)) {
      used.add(x);
      bandPicks[i].push(x);
      picked6.push(x);
      bandOfBall[x] = key;
    }
  }

  // Edge safety if any band had fewer than 2 available balls (very rare in synthetic data)
  const fallbackPool = ALL49.filter(x => c.lag[x] >= 4 && !used.has(x)).sort(cmp);
  const backupAll = ALL49.filter(x => !used.has(x)).sort(cmp);
  for (let i = 0; i < 3; i++) {
    const key = bandRanges[i].key;
    while (bandPicks[i].length < 2) {
      const nextBall = fallbackPool.find(x => !used.has(x)) ?? backupAll.find(x => !used.has(x));
      if (nextBall === undefined) break;
      used.add(nextBall);
      bandPicks[i].push(nextBall);
      picked6.push(nextBall);
      bandOfBall[nextBall] = key;
    }
  }

  picked6.sort(cmp);
  const core5 = picked6.slice(0, 5);
  const extra6 = picked6[5];

  const extra7Pool = ALL49.filter(x => c.lag[x] >= 4 && !used.has(x)).sort(cmp);
  const extra7 = extra7Pool[0] ?? ALL49.filter(x => !used.has(x)).sort(cmp)[0];
  if (!(extra7 in bandOfBall)) {
    bandOfBall[extra7] = c.lag[extra7] <= 6 ? 'band4_6' : c.lag[extra7] <= 10 ? 'band7_10' : 'band11p';
  }

  const ordered7 = [...core5, extra6, extra7];
  return {
    bandPicks,
    bandPoolSizes,
    picks5: [...core5].sort((a, b) => a - b),
    picks6: [...core5, extra6].sort((a, b) => a - b),
    picks7: [...ordered7].sort((a, b) => a - b),
    extra6,
    extra7,
    ordered7,
    bandOfBall,
  };
}

export function buildFiveNoHit(input: unknown): FiveNoHitResult {
  const startedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();
  const {draws, integrity} = parseDraws(input);
  const latest = {year: draws[draws.length - 1].year, No: draws[draws.length - 1].No};
  const target = nextFiveNoHitIssue(latest);
  const historyDigest = labHistoryDigest(draws);

  // Strictly causal rolling accumulators for O(56) incremental window updates
  const lastSeen = new Int32Array(50).fill(-1);
  const lastWave = new Int32Array(6).fill(-1);
  const lastTail = new Int32Array(10).fill(-1);
  const freq20 = new Int32Array(50);

  const histM: Array<Float64Array | null> = new Array(draws.length).fill(null);
  const histT: Array<Float64Array | null> = new Array(draws.length).fill(null);
  const cumM = new Float64Array(TOTAL_CELLS);
  const cumT = new Float64Array(TOTAL_CELLS);
  const winShortM = new Float64Array(TOTAL_CELLS);
  const winShortT = new Float64Array(TOTAL_CELLS);
  const winMidM = new Float64Array(TOTAL_CELLS);
  const winMidT = new Float64Array(TOTAL_CELLS);

  const pastResonanceScores: number[] = [];
  const rows: FiveNoHitRow[] = [];
  let currentRow: FiveNoHitRow | null = null;
  let currentTriWeights: ArrayLike<number> = new Float64Array(TOTAL_CELLS);
  let currentCumM = new Float64Array(TOTAL_CELLS);
  let currentCumT = new Float64Array(TOTAL_CELLS);

  const totalSteps = draws.length; // t = 0..draws.length-1 are historical; t = draws.length is upcoming target!

  for (let t = 0; t <= totalSteps; t++) {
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
      const sum1 = d1.numbers.reduce((a, b) => a + b, 0);
      const sum1Tail = sum1 % 10;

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
        sum1,
        sum1Tail,
        wCnt,
        zCnt,
        lag,
        tailGap,
        waveGap,
        f20: new Int32Array(freq20),
        tailDiff12: Math.abs(t1 - t2),
        tailDiff23: Math.abs(t2 - t3),
        tailSum12: (t1 + t2) % 10,
        heS1: heOf(s1),
        heTailSum12: (heOf(s1) + heOf(s2)) % 10,
        zSum12: (z1 + z2) % 12,
      };

      cellsAtT = new Array(50);
      for (let x = 1; x <= 49; x++) {
        cellsAtT[x] = getBallCells(x, ctx);
      }

      if (t >= FIVE_NO_HIT_WARMUP) {
        // Compute three-window unit-normalized weight vector strictly from < t
        const w240 = buildUnitLogOddsVec(winShortM, winShortT, 120);
        const w540 = buildUnitLogOddsVec(winMidM, winMidT, 160);
        const wAll = buildUnitLogOddsVec(cumM, cumT, 180);
        const rawTri = new Float64Array(TOTAL_CELLS);
        for (let k = 0; k < TOTAL_CELLS; k++) {
          rawTri[k] = 0.25 * w240[k] + 0.35 * w540[k] + 0.4 * wAll[k];
        }
        const wTri = unitNormalize(rawTri);

        // Score all 49 balls via inner product with wTri
        const ballScores = new Float64Array(50);
        for (let x = 1; x <= 49; x++) {
          let sc = 0;
          for (const cell of cellsAtT[x]) sc += wTri[cell];
          ballScores[x] = sc;
        }

        const primary = pickGolden3FromScores(ctx, ballScores, new Set());
        const splitB = pickGolden3FromScores(ctx, ballScores, new Set(primary.picks5));

        const resonanceScore = primary.picks5.reduce((acc, x) => acc + ballScores[x], 0);

        // Strictly causal rolling 250-draw sniper quantile
        let sniperReady = false;
        let threshold80: number | null = null;
        let threshold33: number | null = null;
        let percentile: number | null = null;
        let signal: FiveNoHitSignalLevel = 'neutral';

        if (pastResonanceScores.length >= FIVE_NO_HIT_SNIPER_MIN_HIST) {
          sniperReady = true;
          const win = pastResonanceScores.slice(-FIVE_NO_HIT_SNIPER_ROLLING_WIN).sort((a, b) => a - b);
          threshold80 = win[Math.floor(win.length * FIVE_NO_HIT_SNIPER_QUANTILE)];
          threshold33 = win[Math.floor(win.length * 0.33)];
          let below = 0;
          for (const v of win) if (v <= resonanceScore) below += 1;
          percentile = Math.round((below / win.length) * 100);
          if (resonanceScore >= threshold80) signal = 'green';
          else if (resonanceScore < threshold33) signal = 'skip';
          else signal = 'neutral';
        }

        // Build per-ball info & human-readable auto-learned tags for ordered7 + splitB5
        const bandLabelMap: Record<'band4_6' | 'band7_10' | 'band11p', string> = {
          band4_6: '4~6期筐',
          band7_10: '7~10期筐',
          band11p: '11+期筐',
        };
        const relevantBalls = new Set<number>([...primary.ordered7, ...splitB.picks5]);
        const ballInfos: Record<number, FiveNoHitBallInfo> = {};
        for (const x of relevantBalls) {
          const bKey =
            primary.bandOfBall[x] ??
            (ctx.lag[x] <= 6 ? 'band4_6' : ctx.lag[x] <= 10 ? 'band7_10' : 'band11p');
          const cellContribs = cellsAtT[x]
            .map(cell => ({cell, weight: wTri[cell], label: shortTagForCell(cell, x, ctx)}))
            .filter((item): item is {cell: number; weight: number; label: string} => item.label !== null)
            .sort((a, b) => Math.abs(b.weight) - Math.abs(a.weight));

          const posTags = cellContribs
            .filter(item => item.weight >= 0.04)
            .slice(0, 3)
            .map(item => ({label: item.label, tone: 'good' as const}));
          const negTags = cellContribs
            .filter(item => item.weight <= -0.05)
            .slice(0, 1)
            .map(item => ({label: `防${item.label}`, tone: 'warn' as const}));
          const tags: Array<{label: string; tone: 'good' | 'warn' | 'neutral'}> = [...posTags, ...negTags];
          if (tags.length === 0) tags.push({label: bandLabelMap[bKey], tone: 'neutral'});

          const col = standardColorForNumber(x)!;
          ballInfos[x] = {
            number: x,
            score: ballScores[x],
            lag: ctx.lag[x],
            freq20: ctx.f20[x],
            bandKey: bKey,
            bandLabel: bandLabelMap[bKey],
            zodiac: ZODIACS[zIdxOf(x, zMap)],
            color: col,
            wave: halfWaveLabelOf(x, col),
            tags,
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
            he: heOf(num),
          };
        };

        const excludedRecent3Numbers = ALL49.filter(x => ctx.lag[x] <= 3);
        const specialBrief: FiveNoHitSpecialBrief = {
          s1: makeSpItem(d1),
          s2: makeSpItem(d2),
          s3: makeSpItem(d3),
          prevSum7: sum1,
          prevSum7Tail: sum1Tail,
          tailDiff12: ctx.tailDiff12,
          tailSum12: ctx.tailSum12,
          tailDiff23: ctx.tailDiff23,
          goldTails: Array.from({length: 10}, (_, tl) => tl).filter(tl => ctx.tailGap[tl] === 3),
          reboundWaves: HALF_WAVE_CLASSES.map((cls, wi) => ({label: cls.label, gap: ctx.waveGap[wi]})).filter(
            w => w.gap >= 3,
          ),
          excludedRecent3Count: excludedRecent3Numbers.length,
          excludedRecent3Numbers,
        };

        const bandMeta: Array<{
          key: 'band4_6' | 'band7_10' | 'band11p';
          name: string;
          shortName: string;
          lagRangeLabel: string;
        }> = [
          {key: 'band4_6', name: '筐 ① · 中近冷区（4~6 期）', shortName: '4~6期筐', lagRangeLabel: '距今 4~6 期'},
          {key: 'band7_10', name: '筐 ② · 黄金冷区（7~10 期）', shortName: '7~10期筐', lagRangeLabel: '距今 7~10 期'},
          {key: 'band11p', name: '筐 ③ · 深冷区（11+ 期外）', shortName: '11+期筐', lagRangeLabel: '连续 ≥11 期未开'},
        ];

        const bands: [FiveNoHitBandSlot, FiveNoHitBandSlot, FiveNoHitBandSlot] = [0, 1, 2].map(i => {
          const bp = primary.bandPicks[i];
          const scs = bp.map(n => ballScores[n]);
          const detailStr = bp
            .map(n => `${String(n).padStart(2, '0')}(${(ballScores[n] * 10).toFixed(1)}分·遗${ctx.lag[n]}期)`)
            .join('、');
          return {
            ...bandMeta[i],
            poolSize: primary.bandPoolSizes[i],
            picks: bp,
            scores: scs,
            details: detailStr,
          };
        }) as [FiveNoHitBandSlot, FiveNoHitBandSlot, FiveNoHitBandSlot];

        const isUpcoming = t === totalSteps;
        const actual = isUpcoming ? null : draws[t].numbers;
        const actSet = actual ? new Set(actual) : null;
        const appeared5 = actSet ? primary.picks5.filter(n => actSet.has(n)) : [];
        const hit5 = actSet ? appeared5.length === 0 : null;
        const hit6 = actSet ? primary.picks6.every(n => !actSet.has(n)) : null;
        const hit7 = actSet ? primary.picks7.every(n => !actSet.has(n)) : null;
        const bandHits: [boolean | null, boolean | null, boolean | null] = [0, 1, 2].map(i =>
          actSet ? primary.bandPicks[i].every(n => !actSet.has(n)) : null,
        ) as [boolean | null, boolean | null, boolean | null];
        const splitHitB5 = actSet ? splitB.picks5.every(n => !actSet.has(n)) : null;

        const row: FiveNoHitRow = {
          year: isUpcoming ? target.year : draws[t].year,
          No: isUpcoming ? target.No : draws[t].No,
          actual,
          warmupReady: true,
          sniperReady,
          signal,
          resonanceScore,
          threshold80,
          threshold33,
          percentile,
          bands,
          picks5: primary.picks5,
          picks6: primary.picks6,
          picks7: primary.picks7,
          extra6: primary.extra6,
          extra7: primary.extra7,
          ordered7: primary.ordered7,
          splitB5: splitB.picks5,
          ballInfos,
          specialBrief,
          hit5,
          hit6,
          hit7,
          bandHits,
          appeared5,
          splitHitB5,
        };

        if (isUpcoming) {
          currentRow = row;
          currentTriWeights = wTri;
          currentCumM = new Float64Array(cumM);
          currentCumT = new Float64Array(cumT);
        } else {
          rows.push(row);
          pastResonanceScores.push(resonanceScore);
        }
      }
    }

    // Strictly causal post-draw updates AFTER evaluating draw t
    if (t < totalSteps) {
      const draw = draws[t];
      const actSet = new Set(draw.numbers);

      if (t >= 15 && cellsAtT) {
        const cm = new Float64Array(TOTAL_CELLS);
        const ct = new Float64Array(TOTAL_CELLS);
        for (let x = 1; x <= 49; x++) {
          const miss = actSet.has(x) ? 0 : 1;
          for (const cell of cellsAtT[x]) {
            cm[cell] += miss;
            ct[cell] += 1;
          }
        }
        histM[t] = cm;
        histT[t] = ct;

        // Add draw t to cumulative + short/mid sliding windows
        const dropShortIdx = t - WIN_SHORT;
        const dropMidIdx = t - WIN_MID;
        const dropSM = dropShortIdx >= 15 ? histM[dropShortIdx] : null;
        const dropST = dropShortIdx >= 15 ? histT[dropShortIdx] : null;
        const dropMM = dropMidIdx >= 15 ? histM[dropMidIdx] : null;
        const dropMT = dropMidIdx >= 15 ? histT[dropMidIdx] : null;

        for (let k = 0; k < TOTAL_CELLS; k++) {
          cumM[k] += cm[k];
          cumT[k] += ct[k];
          winShortM[k] += cm[k] - (dropSM ? dropSM[k] : 0);
          winShortT[k] += ct[k] - (dropST ? dropST[k] : 0);
          winMidM[k] += cm[k] - (dropMM ? dropMM[k] : 0);
          winMidT[k] += ct[k] - (dropMT ? dropMT[k] : 0);
        }
      }

      // Update lastSeen / lastWave / lastTail / rolling 20-draw frequency
      for (const n of draw.numbers) {
        lastSeen[n] = t;
        lastWave[waveIdxOf(n)] = t;
        lastTail[tailOf(n)] = t;
        freq20[n] += 1;
      }
      if (t >= 20) {
        for (const oldN of draws[t - 20].numbers) {
          freq20[oldN] -= 1;
        }
      }
    }
  }

  if (!currentRow) throw new Error('未能生成下一期五不中预测');

  // Build summaries for both `green` (绿灯狙击局) and `all` (全部期次)
  const settledAll = rows.filter(r => r.actual !== null && r.warmupReady);
  const settledGreen = settledAll.filter(r => r.sniperReady && r.signal === 'green');

  const oosAllRows = settledAll.filter(r => r.year === FIVE_NO_HIT_FOCUS_YEAR && r.No >= FIVE_NO_HIT_OOS_START_NO);
  const oosGreenRows = settledGreen.filter(r => r.year === FIVE_NO_HIT_FOCUS_YEAR && r.No >= FIVE_NO_HIT_OOS_START_NO);
  const y3AllRows = settledAll.filter(r => r.year >= 2024);
  const y3GreenRows = settledGreen.filter(r => r.year >= 2024);

  const oosSummary: Record<FiveNoHitViewKey, FiveNoHitSummary> = {
    green: summarizeRows(oosGreenRows),
    all: summarizeRows(oosAllRows),
  };
  const threeYearSummary: Record<FiveNoHitViewKey, FiveNoHitSummary> = {
    green: summarizeRows(y3GreenRows),
    all: summarizeRows(y3AllRows),
  };

  const windowRows: FiveNoHitWindowRow[] = [
    {
      key: 'recent20',
      label: '近 20 次出手 / 近 20 期',
      green: summarizeRows(settledGreen.slice(-20)),
      all: summarizeRows(settledAll.slice(-20)),
    },
    {
      key: 'recent50',
      label: '近 50 次出手 / 近 50 期',
      green: summarizeRows(settledGreen.slice(-50)),
      all: summarizeRows(settledAll.slice(-50)),
    },
    {
      key: 'oos255',
      label: `近 100 期样本外 (${FIVE_NO_HIT_FOCUS_YEAR}-${FIVE_NO_HIT_OOS_START_NO}起)`,
      green: oosSummary.green,
      all: oosSummary.all,
    },
    {
      key: 'year2026',
      label: `${FIVE_NO_HIT_FOCUS_YEAR} 全年`,
      green: summarizeRows(settledGreen.filter(r => r.year === FIVE_NO_HIT_FOCUS_YEAR)),
      all: summarizeRows(settledAll.filter(r => r.year === FIVE_NO_HIT_FOCUS_YEAR)),
    },
    {
      key: 'threeYear',
      label: `跨年三年 (2024–${FIVE_NO_HIT_FOCUS_YEAR})`,
      green: threeYearSummary.green,
      all: threeYearSummary.all,
    },
  ];

  const years = [...new Set(settledAll.map(r => r.year))].filter(y => y >= 2024).sort((a, b) => a - b);
  const yearRows: FiveNoHitYearRow[] = years.map(year => ({
    year,
    green: summarizeRows(settledGreen.filter(r => r.year === year)),
    all: summarizeRows(settledAll.filter(r => r.year === year)),
  }));

  const missRuns2026: Record<
    FiveNoHitViewKey,
    Array<{from: Issue; through: Issue; length: number; ongoing: boolean}>
  > = {
    green: buildMissRuns(settledGreen.filter(r => r.year === FIVE_NO_HIT_FOCUS_YEAR)),
    all: buildMissRuns(settledAll.filter(r => r.year === FIVE_NO_HIT_FOCUS_YEAR)),
  };

  // Top learned positive & negative rules from the 56-dim unit vector
  const learnedRules: FiveNoHitLearnedRule[] = [];
  for (let i = 0; i < TOTAL_CELLS; i++) {
    const desc = describeCell(i);
    learnedRules.push({
      cellIndex: i,
      category: desc.category,
      label: desc.label,
      weight: currentTriWeights[i],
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

  // Execution guide metrics
  const recent20Green = settledGreen.slice(-20);
  const recent20All = settledAll.slice(-20);
  let drawsSinceLastGreen = 0;
  for (let i = settledAll.length - 1; i >= 0; i--) {
    if (settledAll[i].sniperReady && settledAll[i].signal === 'green') break;
    drawsSinceLastGreen += 1;
  }

  const executionGuide: FiveNoHitExecutionGuide = {
    signal: currentRow.signal,
    resonanceScore: currentRow.resonanceScore,
    threshold80: currentRow.threshold80,
    percentile: currentRow.percentile,
    recent20GreenCount: recent20Green.length,
    recent20GreenHits5: recent20Green.filter(r => r.hit5 === true).length,
    recent20AllCount: recent20All.length,
    recent20AllHits5: recent20All.filter(r => r.hit5 === true).length,
    currentGreenHitStreak: threeYearSummary.green.k5.currentHit ?? 0,
    currentGreenMissStreak: threeYearSummary.green.k5.currentMiss ?? 0,
    currentAllHitStreak: threeYearSummary.all.k5.currentHit ?? 0,
    currentAllMissStreak: threeYearSummary.all.k5.currentMiss ?? 0,
    drawsSinceLastGreen,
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
    oosSummary,
    threeYearSummary,
    windowRows,
    yearRows,
    executionGuide,
    missRuns2026,
  };
}
