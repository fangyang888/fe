import {ZODIACS, isZodiac} from './zodiacLabels';
import type {Zodiac} from './zodiacLabels';
import {
  buildCrossYearVectorZodiacs,
  buildVectorZodiacDecisions,
  zodiacForNumber,
  zodiacMapping,
  ZODIAC_VECTOR_SWITCH_WINDOW,
  ZODIAC_VECTOR_TRIAL_START,
} from './vectorZodiacObservation';
import type {
  CrossVectorZodiacEntry,
  CrossVectorZodiacKey,
  CrossYearSlotDraw,
  VectorZodiacDecision,
  VectorZodiacDraw,
  VectorZodiacPrediction,
} from './vectorZodiacObservation';
import {summarizeMissStreaks} from './likely32Tracker';

export {ZODIACS};
export type {Zodiac};
export type ZodiacModel = 'stable' | 'recent';

const YEAR = 2026;
const MODEL_START = 48;
const BACKTEST_START = 151;
const LOOKBACK = 15;
const SWITCH_MARGIN = 1;
const PRIOR_STRENGTH = 12;
const PRIOR = ZODIACS.map(zodiac => (zodiac === '马' ? 5 : 4) / 49);

type ZodiacDraw = VectorZodiacDraw & {
  year: number;
};

type ModelConfig = {
  key: ZodiacModel;
  label: string;
  neighbors: number;
  marginalWindow: number | null;
};

export const ZODIAC_MODELS: Record<ZodiacModel, ModelConfig> = {
  stable: { key: 'stable', label: '稳定模型', neighbors: 60, marginalWindow: null },
  recent: { key: 'recent', label: '近期模型', neighbors: 50, marginalWindow: 80 },
};

export type ZodiacObservationRow = {
  targetNo: number;
  actual: ZodiacDraw | null;
  state: 'ready' | 'incomplete';
  choice: ZodiacModel | null;
  switched: boolean;
  rolling: { count: number; stableWins: number; recentWins: number };
  rankings: Record<ZodiacModel, Zodiac[]> | null;
  selected: Zodiac[];
  twoSuccess: boolean | null;
  threeSuccess: boolean | null;
  vector: VectorZodiacPrediction | null;
  vectorDecision: VectorZodiacDecision | null;
  vectorSuccess: boolean | null;
  crossVector: CrossVectorZodiacEntry | null;
  a6Success: boolean | null;
  a3Success: boolean | null;
  modelResults: Record<ZodiacModel, { twoSuccess: boolean | null; threeSuccess: boolean | null }>;
};

export type ZodiacBacktestSummary = {
  count: number;
  twoSuccessCount: number;
  twoSuccessRate: number;
  threeSuccessCount: number;
  threeSuccessRate: number;
};
export type VectorZodiacSummary = {count: number; successCount: number; successRate: number};
export type PositionKillStat = {count: number; successCount: number; successRate: number};
export type CrossVectorSummary = VectorZodiacSummary & {positions: PositionKillStat[]};
export type ZodiacMissStreak = {current: number | null; recentLongest: number | null; allLongest: number | null};

function parseRegularNumbers(record: Record<string, unknown>, numberInfos: unknown, special: number, specialZodiac: Zodiac): number[] | null {
  if (!Array.isArray(numberInfos)) return null;
  const mapping = zodiacMapping(special, specialZodiac);
  const seen = new Set([special]);
  const numbers: number[] = [];
  for (let index = 0; index < 6; index++) {
    const number = record[`n${index + 1}`];
    const info = numberInfos[index];
    if (typeof number !== 'number' || !Number.isInteger(number) || number < 1 || number > 49 || seen.has(number)
        || !info || typeof info !== 'object' || info.number !== number || info.zodiac !== zodiacForNumber(mapping, number)) return null;
    seen.add(number);
    numbers.push(number);
  }
  return numbers;
}

