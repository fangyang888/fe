import {summarizeMissStreaks} from './likely32Tracker';

export type BallColor = '红' | '蓝' | '绿';
export type BallParity = '单' | '双';
export type ColorParityModelKey = 'c6' | 'prior';

export const COLOR_PARITY_YEAR = 2026;
export const COLOR_PARITY_BACKTEST_START = 1;
export const COLOR_PARITY_ROLLING_WINDOWS = [15, 30, 50, 100] as const;

export const COLOR_PARITY_C6_CONFIG = {
  version: 'c6-mid15-20-antihot3-no9ball-v1',
  shortWindow: 15,
  shortSpecPenalty: 0.75,
  longWindow: 20,
  longSpecPenalty: 0.5,
  hotWindow: 3,
  hotThreshold: 2,
  hotPenalty: 0.6,
  temperature: 0.45,
  maxAllowedBalls: 8,
} as const;

export const HALF_WAVE_LABELS = ['红单', '红双', '绿单', '绿双', '蓝单', '蓝双'] as const;
export type HalfWaveLabel = (typeof HALF_WAVE_LABELS)[number];

const RED_NUMBERS = new Set([1, 2, 7, 8, 12, 13, 18, 19, 23, 24, 29, 30, 34, 35, 40, 45, 46]);
const BLUE_NUMBERS = new Set([3, 4, 9, 10, 14, 15, 20, 25, 26, 31, 36, 37, 41, 42, 47, 48]);
const GREEN_NUMBERS = new Set([5, 6, 11, 16, 17, 21, 22, 27, 28, 32, 33, 38, 39, 43, 44, 49]);

export function standardColorForNumber(n: number): BallColor | null {
  if (RED_NUMBERS.has(n)) return '红';
  if (BLUE_NUMBERS.has(n)) return '蓝';
  if (GREEN_NUMBERS.has(n)) return '绿';
  return null;
}

export function isBallColor(value: unknown): value is BallColor {
  return value === '红' || value === '蓝' || value === '绿';
}

export function parityForNumber(n: number): BallParity {
  return n % 2 === 1 ? '单' : '双';
}

export function halfWaveLabelOf(n: number, color: BallColor): HalfWaveLabel {
  return `${color}${parityForNumber(n)}` as HalfWaveLabel;
}

export type HalfWaveMeta = {
  label: HalfWaveLabel;
  color: BallColor;
  parity: BallParity;
  numbers: number[];
  ballCount: number;
  prior: number;
  theoreticalNotRate: number;
  forbiddenForC6: boolean;
};

const INDEX_BY_LABEL = new Map<HalfWaveLabel, number>(
  HALF_WAVE_LABELS.map((label, idx) => [label, idx]),
);

function buildHalfWaveMetas(): HalfWaveMeta[] {
  const buckets = new Map<HalfWaveLabel, number[]>(HALF_WAVE_LABELS.map(label => [label, []]));
  for (let n = 1; n <= 49; n++) {
    const color = standardColorForNumber(n)!;
    buckets.get(halfWaveLabelOf(n, color))!.push(n);
  }
  return HALF_WAVE_LABELS.map(label => {
    const numbers = buckets.get(label)!;
    const color = label[0] as BallColor;
    const parity = label[1] as BallParity;
    const ballCount = numbers.length;
    return {
      label,
      color,
      parity,
      numbers,
      ballCount,
      prior: ballCount / 49,
      theoreticalNotRate: (49 - ballCount) / 49,
      forbiddenForC6: ballCount > COLOR_PARITY_C6_CONFIG.maxAllowedBalls,
    };
  });
}

export const HALF_WAVE_CLASSES = buildHalfWaveMetas();
export const HALF_WAVE_THEORETICAL_MAX_NOT_RATE = 42 / 49;
export const HALF_WAVE_MARGINAL_DF = 5;
export const HALF_WAVE_MARGINAL_CRIT05 = 11.07;
export const HALF_WAVE_MARKOV_DF = 25;
export const HALF_WAVE_MARKOV_CRIT05 = 37.65;

const BALL_CLASS_INDEX = Array.from({length: 49}, (_, i) => {
  const n = i + 1;
  return INDEX_BY_LABEL.get(halfWaveLabelOf(n, standardColorForNumber(n)!))!;
});

