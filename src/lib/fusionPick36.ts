import {createFeatureTracker, labHistoryDigest} from './likely32Lab';
import type {Draw} from './likely32Lab';
import {
  DEOVERLAP_VECTOR_RULE,
  MID15_DEOV_RULE,
  midFreqNoSpecRanking,
  numberContext,
  scoreNeighborsFromSimilarities,
  VECTOR_NEIGHBOR_WARMUP,
  VECTOR_SWAP_WARMUP,
} from './likely32Vector';
import {summarizeHitStreaks, summarizeMissStreaks} from './likely32Tracker';
import type {Issue} from './likely32Tracker';
import {buildAdaptiveZodiacObservation} from './adaptiveZodiacObservation';
import {isZodiac, type Zodiac} from './zodiacLabels';
import {
  buildCrossYearVectorZodiacs,
  zodiacForNumber,
  zodiacMapping,
  type CrossYearSlotDraw,
  type VectorZodiacDraw,
} from './vectorZodiacObservation';
import {
  computeC6Forecast,
  HALF_WAVE_CLASSES,
  halfWaveLabelOf,
  isBallColor,
  parityForNumber,
  standardColorForNumber,
  type BallColor,
  type HalfWaveLabel,
  type ParsedColorParityDraw,
} from './colorParityObservation';
import {
  computeH1Forecast,
  HALF_HEAD_CLASSES,
  HALF_HEAD_H1_CONFIG,
  halfHeadIndexOf,
  type HalfHeadLabel,
  type HalfHeadTriggerMode,
  type ParsedHalfHeadDraw,
} from './halfHeadObservation';
import {buildFiveNoHit} from './fiveNoHit';

export const FUSION_PICK36_VERSION = 'fusion36-v4-ewma-momentum-shield-v4';
export const FUSION_PICK_COUNT = 36;
export const FUSION_EXCLUDE_COUNT = 49 - FUSION_PICK_COUNT; // 13
export const FUSION_RANDOM_BASELINE = FUSION_PICK_COUNT / 49;
export const FUSION_FOCUS_YEAR = 2026;
export const FUSION_FULL_START_NO = 151;
export const FUSION_OOS_START_NO = 276;
export const FUSION_ANCHOR_HEALTH_WINDOW = 40;
export const FUSION_EWMA_DECAY = 0.994;
export const FUSION_EWMA_GAIN = 12;

export type FusionModeKey = 'full5' | 'stat4';
export type FusionKillTag =
  | 'anchor'
  | 'fnh7'
  | 'mirror'
  | 'goldTail'
  | 'specHot15'
  | 'specGap34'
  | 'specCold66'
  | 'zodiac'
  | 'wave'
  | 'head'
  | 'shieldTail2'
  | 'shieldBand7'
  | 'shieldBig4'
  | 'shieldHead2';
export type FusionWeatherLevel = 'tailwind' | 'normal' | 'scattered';

export type FusionLayerWeightItem = {
  key:
    | 'anchor'
    | 'fnh7'
    | 'mirror'
    | 'goldTail'
    | 'specHot15'
    | 'specGap34'
    | 'specCold66'
    | 'zodiac'
    | 'wave'
    | 'head';
  label: string;
  baseWeight: number;
  dynamicWeight: number;
  ewmaEdge: number;
};

export type FusionExecutionGuide = {
  weather: FusionWeatherLevel;
  multiKillCount: number;
  isStrongHeadGap: boolean;
  recent20Count: number;
  recent20Hits: number;
  recent20TotalBalls: number;
  recent20HitRate: number;
  recent20Pnl47: number;
  recent20Pnl485: number;
  isOverheated: boolean;
};

export type TieredStakePlan = {
  protectionRatio: number;
  protectionUnitStake: number;
  totalStake: number;
  equalTotalStake: number;
  savedStake: number;
  netIfCoreHit: number;
  netIfProtectionHit: number;
  netIfMiss: number;
};

export function computeTieredStakePlan(params: {
  coreCount: number;
  protectionCount: number;
  odds: number;
  coreUnitStake: number;
}): TieredStakePlan {
  const {coreCount, protectionCount, odds, coreUnitStake} = params;
  const totalCount = coreCount + protectionCount;
  const equalTotalStake = totalCount * coreUnitStake;
  if (protectionCount <= 0 || coreCount <= 0) {
    const totalStake = totalCount * coreUnitStake;
    return {
      protectionRatio: 0,
      protectionUnitStake: 0,
      totalStake,
      equalTotalStake,
      savedStake: 0,
      netIfCoreHit: coreCount > 0 ? odds * coreUnitStake - totalStake : -totalStake,
      netIfProtectionHit: protectionCount > 0 ? odds * coreUnitStake - totalStake : 0,
      netIfMiss: -totalStake,
    };
  }
  const denom = odds - protectionCount;
  const rawRatio = denom > 0 ? coreCount / denom : 1;
  const protectionRatio = Math.max(0, Math.min(1, rawRatio));
  const protectionUnitStake = coreUnitStake * protectionRatio;
  const totalStake = coreCount * coreUnitStake + protectionCount * protectionUnitStake;
  return {
    protectionRatio,
    protectionUnitStake,
    totalStake,
    equalTotalStake,
    savedStake: equalTotalStake - totalStake,
    netIfCoreHit: odds * coreUnitStake - totalStake,
    netIfProtectionHit: odds * protectionUnitStake - totalStake,
    netIfMiss: -totalStake,
  };
}

export type AnchorDetail = {
  key: 'L14' | 'L100' | 'A14Phase' | 'Prev7Quad' | 'L63' | 'DT2234' | 'Xor4';
  label: string;
  formula: string;
  number: number;
};

export type AnchorHealthItem = {
  key: AnchorDetail['key'];
  label: string;
  count: number;
  specialMissCount: number;
  specialMissRate: number;
  sevenMissCount: number;
  sevenMissRate: number;
  status: 'healthy' | 'watch';
};

export type FusionBallDetail = {
  number: number;
  color: BallColor;
  zodiac: Zodiac | null;
  mid15Rank: number; // 1..49
  full5Rank: number; // 1..49
  stat4Rank: number; // 1..49
  full5Votes: number; // net kill votes (attacks - shields)
  stat4Votes: number; // net kill votes without formula attacks
  full5Score: number; // Dual-Core 72/28 composite score (higher = safer keep)
  stat4Score: number; // 0-formula Dual-Core 72/28 score
  tags: FusionKillTag[];
  keptFull5: boolean;
  keptStat4: boolean;
};

export type FusionSignals = {
  anchors: AnchorDetail[];
  anchorNumbers: number[];
  coreAnchorNumbers: number[];
  fnh7Numbers: number[];
  mirrorTop2: number[];
  goldTails: number[];
  goldTailNumbers: number[];
  specHot15Numbers: number[];
  specGap34Numbers: number[];
  specCold66Numbers: number[];
  shieldTail2Tails: number[];
  shieldTail2Numbers: number[];
  shieldBand7Bands: number[];
  shieldBand7Numbers: number[];
  shieldBig4Side: 'big' | 'small' | null;
  shieldBig4Numbers: number[];
  shieldHead2Head: number | null;
  shieldHead2Numbers: number[];
  zodiacSources: {
    a6Mid: Zodiac | null;
    a3Mid: Zodiac | null;
    adaptivePos3: Zodiac | null;
  };
  zodiacs: Zodiac[];
  zodiacNumbers: number[];
  waveLabel: HalfWaveLabel;
  waveNumbers: number[];
  waveExcludeProb: number;
  headLabel: HalfHeadLabel;
  headNumbers: number[];
  headTriggerMode: HalfHeadTriggerMode;
};

export type FusionModePicks = {
  picks: number[]; // sorted ascending (36 numbers)
  excluded: number[]; // ordered by elimination strength (13 numbers)
  excludedTags: Record<number, FusionKillTag[]>;
  allKillNumbers: number[]; // sorted ascending deduplicated union of active kill sources
  secondaryFilterNumbers: number[]; // Scheme A: anchor ∪ head (full5) or head (stat4)
  filteredOutDuplicates: number[]; // numbers in 36 picks removed by Scheme A secondary filter
  filteredTags: Record<number, FusionKillTag[]>;
  pureFinalPicks: number[]; // sorted ascending: picks minus secondaryFilterNumbers (Scheme A final)
  corePicks: number[]; // sorted ascending subset of pureFinalPicks with 0 active kill votes
  protectionPicks: number[]; // sorted ascending subset of pureFinalPicks with >= 1 active kill vote
  protectionTags: Record<number, FusionKillTag[]>;
  multiKillCount: number; // count of balls (1..49) with >= 2 active kill votes
  weather: FusionWeatherLevel;
};

