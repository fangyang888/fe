import {standardColorForNumber, type BallColor, type BallParity} from './colorParityObservation';
import {summarizeMissStreaks} from './likely32Tracker';

export type HalfHeadModelKey = 'h1' | 'prior';
export type HalfHeadTriggerMode = 'strong-gap5' | 'gap4' | 'spec30-hot';

export const HALF_HEAD_YEAR = 2026;
export const HALF_HEAD_ROLLING_WINDOWS = [15, 30, 50, 100] as const;

export const HALF_HEAD_H1_CONFIG = {
  version: 'h1-gap4-fallback-spec30-v1',
  gapWindow: 4,
  strongGapWindow: 5,
  specHotWindow: 30,
  warmupWindow: 30,
} as const;

export const HALF_HEAD_LABELS = [
  '0头单',
  '0头双',
  '1头单',
  '1头双',
  '2头单',
  '2头双',
  '3头单',
  '3头双',
  '4头单',
  '4头双',
] as const;

export type HalfHeadLabel = (typeof HALF_HEAD_LABELS)[number];

export type HalfHeadMeta = {
  classIdx: number;
  label: HalfHeadLabel;
  head: number;
  parity: BallParity;
  numbers: number[];
  ballCount: number;
  prior: number;
  theoreticalNotRate: number;
};

export function halfHeadIndexOf(n: number): number {
  const head = Math.floor(n / 10);
  const parityOffset = n % 2 === 1 ? 0 : 1;
  return head * 2 + parityOffset;
}

export function halfHeadLabelOf(n: number): HalfHeadLabel {
  return HALF_HEAD_LABELS[halfHeadIndexOf(n)];
}

function buildHalfHeadMetas(): HalfHeadMeta[] {
  const buckets = Array.from({length: 10}, () => [] as number[]);
  for (let n = 1; n <= 49; n++) {
    buckets[halfHeadIndexOf(n)].push(n);
  }
  return HALF_HEAD_LABELS.map((label, classIdx) => {
    const numbers = buckets[classIdx];
    const head = Math.floor(classIdx / 2);
    const parity: BallParity = classIdx % 2 === 0 ? '单' : '双';
    const ballCount = numbers.length;
    return {
      classIdx,
      label,
      head,
      parity,
      numbers,
      ballCount,
      prior: ballCount / 49,
      theoreticalNotRate: (49 - ballCount) / 49,
    };
  });
}

export const HALF_HEAD_CLASSES = buildHalfHeadMetas();
export const HALF_HEAD_PRIOR_IDX = 1; // 0头双 (02/04/06/08, 4码最小号池)
export const HALF_HEAD_THEORETICAL_MAX_NOT_RATE = 45 / 49;

export const HALF_HEAD_MODELS: Record<
  HalfHeadModelKey,
  {
    key: HalfHeadModelKey;
    label: string;
    shortLabel: string;
    summary: string;
  }
> = {
  h1: {
    key: 'h1',
    label: 'H1 · 近4期7码断档优先 → 回退近30期特热',
    shortLabel: 'H1 方案',
    summary:
      '优先排除近 4 期全部 7 码（28 球）出现 0 次的全断档半头（近 5 期 0 次标为强断档）；无断档时自动回退排除近 30 期第 7 码单球频次最高的过热半头（同频优先 4 码 0 头双）。',
  },
  prior: {
    key: 'prior',
    label: '静态 0头双基准（4码最小号池）',
    shortLabel: '静态0头双',
    summary:
      '无参数理论基准：固定排除号码最少的「0头双」（4 码：02 / 04 / 06 / 08），均匀随机下理论不开率 45/49 = 91.84%。',
  },
};

export const HALF_HEAD_MODEL_KEYS: HalfHeadModelKey[] = ['h1', 'prior'];

export type ParsedHalfHeadDraw = {
  year: number;
  No: number;
  numbers: number[];
  ballHalfHeadIdxs: number[];
  specialNumber: number;
  specialColor: BallColor;
  specialParity: BallParity;
  specialHead: number;
  specialClassIdx: number;
  specialLabel: HalfHeadLabel;
};