export const COLOR_PARITY_MODELS: Record<ColorParityModelKey, {
  key: ColorParityModelKey;
  label: string;
  shortLabel: string;
  summary: string;
}> = {
  c6: {
    key: 'c6',
    label: 'C6 · 49码中频聚合（禁杀9码）',
    shortLabel: 'C6 方案',
    summary: '先对 01～49 每个号码计算近 15/20 期双窗中频偏离、特码防重与近 3 期极热惩戒，聚合到 6 类半波，仅在 7～8 码半波（绿双/红单/蓝单/蓝双）中排除开出概率最低项，强禁杀 9 码红双与绿单。',
  },
  prior: {
    key: 'prior',
    label: '静态绿双基准（7码最小号池）',
    shortLabel: '静态绿双',
    summary: '无参数理论基准：固定排除号码数最少的「绿双」（7 码：06 / 16 / 22 / 28 / 32 / 38 / 44），均匀随机下理论不开率 42/49 = 85.71%。',
  },
};

export const MODEL_KEYS: ColorParityModelKey[] = ['c6', 'prior'];

export type ParsedColorParityDraw = {
  year: number;
  No: number;
  numbers: number[];
  specialNumber: number;
  specialColor: BallColor;
  specialParity: BallParity;
  specialClassIdx: number;
  specialLabel: HalfWaveLabel;
};

export type DataIntegrity = {
  rejected: number;
  duplicatePeriods: number;
  missingOrInvalidPeriods: number;
  missingYearPeriods: number[];
};

export type BallC6Detail = {
  number: number;
  color: BallColor;
  label: HalfWaveLabel;
  freq15: number;
  spec15: number;
  freq20: number;
  spec20: number;
  freq3: number;
  distance: number;
  openProb: number;
};

export type ClassScoreItem = {
  classIdx: number;
  label: HalfWaveLabel;
  color: BallColor;
  parity: BallParity;
  ballCount: number;
  openProb: number;
  excludeProb: number;
  theoreticalNotRate: number;
  eligible: boolean;
};

export type ModelForecast = {
  pickIdx: number;
  pickLabel: HalfWaveLabel;
  runnerUpIdx: number;
  runnerUpLabel: HalfWaveLabel;
  probs: number[];
  ranked: ClassScoreItem[];
};

export type ColorParityRow = {
  year: number;
  targetNo: number;
  actual: ParsedColorParityDraw | null;
  windowComplete: boolean;
  forecasts: Record<ColorParityModelKey, ModelForecast>;
  results: Record<ColorParityModelKey, boolean | null>;
  agreed: boolean;
  ballDetails?: BallC6Detail[];
};

export type ModelBacktestSummary = {
  count: number;
  successCount: number;
  failureCount: number;
  successRate: number;
};

export type ModelStreakSummary = {
  current: number | null;
  recentLongest: number | null;
  allLongest: number | null;
};

export type YearBreakdownRow = {
  year: number;
  c6: ModelBacktestSummary;
  prior: ModelBacktestSummary;
  diffWins: number;
  c6LongestMiss: number | null;
  priorLongestMiss: number | null;
};

export type WindowComparisonRow = {
  label: string;
  c6: ModelBacktestSummary;
  prior: ModelBacktestSummary;
  diffWins: number;
  c6LongestMiss: number | null;
};

export type ClassDiagnostic = HalfWaveMeta & {
  actualCount: number;
  expectedCount: number;
  actualNotRate: number;
  currentOmission: number;
  maxOmission: number;
};

export type StatisticalDiagnostics = {
  sampleCount: number;
  marginalChi2: number;
  marginalDf: number;
  marginalCritical05: number;
  marginalSignificant: boolean;
  markovChi2: number;
  markovDf: number;
  markovCritical05: number;
  markovSignificant: boolean;
  theoreticalMaxNotRate: number;
  classes: ClassDiagnostic[];
};