function parseCrossNumbers(record: Record<string, unknown>): {regularNumbers: number[]; specialNumber: number} | null {
  const seen = new Set<number>();
  const nums: number[] = [];
  for (let i = 1; i <= 7; i++) {
    const n = record[`n${i}`];
    if (typeof n !== 'number' || !Number.isInteger(n) || n < 1 || n > 49 || seen.has(n)) return null;
    seen.add(n);
    nums.push(n);
  }
  return {regularNumbers: nums.slice(0, 6), specialNumber: nums[6]};
}

function parseHistory(input: unknown) {
  if (!Array.isArray(input)) throw new Error('历史接口返回格式错误，应为记录数组');
  const buckets = new Map<number, Array<ZodiacDraw | null>>();
  const crossBuckets = new Map<string, Array<CrossYearSlotDraw | null>>();
  let rejected = 0;
  let latestNo: number | null = null;

  for (const value of input) {
    if (!value || typeof value !== 'object') {
      rejected += 1;
      continue;
    }
    const record = value as Record<string, unknown>;
    const year = record.year;
    const No = record.No;
    if (
      typeof year !== 'number' ||
      !Number.isSafeInteger(year) ||
      year < 2000 ||
      year > YEAR ||
      typeof No !== 'number' ||
      !Number.isSafeInteger(No) ||
      No < 1
    ) {
      rejected += 1;
      continue;
    }

    const crossKey = `${year}-${No}`;
    const crossEntries = crossBuckets.get(crossKey) ?? [];
    const crossParsed = parseCrossNumbers(record);
    crossEntries.push(crossParsed ? {year, No, ...crossParsed} : null);
    crossBuckets.set(crossKey, crossEntries);

    if (year !== YEAR) {
      if (!crossParsed) rejected += 1;
      continue;
    }

    latestNo = Math.max(latestNo ?? 0, No);
    const periodEntries = buckets.get(No) ?? [];
    const specialNumber = record.n7;
    const numberInfos = record.numberInfos;
    const specialInfo = Array.isArray(numberInfos) ? numberInfos[6] : null;
    const validInfo = specialInfo && typeof specialInfo === 'object'
      ? specialInfo as Record<string, unknown>
      : null;
    const zodiac = validInfo?.zodiac;
    const valid =
      typeof specialNumber === 'number' &&
      Number.isInteger(specialNumber) &&
      specialNumber >= 1 &&
      specialNumber <= 49 &&
      validInfo?.number === specialNumber &&
      isZodiac(zodiac);

    if (!valid) {
      rejected += 1;
      periodEntries.push(null);
    } else {
      periodEntries.push({
        year: YEAR,
        No,
        specialNumber,
        zodiac,
        regularNumbers: parseRegularNumbers(record, numberInfos, specialNumber, zodiac),
      });
    }
    buckets.set(No, periodEntries);
  }

  const draws: ZodiacDraw[] = [];
  let duplicatePeriods = 0;
  for (const entries of buckets.values()) {
    if (entries.length !== 1) {
      duplicatePeriods += 1;
      continue;
    }
    if (entries[0]) draws.push(entries[0]);
  }
  draws.sort((a, b) => a.No - b.No);

  const crossDraws: CrossYearSlotDraw[] = [];
  for (const entries of crossBuckets.values()) {
    if (entries.length !== 1) continue;
    if (entries[0]) crossDraws.push(entries[0]);
  }
  crossDraws.sort((a, b) => a.year - b.year || a.No - b.No);

  return {
    draws,
    crossDraws,
    latestNo,
    integrity: {
      rejected,
      duplicatePeriods,
      missingOrInvalidPeriods: latestNo === null ? 0 : latestNo - draws.length,
      vectorMissingMetadata: draws.filter(draw => !draw.regularNumbers).length,
    },
  };
}