export type HalfHeadDataIntegrity = {
  rejected: number;
  duplicatePeriods: number;
  missingOrInvalidPeriods: number;
  missingYearPeriods: number[];
};

export type HalfHeadScoreItem = {
  classIdx: number;
  label: HalfHeadLabel;
  head: number;
  parity: BallParity;
  ballCount: number;
  ballCount4: number;
  ballCount5: number;
  specCount30: number;
  specRate30: number;
  isGap4: boolean;
  isStrongGap5: boolean;
  theoreticalNotRate: number;
};

export type HalfHeadForecast = {
  pickIdx: number;
  pickLabel: HalfHeadLabel;
  runnerUpIdx: number;
  runnerUpLabel: HalfHeadLabel;
  triggerMode: HalfHeadTriggerMode;
  gap4Count: number;
  strongGap5Count: number;
  ranked: HalfHeadScoreItem[];
};

export type HalfHeadRow = {
  year: number;
  targetNo: number;
  actual: ParsedHalfHeadDraw | null;
  windowComplete: boolean;
  forecasts: Record<HalfHeadModelKey, HalfHeadForecast>;
  results: Record<HalfHeadModelKey, boolean | null>;
  runnerUpResult: boolean | null;
  agreed: boolean;
};

export type HalfHeadBacktestSummary = {
  count: number;
  successCount: number;
  failureCount: number;
  successRate: number;
};

export type HalfHeadStreakSummary = {
  current: number | null;
  recentLongest: number | null;
  allLongest: number | null;
};

export type HalfHeadYearBreakdownRow = {
  year: number;
  h1: HalfHeadBacktestSummary;
  prior: HalfHeadBacktestSummary;
  diffWins: number;
  h1LongestMiss: number | null;
  priorLongestMiss: number | null;
};

export type HalfHeadWindowComparisonRow = {
  label: string;
  h1: HalfHeadBacktestSummary;
  prior: HalfHeadBacktestSummary;
  diffWins: number;
  h1LongestMiss: number | null;
};

export type HalfHeadClassDiagnostic = HalfHeadMeta & {
  actualCount: number;
  expectedCount: number;
  actualNotRate: number;
  currentOmission: number;
  maxOmission: number;
};

export type HalfHeadTriggerBreakdown = {
  gap4Any: HalfHeadBacktestSummary;
  strongGap5: HalfHeadBacktestSummary;
  fallback: HalfHeadBacktestSummary;
};

export type HalfHeadObservation = {
  year: number;
  validCount: number;
  crossYearCount: number;
  latestNo: number | null;
  integrity: HalfHeadDataIntegrity;
  rows: HalfHeadRow[];
  current: HalfHeadRow | null;
  totals: Record<HalfHeadModelKey, HalfHeadBacktestSummary>;
  allHistoryTotals: Record<HalfHeadModelKey, HalfHeadBacktestSummary>;
  streaks: Record<HalfHeadModelKey, HalfHeadStreakSummary>;
  allHistoryStreaks: Record<HalfHeadModelKey, HalfHeadStreakSummary>;
  runnerUpTotals: HalfHeadBacktestSummary;
  runnerUpAllHistoryTotals: HalfHeadBacktestSummary;
  runnerUpStreaks: HalfHeadStreakSummary;
  runnerUpAllHistoryStreaks: HalfHeadStreakSummary;
  runnerUpWindows: Array<{
    window: number;
    stats: HalfHeadBacktestSummary;
  }>;
  bothExcludedTotals: HalfHeadBacktestSummary;
  bothExcludedAllHistoryTotals: HalfHeadBacktestSummary;
  triggerStats: HalfHeadTriggerBreakdown;
  allHistoryTriggerStats: HalfHeadTriggerBreakdown;
  switchedStats: {
    count: number;
    h1Wins: number;
    priorWins: number;
    h1Rate: number;
  };
  yearBreakdowns: HalfHeadYearBreakdownRow[];
  windowComparisons: HalfHeadWindowComparisonRow[];
  windows: Array<{
    window: number;
    stats: Record<HalfHeadModelKey, HalfHeadBacktestSummary>;
  }>;
  diagnostics: {
    sampleCount: number;
    theoreticalMaxNotRate: number;
    classes: HalfHeadClassDiagnostic[];
  };
};

