import {labHistoryDigest} from './likely32Lab';
import type {Draw} from './likely32Lab';
import {VECTOR_SWAP_WARMUP} from './likely32Vector';
import {HALF_WAVE_CLASSES, halfWaveLabelOf, standardColorForNumber} from './colorParityObservation';
import {ZODIACS} from './zodiacLabels';

export const TRACKER_ENGINE_VERSION = 'likely32-vec-boost-v3';
export type TrackerModel = 'vecBoostU12' | 'mid15U12' | 'pureMultiVec' | 'zodiacA6Vec';
export const TRACKER_MODELS: TrackerModel[] = ['vecBoostU12', 'mid15U12', 'pureMultiVec', 'zodiacA6Vec'];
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

type ParsedTrackerDraw = Draw & {zMap: number};

export const issueKey = (r: Issue) => `${r.year}-${r.No}`;
const issue = (r: Issue): Issue => ({year: r.year, No: r.No});
const isAdjacent = (prev: Issue, next: Issue) =>
  (next.year === prev.year && next.No === prev.No + 1) || (next.year === prev.year + 1 && next.No === 1);

const ALL49 = Array.from({length: 49}, (_, i) => i + 1);
const BASE_ALL7_MISS = 42 / 49;
const BASE_LO_MISS = Math.log(42 / 7);
const wrap49 = (v: number) => ((((v - 1) % 49) + 49) % 49) + 1;
const slot12 = (n: number) => (n - 1) % 12;
const tailOf = (n: number) => n % 10;
const heOf = (n: number) => Math.floor(n / 10) + (n % 10);
const halfHeadIdxOf = (n: number) => Math.floor(n / 10) * 2 + (n % 2 === 1 ? 0 : 1);
const zIdxOf = (n: number, zMap: number) => (zMap - ((n - 1) % 12) + 12) % 12;

const colorIdxOf = (n: number): number => {
  const c = standardColorForNumber(n)!;
  return c === '红' ? 0 : c === '蓝' ? 1 : 2;
};
const waveIdxOf = (n: number): number => {
  const label = halfWaveLabelOf(n, standardColorForNumber(n)!);
  return HALF_WAVE_CLASSES.findIndex(c => c.label === label);
};

const ZOD_COUNTS = Array.from({length: 12}, (_, s) => ALL49.filter(n => slot12(n) === s).length);
const HEAD_COUNTS = Array.from({length: 10}, (_, s) => ALL49.filter(n => halfHeadIdxOf(n) === s).length);
const WAVE_COUNTS = Array.from({length: 6}, (_, s) => ALL49.filter(n => waveIdxOf(n) === s).length);

// 12 clean full-range uniform formulas (zero degenerate quadratic anchors)
const U12_FNS: ReadonlyArray<(d: ParsedTrackerDraw[], t: number) => number> = [
  (d, t) => wrap49(2 * d[t - 14].numbers[0] + 15),
  (d, t) => wrap49(48 * d[t - 100].numbers[6]),
  (d, t) => wrap49(-3 * d[t - 14].numbers[3] + 2 * d[t - 1].No - 19),
  (d, t) => wrap49(4 * d[t - 1].numbers[6] - 2),
  (d, t) => wrap49(3 * d[t - 63].numbers[0] + 38),
  (d, t) => wrap49(48 * d[t - 207].numbers[4] + 26),
  (d, t) => d[t - 1].numbers[3],
  (d, t) => wrap49(-2 * d[t - 49].numbers[3] - d[t - 63].numbers[0] + 10),
  (d, t) => wrap49(d[t - 22].numbers[5] + 2 * d[t - 34].numbers[5] + 47),
  (d, t) =>
    wrap49(-3 * d[t - 53].numbers[3] - 6 * d[t - 52].numbers[1] - 4 * d[t - 95].numbers[5] + 17),
  (d, t) =>
    wrap49(
      ((7 * d[t - 67].numbers[2]) ^
        (6 * d[t - 70].numbers[5]) ^
        (5 * d[t - 105].numbers[1]) ^
        (6 * d[t - 36].numbers[1])) +
        17,
    ),
  (d, t) => {
    const x = d[t - 27].numbers[0];
    const y = d[t - 110].numbers[4];
    const z = d[t - 57].numbers[5];
    return wrap49(-4 * x * y - y * z - 5 * z * x + 30);
  },
];
const U12_ACTIVE_MIN_T = 260;