function modelRanking(
  byNo: Map<number, ZodiacDraw>,
  targetNo: number,
  config: ModelConfig,
): Zodiac[] | null {
  const currentState = Array.from({length: 5}, (_, index) => byNo.get(targetNo - 1 - index));
  if (currentState.some(draw => !draw)) return null;

  const candidates: Array<{ target: ZodiacDraw; distance: number }> = [];
  for (let candidateNo = MODEL_START + 5; candidateNo < targetNo; candidateNo += 1) {
    const target = byNo.get(candidateNo);
    if (!target) continue;
    let distance = 0;
    let complete = true;
    for (let lag = 1; lag <= 5; lag += 1) {
      const historic = byNo.get(candidateNo - lag);
      const current = byNo.get(targetNo - lag);
      if (!historic || !current) {
        complete = false;
        break;
      }
      distance += Number(historic.zodiac !== current.zodiac) * 0.7 ** (lag - 1);
    }
    if (complete) candidates.push({target, distance});
  }
  if (candidates.length === 0) return null;
  candidates.sort((a, b) => a.distance - b.distance || a.target.No - b.target.No);

  const selected = candidates.slice(0, config.neighbors);
  const conditionalCounts = new Array<number>(ZODIACS.length).fill(0);
  for (const candidate of selected) {
    conditionalCounts[ZODIACS.indexOf(candidate.target.zodiac)] += 1;
  }

  const marginalStart = config.marginalWindow === null
    ? MODEL_START + 5
    : Math.max(MODEL_START + 5, targetNo - config.marginalWindow);
  const marginalCounts = new Array<number>(ZODIACS.length).fill(0);
  let marginalCount = 0;
  for (let no = marginalStart; no < targetNo; no += 1) {
    const draw = byNo.get(no);
    if (!draw) continue;
    marginalCounts[ZODIACS.indexOf(draw.zodiac)] += 1;
    marginalCount += 1;
  }
  if (marginalCount === 0) return null;

  const scores = ZODIACS.map((_, index) => {
    const conditional = (conditionalCounts[index] + PRIOR_STRENGTH * PRIOR[index])
      / (selected.length + PRIOR_STRENGTH);
    const marginal = (marginalCounts[index] + PRIOR_STRENGTH * PRIOR[index])
      / (marginalCount + PRIOR_STRENGTH);
    return conditional / marginal;
  });

  return [...ZODIACS].sort((a, b) => {
    const aIndex = ZODIACS.indexOf(a);
    const bIndex = ZODIACS.indexOf(b);
    return scores[aIndex] - scores[bIndex] || aIndex - bIndex;
  });
}

function summarize(
  rows: ZodiacObservationRow[],
  model: ZodiacModel | 'adaptive' = 'adaptive',
): ZodiacBacktestSummary {
  const settled = rows.filter(row => {
    if (!row.actual || row.state !== 'ready') return false;
    return model === 'adaptive' ? row.choice !== null : row.rankings !== null;
  });
  const resultFor = (row: ZodiacObservationRow) => model === 'adaptive'
    ? { twoSuccess: row.twoSuccess, threeSuccess: row.threeSuccess }
    : row.modelResults[model];
  const twoSuccessCount = settled.filter(row => resultFor(row).twoSuccess).length;
  const threeSuccessCount = settled.filter(row => resultFor(row).threeSuccess).length;
  return {
    count: settled.length,
    twoSuccessCount,
    twoSuccessRate: settled.length ? twoSuccessCount / settled.length : 0,
    threeSuccessCount,
    threeSuccessRate: settled.length ? threeSuccessCount / settled.length : 0,
  };
}

function summarizeVector(rows: ZodiacObservationRow[]): VectorZodiacSummary {
  const settled = rows.filter(row => row.vectorSuccess !== null);
  const successCount = settled.filter(row => row.vectorSuccess).length;
  return {count: settled.length, successCount, successRate: settled.length ? successCount / settled.length : 0};
}

function compareVectors(rows: ZodiacObservationRow[]) {
  const paired = rows.filter(row => row.vectorSuccess !== null);
  return {
    count: paired.length,
    vectorWins: paired.filter(row => row.vectorSuccess).length,
    learningWins: paired.filter(row => row.vectorDecision?.results.learning).length,
    shortWins: paired.filter(row => row.vectorDecision?.results.short).length,
  };
}

function summarizePositions(
  rows: ZodiacObservationRow[],
  picksOf: (row: ZodiacObservationRow) => Zodiac[] | null,
): PositionKillStat[] {
  return [0, 1, 2].map(pos => {
    let count = 0;
    let successCount = 0;
    for (const row of rows) {
      if (!row.actual) continue;
      const picks = picksOf(row);
      if (!picks || picks.length <= pos) continue;
      count++;
      if (picks[pos] !== row.actual.zodiac) successCount++;
    }
    return {count, successCount, successRate: count ? successCount / count : 0};
  });
}