export type FusionPureMetricSummary = {
  count: number;
  hits: number;
  misses: number;
  hitRate: number;
  avgPickCount: number;
  minPickCount: number;
  maxPickCount: number;
  randomBaseline: number;
  edge: number;
  roi47: number;
  roi485: number;
  longestMiss: number | null;
  longestHit: number | null;
};

export type FusionRow = {
  year: number;
  No: number;
  actual: {
    numbers: number[];
    special: number;
    specialColor: BallColor;
    specialZodiac: Zodiac | null;
    specialWave: HalfWaveLabel;
    specialHead: HalfHeadLabel;
  } | null;
  warmupReady: boolean;
  windowComplete: boolean;
  hasAdaptiveZodiac: boolean;
  signals: FusionSignals;
  modes: Record<FusionModeKey, FusionModePicks>;
  mid15Picks: number[]; // baseline 36 numbers from pure mid15Deov
  hits: Record<FusionModeKey | 'mid15' | 'pureFull5' | 'pureStat4', boolean | null>;
  ballDetails?: FusionBallDetail[];
};

export type FusionMetricSummary = {
  count: number;
  hits: number;
  misses: number;
  hitRate: number;
  edge: number;
  roi47: number;
  roi485: number;
};

export type FusionStreakSummary = {
  currentMiss: number | null;
  recentLongestMiss: number | null;
  allLongestMiss: number | null;
  currentHit: number | null;
  recentLongestHit: number | null;
  allLongestHit: number | null;
  missRuns: Array<{from: Issue; through: Issue; length: number; ongoing: boolean}>;
};

export type FusionWindowRow = {
  key: string;
  label: string;
  full5: FusionMetricSummary;
  stat4: FusionMetricSummary;
  mid15: FusionMetricSummary;
  full5LongestMiss: number | null;
  stat4LongestMiss: number | null;
};

export type FusionYearRow = {
  year: number;
  full5: FusionMetricSummary;
  stat4: FusionMetricSummary;
  mid15: FusionMetricSummary;
  full5LongestMiss: number | null;
  stat4LongestMiss: number | null;
  mid15LongestMiss: number | null;
};

export type FusionIntegrity = {
  rejected: number;
  duplicatePeriods: number;
  missingPeriods: number;
  droppedAfterGap: number;
  totalValid: number;
  usedCount: number;
  latestRaw: Issue | null;
};

export type FusionPick36Result = {
  version: string;
  pickCount: number;
  excludeCount: number;
  randomBaseline: number;
  focusYear: number;
  latest: Issue;
  target: Issue;
  historyDigest: string;
  computeMs: number;
  integrity: FusionIntegrity;
  canRecordForward: boolean;
  rows: FusionRow[];
  current: FusionRow;
  focusFullSummary: Record<FusionModeKey | 'mid15', FusionMetricSummary>;
  focusYearSummary: Record<FusionModeKey | 'mid15', FusionMetricSummary>;
  oosSummary: Record<FusionModeKey | 'mid15', FusionMetricSummary>;
  threeYearSummary: Record<FusionModeKey | 'mid15', FusionMetricSummary>;
  streaks: Record<FusionModeKey, FusionStreakSummary>;
  focusFullStreaks: Record<FusionModeKey, FusionStreakSummary>;
  windowRows: FusionWindowRow[];
  yearRows: FusionYearRow[];
  pureSummary: Record<
    FusionModeKey,
    {
      focusFull: FusionPureMetricSummary;
      oos: FusionPureMetricSummary;
      focusYear: FusionPureMetricSummary;
      recent50: FusionPureMetricSummary;
      recent20: FusionPureMetricSummary;
      threeYear: FusionPureMetricSummary;
    }
  >;
  executionGuide: Record<FusionModeKey, FusionExecutionGuide>;
  anchorHealth: {
    window: number;
    combinedCount: number;
    combinedSpecialMissCount: number;
    combinedSpecialMissRate: number;
    items: AnchorHealthItem[];
  };
  layerWeights: FusionLayerWeightItem[];
};

type RichDraw = Draw & {
  specialNumber: number;
  specialColor: BallColor;
  specialZodiac: Zodiac | null;
  specialWaveIdx: number;
  specialWave: HalfWaveLabel;
  specialHeadIdx: number;
  specialHead: HalfHeadLabel;
  ballHalfHeadIdxs: number[];
};

const wrap49 = (value: number) => ((((value - 1) % 49) + 49) % 49) + 1;

const isLeapYear = (year: number) => new Date(Date.UTC(year, 1, 29)).getUTCMonth() === 1;

export function nextIssueAfter(issue: Issue): Issue {
  const yearLength = isLeapYear(issue.year) ? 366 : 365;
  return issue.No >= yearLength ? {year: issue.year + 1, No: 1} : {year: issue.year, No: issue.No + 1};
}

const isAdjacent = (prev: Issue, next: Issue) =>
  (next.year === prev.year && next.No === prev.No + 1) ||
  (next.year === prev.year + 1 && next.No === 1);

