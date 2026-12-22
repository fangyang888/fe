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

export const FUSION_PICK36_VERSION = 'fusion36-mid15-anchor5-z3hi-c6-h1-v1';
export const FUSION_PICK_COUNT = 36;
export const FUSION_EXCLUDE_COUNT = 49 - FUSION_PICK_COUNT; // 13
export const FUSION_RANDOM_BASELINE = FUSION_PICK_COUNT / 49;
export const FUSION_FOCUS_YEAR = 2026;
export const FUSION_FULL_START_NO = 151;
export const FUSION_OOS_START_NO = 276;
export const FUSION_ANCHOR_HEALTH_WINDOW = 40;

export type FusionModeKey = 'full5' | 'stat4';
export type FusionKillTag = 'anchor' | 'zodiac' | 'wave' | 'head';
export type FusionWeatherLevel = 'tailwind' | 'normal' | 'scattered';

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
  key: 'L14' | 'L100' | 'A14Phase' | 'Q53' | 'Prev7Quad';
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
  full5Votes: number;
  stat4Votes: number;
  tags: FusionKillTag[];
  keptFull5: boolean;
  keptStat4: boolean;
};

export type FusionSignals = {
  anchors: AnchorDetail[];
  anchorNumbers: number[];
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

function computeAnchorsAt(draws: RichDraw[], t: number): AnchorDetail[] {
  if (t < 100) return [];
  const d14 = draws[t - 14];
  const d100 = draws[t - 100];
  const d53 = draws[t - 53];
  const d1 = draws[t - 1];

  const xL14 = d14.numbers[0];
  const xL100 = d100.numbers[6];
  const xA14 = d14.numbers[3];
  const qPrev = d1.No;
  const xQ53 = d53.numbers[1];
  const xP7 = d1.numbers[6];

  return [
    {key: 'L14', label: '14期双锚点', formula: `2×${xL14}+15`, number: wrap49(2 * xL14 + 15)},
    {key: 'L100', label: '100期双锚点', formula: `48×${xL100}`, number: wrap49(48 * xL100)},
    {
      key: 'A14Phase',
      label: '14期+期号相位',
      formula: `-3×${xA14}+2×${qPrev}-19`,
      number: wrap49(-3 * xA14 + 2 * qPrev - 19),
    },
    {
      key: 'Q53',
      label: '53期二次锚点',
      formula: `2×${xQ53}²+3×${xQ53}-7`,
      number: wrap49(2 * xQ53 * xQ53 + 3 * xQ53 - 7),
    },
    {
      key: 'Prev7Quad',
      label: '上期七码四倍',
      formula: `4×${xP7}-2`,
      number: wrap49(4 * xP7 - 2),
    },
  ];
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

  // Vector + mid15Deov streaming setup (strictly causal)
  const totalSteps = draws.length - 10;
  const DIM = 343;
  const flatVectors = new Float64Array((totalSteps + 1) * DIM);
  const specials = new Uint8Array(totalSteps);
  const similarities = new Float64Array(totalSteps);
  const featureTracker = createFeatureTracker();
  for (let t = 0; t < 10; t++) featureTracker.push(draws[t]);

  const colorDraws = draws.map(toColorDraw);
  const headDraws = draws.map(toHeadDraw);

  const computeRowAt = (t: number, stepIndex: number, includeBallDetails: boolean): {ctx: number[]; row: FusionRow} => {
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

    const warmupReady = stepIndex >= VECTOR_SWAP_WARMUP && t >= 100 && t >= HALF_HEAD_H1_CONFIG.warmupWindow;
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

    // 1. Anchors (5 formulas)
    const anchors = computeAnchorsAt(draws, t);
    const anchorSet = new Set(anchors.map(a => a.number));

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

    // Build per-ball tags & composite ordering
    const tagsByBall: Record<number, FusionKillTag[]> = {};
    const full5Votes = new Int32Array(49);
    const stat4Votes = new Int32Array(49);

    for (let n = 1; n <= 49; n++) {
      const tags: FusionKillTag[] = [];
      if (anchorSet.has(n)) tags.push('anchor');
      if (zodiacSet.has(n)) tags.push('zodiac');
      if (waveSet.has(n)) tags.push('wave');
      if (headSet.has(n)) tags.push('head');
      tagsByBall[n] = tags;
      full5Votes[n - 1] = tags.length;
      stat4Votes[n - 1] = tags.length - (anchorSet.has(n) ? 1 : 0);
    }

    const full5Order = Array.from({length: 49}, (_, i) => i + 1).sort(
      (a, b) => full5Votes[a - 1] - full5Votes[b - 1] || mid15Rank[a - 1] - mid15Rank[b - 1],
    );
    const stat4Order = Array.from({length: 49}, (_, i) => i + 1).sort(
      (a, b) => stat4Votes[a - 1] - stat4Votes[b - 1] || mid15Rank[a - 1] - mid15Rank[b - 1],
    );

    const buildModePicks = (
      ordered: number[],
      votesArr: Int32Array,
      includeAnchorTag: boolean,
    ): FusionModePicks => {
      const picks = ordered.slice(0, FUSION_PICK_COUNT).sort((a, b) => a - b);
      // Excluded ordered strongest-kill first (reverse of tail)
      const excluded = ordered.slice(FUSION_PICK_COUNT).reverse();
      const excludedTags: Record<number, FusionKillTag[]> = {};
      for (const n of excluded) {
        excludedTags[n] = includeAnchorTag
          ? tagsByBall[n]
          : tagsByBall[n].filter(tag => tag !== 'anchor');
      }

      const activeKillSet = new Set<number>([
        ...(includeAnchorTag ? anchorSet : []),
        ...zodiacSet,
        ...waveSet,
        ...headSet,
      ]);
      const allKillNumbers = [...activeKillSet].sort((a, b) => a - b);

      // Scheme A secondary filter: only remove leftover anchor + head overlaps (protect against zodiac/wave over-killing)
      const secondaryFilterSet = new Set<number>([
        ...(includeAnchorTag ? anchorSet : []),
        ...headSet,
      ]);
      const secondaryFilterNumbers = [...secondaryFilterSet].sort((a, b) => a - b);
      const filteredOutDuplicates = picks.filter(n => secondaryFilterSet.has(n));
      const filteredTags: Record<number, FusionKillTag[]> = {};
      for (const n of filteredOutDuplicates) {
        const tags: FusionKillTag[] = [];
        if (includeAnchorTag && anchorSet.has(n)) tags.push('anchor');
        if (headSet.has(n)) tags.push('head');
        filteredTags[n] = tags;
      }
      const pureFinalPicks = picks.filter(n => !secondaryFilterSet.has(n));

      const corePicks: number[] = [];
      const protectionPicks: number[] = [];
      const protectionTags: Record<number, FusionKillTag[]> = {};
      for (const n of pureFinalPicks) {
        if (votesArr[n - 1] === 0) {
          corePicks.push(n);
        } else {
          protectionPicks.push(n);
          protectionTags[n] = includeAnchorTag
            ? tagsByBall[n]
            : tagsByBall[n].filter(tag => tag !== 'anchor');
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

    return {ctx, row};
  };

  const rows: FusionRow[] = [];
  for (let t = 10; t < draws.length; t++) {
    const stepIndex = t - 10;
    const {ctx, row} = computeRowAt(t, stepIndex, false);
    rows.push(row);
    // Update state strictly AFTER producing predictions for draw t
    flatVectors.set(ctx, stepIndex * DIM);
    specials[stepIndex] = draws[t].specialNumber;
    featureTracker.push(draws[t]);
  }

  const {row: current} = computeRowAt(draws.length, totalSteps, true);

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

  // Rolling 40-draw anchor health monitor
  const anchorRecent = settledAll.slice(-FUSION_ANCHOR_HEALTH_WINDOW);
  const anchorKeys: Array<{key: AnchorDetail['key']; label: string}> = [
    {key: 'L14', label: '14期双锚点'},
    {key: 'L100', label: '100期双锚点'},
    {key: 'A14Phase', label: '14期+期号相位'},
    {key: 'Q53', label: '53期二次锚点'},
    {key: 'Prev7Quad', label: '上期七码四倍'},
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
  };
}