export type ColorParityObservation = {
  year: number;
  validCount: number;
  crossYearCount: number;
  latestNo: number | null;
  integrity: DataIntegrity;
  rows: ColorParityRow[];
  current: ColorParityRow | null;
  totals: Record<ColorParityModelKey, ModelBacktestSummary>;
  allHistoryTotals: Record<ColorParityModelKey, ModelBacktestSummary>;
  streaks: Record<ColorParityModelKey, ModelStreakSummary>;
  allHistoryStreaks: Record<ColorParityModelKey, ModelStreakSummary>;
  switchedStats: {
    count: number;
    c6Wins: number;
    priorWins: number;
    c6Rate: number;
  };
  yearBreakdowns: YearBreakdownRow[];
  windowComparisons: WindowComparisonRow[];
  ranges: Array<{
    label: string;
    min: number;
    max: number;
    stats: Record<ColorParityModelKey, ModelBacktestSummary>;
  }>;
  windows: Array<{
    window: number;
    stats: Record<ColorParityModelKey, ModelBacktestSummary>;
  }>;
  diagnostics: StatisticalDiagnostics;
};

const isAdjacentIssue = (prev: {year: number; No: number}, next: {year: number; No: number}) =>
  (next.year === prev.year && next.No === prev.No + 1) || (next.year === prev.year + 1 && next.No === 1);