const isAdjacentIssue = (prev: {year: number; No: number}, next: {year: number; No: number}) =>
  (next.year === prev.year && next.No === prev.No + 1) || (next.year === prev.year + 1 && next.No === 1);

function parseHistory(input: unknown) {
  if (!Array.isArray(input)) throw new Error('历史接口返回格式错误，应为记录数组');
  const buckets = new Map<string, Array<ParsedHalfHeadDraw | null>>();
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
      year > HALF_HEAD_YEAR ||
      typeof No !== 'number' ||
      !Number.isSafeInteger(No) ||
      No < 1
    ) {
      rejected += 1;
      continue;
    }

    if (year === HALF_HEAD_YEAR) {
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
    const specialColor = standardColorForNumber(specialNumber)!;
    const specialClassIdx = halfHeadIndexOf(specialNumber);
    entries.push({
      year,
      No,
      numbers,
      ballHalfHeadIdxs: numbers.map(halfHeadIndexOf),
      specialNumber,
      specialColor,
      specialParity: specialNumber % 2 === 1 ? '单' : '双',
      specialHead: Math.floor(specialNumber / 10),
      specialClassIdx,
      specialLabel: HALF_HEAD_LABELS[specialClassIdx],
    });
    buckets.set(key, entries);
  }

  const allDraws: ParsedHalfHeadDraw[] = [];
  let duplicatePeriods = 0;
  for (const entries of buckets.values()) {
    if (entries.length !== 1) {
      duplicatePeriods += 1;
      continue;
    }
    if (entries[0]) allDraws.push(entries[0]);
  }
  allDraws.sort((a, b) => a.year - b.year || a.No - b.No);

  const yearDraws = allDraws.filter(draw => draw.year === HALF_HEAD_YEAR);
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

function isWindowContiguous(windowDraws: ParsedHalfHeadDraw[], target: {year: number; No: number}): boolean {
  if (windowDraws.length < HALF_HEAD_H1_CONFIG.warmupWindow) return false;
  let next = target;
  for (let i = windowDraws.length - 1; i >= 0; i--) {
    if (!isAdjacentIssue(windowDraws[i], next)) return false;
    next = windowDraws[i];
  }
  return true;
}

export function computeH1Forecast(recentDraws: ParsedHalfHeadDraw[]): HalfHeadForecast {
  const {gapWindow, strongGapWindow, specHotWindow} = HALF_HEAD_H1_CONFIG;
  const slice30 = recentDraws.slice(-specHotWindow);
  const slice5 = recentDraws.slice(-strongGapWindow);
  const slice4 = recentDraws.slice(-gapWindow);

  const ballCount4 = new Int32Array(10);
  const ballCount5 = new Int32Array(10);
  const specCount30 = new Int32Array(10);

  for (const draw of slice4) {
    for (let k = 0; k < draw.ballHalfHeadIdxs.length; k++) {
      ballCount4[draw.ballHalfHeadIdxs[k]] += 1;
    }
  }
  for (const draw of slice5) {
    for (let k = 0; k < draw.ballHalfHeadIdxs.length; k++) {
      ballCount5[draw.ballHalfHeadIdxs[k]] += 1;
    }
  }
  for (const draw of slice30) {
    specCount30[draw.specialClassIdx] += 1;
  }

  const ranked: HalfHeadScoreItem[] = HALF_HEAD_CLASSES.map(meta => {
    const c4 = ballCount4[meta.classIdx];
    const c5 = ballCount5[meta.classIdx];
    const s30 = specCount30[meta.classIdx];
    return {
      classIdx: meta.classIdx,
      label: meta.label,
      head: meta.head,
      parity: meta.parity,
      ballCount: meta.ballCount,
      ballCount4: c4,
      ballCount5: c5,
      specCount30: s30,
      specRate30: s30 / meta.ballCount,
      isGap4: slice4.length >= gapWindow && c4 === 0,
      isStrongGap5: slice5.length >= strongGapWindow && c5 === 0,
      theoreticalNotRate: meta.theoreticalNotRate,
    };
  });

  ranked.sort((a, b) => {
    if (a.isGap4 !== b.isGap4) return a.isGap4 ? -1 : 1;
    const rateDiff = b.specRate30 - a.specRate30;
    if (Math.abs(rateDiff) > 1e-12) return rateDiff;
    if (a.ballCount !== b.ballCount) return a.ballCount - b.ballCount;
    return a.classIdx - b.classIdx;
  });

  const top = ranked[0];
  const runnerUp = ranked[1];
  const triggerMode: HalfHeadTriggerMode = top.isStrongGap5
    ? 'strong-gap5'
    : top.isGap4
      ? 'gap4'
      : 'spec30-hot';

  return {
    pickIdx: top.classIdx,
    pickLabel: top.label,
    runnerUpIdx: runnerUp.classIdx,
    runnerUpLabel: runnerUp.label,
    triggerMode,
    gap4Count: ranked.filter(item => item.isGap4).length,
    strongGap5Count: ranked.filter(item => item.isStrongGap5).length,
    ranked,
  };
}