// 85-dim clean symmetric feature tables (identical to fiveNoHit Unit85 + Whitened BalRidge85)
const TS85 = [10, 12, 2, 2, 2, 2, 5, 2, 2, 3, 3, 2, 5, 4, 4, 5, 3, 3, 5, 3, 6] as const;
const D85 = 85;
const OFF85: number[] = [];
{
  let o = 0;
  for (const s of TS85) {
    OFF85.push(o);
    o += s;
  }
}

const WIN_SHORT = 240;
const WIN_MID = 540;
const BAL_RIDGE_DECAY = 0.995;

// Cross-year A6 (K=64 Borda) & A3 (K=96 Mean) zodiac cosine windows
const ZOD_WINDOWS: ReadonlyArray<{L: number; S: number}> = [
  {L: 12, S: 4},
  {L: 24, S: 6},
  {L: 36, S: 9},
];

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
  return (((year - 2020) % 12) + 12) % 12;
}

function parseTrackerDrawsInternal(input: unknown): {draws: ParsedTrackerDraw[]; integrity: TrackerIntegrity} {
  if (!Array.isArray(input)) throw new Error('历史接口应返回记录数组');
  const buckets = new Map<string, Array<ParsedTrackerDraw | null>>();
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
      list.push({year, No, numbers, zMap: inferZMap(row, year)});
    }
    buckets.set(key, list);
  }

  const valid: ParsedTrackerDraw[] = [];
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

  const segments: ParsedTrackerDraw[][] = [];
  let currentSegment: ParsedTrackerDraw[] = [valid[0]];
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

export function parseTrackerHistory(input: unknown): {draws: Draw[]; integrity: TrackerIntegrity} {
  const {draws, integrity} = parseTrackerDrawsInternal(input);
  return {
    draws: draws.map(({year, No, numbers}) => ({year, No, numbers})),
    integrity,
  };
}

function centeredUnitInto(src: Float64Array, dst: Float64Array, offset: number): void {
  const len = src.length;
  let mean = 0;
  for (let i = 0; i < len; i++) mean += src[i];
  mean /= len;
  let sq = 0;
  for (let i = 0; i < len; i++) {
    const c = src[i] - mean;
    dst[offset + i] = c;
    sq += c * c;
  }
  if (sq > 1e-18) {
    const inv = 1 / Math.sqrt(sq);
    for (let i = 0; i < len; i++) dst[offset + i] *= inv;
  }
}

function normalizeVecInPlace(v: Float64Array): Float64Array {
  let sq = 0;
  for (let i = 0; i < v.length; i++) sq += v[i] * v[i];
  if (sq > 1e-18) {
    const inv = 1 / Math.sqrt(sq);
    for (let i = 0; i < v.length; i++) v[i] *= inv;
  }
  return v;
}

function dotVec(a: Float64Array, b: Float64Array): number {
  let s = 0;
  for (let i = 0; i < a.length; i++) s += a[i] * b[i];
  return s;
}

function zNormalize49(arr: Float64Array): Float64Array {
  let s = 0;
  for (let x = 1; x <= 49; x++) s += arr[x];
  const m = s / 49;
  let v = 0;
  for (let x = 1; x <= 49; x++) v += (arr[x] - m) ** 2;
  const sd = Math.sqrt(v / 49) || 1;
  const out = new Float64Array(50);
  for (let x = 1; x <= 49; x++) out[x] = (arr[x] - m) / sd;
  return out;
}

function unitNorm85(vec: Float64Array): Float64Array {
  let sq = 0;
  for (let i = 0; i < D85; i++) sq += vec[i] * vec[i];
  const norm = Math.max(1e-12, Math.sqrt(sq));
  const out = new Float64Array(D85);
  for (let i = 0; i < D85; i++) out[i] = vec[i] / norm;
  return out;
}

function buildTriWin85Miss(
  sM: Float64Array,
  sT: Float64Array,
  mM: Float64Array,
  mT: Float64Array,
  aM: Float64Array,
  aT: Float64Array,
): Float64Array {
  const b1 = (mA: Float64Array, tA: Float64Array, priorN: number) => {
    const r = new Float64Array(D85);
    const pm = priorN * BASE_ALL7_MISS;
    for (let i = 0; i < D85; i++) {
      const p = (mA[i] + pm) / (tA[i] + priorN);
      r[i] = Math.log(p / (1 - p)) - BASE_LO_MISS;
    }
    return unitNorm85(r);
  };
  const w1 = b1(sM, sT, 120);
  const w2 = b1(mM, mT, 160);
  const w3 = b1(aM, aT, 180);
  const bl = new Float64Array(D85);
  for (let i = 0; i < D85; i++) bl[i] = 0.25 * w1[i] + 0.35 * w2[i] + 0.4 * w3[i];
  return unitNorm85(bl);
}