function summarizeCrossVector(rows: ZodiacObservationRow[], key: CrossVectorZodiacKey): CrossVectorSummary {
  const settled = rows.filter(row => row.crossVector?.results[key] != null);
  const successCount = settled.filter(row => row.crossVector?.results[key] === true).length;
  return {
    count: settled.length,
    successCount,
    successRate: settled.length ? successCount / settled.length : 0,
    positions: summarizePositions(settled, row => row.crossVector?.[key].selected ?? null),
  };
}

function buildMissStreak<T extends {year: number; No: number}>(
  rows: T[],
  hit: (row: T) => boolean,
  eligible: (row: T) => boolean,
): ZodiacMissStreak {
  const all = summarizeMissStreaks(rows, hit, eligible);
  const recent = summarizeMissStreaks(rows.slice(-20), hit, eligible);
  const last = rows.at(-1);
  return {
    current: all.eligibleCount && last && eligible(last) ? all.current : null,
    recentLongest: recent.eligibleCount ? recent.longest : null,
    allLongest: all.eligibleCount ? all.longest : null,
  };
}

export function buildAdaptiveZodiacObservation(input: unknown) {
  const history = parseHistory(input);
  const byNo = new Map(history.draws.map(draw => [draw.No, draw]));
  const rows: ZodiacObservationRow[] = [];
  const finalTarget = history.latestNo === null ? BACKTEST_START : history.latestNo + 1;
  const firstTarget = Math.min(BACKTEST_START, finalTarget);
  const targets = Array.from({length: finalTarget - firstTarget + 1}, (_, index) => firstTarget + index);
  const vectorDecisions = buildVectorZodiacDecisions(history.draws, finalTarget);
  const crossVectors = buildCrossYearVectorZodiacs(history.crossDraws, history.draws, YEAR, targets);

  for (const targetNo of targets) {
    const stable = targetNo >= BACKTEST_START ? modelRanking(byNo, targetNo, ZODIAC_MODELS.stable) : null;
    const recent = targetNo >= BACKTEST_START ? modelRanking(byNo, targetNo, ZODIAC_MODELS.recent) : null;
    const rankings = stable && recent ? {stable, recent} : null;
    const eligibleHistory = rows
      .filter(row => row.actual && row.rankings)
      .slice(-LOOKBACK);
    const stableWins = eligibleHistory.filter(row => row.modelResults.stable.twoSuccess).length;
    const recentWins = eligibleHistory.filter(row => row.modelResults.recent.twoSuccess).length;
    const choice: ZodiacModel | null = rankings
      ? eligibleHistory.length === LOOKBACK && recentWins - stableWins >= SWITCH_MARGIN
        ? 'recent'
        : 'stable'
      : null;
    const selected = choice && rankings ? rankings[choice].slice(0, 3) : [];
    const actual = byNo.get(targetNo) ?? null;
    const vectorDecision = vectorDecisions.get(targetNo) ?? null;
    const vector = vectorDecision?.forecasts[vectorDecision.scheme] ?? null;
    const crossVector = crossVectors.get(targetNo) ?? null;
    const previousChoice = [...rows].reverse().find(row => row.choice)?.choice ?? null;
    const result = (ranking: Zodiac[] | null, take: number) =>
      actual && ranking ? !ranking.slice(0, take).includes(actual.zodiac) : null;

    rows.push({
      targetNo,
      actual,
      state: rankings ? 'ready' : 'incomplete',
      choice,
      switched: previousChoice !== null && choice !== null && previousChoice !== choice,
      rolling: {count: eligibleHistory.length, stableWins, recentWins},
      rankings,
      selected,
      twoSuccess: actual && selected.length === 3 ? !selected.slice(0, 2).includes(actual.zodiac) : null,
      threeSuccess: actual && selected.length === 3 ? !selected.includes(actual.zodiac) : null,
      vector,
      vectorDecision,
      vectorSuccess: vectorDecision?.results[vectorDecision.scheme] ?? null,
      crossVector,
      a6Success: crossVector?.results.a6 ?? null,
      a3Success: crossVector?.results.a3 ?? null,
      modelResults: {
        stable: {twoSuccess: result(stable, 2), threeSuccess: result(stable, 3)},
        recent: {twoSuccess: result(recent, 2), threeSuccess: result(recent, 3)},
      },
    });
  }

  const settledRows = rows.filter(row => row.actual);
  const rangeDefinitions = [
    {label: '初段记录 · 151～180期', min: 151, max: 180},
    {label: '确认记录 · 181～200期', min: 181, max: 200},
    {label: '近期回看 · 201～254期', min: 201, max: 254},
    {label: '后续观察 · 255期起', min: 255, max: Infinity},
  ];
  const windows = [15, 30, 54, 104].map(window => {
    const sample = settledRows.slice(-window);
    return {
      window,
      ...summarize(sample),
      vector: summarizeVector(sample),
      a6: summarizeCrossVector(sample, 'a6'),
      a3: summarizeCrossVector(sample, 'a3'),
    };
  });
  const vectorRows = rows.slice(0, -1).map(row => ({...row, year: YEAR, No: row.targetNo}));
  const paired = settledRows.filter(row => row.vectorSuccess !== null && row.threeSuccess !== null);

  return {
    year: YEAR,
    validCount: history.draws.length,
    crossYearCount: history.crossDraws.length,
    latestNo: history.latestNo,
    integrity: history.integrity,
    rows,
    current: rows.at(-1) ?? null,
    total: summarize(settledRows),
    adaptivePositions: summarizePositions(settledRows, row => (row.selected.length === 3 ? row.selected : null)),
    stableTotal: summarize(settledRows, 'stable'),
    recentTotal: summarize(settledRows, 'recent'),
    vectorTotal: summarizeVector(settledRows),
    vectorPositions: summarizePositions(settledRows, row => row.vector?.selected ?? null),
    a6Total: summarizeCrossVector(settledRows, 'a6'),
    a3Total: summarizeCrossVector(settledRows, 'a3'),
    vectorComparison: compareVectors(settledRows),
    vectorRecent: compareVectors(rows.slice(0, -1).slice(-ZODIAC_VECTOR_SWITCH_WINDOW)),
    vectorTrial: compareVectors(settledRows.filter(row => row.targetNo >= ZODIAC_VECTOR_TRIAL_START)),
    vectorPaired: {count: paired.length, vectorWins: paired.filter(row => row.vectorSuccess).length,
      adaptiveWins: paired.filter(row => row.threeSuccess).length},
    vectorStreak: buildMissStreak(vectorRows, row => row.vectorSuccess === true, row => row.vectorSuccess !== null),
    a6Streak: buildMissStreak(vectorRows, row => row.a6Success === true, row => row.a6Success !== null),
    a6MidStreak: buildMissStreak(
      vectorRows,
      row => row.crossVector?.positionResults.a6[1] === true,
      row => row.crossVector?.positionResults.a6[1] != null,
    ),
    a3Streak: buildMissStreak(vectorRows, row => row.a3Success === true, row => row.a3Success !== null),
    a3MidStreak: buildMissStreak(
      vectorRows,
      row => row.crossVector?.positionResults.a3[1] === true,
      row => row.crossVector?.positionResults.a3[1] != null,
    ),
    ranges: rangeDefinitions.map(({label, min, max}) => {
      const sample = settledRows.filter(row => row.targetNo >= min && row.targetNo <= max);
      return {
        label,
        ...summarize(sample),
        vector: summarizeVector(sample),
        a6: summarizeCrossVector(sample, 'a6'),
        a3: summarizeCrossVector(sample, 'a3'),
      };
    }),
    windows,
    settings: {lookback: LOOKBACK, switchMargin: SWITCH_MARGIN, backtestStart: BACKTEST_START},
  };
}

export type AdaptiveZodiacObservation = ReturnType<typeof buildAdaptiveZodiacObservation>;