function buildPriorForecast(): HalfHeadForecast {
  const ranked: HalfHeadScoreItem[] = HALF_HEAD_CLASSES.map(meta => ({
    classIdx: meta.classIdx,
    label: meta.label,
    head: meta.head,
    parity: meta.parity,
    ballCount: meta.ballCount,
    ballCount4: 0,
    ballCount5: 0,
    specCount30: 0,
    specRate30: 0,
    isGap4: false,
    isStrongGap5: false,
    theoreticalNotRate: meta.theoreticalNotRate,
  })).sort((a, b) => a.ballCount - b.ballCount || a.classIdx - b.classIdx);

  return {
    pickIdx: HALF_HEAD_PRIOR_IDX,
    pickLabel: HALF_HEAD_LABELS[HALF_HEAD_PRIOR_IDX],
    runnerUpIdx: ranked[1].classIdx,
    runnerUpLabel: ranked[1].label,
    triggerMode: 'spec30-hot',
    gap4Count: 0,
    strongGap5Count: 0,
    ranked,
  };
}

function summarizeResult(
  rows: HalfHeadRow[],
  pick: (row: HalfHeadRow) => boolean | null,
): HalfHeadBacktestSummary {
  const settled = rows.filter(row => row.actual !== null && pick(row) !== null);
  const successCount = settled.filter(row => pick(row) === true).length;
  return {
    count: settled.length,
    successCount,
    failureCount: settled.length - successCount,
    successRate: settled.length > 0 ? successCount / settled.length : 0,
  };
}

function summarizeModel(rows: HalfHeadRow[], model: HalfHeadModelKey): HalfHeadBacktestSummary {
  return summarizeResult(rows, row => row.results[model]);
}

function summarizeAllModels(rows: HalfHeadRow[]): Record<HalfHeadModelKey, HalfHeadBacktestSummary> {
  return {
    h1: summarizeModel(rows, 'h1'),
    prior: summarizeModel(rows, 'prior'),
  };
}

function computeStreakFor(
  rows: HalfHeadRow[],
  pick: (row: HalfHeadRow) => boolean | null,
): HalfHeadStreakSummary {
  const settled = rows.filter(row => row.actual !== null);
  const streakRows = settled.map(row => ({...row, No: row.targetNo}));
  const all = summarizeMissStreaks(
    streakRows,
    row => pick(row) === true,
    row => pick(row) !== null,
  );
  const recent = summarizeMissStreaks(
    streakRows.slice(-20),
    row => pick(row) === true,
    row => pick(row) !== null,
  );
  const lastRow = streakRows.at(-1);
  return {
    current: all.eligibleCount && lastRow && pick(lastRow) !== null ? all.current : null,
    recentLongest: recent.eligibleCount ? recent.longest : null,
    allLongest: all.eligibleCount ? all.longest : null,
  };
}

function computeStreaks(rows: HalfHeadRow[]): Record<HalfHeadModelKey, HalfHeadStreakSummary> {
  return Object.fromEntries(
    HALF_HEAD_MODEL_KEYS.map(model => [model, computeStreakFor(rows, row => row.results[model])]),
  ) as Record<HalfHeadModelKey, HalfHeadStreakSummary>;
}