function solveBalancedRidge85(
  XtX: Float64Array,
  Xty: Float64Array,
  lamRatio: number,
  lamFloor: number,
  bufA: Float64Array,
  bufL: Float64Array,
  bufY: Float64Array,
): Float64Array {
  for (let i = 0; i < D85; i++) {
    const rOff = i * D85;
    for (let j = 0; j < D85; j++) bufA[rOff + j] = XtX[rOff + j];
    bufA[rOff + i] += lamFloor + lamRatio * XtX[rOff + i];
  }
  bufL.fill(0);
  for (let i = 0; i < D85; i++) {
    const iOff = i * D85;
    for (let j = 0; j <= i; j++) {
      const jOff = j * D85;
      let s = bufA[iOff + j];
      for (let k = 0; k < j; k++) s -= bufL[iOff + k] * bufL[jOff + k];
      bufL[iOff + j] = i === j ? Math.sqrt(Math.max(1e-12, s)) : s / bufL[jOff + j];
    }
  }
  for (let i = 0; i < D85; i++) {
    const iOff = i * D85;
    let s = Xty[i];
    for (let k = 0; k < i; k++) s -= bufL[iOff + k] * bufY[k];
    bufY[i] = s / bufL[iOff + i];
  }
  const w = new Float64Array(D85);
  for (let i = D85 - 1; i >= 0; i--) {
    let s = bufY[i];
    for (let k = i + 1; k < D85; k++) s -= bufL[k * D85 + i] * w[k];
    w[i] = s / bufL[i * D85 + i];
  }
  return w;
}

function buildZodiacWindowVectors(
  draws: ParsedTrackerDraw[],
  L: number,
  S: number,
): Array<Float64Array | null> {
  const N = draws.length;
  const vecs: Array<Float64Array | null> = new Array(N + 1).fill(null);
  const rS = new Float64Array(12);
  const rL = new Float64Array(12);
  const rG = new Float64Array(12);
  const sS = new Float64Array(12);
  const sL = new Float64Array(12);
  const sG = new Float64Array(12);
  for (let t = L; t <= N; t++) {
    rS.fill(0);
    rL.fill(0);
    rG.fill(L);
    sS.fill(0);
    sL.fill(0);
    sG.fill(L);
    for (let lag = 0; lag < L; lag++) {
      const dr = draws[t - 1 - lag];
      for (let p = 0; p < 6; p++) {
        const c = slot12(dr.numbers[p]);
        rL[c] += 1;
        if (lag < S) rS[c] += 1;
        if (lag < rG[c]) rG[c] = lag;
      }
      const sc = slot12(dr.numbers[6]);
      sL[sc] += 1;
      if (lag < S) sS[sc] += 1;
      if (lag < sG[sc]) sG[sc] = lag;
    }
    for (let i = 0; i < 12; i++) {
      rG[i] = Math.log1p(rG[i]);
      sG[i] = Math.log1p(sG[i]);
    }
    const v = new Float64Array(72);
    centeredUnitInto(rS, v, 0);
    centeredUnitInto(rL, v, 12);
    centeredUnitInto(sS, v, 24);
    centeredUnitInto(sL, v, 36);
    centeredUnitInto(rG, v, 48);
    centeredUnitInto(sG, v, 60);
    vecs[t] = normalizeVecInPlace(v);
  }
  return vecs;
}

type ZodQueryResult = {
  ready: boolean;
  zA6Borda: Float64Array;
  zZodDual: Float64Array;
  killA6Bot2: Float64Array;
  a6BallScore: Float64Array;
};