function parseRawNumberInfos(record: Record<string, unknown>): unknown[] | null {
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

function classIndexOf(n: number, color: BallColor): number {
  return INDEX_BY_LABEL.get(halfWaveLabelOf(n, color))!;
}

function parseHistory(input: unknown) {
  if (!Array.isArray(input)) throw new Error('历史接口返回格式错误，应为记录数组');
  const buckets = new Map<string, Array<ParsedColorParityDraw | null>>();
  let rejected = 0;
  let latestNo: number | null = null;

  for (const item of input) {
    if (!item || typeof item !== 'object') {
      rejected += 1;
      continue;
    }
    const record = item as Record<string, unknown>;
    const year = record.year;
    const No = record.No;
    if (
      typeof year !== 'number' ||
      !Number.isSafeInteger(year) ||
      year < 2000 ||
      year > COLOR_PARITY_YEAR ||
      typeof No !== 'number' ||
      !Number.isSafeInteger(No) ||
      No < 1
    ) {
      rejected += 1;
      continue;
    }

    if (year === COLOR_PARITY_YEAR) {
      latestNo = Math.max(latestNo ?? 0, No);
    }

    const key = `${year}-${No}`;
    const entries = buckets.get(key) ?? [];
    const seen = new Set<number>();
    const numbers: number[] = [];
    let validNumbers = true;
    for (let pos = 1; pos <= 7; pos++) {
      const num = record[`n${pos}`];
      if (typeof num !== 'number' || !Number.isInteger(num) || num < 1 || num > 49 || seen.has(num)) {
        validNumbers = false;
        break;
      }
      seen.add(num);
      numbers.push(num);
    }

    if (!validNumbers) {
      rejected += 1;
      entries.push(null);
      buckets.set(key, entries);
      continue;
    }

    const specialNumber = numbers[6];
    const infos = parseRawNumberInfos(record);
    const specialInfo = infos && infos.length >= 7 && infos[6] && typeof infos[6] === 'object'
      ? infos[6] as Record<string, unknown>
      : null;

    let specialColor = standardColorForNumber(specialNumber)!;
    if (specialInfo) {
      if (specialInfo.number !== specialNumber || !isBallColor(specialInfo.color)) {
        rejected += 1;
        entries.push(null);
        buckets.set(key, entries);
        continue;
      }
      specialColor = specialInfo.color;
    }

    const specialClassIdx = classIndexOf(specialNumber, specialColor);
    entries.push({
      year,
      No,
      numbers,
      specialNumber,
      specialColor,
      specialParity: parityForNumber(specialNumber),
      specialClassIdx,
      specialLabel: HALF_WAVE_LABELS[specialClassIdx],
    });
    buckets.set(key, entries);
  }

  const allDraws: ParsedColorParityDraw[] = [];
  let duplicatePeriods = 0;
  for (const entries of buckets.values()) {
    if (entries.length !== 1) {
      duplicatePeriods += 1;
      continue;
    }
    if (entries[0]) allDraws.push(entries[0]);
  }
  allDraws.sort((a, b) => a.year - b.year || a.No - b.No);

  const yearDraws = allDraws.filter(draw => draw.year === COLOR_PARITY_YEAR);
  const yearSet = new Set(yearDraws.map(draw => draw.No));
  const missingYearPeriods: number[] = [];
  if (latestNo !== null) {
    for (let no = 1; no <= latestNo; no++) {
      if (!yearSet.has(no)) missingYearPeriods.push(no);
    }
  }

  return {
    allDraws,
    yearDraws,
    latestNo,
    integrity: {
      rejected,
      duplicatePeriods,
      missingOrInvalidPeriods: missingYearPeriods.length,
      missingYearPeriods,
    },
  };
}

function normalizeProbs(values: number[]): number[] {
  const sum = values.reduce((acc, v) => acc + v, 0);
  if (sum <= 0) return values.map(() => 1 / values.length);
  return values.map(v => v / sum);
}

function forecastFromProbs(probs: number[], restrictToMaxBalls: number | null): ModelForecast {
  const normalized = normalizeProbs(probs);
  const ranked: ClassScoreItem[] = HALF_WAVE_CLASSES.map((meta, classIdx) => ({
    classIdx,
    label: meta.label,
    color: meta.color,
    parity: meta.parity,
    ballCount: meta.ballCount,
    openProb: normalized[classIdx],
    excludeProb: 1 - normalized[classIdx],
    theoreticalNotRate: meta.theoreticalNotRate,
    eligible: restrictToMaxBalls === null || meta.ballCount <= restrictToMaxBalls,
  }));

  ranked.sort((a, b) => {
    if (a.eligible !== b.eligible) return a.eligible ? -1 : 1;
    const probDiff = a.openProb - b.openProb;
    if (Math.abs(probDiff) > 1e-12) return probDiff;
    return a.ballCount - b.ballCount || a.classIdx - b.classIdx;
  });

  return {
    pickIdx: ranked[0].classIdx,
    pickLabel: ranked[0].label,
    runnerUpIdx: ranked[1].classIdx,
    runnerUpLabel: ranked[1].label,
    probs: normalized,
    ranked,
  };
}

function isWindowContiguous(windowDraws: ParsedColorParityDraw[], target: {year: number; No: number}): boolean {
  if (windowDraws.length < COLOR_PARITY_C6_CONFIG.longWindow) return false;
  let next = target;
  for (let i = windowDraws.length - 1; i >= 0; i--) {
    if (!isAdjacentIssue(windowDraws[i], next)) return false;
    next = windowDraws[i];
  }
  return true;
}

export function computeC6Forecast(
  recentDraws: ParsedColorParityDraw[],
  includeBallDetails = false,
): {forecast: ModelForecast; ballDetails?: BallC6Detail[]} {
  const {shortWindow, shortSpecPenalty, longWindow, longSpecPenalty, hotWindow, hotThreshold, hotPenalty, temperature, maxAllowedBalls} =
    COLOR_PARITY_C6_CONFIG;

  const slice = recentDraws.slice(-longWindow);
  if (slice.length === 0) {
    return {forecast: forecastFromProbs(HALF_WAVE_CLASSES.map(c => c.prior), maxAllowedBalls)};
  }

  const len20 = slice.length;
  const len15 = Math.min(shortWindow, len20);
  const start15 = len20 - len15;
  const start3 = Math.max(0, len20 - hotWindow);

  const f15 = new Int32Array(49);
  const s15 = new Int32Array(49);
  const f20 = new Int32Array(49);
  const s20 = new Int32Array(49);
  const f3 = new Int32Array(49);

  for (let i = 0; i < len20; i++) {
    const draw = slice[i];
    const in15 = i >= start15;
    const in3 = i >= start3;
    for (let k = 0; k < 7; k++) {
      const idx = draw.numbers[k] - 1;
      f20[idx]++;
      if (in15) f15[idx]++;
      if (in3) f3[idx]++;
    }
    const spIdx = draw.specialNumber - 1;
    s20[spIdx]++;
    if (in15) s15[spIdx]++;
  }

  const mean15 = (len15 * 7) / 49;
  const mean20 = (len20 * 7) / 49;
  const distances = new Float64Array(49);
  const logits = new Float64Array(49);
  let maxLogit = -Infinity;

  for (let i = 0; i < 49; i++) {
    const dist =
      0.5 * (Math.abs(f15[i] - mean15) + shortSpecPenalty * s15[i]) +
      0.5 * (Math.abs(f20[i] - mean20) + longSpecPenalty * s20[i]) +
      (f3[i] >= hotThreshold ? hotPenalty : 0);
    distances[i] = dist;
    const logit = -temperature * dist;
    logits[i] = logit;
    if (logit > maxLogit) maxLogit = logit;
  }

  const ballProbs = new Float64Array(49);
  let mass = 0;
  for (let i = 0; i < 49; i++) {
    const weight = Math.exp(logits[i] - maxLogit);
    ballProbs[i] = weight;
    mass += weight;
  }

  const classProbs = Array<number>(HALF_WAVE_CLASSES.length).fill(0);
  for (let i = 0; i < 49; i++) {
    ballProbs[i] /= mass;
    classProbs[BALL_CLASS_INDEX[i]] += ballProbs[i];
  }

  const forecast = forecastFromProbs(classProbs, maxAllowedBalls);
  if (!includeBallDetails) return {forecast};

  const ballDetails: BallC6Detail[] = Array.from({length: 49}, (_, i) => {
    const number = i + 1;
    const color = standardColorForNumber(number)!;
    return {
      number,
      color,
      label: halfWaveLabelOf(number, color),
      freq15: f15[i],
      spec15: s15[i],
      freq20: f20[i],
      spec20: s20[i],
      freq3: f3[i],
      distance: distances[i],
      openProb: ballProbs[i],
    };
  });

  return {forecast, ballDetails};
}

function summarizeModel(rows: ColorParityRow[], model: ColorParityModelKey): ModelBacktestSummary {
  const settled = rows.filter(row => row.actual !== null && row.results[model] !== null);
  const successCount = settled.filter(row => row.results[model] === true).length;
  return {
    count: settled.length,
    successCount,
    failureCount: settled.length - successCount,
    successRate: settled.length > 0 ? successCount / settled.length : 0,
  };
}

function summarizeAllModels(rows: ColorParityRow[]): Record<ColorParityModelKey, ModelBacktestSummary> {
  return {
    c6: summarizeModel(rows, 'c6'),
    prior: summarizeModel(rows, 'prior'),
  };
}

function computeStreaks(rows: ColorParityRow[]): Record<ColorParityModelKey, ModelStreakSummary> {
  const settled = rows.filter(row => row.actual !== null);
  const streakRows = settled.map(row => ({...row, No: row.targetNo}));
  return Object.fromEntries(
    MODEL_KEYS.map(model => {
      const all = summarizeMissStreaks(
        streakRows,
        row => row.results[model] === true,
        row => row.results[model] !== null,
      );
      const recent = summarizeMissStreaks(
        streakRows.slice(-20),
        row => row.results[model] === true,
        row => row.results[model] !== null,
      );
      return [
        model,
        {
          current: all.eligibleCount && streakRows.at(-1)?.results[model] !== null ? all.current : null,
          recentLongest: recent.eligibleCount ? recent.longest : null,
          allLongest: all.eligibleCount ? all.longest : null,
        },
      ];
    }),
  ) as Record<ColorParityModelKey, ModelStreakSummary>;
}

function computeDiagnostics(
  draws: ParsedColorParityDraw[],
  byNo: Map<number, ParsedColorParityDraw>,
): StatisticalDiagnostics {
  const classCount = HALF_WAVE_CLASSES.length;
  const sampleCount = draws.length;
  const counts = Array<number>(classCount).fill(0);
  const maxOmission = Array<number>(classCount).fill(0);
  const curOmission = Array<number>(classCount).fill(0);

  for (const draw of draws) {
    counts[draw.specialClassIdx] += 1;
    for (let c = 0; c < classCount; c++) {
      if (c === draw.specialClassIdx) {
        curOmission[c] = 0;
      } else {
        curOmission[c] += 1;
        if (curOmission[c] > maxOmission[c]) maxOmission[c] = curOmission[c];
      }
    }
  }

  let marginalChi2 = 0;
  const classDiagnostics: ClassDiagnostic[] = HALF_WAVE_CLASSES.map((cls, idx) => {
    const expectedCount = sampleCount * cls.prior;
    if (expectedCount > 0) {
      marginalChi2 += (counts[idx] - expectedCount) ** 2 / expectedCount;
    }
    return {
      ...cls,
      actualCount: counts[idx],
      expectedCount,
      actualNotRate: sampleCount > 0 ? 1 - counts[idx] / sampleCount : cls.theoreticalNotRate,
      currentOmission: curOmission[idx],
      maxOmission: maxOmission[idx],
    };
  });

  const obs = Array.from({length: classCount}, () => Array<number>(classCount).fill(0));
  const rowSum = Array<number>(classCount).fill(0);
  const colSum = Array<number>(classCount).fill(0);
  let pairs = 0;
  for (const draw of draws) {
    const prev = byNo.get(draw.No - 1);
    if (!prev) continue;
    obs[prev.specialClassIdx][draw.specialClassIdx] += 1;
    rowSum[prev.specialClassIdx] += 1;
    colSum[draw.specialClassIdx] += 1;
    pairs += 1;
  }

  let markovChi2 = 0;
  if (pairs > 0) {
    for (let r = 0; r < classCount; r++) {
      for (let c = 0; c < classCount; c++) {
        const exp = (rowSum[r] * colSum[c]) / pairs;
        if (exp > 0) markovChi2 += (obs[r][c] - exp) ** 2 / exp;
      }
    }
  }

  return {
    sampleCount,
    marginalChi2,
    marginalDf: HALF_WAVE_MARGINAL_DF,
    marginalCritical05: HALF_WAVE_MARGINAL_CRIT05,
    marginalSignificant: sampleCount >= 30 && marginalChi2 > HALF_WAVE_MARGINAL_CRIT05,
    markovChi2,
    markovDf: HALF_WAVE_MARKOV_DF,
    markovCritical05: HALF_WAVE_MARKOV_CRIT05,
    markovSignificant: pairs >= 60 && markovChi2 > HALF_WAVE_MARKOV_CRIT05,
    theoreticalMaxNotRate: HALF_WAVE_THEORETICAL_MAX_NOT_RATE,
    classes: classDiagnostics,
  };
}

export function buildColorParityObservation(input: unknown): ColorParityObservation {
  const history = parseHistory(input);
  const priors = HALF_WAVE_CLASSES.map(c => c.prior);
  const priorForecast = forecastFromProbs(priors, null);
  const {longWindow} = COLOR_PARITY_C6_CONFIG;

  const allHistoryRows: ColorParityRow[] = [];
  for (let idx = longWindow; idx < history.allDraws.length; idx++) {
    const actual = history.allDraws[idx];
    const windowDraws = history.allDraws.slice(idx - longWindow, idx);
    const windowComplete = isWindowContiguous(windowDraws, actual);
    const {forecast: c6Forecast} = computeC6Forecast(windowDraws, false);
    const forecasts: Record<ColorParityModelKey, ModelForecast> = {
      c6: c6Forecast,
      prior: priorForecast,
    };
    const results: Record<ColorParityModelKey, boolean | null> = {
      c6: windowComplete ? actual.specialClassIdx !== c6Forecast.pickIdx : null,
      prior: windowComplete ? actual.specialClassIdx !== priorForecast.pickIdx : null,
    };
    allHistoryRows.push({
      year: actual.year,
      targetNo: actual.No,
      actual,
      windowComplete,
      forecasts,
      results,
      agreed: c6Forecast.pickIdx === priorForecast.pickIdx,
    });
  }

  const yearRows = allHistoryRows.filter(row => row.year === COLOR_PARITY_YEAR);
  let current: ColorParityRow | null = null;
  if (history.latestNo !== null && history.allDraws.length >= longWindow) {
    const targetNo = history.latestNo + 1;
    const windowDraws = history.allDraws.slice(-longWindow);
    const windowComplete = isWindowContiguous(windowDraws, {year: COLOR_PARITY_YEAR, No: targetNo});
    const {forecast: c6Forecast, ballDetails} = computeC6Forecast(windowDraws, true);
    current = {
      year: COLOR_PARITY_YEAR,
      targetNo,
      actual: null,
      windowComplete,
      forecasts: {c6: c6Forecast, prior: priorForecast},
      results: {c6: null, prior: null},
      agreed: c6Forecast.pickIdx === priorForecast.pickIdx,
      ballDetails,
    };
  }

  const rows = current ? [...yearRows, current] : [...yearRows];
  const settledYearRows = yearRows.filter(row => row.actual !== null && row.results.c6 !== null);
  const settledAllRows = allHistoryRows.filter(row => row.actual !== null && row.results.c6 !== null);

  const switchedRows = settledYearRows.filter(row => !row.agreed);
  const switchedC6Wins = switchedRows.filter(row => row.results.c6 === true).length;
  const switchedPriorWins = switchedRows.filter(row => row.results.prior === true).length;

  const yearsPresent = [...new Set(settledAllRows.map(row => row.year))].sort((a, b) => a - b);
  const yearBreakdowns: YearBreakdownRow[] = yearsPresent.map(yr => {
    const sub = settledAllRows.filter(row => row.year === yr);
    const c6 = summarizeModel(sub, 'c6');
    const prior = summarizeModel(sub, 'prior');
    const st = computeStreaks(sub);
    return {
      year: yr,
      c6,
      prior,
      diffWins: c6.successCount - prior.successCount,
      c6LongestMiss: st.c6.allLongest,
      priorLongestMiss: st.prior.allLongest,
    };
  });

  const makeWindowComparison = (label: string, sample: ColorParityRow[]): WindowComparisonRow => {
    const c6 = summarizeModel(sample, 'c6');
    const prior = summarizeModel(sample, 'prior');
    const st = computeStreaks(sample);
    return {
      label,
      c6,
      prior,
      diffWins: c6.successCount - prior.successCount,
      c6LongestMiss: st.c6.allLongest,
    };
  };

  const windowComparisons: WindowComparisonRow[] = [
    ...COLOR_PARITY_ROLLING_WINDOWS.map(w => makeWindowComparison(`最近 ${w} 期`, settledYearRows.slice(-w))),
    makeWindowComparison(`${COLOR_PARITY_YEAR} 全段`, settledYearRows),
    ...(yearsPresent.length > 1
      ? [makeWindowComparison(`跨年全历史 (${yearsPresent[0]}～${yearsPresent[yearsPresent.length - 1]})`, settledAllRows)]
      : []),
  ];

  const rangeDefinitions = [
    {label: '初段 · 1～100期', min: 1, max: 100},
    {label: '中段 · 101～200期', min: 101, max: 200},
    {label: '近期 · 201期起', min: 201, max: Infinity},
  ];
  const ranges = rangeDefinitions.map(def => ({
    ...def,
    stats: summarizeAllModels(settledYearRows.filter(row => row.targetNo >= def.min && row.targetNo <= def.max)),
  }));
  const windows = COLOR_PARITY_ROLLING_WINDOWS.map(window => ({
    window,
    stats: summarizeAllModels(settledYearRows.slice(-window)),
  }));

  const yearByNo = new Map(history.yearDraws.map(draw => [draw.No, draw]));

  return {
    year: COLOR_PARITY_YEAR,
    validCount: history.yearDraws.length,
    crossYearCount: history.allDraws.length,
    latestNo: history.latestNo,
    integrity: history.integrity,
    rows,
    current,
    totals: summarizeAllModels(settledYearRows),
    allHistoryTotals: summarizeAllModels(settledAllRows),
    streaks: computeStreaks(settledYearRows),
    allHistoryStreaks: computeStreaks(settledAllRows),
    switchedStats: {
      count: switchedRows.length,
      c6Wins: switchedC6Wins,
      priorWins: switchedPriorWins,
      c6Rate: switchedRows.length > 0 ? switchedC6Wins / switchedRows.length : 0,
    },
    yearBreakdowns,
    windowComparisons,
    ranges,
    windows,
    diagnostics: computeDiagnostics(history.yearDraws, yearByNo),
  };
}