function computeTriggerBreakdown(rows: HalfHeadRow[]): HalfHeadTriggerBreakdown {
  return {
    gap4Any: summarizeResult(
      rows.filter(row => row.forecasts.h1.triggerMode === 'gap4' || row.forecasts.h1.triggerMode === 'strong-gap5'),
      row => row.results.h1,
    ),
    strongGap5: summarizeResult(
      rows.filter(row => row.forecasts.h1.triggerMode === 'strong-gap5'),
      row => row.results.h1,
    ),
    fallback: summarizeResult(
      rows.filter(row => row.forecasts.h1.triggerMode === 'spec30-hot'),
      row => row.results.h1,
    ),
  };
}

function computeDiagnostics(draws: ParsedHalfHeadDraw[]) {
  const sampleCount = draws.length;
  const counts = Array<number>(10).fill(0);
  const maxOmission = Array<number>(10).fill(0);
  const curOmission = Array<number>(10).fill(0);

  for (const draw of draws) {
    counts[draw.specialClassIdx] += 1;
    for (let c = 0; c < 10; c++) {
      if (c === draw.specialClassIdx) {
        curOmission[c] = 0;
      } else {
        curOmission[c] += 1;
        if (curOmission[c] > maxOmission[c]) maxOmission[c] = curOmission[c];
      }
    }
  }

  const classes: HalfHeadClassDiagnostic[] = HALF_HEAD_CLASSES.map(meta => ({
    ...meta,
    actualCount: counts[meta.classIdx],
    expectedCount: sampleCount * meta.prior,
    actualNotRate: sampleCount > 0 ? 1 - counts[meta.classIdx] / sampleCount : meta.theoreticalNotRate,
    currentOmission: curOmission[meta.classIdx],
    maxOmission: maxOmission[meta.classIdx],
  }));

  return {
    sampleCount,
    theoreticalMaxNotRate: HALF_HEAD_THEORETICAL_MAX_NOT_RATE,
    classes,
  };
}