function queryZodiacA6A3(
  zodMats: Array<Array<Float64Array | null>>,
  draws: ParsedTrackerDraw[],
  t: number,
): ZodQueryResult {
  const a6Borda = new Float64Array(12);
  const a3Mean = new Float64Array(12);
  let ok = 0;

  for (let w = 0; w < ZOD_WINDOWS.length; w++) {
    const L = ZOD_WINDOWS[w].L;
    const vecs = zodMats[w];
    const ctx = vecs[t];
    if (!ctx) continue;
    const maxIdx = t - L;
    if (maxIdx < L) continue;

    const cands: Array<{idx: number; sim: number}> = [];
    for (let i = L; i <= maxIdx; i++) {
      const vi = vecs[i];
      if (vi) cands.push({idx: i, sim: dotVec(vi, ctx)});
    }
    cands.sort((a, b) => b.sim - a.sim || b.idx - a.idx);

    const chosen: Array<{idx: number; sim: number}> = [];
    for (let p = 0; p < cands.length; p++) {
      const idx = cands[p].idx;
      let separated = true;
      for (let q = 0; q < chosen.length; q++) {
        if (Math.abs(chosen[q].idx - idx) < 3) {
          separated = false;
          break;
        }
      }
      if (separated) {
        chosen.push(cands[p]);
        if (chosen.length === 96) break;
      }
    }
    if (chosen.length < 24) continue;

    const scoreTopK = (K: number) => {
      const len = Math.min(K, chosen.length);
      const topSim = chosen[0].sim;
      let mass = 0;
      const ws = new Float64Array(len);
      for (let i = 0; i < len; i++) {
        const wt = Math.exp((chosen[i].sim - topSim) / 0.2);
        ws[i] = wt;
        mass += wt;
      }
      const scale = len / mass;
      const hits = new Float64Array(12);
      for (let i = 0; i < len; i++) {
        hits[slot12(draws[chosen[i].idx].numbers[6])] += ws[i] * scale;
      }
      const norm = new Float64Array(12);
      for (let c = 0; c < 12; c++) {
        const pr = ZOD_COUNTS[c] / 49;
        norm[c] = (hits[c] + 24 * pr) / (len + 24) / pr;
      }
      return norm;
    };

    const s64 = scoreTopK(64);
    const s96 = scoreTopK(96);
    ok += 1;
    const ord = Array.from({length: 12}, (_, i) => i).sort((a, b) => s64[a] - s64[b] || a - b);
    for (let i = 0; i < 12; i++) a6Borda[ord[i]] += i;
    for (let c = 0; c < 12; c++) a3Mean[c] += Math.log(s96[c]);
  }

  if (ok === 0) {
    return {
      ready: false,
      zA6Borda: new Float64Array(50),
      zZodDual: new Float64Array(50),
      killA6Bot2: new Float64Array(50),
      a6BallScore: new Float64Array(50),
    };
  }

  const ordZod = Array.from({length: 12}, (_, i) => i).sort((a, b) => a6Borda[a] - a6Borda[b] || a - b);
  const bot2 = new Set(ordZod.slice(0, 2));
  const a6BallScore = new Float64Array(50);
  const a3BallScore = new Float64Array(50);
  const killA6Bot2 = new Float64Array(50);
  for (let x = 1; x <= 49; x++) {
    const c = slot12(x);
    a6BallScore[x] = a6Borda[c] / ok;
    a3BallScore[x] = a3Mean[c] / ok;
    if (bot2.has(c)) killA6Bot2[x] = -1;
  }
  const zA6Borda = zNormalize49(a6BallScore);
  const zA3Mean = zNormalize49(a3BallScore);
  const zZodDual = new Float64Array(50);
  for (let x = 1; x <= 49; x++) zZodDual[x] = 0.55 * zA6Borda[x] + 0.45 * zA3Mean[x];

  return {ready: true, zA6Borda, zZodDual, killA6Bot2, a6BallScore};
}