function parseNumberInfos(record: Record<string, unknown>): unknown[] | null {
  const raw = record.numberInfos ?? record.number_infos;
  if (Array.isArray(raw)) return raw;
  if (typeof raw !== 'string') return null;
  try {
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

function parseRichHistory(input: unknown): {draws: RichDraw[]; integrity: FusionIntegrity} {
  if (!Array.isArray(input)) throw new Error('历史接口应返回记录数组');
  const buckets = new Map<string, Array<RichDraw | null>>();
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
    const validKey = Number.isInteger(year) && year >= 2000 && Number.isInteger(No) && No >= 1;
    if (!validKey) {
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

    const specialNumber = numbers[6];
    const infos = parseNumberInfos(row);
    const specialInfo =
      infos && infos.length >= 7 && infos[6] && typeof infos[6] === 'object'
        ? (infos[6] as Record<string, unknown>)
        : null;

    let specialColor = standardColorForNumber(specialNumber)!;
    if (specialInfo && specialInfo.number === specialNumber && isBallColor(specialInfo.color)) {
      specialColor = specialInfo.color;
    }
    const specialZodiac =
      specialInfo && specialInfo.number === specialNumber && isZodiac(specialInfo.zodiac)
        ? specialInfo.zodiac
        : null;

    const specialWave = halfWaveLabelOf(specialNumber, specialColor);
    const specialWaveIdx = HALF_WAVE_CLASSES.findIndex(c => c.label === specialWave);
    const specialHeadIdx = halfHeadIndexOf(specialNumber);
    const specialHead = HALF_HEAD_CLASSES[specialHeadIdx].label;

    list.push({
      year,
      No,
      numbers,
      specialNumber,
      specialColor,
      specialZodiac,
      specialWaveIdx,
      specialWave,
      specialHeadIdx,
      specialHead,
      ballHalfHeadIdxs: numbers.map(halfHeadIndexOf),
    });
    buckets.set(key, list);
  }

  const valid: RichDraw[] = [];
  let duplicatePeriods = 0;
  for (const entries of buckets.values()) {
    if (entries.length !== 1) {
      duplicatePeriods += 1;
      continue;
    }
    if (entries[0]) valid.push(entries[0]);
  }
  valid.sort((a, b) => a.year - b.year || a.No - b.No);
  if (valid.length < 130) {
    throw new Error('至少需要 130 期连续历史数据才能完成 36 码多维融合回测');
  }

  const segments: RichDraw[][] = [];
  let currentSegment: RichDraw[] = [valid[0]];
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
  if (best.length < 130) {
    throw new Error('最长连续历史不足 130 期，请先补齐缺失期号');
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

const CORE_ANCHOR_KEYS = new Set<AnchorDetail['key']>(['L14', 'L100', 'A14Phase', 'Prev7Quad']);
const ZOD_DUAL_WINDOWS: ReadonlyArray<{L: number; S: number}> = [
  {L: 12, S: 4},
  {L: 24, S: 6},
  {L: 36, S: 9},
];
const slot12Of = (n: number) => (n - 1) % 12;
const band7Of = (n: number) => Math.floor((n - 1) / 7);

function zNormalize49(arr: Float64Array): Float64Array {
  let sum = 0;
  for (let x = 1; x <= 49; x++) sum += arr[x];
  const mean = sum / 49;
  let sq = 0;
  for (let x = 1; x <= 49; x++) {
    const d = arr[x] - mean;
    sq += d * d;
  }
  const sd = Math.sqrt(sq / 49) || 1;
  const out = new Float64Array(50);
  for (let x = 1; x <= 49; x++) out[x] = (arr[x] - mean) / sd;
  return out;
}

function unitNormalizeVec(vec: Float64Array): Float64Array {
  let sq = 0;
  for (let i = 0; i < vec.length; i++) sq += vec[i] * vec[i];
  const norm = Math.max(1e-12, Math.sqrt(sq));
  const out = new Float64Array(vec.length);
  for (let i = 0; i < vec.length; i++) out[i] = vec[i] / norm;
  return out;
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

function buildZodiacDualWindowVectors(
  draws: RichDraw[],
  L: number,
  S: number,
): Array<Float64Array | null> {
  const nDraws = draws.length;
  const out: Array<Float64Array | null> = new Array(nDraws + 1).fill(null);
  const specCnt = new Float64Array(12);
  const allCnt = new Float64Array(12);
  const recCnt = new Float64Array(12);

  for (let t = 0; t <= nDraws; t++) {
    if (t >= L) {
      const vec = new Float64Array(48);
      const miss = new Float64Array(12);
      for (let c = 0; c < 12; c++) {
        let gap = L;
        for (let k = 1; k <= L; k++) {
          if (slot12Of(draws[t - k].specialNumber) === c) {
            gap = k - 1;
            break;
          }
        }
        miss[c] = gap;
      }
      centeredUnitInto(specCnt, vec, 0);
      centeredUnitInto(allCnt, vec, 12);
      centeredUnitInto(recCnt, vec, 24);
      centeredUnitInto(miss, vec, 36);
      out[t] = unitNormalizeVec(vec);
    }
    if (t === nDraws) break;
    const d = draws[t];
    specCnt[slot12Of(d.specialNumber)] += 1;
    for (const num of d.numbers) allCnt[slot12Of(num)] += 1;
    recCnt[slot12Of(d.specialNumber)] += 1;
    if (t >= S) recCnt[slot12Of(draws[t - S].specialNumber)] -= 1;
    if (t >= L) {
      const old = draws[t - L];
      specCnt[slot12Of(old.specialNumber)] -= 1;
      for (const num of old.numbers) allCnt[slot12Of(num)] -= 1;
    }
  }
  return out;
}

function queryZodiacDualAt(
  zodMats: Array<Array<Float64Array | null>>,
  draws: RichDraw[],
  zodCounts: number[],
  t: number,
): Float64Array {
  const a6Borda = new Float64Array(12);
  const a3Mean = new Float64Array(12);
  let ok = 0;

  for (let w = 0; w < ZOD_DUAL_WINDOWS.length; w++) {
    const L = ZOD_DUAL_WINDOWS[w].L;
    const vecs = zodMats[w];
    const ctx = vecs[t];
    if (!ctx) continue;
    const maxIdx = t - L;
    if (maxIdx < L) continue;

    const cands: Array<{idx: number; sim: number}> = [];
    for (let i = L; i <= maxIdx; i++) {
      const vi = vecs[i];
      if (!vi) continue;
      let dot = 0;
      for (let j = 0; j < 48; j++) dot += vi[j] * ctx[j];
      cands.push({idx: i, sim: dot});
    }
    cands.sort((a, b) => b.sim - a.sim || b.idx - a.idx);

    const chosen: Array<{idx: number; sim: number}> = [];
    for (let p = 0; p < cands.length; p++) {
      const idx = cands[p].idx;
      let sep = true;
      for (let q = 0; q < chosen.length; q++) {
        if (Math.abs(chosen[q].idx - idx) < 3) {
          sep = false;
          break;
        }
      }
      if (sep) {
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
        hits[slot12Of(draws[chosen[i].idx].specialNumber)] += ws[i] * scale;
      }
      const norm = new Float64Array(12);
      for (let c = 0; c < 12; c++) {
        const pr = zodCounts[c] / 49;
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

  const a6 = new Float64Array(50);
  const a3 = new Float64Array(50);
  if (ok > 0) {
    for (let x = 1; x <= 49; x++) {
      const c = slot12Of(x);
      a6[x] = a6Borda[c] / ok;
      a3[x] = a3Mean[c] / ok;
    }
  }
  const z6 = zNormalize49(a6);
  const z3 = zNormalize49(a3);
  const out = new Float64Array(50);
  for (let x = 1; x <= 49; x++) out[x] = 0.55 * z6[x] + 0.45 * z3[x];
  return out;
}

const EWMA_LAYER_META: ReadonlyArray<{
  key: FusionLayerWeightItem['key'];
  label: string;
  baseWeight: number;
  gainScale: number;
}> = [
  {key: 'anchor', label: '7 洁锚', baseWeight: 1.0, gainScale: 1.0},
  {key: 'fnh7', label: '五不中 7 码', baseWeight: 1.0, gainScale: 1.0},
  {key: 'mirror', label: '冷镜像 2 码', baseWeight: 1.0, gainScale: 1.0},
  {key: 'goldTail', label: '断 3 期金尾', baseWeight: 1.0, gainScale: 1.0},
  {key: 'specHot15', label: '15期特码热球', baseWeight: 1.0, gainScale: 1.0},
  {key: 'specGap34', label: '前3/4期特 S34', baseWeight: 1.0, gainScale: 1.0},
  {key: 'specCold66', label: '66~95期冷区', baseWeight: 0.5, gainScale: 0.65},
  {key: 'zodiac', label: '3 肖高亮', baseWeight: 1.0, gainScale: 1.0},
  {key: 'wave', label: 'C6 半波', baseWeight: 1.0, gainScale: 1.0},
  {key: 'head', label: 'H1 半头', baseWeight: 1.0, gainScale: 1.0},
];

function computeEwmaWeights(edges: Float64Array): number[] {
  return EWMA_LAYER_META.map((meta, idx) => {
    const raw = meta.baseWeight + FUSION_EWMA_GAIN * meta.gainScale * edges[idx];
    return Math.max(meta.baseWeight * 0.4, Math.min(meta.baseWeight * 1.8, raw));
  });
}

function computeAnchorsAt(draws: RichDraw[], t: number): AnchorDetail[] {
  const out: AnchorDetail[] = [];
  if (t >= 14) {
    const xL14 = draws[t - 14].numbers[0];
    out.push({key: 'L14', label: '14期双锚点', formula: `2×${xL14}+15`, number: wrap49(2 * xL14 + 15)});
  }
  if (t >= 100) {
    const xL100 = draws[t - 100].numbers[6];
    out.push({key: 'L100', label: '100期双锚点', formula: `48×${xL100}`, number: wrap49(48 * xL100)});
  }
  if (t >= 14) {
    const xA14 = draws[t - 14].numbers[3];
    const qPrev = draws[t - 1].No;
    out.push({
      key: 'A14Phase',
      label: '14期+期号相位',
      formula: `-3×${xA14}+2×${qPrev}-19`,
      number: wrap49(-3 * xA14 + 2 * qPrev - 19),
    });
  }
  if (t >= 1) {
    const xP7 = draws[t - 1].numbers[6];
    out.push({
      key: 'Prev7Quad',
      label: '上期七码四倍',
      formula: `4×${xP7}-2`,
      number: wrap49(4 * xP7 - 2),
    });
  }
  if (t >= 63) {
    const xL63 = draws[t - 63].numbers[0];
    out.push({key: 'L63', label: '63期首位线性', formula: `3×${xL63}+38`, number: wrap49(3 * xL63 + 38)});
  }
  if (t >= 34) {
    const x22 = draws[t - 22].numbers[5];
    const y34 = draws[t - 34].numbers[5];
    out.push({
      key: 'DT2234',
      label: '22/34双时间',
      formula: `${x22}+2×${y34}+47`,
      number: wrap49(x22 + 2 * y34 + 47),
    });
  }
  if (t >= 105) {
    const a = draws[t - 67].numbers[2];
    const b = draws[t - 70].numbers[5];
    const c = draws[t - 105].numbers[1];
    const d = draws[t - 36].numbers[1];
    out.push({
      key: 'Xor4',
      label: '四锚点XOR',
      formula: `(7×${a}^6×${b}^5×${c}^6×${d})+17`,
      number: wrap49(((7 * a) ^ (6 * b) ^ (5 * c) ^ (6 * d)) + 17),
    });
  }
  return out;
}

function summarize(rows: FusionRow[], key: FusionModeKey | 'mid15'): FusionMetricSummary {
  const settled = rows.filter(r => r.actual !== null && r.windowComplete && r.hits[key] !== null);
  const count = settled.length;
  const hits = settled.filter(r => r.hits[key] === true).length;
  const hitRate = count > 0 ? hits / count : 0;
  return {
    count,
    hits,
    misses: count - hits,
    hitRate,
    edge: count > 0 ? hitRate - FUSION_RANDOM_BASELINE : 0,
    roi47: count > 0 ? (hitRate * 47) / FUSION_PICK_COUNT - 1 : 0,
    roi485: count > 0 ? (hitRate * 48.5) / FUSION_PICK_COUNT - 1 : 0,
  };
}

function summarizePure(rows: FusionRow[], mode: FusionModeKey): FusionPureMetricSummary {
  const hitKey = mode === 'full5' ? 'pureFull5' : 'pureStat4';
  const settled = rows.filter(r => r.actual !== null && r.windowComplete && r.hits[hitKey] !== null);
  const count = settled.length;
  let hits = 0;
  let totalBalls = 0;
  let minPickCount = Infinity;
  let maxPickCount = 0;
  for (const r of settled) {
    if (r.hits[hitKey] === true) hits += 1;
    const k = r.modes[mode].pureFinalPicks.length;
    totalBalls += k;
    if (k < minPickCount) minPickCount = k;
    if (k > maxPickCount) maxPickCount = k;
  }
  const hitRate = count > 0 ? hits / count : 0;
  const avgPickCount = count > 0 ? totalBalls / count : 0;
  const randomBaseline = avgPickCount / 49;
  const missStreak = summarizeMissStreaks(
    settled,
    r => r.hits[hitKey] === true,
    r => r.windowComplete && r.hits[hitKey] !== null,
  );
  const hitStreak = summarizeHitStreaks(
    settled,
    r => r.hits[hitKey] === true,
    r => r.windowComplete && r.hits[hitKey] !== null,
  );
  return {
    count,
    hits,
    misses: count - hits,
    hitRate,
    avgPickCount,
    minPickCount: count > 0 ? minPickCount : 0,
    maxPickCount: count > 0 ? maxPickCount : 0,
    randomBaseline,
    edge: count > 0 ? hitRate - randomBaseline : 0,
    roi47: totalBalls > 0 ? (hits * 47 - totalBalls) / totalBalls : 0,
    roi485: totalBalls > 0 ? (hits * 48.5 - totalBalls) / totalBalls : 0,
    longestMiss: missStreak.eligibleCount ? missStreak.longest : null,
    longestHit: hitStreak.eligibleCount ? hitStreak.longest : null,
  };
}

function computeStreakSummary(rows: FusionRow[], key: FusionModeKey): FusionStreakSummary {
  const settled = rows.filter(r => r.actual !== null);
  const eligible = (r: FusionRow) => r.windowComplete && r.hits[key] !== null;
  const isHit = (r: FusionRow) => r.hits[key] === true;
  const missAll = summarizeMissStreaks(settled, isHit, eligible);
  const missRec = summarizeMissStreaks(settled.slice(-20), isHit, eligible);
  const hitAll = summarizeHitStreaks(settled, isHit, eligible);
  const hitRec = summarizeHitStreaks(settled.slice(-20), isHit, eligible);
  const last = settled.at(-1);
  const lastEligible = Boolean(last && eligible(last));

  return {
    currentMiss: missAll.eligibleCount && lastEligible ? missAll.current : null,
    recentLongestMiss: missRec.eligibleCount ? missRec.longest : null,
    allLongestMiss: missAll.eligibleCount ? missAll.longest : null,
    currentHit: hitAll.eligibleCount && lastEligible ? hitAll.current : null,
    recentLongestHit: hitRec.eligibleCount ? hitRec.longest : null,
    allLongestHit: hitAll.eligibleCount ? hitAll.longest : null,
    missRuns: missAll.runs,
  };
}

function toColorDraw(d: RichDraw): ParsedColorParityDraw {
  return {
    year: d.year,
    No: d.No,
    numbers: d.numbers,
    specialNumber: d.specialNumber,
    specialColor: d.specialColor,
    specialParity: parityForNumber(d.specialNumber),
    specialClassIdx: d.specialWaveIdx,
    specialLabel: d.specialWave,
  };
}

function toHeadDraw(d: RichDraw): ParsedHalfHeadDraw {
  return {
    year: d.year,
    No: d.No,
    numbers: d.numbers,
    specialNumber: d.specialNumber,
    specialColor: d.specialColor,
    specialParity: parityForNumber(d.specialNumber),
    specialHead: Math.floor(d.specialNumber / 10) as ParsedHalfHeadDraw['specialHead'],
    specialClassIdx: d.specialHeadIdx,
    specialLabel: d.specialHead,
    ballHalfHeadIdxs: d.ballHalfHeadIdxs,
  };
}

export function buildFusionPick36(input: unknown): FusionPick36Result {
  const startedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();
  const {draws, integrity} = parseRichHistory(input);
  const latest = {year: draws[draws.length - 1].year, No: draws[draws.length - 1].No};
  const target = nextIssueAfter(latest);

  // Precompute cross-year A6/A3 zodiac predictions per year (including upcoming target)
  const crossDraws: CrossYearSlotDraw[] = draws.map(d => ({
    year: d.year,
    No: d.No,
    regularNumbers: d.numbers.slice(0, 6),
    specialNumber: d.specialNumber,
  }));
  const yearsPresent = [...new Set([...draws.map(d => d.year), target.year])].sort((a, b) => a - b);
  const crossMapByKey = new Map<string, {a6Mid: Zodiac; a3Mid: Zodiac}>();

  for (const yr of yearsPresent) {
    const yearDraws: VectorZodiacDraw[] = draws
      .filter(d => d.year === yr && d.specialZodiac !== null)
      .map(d => ({
        No: d.No,
        specialNumber: d.specialNumber,
        zodiac: d.specialZodiac!,
        regularNumbers: d.numbers.slice(0, 6),
      }));
    if (yearDraws.length === 0) continue;
    const targets = yearDraws.map(d => d.No);
    if (yr === target.year && !targets.includes(target.No)) targets.push(target.No);
    const entries = buildCrossYearVectorZodiacs(crossDraws, yearDraws, yr, targets);
    for (const [no, entry] of entries) {
      crossMapByKey.set(`${yr}-${no}`, {
        a6Mid: entry.a6.selected[1],
        a3Mid: entry.a3.selected[1],
      });
    }
  }

  // Precompute 2026 adaptive zodiac observation (for position 3 from 2026-151 onward)
  const adaptivePos3ByKey = new Map<string, Zodiac>();
  try {
    const adaptive = buildAdaptiveZodiacObservation(input);
    for (const row of adaptive.rows) {
      if (row.selected.length >= 3) {
        adaptivePos3ByKey.set(`${adaptive.year}-${row.targetNo}`, row.selected[2]);
      }
    }
  } catch {
    // Graceful fallback if input contains no 2026 zodiac metadata.
  }

  // Precompute strictly causal Five-No-Hit v2 Top-7 kill balls (active when history >= 292 draws)
  const fnh7ByKey = new Map<string, number[]>();
  try {
    const fnh = buildFiveNoHit(input);
    for (const row of fnh.rows) {
      fnh7ByKey.set(`${row.year}-${row.No}`, row.picks7);
    }
    fnh7ByKey.set(`${fnh.current.year}-${fnh.current.No}`, fnh.current.picks7);
  } catch {
    // Graceful fallback when history has fewer than 292 draws (e.g. short unit tests).
  }

  // Vector + mid15Deov + V3 Dual-Core (continuous vectors + attack/shield rolling state, strictly causal)
  const totalSteps = draws.length - 10;
  const DIM = 343;
  const flatVectors = new Float64Array((totalSteps + 1) * DIM);
  const specials = new Uint8Array(totalSteps);
  const similarities = new Float64Array(totalSteps);
  const featureTracker = createFeatureTracker();

  const ballWaveIdx = new Int32Array(50);
  const ballHeadIdx = new Int32Array(50);
  for (let n = 1; n <= 49; n++) {
    const lbl = halfWaveLabelOf(n, standardColorForNumber(n)!);
    ballWaveIdx[n] = HALF_WAVE_CLASSES.findIndex(c => c.label === lbl);
    ballHeadIdx[n] = halfHeadIndexOf(n);
  }
  const zodCounts = Array.from({length: 12}, (_, s) => {
    let cnt = 0;
    for (let n = 1; n <= 49; n++) if (slot12Of(n) === s) cnt += 1;
    return cnt;
  });
  const headCounts = HALF_HEAD_CLASSES.map(c => c.numbers.length);
  const waveCounts = HALF_WAVE_CLASSES.map(c => c.ballCount);
  const zodDualMats = ZOD_DUAL_WINDOWS.map(({L, S}) => buildZodiacDualWindowVectors(draws, L, S));

  const ballTot = new Int32Array(50);
  const freq100 = new Int32Array(50);
  const f3 = new Int32Array(50);
  const f15 = new Int32Array(50);
  const f20 = new Int32Array(50);
  const s15 = new Int32Array(50);
  const s20 = new Int32Array(50);
  const hhAll4 = new Int32Array(10);
  const hhAll5 = new Int32Array(10);
  const hhSpec30 = new Int32Array(10);
  const lastSpec = new Int32Array(50).fill(-1);
  const lastTail = new Int32Array(10).fill(-1);
  const lastBand7 = new Int32Array(7).fill(-1);
  // Strictly causal per-layer EWMA excess special-miss edge tracker (V4)
  const ewmaLayerEdge = new Float64Array(EWMA_LAYER_META.length);

  const pushRollingAux = (idx: number) => {
    const d = draws[idx];
    for (const n of d.numbers) {
      ballTot[n] += 1;
      freq100[n] += 1;
      f3[n] += 1;
      f15[n] += 1;
      f20[n] += 1;
      hhAll4[ballHeadIdx[n]] += 1;
      hhAll5[ballHeadIdx[n]] += 1;
      lastTail[n % 10] = idx;
      lastBand7[band7Of(n)] = idx;
    }
    const sp = d.specialNumber;
    lastSpec[sp] = idx;
    s15[sp] += 1;
    s20[sp] += 1;
    hhSpec30[ballHeadIdx[sp]] += 1;

    if (idx >= 3) for (const oldN of draws[idx - 3].numbers) f3[oldN] -= 1;
    if (idx >= 4) for (const oldN of draws[idx - 4].numbers) hhAll4[ballHeadIdx[oldN]] -= 1;
    if (idx >= 5) for (const oldN of draws[idx - 5].numbers) hhAll5[ballHeadIdx[oldN]] -= 1;
    if (idx >= 15) {
      for (const oldN of draws[idx - 15].numbers) f15[oldN] -= 1;
      s15[draws[idx - 15].specialNumber] -= 1;
    }
    if (idx >= 20) {
      for (const oldN of draws[idx - 20].numbers) f20[oldN] -= 1;
      s20[draws[idx - 20].specialNumber] -= 1;
    }
    if (idx >= 30) hhSpec30[ballHeadIdx[draws[idx - 30].specialNumber]] -= 1;
    if (idx >= 100) for (const oldN of draws[idx - 100].numbers) freq100[oldN] -= 1;
  };
  for (let t = 0; t < 10; t++) {
    featureTracker.push(draws[t]);
    pushRollingAux(t);
  }

  const colorDraws = draws.map(toColorDraw);
  const headDraws = draws.map(toHeadDraw);

  const computeRowAt = (
    t: number,
    stepIndex: number,
    includeBallDetails: boolean,
  ): {ctx: number[]; row: FusionRow; attackSets: Array<Set<number>>} => {
    const actualDraw = t < draws.length ? draws[t] : null;
    const issue = actualDraw ? {year: actualDraw.year, No: actualDraw.No} : target;
    const issueStr = `${issue.year}-${issue.No}`;

    const items = featureTracker.snapshot();
    const order = [...items].sort((a, b) => b.score - a.score || a.n - b.n).map(x => x.n);
    const recent40 = draws.slice(Math.max(0, t - 40), t);
    const ctx = numberContext(recent40, items, order);

    const maxDeov = stepIndex - DEOVERLAP_VECTOR_RULE.minLag;
    const deovEligible: number[] = [];
    for (let j = VECTOR_NEIGHBOR_WARMUP; j <= maxDeov; j++) {
      const offset = j * DIM;
      let dot = 0;
      for (let d = 0; d < DIM; d++) dot += flatVectors[offset + d] * ctx[d];
      similarities[j] = dot;
      deovEligible.push(j);
    }
    deovEligible.sort((a, b) => similarities[b] - similarities[a] || b - a);
    const deovScored = scoreNeighborsFromSimilarities(
      deovEligible,
      similarities,
      specials,
      DEOVERLAP_VECTOR_RULE.neighbors,
      DEOVERLAP_VECTOR_RULE.spacing,
      DEOVERLAP_VECTOR_RULE.temperature,
      true,
    );

    const warmupReady =
      stepIndex >= VECTOR_SWAP_WARMUP && t >= 105 && t >= HALF_HEAD_H1_CONFIG.warmupWindow;
    const mid15FullOrder = midFreqNoSpecRanking(
      recent40,
      items,
      deovScored.scores,
      stepIndex >= VECTOR_SWAP_WARMUP,
      MID15_DEOV_RULE.window,
      MID15_DEOV_RULE.specialPenalty,
    );
    const mid15Rank = new Int32Array(49);
    for (let i = 0; i < 49; i++) mid15Rank[mid15FullOrder[i] - 1] = i;

    // 1. 7 Clean Full-Range Anchors (all bijective/uniform mod 49; per-anchor collision counting)
    const anchors = computeAnchorsAt(draws, t);
    const anchorCountByBall = new Int32Array(50);
    const anchorSet = new Set<number>();
    const coreAnchorSet = new Set<number>();
    for (const a of anchors) {
      anchorCountByBall[a.number] += 1;
      anchorSet.add(a.number);
      if (CORE_ANCHOR_KEYS.has(a.key)) coreAnchorSet.add(a.number);
    }

    // 1b. Five-No-Hit v2 Extended 7 Balls (strictly causal Triple-Vector Fusion Top-7)
    const fnh7Numbers = [...(fnh7ByKey.get(issueStr) ?? [])].sort((a, b) => a - b);
    const fnh7Set = new Set(fnh7Numbers);

    // 1c. Top-2 Coldest 2-Draw Mirrors (50 - x, excluding previous draw)
    const d1 = draws[t - 1];
    const d2 = draws[t - 2];
    const prev1Set = new Set(d1.numbers);
    const union2 = [...new Set([...d1.numbers, ...d2.numbers])];
    const mirrorTop2 = [...new Set(union2.map(n => 50 - n))]
      .filter(n => !prev1Set.has(n))
      .sort((a, b) => ballTot[a] - ballTot[b] || freq100[a] - freq100[b] || a - b)
      .slice(0, 2)
      .sort((a, b) => a - b);
    const mirrorSet = new Set(mirrorTop2);

    // 1d. Gold Tail (exact 3-draw absent tail, upgraded to full +1 vote)
    const goldTails = Array.from({length: 10}, (_, tl) => tl).filter(
      tl => (lastTail[tl] < 0 ? 99 : t - 1 - lastTail[tl]) === 3,
    );
    const goldTailSet = new Set(goldTails);
    const goldTailNumbers = Array.from({length: 49}, (_, i) => i + 1).filter(n =>
      goldTailSet.has(n % 10),
    );
    const goldTailNumSet = new Set(goldTailNumbers);

    // 1e. V3 Special-Specific Attack Kills (all multi-year verified)
    //     - specHot15: special appeared >= 2 times in last 15 draws (+1 vote)
    //     - specGap34: special ball from t-3 and t-4 (+1 vote)
    //     - specCold66: special dormant 66..95 draws (+0.5 vote)
    const specHot15Numbers = Array.from({length: 49}, (_, i) => i + 1).filter(n => s15[n] >= 2);
    const specHot15Set = new Set(specHot15Numbers);
    const specGap34Numbers =
      t >= 4
        ? [...new Set([draws[t - 3].specialNumber, draws[t - 4].specialNumber])].sort((a, b) => a - b)
        : [];
    const specGap34Set = new Set(specGap34Numbers);
    const specCold66Numbers = Array.from({length: 49}, (_, i) => i + 1).filter(n => {
      const g = lastSpec[n] < 0 ? 999 : t - lastSpec[n];
      return g >= 66 && g <= 95;
    });
    const specCold66Set = new Set(specCold66Numbers);

    // 1f. V4 Four Protect Shields (-0.5 kill vote each, cross-year verified):
    //     - shieldTail2: tail absent exactly 2 draws (draw-3 rebound)
    //     - shieldBand7: 7-ball band absent >= 3 draws
    //     - shieldBig4: 4+ consecutive specials on same big(>=25)/small(<=24) side (momentum continuation)
    //     - shieldHead2: 2+ consecutive specials on same tens-head 0..4 (momentum continuation)
    const shieldTail2Tails = Array.from({length: 10}, (_, tl) => tl).filter(
      tl => (lastTail[tl] < 0 ? 99 : t - 1 - lastTail[tl]) === 2,
    );
    const shieldTail2TailSet = new Set(shieldTail2Tails);
    const shieldTail2Numbers = Array.from({length: 49}, (_, i) => i + 1).filter(n =>
      shieldTail2TailSet.has(n % 10),
    );
    const shieldTail2Set = new Set(shieldTail2Numbers);

    const shieldBand7Bands = Array.from({length: 7}, (_, b) => b).filter(
      b => (lastBand7[b] < 0 ? 99 : t - 1 - lastBand7[b]) >= 3,
    );
    const shieldBand7BandSet = new Set(shieldBand7Bands);
    const shieldBand7Numbers = Array.from({length: 49}, (_, i) => i + 1).filter(n =>
      shieldBand7BandSet.has(band7Of(n)),
    );
    const shieldBand7Set = new Set(shieldBand7Numbers);

    const s1 = d1.specialNumber;
    const s2 = d2.specialNumber;
    const isBig1 = s1 >= 25;
    const shieldBig4Triggered =
      t >= 4 &&
      (s2 >= 25) === isBig1 &&
      (draws[t - 3].specialNumber >= 25) === isBig1 &&
      (draws[t - 4].specialNumber >= 25) === isBig1;
    const shieldBig4Side: 'big' | 'small' | null = shieldBig4Triggered
      ? isBig1
        ? 'big'
        : 'small'
      : null;
    const shieldBig4Numbers = shieldBig4Triggered
      ? Array.from({length: 49}, (_, i) => i + 1).filter(n => (n >= 25) === isBig1)
      : [];
    const shieldBig4Set = new Set(shieldBig4Numbers);

    const head1 = Math.floor(s1 / 10);
    const shieldHead2Triggered = Math.floor(s2 / 10) === head1;
    const shieldHead2Head: number | null = shieldHead2Triggered ? head1 : null;
    const shieldHead2Numbers = shieldHead2Triggered
      ? Array.from({length: 49}, (_, i) => i + 1).filter(n => Math.floor(n / 10) === head1)
      : [];
    const shieldHead2Set = new Set(shieldHead2Numbers);

    // 2. Zodiacs (A6 mid + A3 mid + adaptive pos3)
    const crossEntry = crossMapByKey.get(issueStr);
    const adaptivePos3 = adaptivePos3ByKey.get(issueStr) ?? null;
    const zodiacs = [
      ...new Set(
        [crossEntry?.a6Mid ?? null, crossEntry?.a3Mid ?? null, adaptivePos3].filter(
          (z): z is Zodiac => z !== null,
        ),
      ),
    ];

    const prevDraw = t > 0 ? draws[t - 1] : null;
    const prevMapping =
      prevDraw && prevDraw.specialZodiac !== null
        ? zodiacMapping(prevDraw.specialNumber, prevDraw.specialZodiac)
        : null;
    const zodiacSet = new Set<number>();
    if (prevMapping !== null && zodiacs.length > 0) {
      const zLookup = new Set(zodiacs);
      for (let n = 1; n <= 49; n++) {
        if (zLookup.has(zodiacForNumber(prevMapping, n))) zodiacSet.add(n);
      }
    }

    // 3. C6 Half-Wave
    const c6Forecast = computeC6Forecast(colorDraws.slice(Math.max(0, t - 20), t), false).forecast;
    const waveNumbers = [...HALF_WAVE_CLASSES[c6Forecast.pickIdx].numbers];
    const waveSet = new Set(waveNumbers);

    // 4. H1 Half-Head
    const h1Forecast = computeH1Forecast(
      headDraws.slice(Math.max(0, t - HALF_HEAD_H1_CONFIG.warmupWindow), t),
    );
    const headNumbers = [...HALF_HEAD_CLASSES[h1Forecast.pickIdx].numbers];
    const headSet = new Set(headNumbers);

    // 5. V4 Causal EWMA Dynamic Attack/Shield Votes + Continuous Multi-Vector Resonance Core (72/28 Dual-Core)
    const layerDynW = computeEwmaWeights(ewmaLayerEdge);
    const tagsByBall: Record<number, FusionKillTag[]> = {};
    const full5Votes = new Float64Array(49); // dynamic net kill votes (higher = kill)
    const stat4Votes = new Float64Array(49);
    const keepVoteFull = new Float64Array(50); // higher = keep
    const keepVoteStat = new Float64Array(50);

    for (let n = 1; n <= 49; n++) {
      const tags: FusionKillTag[] = [];
      let atkFull = 0;
      let atkStat = 0;
      let shield = 0;

      if (anchorCountByBall[n] > 0) {
        tags.push('anchor');
        atkFull += layerDynW[0] * anchorCountByBall[n];
      }
      if (fnh7Set.has(n)) {
        tags.push('fnh7');
        atkFull += layerDynW[1];
      }
      if (mirrorSet.has(n)) {
        tags.push('mirror');
        atkFull += layerDynW[2];
        atkStat += layerDynW[2];
      }
      if (goldTailNumSet.has(n)) {
        tags.push('goldTail');
        atkFull += layerDynW[3];
        atkStat += layerDynW[3];
      }
      if (specHot15Set.has(n)) {
        tags.push('specHot15');
        atkFull += layerDynW[4];
        atkStat += layerDynW[4];
      }
      if (specGap34Set.has(n)) {
        tags.push('specGap34');
        atkFull += layerDynW[5];
        atkStat += layerDynW[5];
      }
      if (specCold66Set.has(n)) {
        tags.push('specCold66');
        atkFull += layerDynW[6];
        atkStat += layerDynW[6];
      }
      if (zodiacSet.has(n)) {
        tags.push('zodiac');
        atkFull += layerDynW[7];
        atkStat += layerDynW[7];
      }
      if (waveSet.has(n)) {
        tags.push('wave');
        atkFull += layerDynW[8];
        atkStat += layerDynW[8];
      }
      if (headSet.has(n)) {
        tags.push('head');
        atkFull += layerDynW[9];
        atkStat += layerDynW[9];
      }
      if (shieldTail2Set.has(n)) {
        tags.push('shieldTail2');
        shield += 0.5;
      }
      if (shieldBand7Set.has(n)) {
        tags.push('shieldBand7');
        shield += 0.5;
      }
      if (shieldBig4Set.has(n)) {
        tags.push('shieldBig4');
        shield += 0.5;
      }
      if (shieldHead2Set.has(n)) {
        tags.push('shieldHead2');
        shield += 0.5;
      }

      const netFull = atkFull - shield;
      const netStat = atkStat - shield;
      tagsByBall[n] = tags;
      full5Votes[n - 1] = netFull;
      stat4Votes[n - 1] = netStat;
      keepVoteFull[n] = -netFull;
      keepVoteStat[n] = -netStat;
    }

    // Continuous Multi-Vector Resonance Core (Mid15f3 + ZodDual A6/A3 + C6Wave + H1Cont)
    const len15 = Math.min(15, t);
    const len20 = Math.min(20, t);
    const m15 = (len15 * 7) / 49;
    const m20 = (len20 * 7) / 49;
    const scM15f3 = new Float64Array(50);
    const waveLogits = new Float64Array(50);
    const scH1Cont = new Float64Array(50);
    let maxWaveLogit = -Infinity;
    for (let x = 1; x <= 49; x++) {
      const d15 = Math.abs(f15[x] - m15) + 0.75 * s15[x];
      const d20 = Math.abs(f20[x] - m20) + 0.5 * s20[x];
      const burst = f3[x] >= 2 ? 0.5 : 0;
      scM15f3[x] = -(d15 + burst);
      const lg = -0.8 * (0.5 * d15 + 0.5 * d20 + burst);
      waveLogits[x] = lg;
      if (lg > maxWaveLogit) maxWaveLogit = lg;
      const hx = ballHeadIdx[x];
      const gPen = t >= 5 && hhAll5[hx] === 0 ? 1.5 : t >= 4 && hhAll4[hx] === 0 ? 0.9 : 0;
      scH1Cont[x] = -gPen - 0.5 * (hhSpec30[hx] / headCounts[hx]);
    }
    const wProb = new Float64Array(6);
    let wMass = 0;
    for (let x = 1; x <= 49; x++) {
      const wt = Math.exp(waveLogits[x] - maxWaveLogit);
      wMass += wt;
      wProb[ballWaveIdx[x]] += wt;
    }
    const scC6Wave = new Float64Array(50);
    for (let x = 1; x <= 49; x++) {
      const wi = ballWaveIdx[x];
      scC6Wave[x] = Math.log(wProb[wi] / wMass / (waveCounts[wi] / 49));
    }

    const zM15f3 = zNormalize49(scM15f3);
    const zC6Wave = zNormalize49(scC6Wave);
    const zH1Cont = zNormalize49(scH1Cont);
    const zZodDual = queryZodiacDualAt(zodDualMats, draws, zodCounts, t);
    const contRaw = new Float64Array(50);
    for (let x = 1; x <= 49; x++) {
      contRaw[x] = 0.32 * zM15f3[x] + 0.32 * zZodDual[x] + 0.18 * zC6Wave[x] + 0.18 * zH1Cont[x];
    }
    const zCont = zNormalize49(contRaw);
    const zKeepFull = zNormalize49(keepVoteFull);
    const zKeepStat = zNormalize49(keepVoteStat);

    const full5Dual = new Float64Array(50);
    const stat4Dual = new Float64Array(50);
    for (let x = 1; x <= 49; x++) {
      full5Dual[x] = 0.72 * zKeepFull[x] + 0.28 * zCont[x];
      stat4Dual[x] = 0.72 * zKeepStat[x] + 0.28 * zCont[x];
    }

    const full5Order = Array.from({length: 49}, (_, i) => i + 1).sort((a, b) => {
      const sd = full5Dual[b] - full5Dual[a];
      return Math.abs(sd) > 1e-12 ? sd : a - b;
    });
    const stat4Order = Array.from({length: 49}, (_, i) => i + 1).sort((a, b) => {
      const sd = stat4Dual[b] - stat4Dual[a];
      return Math.abs(sd) > 1e-12 ? sd : a - b;
    });

    const buildModePicks = (
      ordered: number[],
      votesArr: Float64Array,
      includeFormulaTags: boolean,
    ): FusionModePicks => {
      const filterTags = (tags: FusionKillTag[]) =>
        includeFormulaTags ? tags : tags.filter(tag => tag !== 'anchor' && tag !== 'fnh7');

      const picks = ordered.slice(0, FUSION_PICK_COUNT).sort((a, b) => a - b);
      // Excluded ordered strongest-kill first (reverse of tail)
      const excluded = ordered.slice(FUSION_PICK_COUNT).reverse();
      const excludedTags: Record<number, FusionKillTag[]> = {};
      for (const n of excluded) {
        excludedTags[n] = filterTags(tagsByBall[n]);
      }

      const activeKillSet = new Set<number>([
        ...(includeFormulaTags ? anchorSet : []),
        ...(includeFormulaTags ? fnh7Set : []),
        ...mirrorSet,
        ...goldTailNumSet,
        ...specHot15Set,
        ...specGap34Set,
        ...specCold66Set,
        ...zodiacSet,
        ...waveSet,
        ...headSet,
      ]);
      const allKillNumbers = [...activeKillSet].sort((a, b) => a - b);

      // Scheme A secondary filter: remove leftover core 4-anchor + head + cold mirror overlaps (highest ROI & OOS stability)
      const secondaryFilterSet = new Set<number>([
        ...(includeFormulaTags ? coreAnchorSet : []),
        ...headSet,
        ...mirrorSet,
      ]);
      const secondaryFilterNumbers = [...secondaryFilterSet].sort((a, b) => a - b);
      const filteredOutDuplicates = picks.filter(n => secondaryFilterSet.has(n));
      const filteredTags: Record<number, FusionKillTag[]> = {};
      for (const n of filteredOutDuplicates) {
        const tags: FusionKillTag[] = [];
        if (includeFormulaTags && coreAnchorSet.has(n)) tags.push('anchor');
        if (mirrorSet.has(n)) tags.push('mirror');
        if (headSet.has(n)) tags.push('head');
        filteredTags[n] = tags;
      }
      const pureFinalPicks = picks.filter(n => !secondaryFilterSet.has(n));

      const corePicks: number[] = [];
      const protectionPicks: number[] = [];
      const protectionTags: Record<number, FusionKillTag[]> = {};
      for (const n of pureFinalPicks) {
        if (votesArr[n - 1] <= 0) {
          corePicks.push(n);
        } else {
          protectionPicks.push(n);
          protectionTags[n] = filterTags(tagsByBall[n]);
        }
      }

      let multiKillCount = 0;
      for (let i = 0; i < 49; i++) {
        if (votesArr[i] >= 2) multiKillCount += 1;
      }
      const isStrongHeadGap = h1Forecast.triggerMode === 'strong-gap5';
      const weather: FusionWeatherLevel =
        isStrongHeadGap || multiKillCount >= 5
          ? 'tailwind'
          : multiKillCount <= 2
            ? 'scattered'
            : 'normal';

      return {
        picks,
        excluded,
        excludedTags,
        allKillNumbers,
        secondaryFilterNumbers,
        filteredOutDuplicates,
        filteredTags,
        pureFinalPicks,
        corePicks,
        protectionPicks,
        protectionTags,
        multiKillCount,
        weather,
      };
    };

    const full5Mode = buildModePicks(full5Order, full5Votes, true);
    const stat4Mode = buildModePicks(stat4Order, stat4Votes, false);
    const mid15Picks = mid15FullOrder.slice(0, FUSION_PICK_COUNT).sort((a, b) => a - b);

    const windowComplete = warmupReady;
    const special = actualDraw?.specialNumber ?? null;
    const hits: FusionRow['hits'] = {
      full5: special !== null && windowComplete ? full5Mode.picks.includes(special) : null,
      stat4: special !== null && windowComplete ? stat4Mode.picks.includes(special) : null,
      mid15: special !== null && windowComplete ? mid15Picks.includes(special) : null,
      pureFull5: special !== null && windowComplete ? full5Mode.pureFinalPicks.includes(special) : null,
      pureStat4: special !== null && windowComplete ? stat4Mode.pureFinalPicks.includes(special) : null,
    };

    let ballDetails: FusionBallDetail[] | undefined;
    if (includeBallDetails) {
      const full5RankMap = new Int32Array(49);
      const stat4RankMap = new Int32Array(49);
      full5Order.forEach((n, i) => {
        full5RankMap[n - 1] = i + 1;
      });
      stat4Order.forEach((n, i) => {
        stat4RankMap[n - 1] = i + 1;
      });
      const full5KeptSet = new Set(full5Mode.picks);
      const stat4KeptSet = new Set(stat4Mode.picks);
      ballDetails = full5Order.map(n => ({
        number: n,
        color: standardColorForNumber(n)!,
        zodiac: prevMapping !== null ? zodiacForNumber(prevMapping, n) : null,
        mid15Rank: mid15Rank[n - 1] + 1,
        full5Rank: full5RankMap[n - 1],
        stat4Rank: stat4RankMap[n - 1],
        full5Votes: full5Votes[n - 1],
        stat4Votes: stat4Votes[n - 1],
        full5Score: full5Dual[n],
        stat4Score: stat4Dual[n],
        tags: tagsByBall[n],
        keptFull5: full5KeptSet.has(n),
        keptStat4: stat4KeptSet.has(n),
      }));
    }

    const row: FusionRow = {
      year: issue.year,
      No: issue.No,
      actual: actualDraw
        ? {
            numbers: actualDraw.numbers,
            special: actualDraw.specialNumber,
            specialColor: actualDraw.specialColor,
            specialZodiac: actualDraw.specialZodiac,
            specialWave: actualDraw.specialWave,
            specialHead: actualDraw.specialHead,
          }
        : null,
      warmupReady,
      windowComplete,
      hasAdaptiveZodiac: adaptivePos3 !== null,
      signals: {
        anchors,
        anchorNumbers: [...anchorSet].sort((a, b) => a - b),
        coreAnchorNumbers: [...coreAnchorSet].sort((a, b) => a - b),
        fnh7Numbers,
        mirrorTop2,
        goldTails,
        goldTailNumbers,
        specHot15Numbers,
        specGap34Numbers,
        specCold66Numbers,
        shieldTail2Tails,
        shieldTail2Numbers,
        shieldBand7Bands,
        shieldBand7Numbers,
        shieldBig4Side,
        shieldBig4Numbers,
        shieldHead2Head,
        shieldHead2Numbers,
        zodiacSources: {
          a6Mid: crossEntry?.a6Mid ?? null,
          a3Mid: crossEntry?.a3Mid ?? null,
          adaptivePos3,
        },
        zodiacs,
        zodiacNumbers: [...zodiacSet].sort((a, b) => a - b),
        waveLabel: c6Forecast.pickLabel,
        waveNumbers,
        waveExcludeProb: c6Forecast.ranked[0].excludeProb,
        headLabel: h1Forecast.pickLabel,
        headNumbers,
        headTriggerMode: h1Forecast.triggerMode,
      },
      modes: {full5: full5Mode, stat4: stat4Mode},
      mid15Picks,
      hits,
      ballDetails,
    };

    const attackSets = [
      anchorSet,
      fnh7Set,
      mirrorSet,
      goldTailNumSet,
      specHot15Set,
      specGap34Set,
      specCold66Set,
      zodiacSet,
      waveSet,
      headSet,
    ];

    return {ctx, row, attackSets};
  };

  const rows: FusionRow[] = [];
  for (let t = 10; t < draws.length; t++) {
    const stepIndex = t - 10;
    const {ctx, row, attackSets} = computeRowAt(t, stepIndex, false);
    rows.push(row);
    // Update state strictly AFTER producing predictions for draw t
    if (row.windowComplete) {
      const sp = draws[t].specialNumber;
      for (let li = 0; li < attackSets.length; li++) {
        const sz = attackSets[li].size;
        if (sz > 0) {
          const missed = attackSets[li].has(sp) ? 0 : 1;
          const perBallEdge = (missed - (1 - sz / 49)) / Math.sqrt(sz);
          ewmaLayerEdge[li] =
            FUSION_EWMA_DECAY * ewmaLayerEdge[li] + (1 - FUSION_EWMA_DECAY) * perBallEdge;
        }
      }
    }
    flatVectors.set(ctx, stepIndex * DIM);
    specials[stepIndex] = draws[t].specialNumber;
    featureTracker.push(draws[t]);
    pushRollingAux(t);
  }

  const {row: current} = computeRowAt(draws.length, totalSteps, true);
  const currentLayerWeightsRaw = computeEwmaWeights(ewmaLayerEdge);
  const layerWeights: FusionLayerWeightItem[] = EWMA_LAYER_META.map((meta, idx) => ({
    key: meta.key,
    label: meta.label,
    baseWeight: meta.baseWeight,
    dynamicWeight: currentLayerWeightsRaw[idx],
    ewmaEdge: ewmaLayerEdge[idx],
  }));

  // Summaries & breakdowns
  const settledAll = rows.filter(r => r.actual !== null && r.windowComplete);
  const focusYearRows = settledAll.filter(r => r.year === FUSION_FOCUS_YEAR);
  const focusFullRows = focusYearRows.filter(r => r.No >= FUSION_FULL_START_NO);
  const oosRows = focusYearRows.filter(r => r.No >= FUSION_OOS_START_NO);
  const threeYearRows = settledAll.filter(r => r.year >= 2024);

  const summarizeAll = (sample: FusionRow[]): Record<FusionModeKey | 'mid15', FusionMetricSummary> => ({
    full5: summarize(sample, 'full5'),
    stat4: summarize(sample, 'stat4'),
    mid15: summarize(sample, 'mid15'),
  });

  const makeWindowRow = (key: string, label: string, sample: FusionRow[]): FusionWindowRow => ({
    key,
    label,
    full5: summarize(sample, 'full5'),
    stat4: summarize(sample, 'stat4'),
    mid15: summarize(sample, 'mid15'),
    full5LongestMiss: computeStreakSummary(sample, 'full5').allLongestMiss,
    stat4LongestMiss: computeStreakSummary(sample, 'stat4').allLongestMiss,
  });

  const windowRows: FusionWindowRow[] = [
    makeWindowRow('recent20', '最近 20 期', focusYearRows.slice(-20)),
    makeWindowRow('recent50', '最近 50 期', focusYearRows.slice(-50)),
    makeWindowRow('oos276', `${FUSION_FOCUS_YEAR} 研究后样本外 (${FUSION_OOS_START_NO}期起)`, oosRows),
    makeWindowRow('full151', `${FUSION_FOCUS_YEAR} 完整融合段 (${FUSION_FULL_START_NO}期起)`, focusFullRows),
    makeWindowRow('yearAll', `${FUSION_FOCUS_YEAR} 全年`, focusYearRows),
  ];

  const availableYears = [...new Set(settledAll.map(r => r.year))].sort((a, b) => a - b);
  const yearRows: FusionYearRow[] = availableYears.map(yr => {
    const sub = settledAll.filter(r => r.year === yr);
    const mid15Streak = summarizeMissStreaks(
      sub,
      r => r.hits.mid15 === true,
      r => r.windowComplete && r.hits.mid15 !== null,
    );
    return {
      year: yr,
      full5: summarize(sub, 'full5'),
      stat4: summarize(sub, 'stat4'),
      mid15: summarize(sub, 'mid15'),
      full5LongestMiss: computeStreakSummary(sub, 'full5').allLongestMiss,
      stat4LongestMiss: computeStreakSummary(sub, 'stat4').allLongestMiss,
      mid15LongestMiss: mid15Streak.eligibleCount ? mid15Streak.longest : null,
    };
  });

  // Rolling 40-draw clean 7-anchor health monitor
  const anchorRecent = settledAll.slice(-FUSION_ANCHOR_HEALTH_WINDOW);
  const anchorKeys: Array<{key: AnchorDetail['key']; label: string}> = [
    {key: 'L14', label: '14期双锚点'},
    {key: 'L100', label: '100期双锚点'},
    {key: 'A14Phase', label: '14期+期号相位'},
    {key: 'Prev7Quad', label: '上期七码四倍'},
    {key: 'L63', label: '63期首位线性'},
    {key: 'DT2234', label: '22/34双时间'},
    {key: 'Xor4', label: '四锚点XOR'},
  ];
  let combinedSpecialMissCount = 0;
  for (const r of anchorRecent) {
    if (r.actual && !r.signals.anchorNumbers.includes(r.actual.special)) combinedSpecialMissCount += 1;
  }
  const anchorItems: AnchorHealthItem[] = anchorKeys.map(({key, label}) => {
    let count = 0;
    let specialMissCount = 0;
    let sevenMissCount = 0;
    for (const r of anchorRecent) {
      const found = r.signals.anchors.find(a => a.key === key);
      if (!found || !r.actual) continue;
      count += 1;
      if (found.number !== r.actual.special) specialMissCount += 1;
      if (!r.actual.numbers.includes(found.number)) sevenMissCount += 1;
    }
    const specialMissRate = count > 0 ? specialMissCount / count : 0;
    const sevenMissRate = count > 0 ? sevenMissCount / count : 0;
    const specialFailures = count - specialMissCount;
    return {
      key,
      label,
      count,
      specialMissCount,
      specialMissRate,
      sevenMissCount,
      sevenMissRate,
      status: specialFailures >= 2 || (count >= 20 && sevenMissRate < 0.83) ? 'watch' : 'healthy',
    };
  });

  const buildExecutionGuide = (mode: FusionModeKey): FusionExecutionGuide => {
    const hitKey = mode === 'full5' ? 'pureFull5' : 'pureStat4';
    const recent20Rows = settledAll.slice(-20);
    let recent20Hits = 0;
    let recent20TotalBalls = 0;
    for (const r of recent20Rows) {
      if (r.hits[hitKey] === true) recent20Hits += 1;
      recent20TotalBalls += r.modes[mode].pureFinalPicks.length;
    }
    const recent20Count = recent20Rows.length;
    const modePicks = current.modes[mode];
    return {
      weather: modePicks.weather,
      multiKillCount: modePicks.multiKillCount,
      isStrongHeadGap: current.signals.headTriggerMode === 'strong-gap5',
      recent20Count,
      recent20Hits,
      recent20TotalBalls,
      recent20HitRate: recent20Count > 0 ? recent20Hits / recent20Count : 0,
      recent20Pnl47: recent20Hits * 47 - recent20TotalBalls,
      recent20Pnl485: recent20Hits * 48.5 - recent20TotalBalls,
      isOverheated: recent20Count >= 20 && recent20Hits >= 18,
    };
  };

  const canRecordForward =
    current.windowComplete &&
    integrity.missingPeriods === 0 &&
    integrity.duplicatePeriods === 0 &&
    integrity.droppedAfterGap === 0 &&
    integrity.rejected === 0;

  const endedAt = typeof performance !== 'undefined' ? performance.now() : Date.now();

  return {
    version: FUSION_PICK36_VERSION,
    pickCount: FUSION_PICK_COUNT,
    excludeCount: FUSION_EXCLUDE_COUNT,
    randomBaseline: FUSION_RANDOM_BASELINE,
    focusYear: FUSION_FOCUS_YEAR,
    latest,
    target,
    historyDigest: labHistoryDigest(draws),
    computeMs: Math.max(1, Math.round(endedAt - startedAt)),
    integrity,
    canRecordForward,
    rows,
    current,
    focusFullSummary: summarizeAll(focusFullRows),
    focusYearSummary: summarizeAll(focusYearRows),
    oosSummary: summarizeAll(oosRows),
    threeYearSummary: summarizeAll(threeYearRows.length > 0 ? threeYearRows : settledAll),
    streaks: {
      full5: computeStreakSummary(focusYearRows, 'full5'),
      stat4: computeStreakSummary(focusYearRows, 'stat4'),
    },
    focusFullStreaks: {
      full5: computeStreakSummary(focusFullRows, 'full5'),
      stat4: computeStreakSummary(focusFullRows, 'stat4'),
    },
    windowRows,
    yearRows,
    pureSummary: {
      full5: {
        focusFull: summarizePure(focusFullRows, 'full5'),
        oos: summarizePure(oosRows, 'full5'),
        focusYear: summarizePure(focusYearRows, 'full5'),
        recent50: summarizePure(focusYearRows.slice(-50), 'full5'),
        recent20: summarizePure(focusYearRows.slice(-20), 'full5'),
        threeYear: summarizePure(threeYearRows.length > 0 ? threeYearRows : settledAll, 'full5'),
      },
      stat4: {
        focusFull: summarizePure(focusFullRows, 'stat4'),
        oos: summarizePure(oosRows, 'stat4'),
        focusYear: summarizePure(focusYearRows, 'stat4'),
        recent50: summarizePure(focusYearRows.slice(-50), 'stat4'),
        recent20: summarizePure(focusYearRows.slice(-20), 'stat4'),
        threeYear: summarizePure(threeYearRows.length > 0 ? threeYearRows : settledAll, 'stat4'),
      },
    },
    executionGuide: {
      full5: buildExecutionGuide('full5'),
      stat4: buildExecutionGuide('stat4'),
    },
    anchorHealth: {
      window: FUSION_ANCHOR_HEALTH_WINDOW,
      combinedCount: anchorRecent.length,
      combinedSpecialMissCount,
      combinedSpecialMissRate:
        anchorRecent.length > 0 ? combinedSpecialMissCount / anchorRecent.length : 0,
      items: anchorItems,
    },
    layerWeights,
  };
}