export function buildHalfHeadObservation(input: unknown): HalfHeadObservation {
  const history = parseHistory(input);
  const priorForecast = buildPriorForecast();
  const {warmupWindow} = HALF_HEAD_H1_CONFIG;

  const allHistoryRows: HalfHeadRow[] = [];
  for (let idx = warmupWindow; idx < history.allDraws.length; idx++) {
    const actual = history.allDraws[idx];
    const windowDraws = history.allDraws.slice(idx - warmupWindow, idx);
    const windowComplete = isWindowContiguous(windowDraws, actual);
    const h1Forecast = computeH1Forecast(windowDraws);
    const forecasts: Record<HalfHeadModelKey, HalfHeadForecast> = {
      h1: h1Forecast,
      prior: priorForecast,
    };
    const results: Record<HalfHeadModelKey, boolean | null> = {
      h1: windowComplete ? actual.specialClassIdx !== h1Forecast.pickIdx : null,
      prior: windowComplete ? actual.specialClassIdx !== priorForecast.pickIdx : null,
    };
    const runnerUpResult = windowComplete ? actual.specialClassIdx !== h1Forecast.runnerUpIdx : null;
    allHistoryRows.push({
      year: actual.year,
      targetNo: actual.No,
      actual,
      windowComplete,
      forecasts,
      results,
      runnerUpResult,
      agreed: h1Forecast.pickIdx === priorForecast.pickIdx,
    });
  }

  const yearRows = allHistoryRows.filter(row => row.year === HALF_HEAD_YEAR);
  let current: HalfHeadRow | null = null;
  if (history.latestNo !== null && history.allDraws.length >= warmupWindow) {
    const targetNo = history.latestNo + 1;
    const windowDraws = history.allDraws.slice(-warmupWindow);
    const windowComplete = isWindowContiguous(windowDraws, {year: HALF_HEAD_YEAR, No: targetNo});
    const h1Forecast = computeH1Forecast(windowDraws);
    current = {
      year: HALF_HEAD_YEAR,
      targetNo,
      actual: null,
      windowComplete,
      forecasts: {h1: h1Forecast, prior: priorForecast},
      results: {h1: null, prior: null},
      runnerUpResult: null,
      agreed: h1Forecast.pickIdx === priorForecast.pickIdx,
    };
  }

  const rows = current ? [...yearRows, current] : [...yearRows];
  const settledYearRows = yearRows.filter(row => row.actual !== null && row.results.h1 !== null);
  const settledAllRows = allHistoryRows.filter(row => row.actual !== null && row.results.h1 !== null);

  const switchedRows = settledYearRows.filter(row => !row.agreed);
  const switchedH1Wins = switchedRows.filter(row => row.results.h1 === true).length;
  const switchedPriorWins = switchedRows.filter(row => row.results.prior === true).length;

  const yearsPresent = [...new Set(settledAllRows.map(row => row.year))].sort((a, b) => a - b);
  const yearBreakdowns: HalfHeadYearBreakdownRow[] = yearsPresent.map(yr => {
    const sub = settledAllRows.filter(row => row.year === yr);
    const h1 = summarizeModel(sub, 'h1');
    const prior = summarizeModel(sub, 'prior');
    const st = computeStreaks(sub);
    return {
      year: yr,
      h1,
      prior,
      diffWins: h1.successCount - prior.successCount,
      h1LongestMiss: st.h1.allLongest,
      priorLongestMiss: st.prior.allLongest,
    };
  });

  const makeWindowComparison = (label: string, sample: HalfHeadRow[]): HalfHeadWindowComparisonRow => {
    const h1 = summarizeModel(sample, 'h1');
    const prior = summarizeModel(sample, 'prior');
    const st = computeStreaks(sample);
    return {
      label,
      h1,
      prior,
      diffWins: h1.successCount - prior.successCount,
      h1LongestMiss: st.h1.allLongest,
    };
  };

  const windowComparisons: HalfHeadWindowComparisonRow[] = [
    ...HALF_HEAD_ROLLING_WINDOWS.map(w => makeWindowComparison(`最近 ${w} 期`, settledYearRows.slice(-w))),
    makeWindowComparison(`${HALF_HEAD_YEAR} 全段`, settledYearRows),
    ...(yearsPresent.length > 1
      ? [makeWindowComparison(`跨年全历史 (${yearsPresent[0]}～${yearsPresent[yearsPresent.length - 1]})`, settledAllRows)]
      : []),
  ];

  const windows = HALF_HEAD_ROLLING_WINDOWS.map(window => ({
    window,
    stats: summarizeAllModels(settledYearRows.slice(-window)),
  }));
  const runnerUpWindows = HALF_HEAD_ROLLING_WINDOWS.map(window => ({
    window,
    stats: summarizeResult(settledYearRows.slice(-window), row => row.runnerUpResult),
  }));
  const bothExcludedOf = (row: HalfHeadRow): boolean | null =>
    row.results.h1 === null || row.runnerUpResult === null ? null : row.results.h1 && row.runnerUpResult;

  return {
    year: HALF_HEAD_YEAR,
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
    runnerUpTotals: summarizeResult(settledYearRows, row => row.runnerUpResult),
    runnerUpAllHistoryTotals: summarizeResult(settledAllRows, row => row.runnerUpResult),
    runnerUpStreaks: computeStreakFor(settledYearRows, row => row.runnerUpResult),
    runnerUpAllHistoryStreaks: computeStreakFor(settledAllRows, row => row.runnerUpResult),
    runnerUpWindows,
    bothExcludedTotals: summarizeResult(settledYearRows, bothExcludedOf),
    bothExcludedAllHistoryTotals: summarizeResult(settledAllRows, bothExcludedOf),
    triggerStats: computeTriggerBreakdown(settledYearRows),
    allHistoryTriggerStats: computeTriggerBreakdown(settledAllRows),
    switchedStats: {
      count: switchedRows.length,
      h1Wins: switchedH1Wins,
      priorWins: switchedPriorWins,
      h1Rate: switchedRows.length > 0 ? switchedH1Wins / switchedRows.length : 0,
    },
    yearBreakdowns,
    windowComparisons,
    windows,
    diagnostics: computeDiagnostics(history.yearDraws),
  };
}