export function buildLikely32Tracker(input: unknown): TrackerResult {
  const startedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();
  const {draws: history, integrity} = parseTrackerDrawsInternal(input);
  const totalDraws = history.length;
  const totalSteps = totalDraws - 10;

  // Precompute cross-year A6/A3 zodiac context vectors (strictly causal: uses draws[0..t-1])
  const zodMats = ZOD_WINDOWS.map(({L, S}) => buildZodiacWindowVectors(history, L, S));

  // Strictly causal rolling accumulators
  const ballTot = new Int32Array(50);
  const lastAll = new Int32Array(50).fill(-1);
  const lastTail = new Int32Array(10).fill(-1);
  const lastWave = new Int32Array(6).fill(-1);
  const lastZod = new Int32Array(12).fill(-1);
  const f3 = new Int32Array(50);
  const f5 = new Int32Array(50);
  const f15 = new Int32Array(50);
  const f20 = new Int32Array(50);
  const f100 = new Int32Array(50);
  const s15 = new Int32Array(50);
  const s20 = new Int32Array(50);
  const hhAll4 = new Int32Array(10);
  const hhAll5 = new Int32Array(10);
  const hhSpec30 = new Int32Array(10);

  // Strictly causal 85-dim Unit85 + Whitened Balanced Ridge accumulators
  const XtX85 = new Float64Array(D85 * D85);
  const Xty85All = new Float64Array(D85);
  const XtX85Rec = new Float64Array(D85 * D85);
  const Xty85Rec = new Float64Array(D85);
  const cumM85 = new Float64Array(D85);
  const cumT85 = new Float64Array(D85);
  const histM85: Array<Float64Array | null> = new Array(totalDraws).fill(null);
  const histT85: Array<Float64Array | null> = new Array(totalDraws).fill(null);
  const wSM85 = new Float64Array(D85);
  const wST85 = new Float64Array(D85);
  const wMM85 = new Float64Array(D85);
  const wMT85 = new Float64Array(D85);
  const ridgeBufA = new Float64Array(D85 * D85);
  const ridgeBufL = new Float64Array(D85 * D85);
  const ridgeBufY = new Float64Array(D85);

  const buildCells85 = (t: number): number[][] => {
    const d1 = history[t - 1];
    const d2 = history[t - 2];
    const d3 = history[t - 3];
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
    const tdCnt = new Int32Array(10);
    for (let p = 0; p < 7; p++) {
      tdCnt[Math.abs(tailOf(d1.numbers[p]) - tailOf(d2.numbers[p]))] += 1;
    }
    const td12 = Math.abs(t1 - t2);
    const td23 = Math.abs(t2 - t3);
    const ts12 = (t1 + t2) % 10;
    const heS1 = heOf(s1);
    const heSum12 = (heOf(s1) + heOf(s2)) % 10;
    const zSum12 = (z1 + z2) % 12;
    const d1Odds = d1.numbers.filter(b => b % 2 === 1).length;
    const oddDom = d1Odds >= 5 ? 1 : d1Odds <= 2 ? 0 : -1;
    const d123Big = [...d1.numbers, ...d2.numbers, ...d3.numbers].filter(b => b >= 25).length;
    const bigDom = d123Big >= 13 ? 1 : d123Big <= 8 ? 0 : -1;
    const m3Cnt = [0, 0, 0];
    for (const b of d1.numbers) m3Cnt[b % 3] += 1;

    const cs: number[][] = new Array(50);
    for (let x = 1; x <= 49; x++) {
      const tx = tailOf(x);
      const zx = zIdxOf(x, zMap);
      const wx = waveIdxOf(x);
      const lg = lastAll[x] < 0 ? 99 : t - lastAll[x];
      const tg = lastTail[tx] < 0 ? 99 : t - 1 - lastTail[tx];
      const wg = lastWave[wx] < 0 ? 99 : t - 1 - lastWave[wx];
      const zg = lastZod[zx] < 0 ? 99 : t - 1 - lastZod[zx];
      const oddCell = oddDom < 0 ? 1 : x % 2 === oddDom ? 2 : 0;
      const bigCell = bigDom < 0 ? 1 : (x >= 25 ? 1 : 0) === bigDom ? 2 : 0;
      const lb = lg <= 1 ? 0 : lg <= 3 ? 1 : lg <= 6 ? 2 : lg <= 10 ? 3 : lg <= 16 ? 4 : 5;
      cs[x] = [
        OFF85[0] + ((tx - t1 + 10) % 10),
        OFF85[1] + ((zx - z1 + 12) % 12),
        OFF85[2] + (tx === td12 ? 1 : 0),
        OFF85[3] + (tx === ts12 ? 1 : 0),
        OFF85[4] + (tx === td23 ? 1 : 0),
        OFF85[5] + (tx === sum1Tail ? 1 : 0),
        OFF85[6] + Math.min(4, Math.abs(heOf(x) - heS1)),
        OFF85[7] + (tx === heSum12 ? 1 : 0),
        OFF85[8] + (colorIdxOf(x) === colorIdxOf(s1) ? 1 : 0),
        OFF85[9] + Math.min(2, zCnt[zx]),
        OFF85[10] + Math.min(2, wCnt[wx]),
        OFF85[11] + (zx === zSum12 ? 1 : 0),
        OFF85[12] + Math.min(4, tg),
        OFF85[13] + Math.min(3, wg),
        OFF85[14] + Math.min(3, tdCnt[tx]),
        OFF85[15] + Math.min(4, zg),
        OFF85[16] + oddCell,
        OFF85[17] + bigCell,
        OFF85[18] + Math.min(4, m3Cnt[x % 3]),
        OFF85[19] + Math.min(2, f5[x]),
        OFF85[20] + lb,
      ];
    }
    return cs;
  };

  const pushDrawState = (t: number, cs85: number[][] | null) => {
    const dr = history[t];
    const actSet = new Set(dr.numbers);
    const sp = dr.numbers[6];

    if (t >= 15 && cs85) {
      const cm = new Float64Array(D85);
      const ct = new Float64Array(D85);
      for (let i = 0; i < D85 * D85; i++) XtX85Rec[i] *= BAL_RIDGE_DECAY;
      for (let i = 0; i < D85; i++) Xty85Rec[i] *= BAL_RIDGE_DECAY;
      for (let x = 1; x <= 49; x++) {
        const miss = actSet.has(x) ? 0 : 1;
        const yMiss = miss - BASE_ALL7_MISS;
        const idxs = cs85[x];
        for (let i = 0; i < idxs.length; i++) {
          const a = idxs[i];
          cm[a] += miss;
          ct[a] += 1;
          Xty85All[a] += yMiss;
          Xty85Rec[a] += yMiss;
          const rOff = a * D85;
          for (let j = 0; j < idxs.length; j++) {
            const b = idxs[j];
            XtX85[rOff + b] += 1;
            XtX85Rec[rOff + b] += 1;
          }
        }
      }
      histM85[t] = cm;
      histT85[t] = ct;
      const dSM = t - WIN_SHORT >= 15 ? histM85[t - WIN_SHORT] : null;
      const dST = t - WIN_SHORT >= 15 ? histT85[t - WIN_SHORT] : null;
      const dMM = t - WIN_MID >= 15 ? histM85[t - WIN_MID] : null;
      const dMT = t - WIN_MID >= 15 ? histT85[t - WIN_MID] : null;
      for (let k = 0; k < D85; k++) {
        cumM85[k] += cm[k];
        cumT85[k] += ct[k];
        wSM85[k] += cm[k] - (dSM ? dSM[k] : 0);
        wST85[k] += ct[k] - (dST ? dST[k] : 0);
        wMM85[k] += cm[k] - (dMM ? dMM[k] : 0);
        wMT85[k] += ct[k] - (dMT ? dMT[k] : 0);
      }
    }

    for (let p = 0; p < 7; p++) {
      const n = dr.numbers[p];
      ballTot[n] += 1;
      lastAll[n] = t;
      lastTail[tailOf(n)] = t;
      lastWave[waveIdxOf(n)] = t;
      lastZod[zIdxOf(n, dr.zMap)] = t;
      f3[n] += 1;
      f5[n] += 1;
      f15[n] += 1;
      f20[n] += 1;
      f100[n] += 1;
      hhAll4[halfHeadIdxOf(n)] += 1;
      hhAll5[halfHeadIdxOf(n)] += 1;
    }
    s15[sp] += 1;
    s20[sp] += 1;
    hhSpec30[halfHeadIdxOf(sp)] += 1;

    if (t >= 3) for (const o of history[t - 3].numbers) f3[o] -= 1;
    if (t >= 4) for (const o of history[t - 4].numbers) hhAll4[halfHeadIdxOf(o)] -= 1;
    if (t >= 5) {
      for (const o of history[t - 5].numbers) {
        f5[o] -= 1;
        hhAll5[halfHeadIdxOf(o)] -= 1;
      }
    }
    if (t >= 15) {
      for (const o of history[t - 15].numbers) f15[o] -= 1;
      s15[history[t - 15].numbers[6]] -= 1;
    }
    if (t >= 20) {
      for (const o of history[t - 20].numbers) f20[o] -= 1;
      s20[history[t - 20].numbers[6]] -= 1;
    }
    if (t >= 30) hhSpec30[halfHeadIdxOf(history[t - 30].numbers[6])] -= 1;
    if (t >= 100) for (const o of history[t - 100].numbers) f100[o] -= 1;
  };

  // Warm initial 10 draws into causal state
  for (let t = 0; t < 10; t++) pushDrawState(t, null);

  const computePicksAt = (t: number, cs85: number[][] | null): Record<TrackerModel, number[]> => {
    const len15 = Math.min(15, t);
    const len20 = Math.min(20, t);
    const m15 = (len15 * 7) / 49;
    const m20 = (len20 * 7) / 49;

    const scM15 = new Float64Array(50);
    const scM15f3 = new Float64Array(50);
    const scC6Ball = new Float64Array(50);
    const logits = new Float64Array(50);
    const scH1Cont = new Float64Array(50);
    let maxLogit = -Infinity;

    for (let x = 1; x <= 49; x++) {
      const d15 = Math.abs(f15[x] - m15) + 0.75 * s15[x];
      const d20 = Math.abs(f20[x] - m20) + 0.5 * s20[x];
      const burst = f3[x] >= 2 ? 0.5 : 0;
      scM15[x] = -d15;
      scM15f3[x] = -(d15 + burst);
      const c6Dist = 0.5 * d15 + 0.5 * d20 + burst;
      scC6Ball[x] = -c6Dist;
      const lg = -0.8 * c6Dist;
      logits[x] = lg;
      if (lg > maxLogit) maxLogit = lg;

      const hx = halfHeadIdxOf(x);
      const gap5Pen = t >= 5 && hhAll5[hx] === 0 ? 1.5 : t >= 4 && hhAll4[hx] === 0 ? 0.9 : 0;
      scH1Cont[x] = -gap5Pen - 0.5 * (hhSpec30[hx] / HEAD_COUNTS[hx]);
    }

    const wProb = new Float64Array(6);
    let wMass = 0;
    for (let x = 1; x <= 49; x++) {
      const wt = Math.exp(logits[x] - maxLogit);
      wMass += wt;
      wProb[waveIdxOf(x)] += wt;
    }
    const scC6Wave = new Float64Array(50);
    for (let x = 1; x <= 49; x++) {
      const wi = waveIdxOf(x);
      scC6Wave[x] = Math.log(wProb[wi] / wMass / (WAVE_COUNTS[wi] / 49));
    }

    const zM15 = zNormalize49(scM15);
    const zM15f3 = zNormalize49(scM15f3);
    const zC6Ball = zNormalize49(scC6Ball);
    const zC6Wave = zNormalize49(scC6Wave);
    const zH1Cont = zNormalize49(scH1Cont);

    // U12 equal kill votes (active once t >= 260, cleanly past max lag 207)
    let zU12Eq: Float64Array = new Float64Array(50);
    if (t >= U12_ACTIVE_MIN_T) {
      const pU12 = new Float64Array(50);
      for (let i = 0; i < U12_FNS.length; i++) pU12[U12_FNS[i](history, t)] -= 1;
      zU12Eq = zNormalize49(pU12);
    }

    // Top-2 coldest mirrors (50 - n) of previous 2 draws, excluding draw[t-1]
    const d1 = history[t - 1];
    const d2 = history[t - 2];
    const p1Set = new Set(d1.numbers);
    const union2 = [...new Set([...d1.numbers, ...d2.numbers])];
    const mir2 = [...new Set(union2.map(n => 50 - n))]
      .filter(n => !p1Set.has(n))
      .sort((a, b) => ballTot[a] - ballTot[b] || f100[a] - f100[b] || a - b)
      .slice(0, 2);
    const mir2Set = new Set(mir2);
    const scMir2 = new Float64Array(50);
    for (let x = 1; x <= 49; x++) scMir2[x] = mir2Set.has(x) ? -1 : 0;
    const zMir2 = mir2.length > 0 ? zNormalize49(scMir2) : new Float64Array(50);

    // 85-dim Dual All-7 Miss Vector (50% Unit85 + 50% Whitened BalRidge85 Dual)
    const zMissMix = new Float64Array(50);
    if (t >= 15 && cs85 && cumT85[0] + cumT85[1] > 0) {
      const wTri85 = buildTriWin85Miss(wSM85, wST85, wMM85, wMT85, cumM85, cumT85);
      const wBalAll = solveBalancedRidge85(XtX85, Xty85All, 0.25, 80, ridgeBufA, ridgeBufL, ridgeBufY);
      const wBalRec = solveBalancedRidge85(XtX85Rec, Xty85Rec, 0.25, 40, ridgeBufA, ridgeBufL, ridgeBufY);
      const scU85 = new Float64Array(50);
      const scBalDual = new Float64Array(50);
      for (let x = 1; x <= 49; x++) {
        let su = 0;
        let sa = 0;
        let sr = 0;
        const cells = cs85[x];
        for (let i = 0; i < cells.length; i++) {
          const c = cells[i];
          su += wTri85[c];
          sa += wBalAll[c];
          sr += wBalRec[c];
        }
        scU85[x] = su;
        scBalDual[x] = 0.6 * sa + 0.4 * sr;
      }
      const zU85 = zNormalize49(scU85);
      const zBal = zNormalize49(scBalDual);
      for (let x = 1; x <= 49; x++) zMissMix[x] = 0.5 * zU85[x] + 0.5 * zBal[x];
    }

    // Cross-year A6 (K=64 Borda) + A3 (K=96 Mean) Zodiac Cosine Vector
    const qZod = queryZodiacA6A3(zodMats, history, t);

    const pick32 = (scoreFn: (x: number) => number) =>
      [...ALL49].sort((a, b) => scoreFn(b) - scoreFn(a) || a - b).slice(0, 32);

    return {
      // 1. Primary: Mid15+f3Burst + U12 + Mir2 + 85-dim Dual Vector + A6 Bottom-2 One-Sided Kill
      vecBoostU12: pick32(
        x =>
          0.55 * zM15f3[x] +
          0.5 * zU12Eq[x] +
          0.18 * zMir2[x] -
          0.22 * zMissMix[x] +
          0.15 * qZod.killA6Bot2[x],
      ),
      // 2. Clean Dual-Core: Mid15 + U12 Equal
      mid15U12: pick32(x => 0.55 * zM15[x] + 0.5 * zU12Eq[x]),
      // 3. 0-Formula Pure Multi-Dim Fusion: C6Ball + ZodDual(A6+A3) + H1 + C6Wave
      pureMultiVec: pick32(
        x => 0.4 * zC6Ball[x] + 0.4 * qZod.zZodDual[x] + 0.2 * zH1Cont[x] + 0.15 * zC6Wave[x],
      ),
      // 4. 0-Formula Pure Zodiac Cosine Vector: A6 3-window Borda
      zodiacA6Vec: qZod.ready
        ? pick32(x => qZod.a6BallScore[x])
        : pick32(x => scM15[x]),
    };
  };

  const rows: TrackerRow[] = new Array(totalSteps);
  for (let t = 10; t < totalDraws; t++) {
    const stepIndex = t - 10;
    const cs85 = t >= 15 ? buildCells85(t) : null;
    const picks = computePicksAt(t, cs85);
    const warmupReady = stepIndex >= VECTOR_SWAP_WARMUP;
    const actual = history[t];
    const special = actual.numbers[6];

    rows[stepIndex] = {
      year: actual.year,
      No: actual.No,
      special,
      picks,
      hits: {
        vecBoostU12: picks.vecBoostU12.includes(special),
        mid15U12: picks.mid15U12.includes(special),
        pureMultiVec: picks.pureMultiVec.includes(special),
        zodiacA6Vec: picks.zodiacA6Vec.includes(special),
      },
      warmupReady,
    };

    // Update state strictly AFTER generating predictions for draw t.
    pushDrawState(t, cs85);
  }

  const currentCs85 = totalDraws >= 15 ? buildCells85(totalDraws) : null;
  const currentPicks = computePicksAt(totalDraws, currentCs85);
  const endedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();

  return {
    latest: issue(history[totalDraws - 1]),
    historyDigest: labHistoryDigest(history),
    computeMs: Math.max(1, Math.round(endedAt - startedAt)),
    integrity,
    rows,
    current: {
      picks: currentPicks,
      warmupReady: totalSteps >= VECTOR_SWAP_WARMUP,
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
  let current = 0,
    longest = 0,
    eligibleCount = 0,
    from: Issue | null = null,
    previous: T | null = null;
  const finish = (ongoing: boolean) => {
    if (current >= 2 && from && previous) runs.push({from, through: issue(previous), length: current, ongoing});
  };
  for (const row of rows) {
    const adjacent = !previous || isAdjacent(previous, row);
    const rowEligible = eligible(row);
    if (!adjacent || !rowEligible) {
      finish(false);
      current = 0;
      from = null;
    }
    if (rowEligible) {
      eligibleCount++;
      if (matches(row)) {
        if (!current) from = issue(row);
        current++;
        longest = Math.max(longest, current);
      } else {
        finish(false);
        current = 0;
        from = null;
      }
    }
    byIssue[issueKey(row)] = current;
    previous = row;
  }
  finish(true);
  return {current, longest, eligibleCount, runs, byIssue};
}

export function summarizeMissStreaks<T extends Issue>(
  rows: T[],
  hit: (row: T) => boolean,
  eligible: (row: T) => boolean = () => true,
) {
  return summarizeStreaks(rows, row => !hit(row), eligible);
}

export function summarizeHitStreaks<T extends Issue>(
  rows: T[],
  hit: (row: T) => boolean,
  eligible: (row: T) => boolean = () => true,
) {
  return summarizeStreaks(rows, hit, eligible);
}
