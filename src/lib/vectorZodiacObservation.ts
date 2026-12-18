import {ZODIACS} from './zodiacLabels';
import type {Zodiac} from './zodiacLabels';

const ZODIAC_COUNT = ZODIACS.length;
export const ZODIAC_VECTOR_CONFIG = {dimensions: 6 * ZODIAC_COUNT, neighbors: 32, minimumNeighbors: 24, temperature: 0.2} as const;
export const ZODIAC_VECTOR_WINDOWS = [
  {lookback: 12, shortWindow: 4},
  {lookback: 24, shortWindow: 6},
  {lookback: 36, shortWindow: 9},
] as const;
export const ZODIAC_VECTOR_SWITCH_WINDOW = 20;
export const ZODIAC_VECTOR_FEEDBACK_WINDOW = 60;
export const ZODIAC_VECTOR_SHORT_HALF_LIFE = 60;
export const ZODIAC_VECTOR_TRIAL_START = 325;

export const ZODIAC_CROSS_MODELS = {
  a6: {
    key: 'a6',
    label: '向量 A6 · 三窗秩共识',
    neighbors: 64,
    minimumNeighbors: 24,
    spacing: 3,
    temperature: 0.2,
    priorStrength: 24,
    aggregation: 'borda',
  },
  a3: {
    key: 'a3',
    label: '向量 A3 · 大近邻 K96',
    neighbors: 96,
    minimumNeighbors: 24,
    spacing: 3,
    temperature: 0.2,
    priorStrength: 24,
    aggregation: 'mean',
  },
} as const;
export type CrossVectorZodiacKey = keyof typeof ZODIAC_CROSS_MODELS;

export type CrossYearSlotDraw = {
  year: number;
  No: number;
  specialNumber: number;
  regularNumbers: number[];
};

export type CrossVectorNeighbor = {
  year: number;
  No: number;
  alignedZodiac: Zodiac;
  similarity: number;
  weight: number;
};

export type CrossVectorZodiacPrediction = {
  selected: Zodiac[];
  scores: {zodiac: Zodiac; score: number; rankSum?: number; isFiveBall: boolean}[];
  windows: (WindowSettings & {neighborCount: number; nearest: CrossVectorNeighbor[]})[];
  libraryCount: number;
};

export type CrossVectorZodiacEntry = {
  a6: CrossVectorZodiacPrediction;
  a3: CrossVectorZodiacPrediction;
  results: Record<CrossVectorZodiacKey, boolean | null>;
  positionResults: Record<CrossVectorZodiacKey, (boolean | null)[]>;
};

export type VectorZodiacDraw = {No: number; zodiac: Zodiac; specialNumber: number; regularNumbers: number[] | null};
export type VectorZodiacScheme = 'learning' | 'short';
const SCHEMES: VectorZodiacScheme[] = ['learning', 'short'];
type Neighbor = {No: number; zodiac: Zodiac; alignedZodiac: Zodiac; similarity: number; weight: number};
type WindowSettings = {lookback: number; shortWindow: number};
type SlotNeighbor = {No: number; zodiac: Zodiac; slot: number; similarity: number; weight: number};
type WindowForecast = WindowSettings & {neighborCount: number; nearest: SlotNeighbor[]; scores: number[]};
export type VectorZodiacPrediction = {
  selected: Zodiac[];
  scores: {zodiac: Zodiac; score: number}[];
  windows: (WindowSettings & {neighborCount: number; nearest: Neighbor[]; share: number})[];
};
export type VectorZodiacRecent = {count: number; learningWins: number; shortWins: number};
export type VectorZodiacDecision = {
  scheme: VectorZodiacScheme;
  forecasts: Record<VectorZodiacScheme, VectorZodiacPrediction>;
  results: Record<VectorZodiacScheme, boolean | null>;
  recent: VectorZodiacRecent;
};

const zodiacIndex = new Map(ZODIACS.map((zodiac, index) => [zodiac, index]));
const slotFor = (number: number) => (number - 1) % ZODIAC_COUNT;
export const zodiacMapping = (number: number, zodiac: Zodiac) => (zodiacIndex.get(zodiac)! + slotFor(number)) % ZODIAC_COUNT;
const zodiacAtSlot = (mapping: number, slot: number) => ZODIACS[(mapping + ZODIAC_COUNT - slot) % ZODIAC_COUNT];
export const zodiacForNumber = (mapping: number, number: number) => zodiacAtSlot(mapping, slotFor(number));

export function selectVectorZodiacScheme(recent: VectorZodiacRecent): VectorZodiacScheme {
  return recent.count === ZODIAC_VECTOR_SWITCH_WINDOW && recent.shortWins > recent.learningWins ? 'short' : 'learning';
}

function centeredUnit(block: number[]) {
  const mean = block.reduce((total, value) => total + value, 0) / block.length;
  const centered = block.map(value => value - mean);
  const norm = Math.hypot(...centered);
  return norm ? centered.map(value => value / norm) : centered;
}

function buildContext(byNo: Map<number, VectorZodiacDraw>, target: number, {lookback, shortWindow}: WindowSettings) {
  const regularShort = Array<number>(ZODIAC_COUNT).fill(0);
  const regularLong = [...regularShort], specialShort = [...regularShort], specialLong = [...regularShort];
  const regularGap = Array<number>(ZODIAC_COUNT).fill(lookback);
  const specialGap = [...regularGap];
  for (let lag = 0; lag < lookback; lag++) {
    const draw = byNo.get(target - lag - 1);
    if (!draw?.regularNumbers) return null;
    for (const number of draw.regularNumbers) {
      const slot = slotFor(number);
      regularLong[slot]++;
      if (lag < shortWindow) regularShort[slot]++;
      regularGap[slot] = Math.min(regularGap[slot], lag);
    }
    const special = slotFor(draw.specialNumber);
    specialLong[special]++;
    if (lag < shortWindow) specialShort[special]++;
    specialGap[special] = Math.min(specialGap[special], lag);
  }
  const vector = [regularShort, regularLong, specialShort, specialLong, regularGap.map(Math.log1p), specialGap.map(Math.log1p)]
    .flatMap(centeredUnit);
  const norm = Math.hypot(...vector);
  return norm ? vector.map(value => value / norm) : null;
}

function buildWindowForecasts(draws: VectorZodiacDraw[], byNo: Map<number, VectorZodiacDraw>, through: number, window: WindowSettings) {
  const {neighbors, minimumNeighbors, temperature} = ZODIAC_VECTOR_CONFIG;
  const library = draws.flatMap(draw => {
    const vector = buildContext(byNo, draw.No, window);
    return vector ? [{draw, vector}] : [];
  });
  const forecasts = new Map<number, Record<VectorZodiacScheme, WindowForecast>>();
  for (let target = 1; target <= through; target++) {
    const context = buildContext(byNo, target, window);
    if (!context) continue;
    const matched = library.filter(({draw}) => draw.No < target - window.lookback)
      .map(({draw, vector}) => ({No: draw.No, zodiac: draw.zodiac, slot: slotFor(draw.specialNumber),
        similarity: vector.reduce((sum, value, index) => sum + value * context[index], 0)}))
      .sort((a, b) => b.similarity - a.similarity || b.No - a.No)
      .slice(0, neighbors);
    if (matched.length < minimumNeighbors) continue;

    const forecast = (scheme: VectorZodiacScheme): WindowForecast => {
      const weights = matched.map(row => {
        const recency = scheme === 'short' ? Math.LN2 * (target - row.No) / ZODIAC_VECTOR_SHORT_HALF_LIFE : 0;
        return Math.exp((row.similarity - matched[0].similarity) / temperature - recency);
      });
      const mass = weights.reduce((sum, weight) => sum + weight, 0);
      const scores = Array<number>(ZODIAC_COUNT).fill(1);
      const nearest = matched.map((row, index) => ({...row, weight: weights[index] * matched.length / mass}));
      for (const row of nearest) scores[row.slot] += row.weight;
      return {...window, scores: scores.map(score => score / (matched.length + ZODIAC_COUNT)),
        neighborCount: matched.length, nearest: nearest.slice(0, 5)};
    };
    forecasts.set(target, {learning: forecast('learning'), short: forecast('short')});
  }
  return forecasts;
}

function windowShares(count: number, feedback: number[][]) {
  if (feedback.length === 0) return Array<number>(count).fill(1 / count);
  const recent = feedback.slice(-ZODIAC_VECTOR_FEEDBACK_WINDOW);
  const means = Array.from({length: count}, (_, index) =>
    recent.reduce((sum, scores) => sum + scores[index], 0) / recent.length);
  const peak = Math.max(...means);
  const scaled = means.map(value => Math.exp(8 * (value - peak)));
  const mass = scaled.reduce((sum, weight) => sum + weight, 0);
  return scaled.map(weight => 0.5 / count + 0.5 * weight / mass);
}

function combineForecast(windows: WindowForecast[], mapping: number, shares: number[]): VectorZodiacPrediction {
  const scores = ZODIACS.map((zodiac, index) => {
    const slot = (mapping + ZODIAC_COUNT - index) % ZODIAC_COUNT;
    return {zodiac, score: windows.reduce((sum, window, at) => sum + window.scores[slot] * shares[at], 0)};
  });
  scores.sort((a, b) => a.score - b.score || zodiacIndex.get(a.zodiac)! - zodiacIndex.get(b.zodiac)!);
  return {
    selected: scores.slice(0, 3).map(row => row.zodiac), scores,
    windows: windows.map(({lookback, shortWindow, neighborCount, nearest}, index) => ({
      lookback, shortWindow, neighborCount, share: shares[index],
      nearest: nearest.map(({No, zodiac, slot, similarity, weight}) => ({
        No, zodiac, alignedZodiac: zodiacAtSlot(mapping, slot), similarity, weight,
      })),
    })),
  };
}

export function buildVectorZodiacDecisions(draws: VectorZodiacDraw[], through: number) {
  const byNo = new Map(draws.map(draw => [draw.No, draw]));
  const models = ZODIAC_VECTOR_WINDOWS.map(window => buildWindowForecasts(draws, byNo, through, window));
  const feedback: Record<VectorZodiacScheme, number[][]> = {learning: [], short: []};
  const outcomes: {No: number; learning: boolean; short: boolean}[] = [];
  const decisions = new Map<number, VectorZodiacDecision>();

  for (let target = 1; target <= through; target++) {
    const last = byNo.get(target - 1);
    const middle = models[1].get(target);
    if (!last || !middle) continue;
    const mapping = zodiacMapping(last.specialNumber, last.zodiac);
    const short = models[0].get(target), long = models[2].get(target);
    const sources = short && long ? [short, middle, long] : [middle];
    const predict = (scheme: VectorZodiacScheme) => combineForecast(sources.map(source => source[scheme]), mapping,
      sources.length === 1 ? [1] : windowShares(sources.length, feedback[scheme]));
    const forecasts = {learning: predict('learning'), short: predict('short')};
    const sample = outcomes.slice(-ZODIAC_VECTOR_SWITCH_WINDOW).filter(row => row.No >= target - ZODIAC_VECTOR_SWITCH_WINDOW);
    const recent = {count: sample.length, learningWins: sample.filter(row => row.learning).length,
      shortWins: sample.filter(row => row.short).length};
    const scheme = selectVectorZodiacScheme(recent);
    const actual = byNo.get(target);
    const results = {
      learning: actual ? !forecasts.learning.selected.includes(actual.zodiac) : null,
      short: actual ? !forecasts.short.selected.includes(actual.zodiac) : null,
    };
    decisions.set(target, {scheme, forecasts, results, recent});

    // Reveal the result only after both forecasts and the choice have been made.
    if (actual && results.learning !== null && results.short !== null) {
      outcomes.push({No: target, learning: results.learning, short: results.short});
      if (sources.length !== ZODIAC_VECTOR_WINDOWS.length) continue;
      const slot = (mapping + ZODIAC_COUNT - zodiacIndex.get(actual.zodiac)!) % ZODIAC_COUNT;
      for (const key of SCHEMES) feedback[key].push(sources.map(source => Math.log(source[key].scores[slot])));
    }
  }
  return decisions;
}

const slotBallCount = (slot: number) => (slot === 0 ? 5 : 4);
const slotPrior = (slot: number) => slotBallCount(slot) / 49;
const isAdjacentIssue = (prev: {year: number; No: number}, next: {year: number; No: number}) =>
  (next.year === prev.year && next.No === prev.No + 1) || (next.year === prev.year + 1 && next.No === 1);

function buildCrossYearContext(
  draws: CrossYearSlotDraw[],
  endIndexExclusive: number,
  targetIssue: {year: number; No: number},
  {lookback, shortWindow}: WindowSettings,
): Float64Array | null {
  if (endIndexExclusive < lookback) return null;
  const regShort = Array<number>(ZODIAC_COUNT).fill(0);
  const regLong = Array<number>(ZODIAC_COUNT).fill(0);
  const spShort = Array<number>(ZODIAC_COUNT).fill(0);
  const spLong = Array<number>(ZODIAC_COUNT).fill(0);
  const regGap = Array<number>(ZODIAC_COUNT).fill(lookback);
  const spGap = Array<number>(ZODIAC_COUNT).fill(lookback);

  let expectedNext = targetIssue;
  for (let lag = 0; lag < lookback; lag++) {
    const draw = draws[endIndexExclusive - 1 - lag];
    if (!draw || !isAdjacentIssue(draw, expectedNext)) return null;
    expectedNext = draw;
    for (let k = 0; k < draw.regularNumbers.length; k++) {
      const slot = slotFor(draw.regularNumbers[k]);
      regLong[slot]++;
      if (lag < shortWindow) regShort[slot]++;
      if (lag < regGap[slot]) regGap[slot] = lag;
    }
    const special = slotFor(draw.specialNumber);
    spLong[special]++;
    if (lag < shortWindow) spShort[special]++;
    if (lag < spGap[special]) spGap[special] = lag;
  }

  for (let slot = 0; slot < ZODIAC_COUNT; slot++) {
    const balls = slotBallCount(slot);
    regShort[slot] /= balls;
    regLong[slot] /= balls;
    spShort[slot] /= balls;
    spLong[slot] /= balls;
  }

  const raw = [regShort, regLong, spShort, spLong, regGap.map(Math.log1p), spGap.map(Math.log1p)].flatMap(centeredUnit);
  const norm = Math.hypot(...raw);
  if (!norm) return null;
  const out = new Float64Array(raw.length);
  for (let i = 0; i < raw.length; i++) out[i] = raw[i] / norm;
  return out;
}

type CrossWindowSlice = {
  window: WindowSettings;
  probs: number[];
  neighborCount: number;
  nearest: {year: number; No: number; slot: number; similarity: number; weight: number}[];
};

function scoreCrossNeighbors(
  chosen: {year: number; No: number; slot: number; similarity: number}[],
  window: WindowSettings,
  temperature: number,
  priorStrength: number,
): CrossWindowSlice {
  const weights = chosen.map(row => Math.exp((row.similarity - chosen[0].similarity) / temperature));
  const mass = weights.reduce((sum, w) => sum + w, 0);
  const scaled = weights.map(w => (w * chosen.length) / mass);
  const scores = Array.from({length: ZODIAC_COUNT}, (_, slot) => priorStrength * slotPrior(slot));
  for (let i = 0; i < chosen.length; i++) scores[chosen[i].slot] += scaled[i];
  const denom = chosen.length + priorStrength;
  return {
    window,
    probs: scores.map(v => v / denom),
    neighborCount: chosen.length,
    nearest: chosen.slice(0, 5).map((row, i) => ({...row, weight: scaled[i]})),
  };
}

function finalizeCrossPrediction(
  slices: CrossWindowSlice[],
  mapping: number,
  aggregation: 'borda' | 'mean',
  libraryCount: number,
): CrossVectorZodiacPrediction {
  const meanProbs = Array<number>(ZODIAC_COUNT).fill(0);
  const bordaSums = Array<number>(ZODIAC_COUNT).fill(0);
  for (const slice of slices) {
    for (let slot = 0; slot < ZODIAC_COUNT; slot++) meanProbs[slot] += slice.probs[slot] / slices.length;
    const ordered = Array.from({length: ZODIAC_COUNT}, (_, s) => s).sort((a, b) => slice.probs[a] - slice.probs[b] || a - b);
    ordered.forEach((slot, rank) => {bordaSums[slot] += rank;});
  }

  const slotOrder = Array.from({length: ZODIAC_COUNT}, (_, s) => s).sort((a, b) => {
    const fiveDiff = (a === 0 ? 1 : 0) - (b === 0 ? 1 : 0);
    if (fiveDiff !== 0) return fiveDiff;
    if (aggregation === 'borda') {
      const rankDiff = bordaSums[a] - bordaSums[b];
      if (rankDiff !== 0) return rankDiff;
      return a - b;
    }
    const probDiff = meanProbs[a] - meanProbs[b];
    if (Math.abs(probDiff) > 1e-12) return probDiff;
    return a - b;
  });

  const scores = slotOrder.map(slot => ({
    zodiac: zodiacAtSlot(mapping, slot),
    score: meanProbs[slot],
    ...(aggregation === 'borda' ? {rankSum: bordaSums[slot]} : {}),
    isFiveBall: slot === 0,
  }));

  return {
    selected: scores.slice(0, 3).map(row => row.zodiac),
    scores,
    windows: slices.map(slice => ({
      lookback: slice.window.lookback,
      shortWindow: slice.window.shortWindow,
      neighborCount: slice.neighborCount,
      nearest: slice.nearest.map(row => ({
        year: row.year,
        No: row.No,
        alignedZodiac: zodiacAtSlot(mapping, row.slot),
        similarity: row.similarity,
        weight: row.weight,
      })),
    })),
    libraryCount,
  };
}

export function buildCrossYearVectorZodiacs(
  crossDraws: CrossYearSlotDraw[],
  yearDraws: VectorZodiacDraw[],
  targetYear: number,
  targets: number[],
): Map<number, CrossVectorZodiacEntry> {
  const result = new Map<number, CrossVectorZodiacEntry>();
  if (crossDraws.length === 0 || targets.length === 0) return result;

  const yearByNo = new Map(yearDraws.map(d => [d.No, d]));
  const crossIndexByKey = new Map<string, number>();
  for (let i = 0; i < crossDraws.length; i++) {
    crossIndexByKey.set(`${crossDraws[i].year}-${crossDraws[i].No}`, i);
  }

  // Precompute normalized slot context vectors for every historical draw in each window.
  const windowLibraries = ZODIAC_VECTOR_WINDOWS.map(window =>
    crossDraws.map((draw, idx) => ({
      idx,
      year: draw.year,
      No: draw.No,
      slot: slotFor(draw.specialNumber),
      vector: buildCrossYearContext(crossDraws, idx, draw, window),
    })),
  );

  const maxNeighbors = Math.max(ZODIAC_CROSS_MODELS.a6.neighbors, ZODIAC_CROSS_MODELS.a3.neighbors);
  const spacing = ZODIAC_CROSS_MODELS.a6.spacing;
  const minNeighbors = ZODIAC_CROSS_MODELS.a6.minimumNeighbors;

  for (const targetNo of targets) {
    const prevDraw = yearByNo.get(targetNo - 1);
    if (!prevDraw) continue;
    const prevCrossIdx = crossIndexByKey.get(`${targetYear}-${targetNo - 1}`);
    if (prevCrossIdx === undefined) continue;
    const endExclusive = prevCrossIdx + 1;
    const targetIssue = {year: targetYear, No: targetNo};
    const mapping = zodiacMapping(prevDraw.specialNumber, prevDraw.zodiac);

    const a6Slices: CrossWindowSlice[] = [];
    const a3Slices: CrossWindowSlice[] = [];
    let libraryCount = 0;

    for (let wi = 0; wi < ZODIAC_VECTOR_WINDOWS.length; wi++) {
      const window = ZODIAC_VECTOR_WINDOWS[wi];
      const ctx = buildCrossYearContext(crossDraws, endExclusive, targetIssue, window);
      if (!ctx) continue;

      const lib = windowLibraries[wi];
      const maxCandidateIdx = endExclusive - window.lookback - 1;
      const candidates: {idx: number; year: number; No: number; slot: number; similarity: number}[] = [];
      for (let j = window.lookback; j <= maxCandidateIdx; j++) {
        const entry = lib[j];
        if (!entry.vector) continue;
        let sim = 0;
        for (let d = 0; d < ctx.length; d++) sim += entry.vector[d] * ctx[d];
        candidates.push({idx: entry.idx, year: entry.year, No: entry.No, slot: entry.slot, similarity: sim});
      }
      if (candidates.length < minNeighbors) continue;
      libraryCount = Math.max(libraryCount, candidates.length);

      candidates.sort((a, b) => b.similarity - a.similarity || b.idx - a.idx);
      const chosen: typeof candidates = [];
      for (let p = 0; p < candidates.length; p++) {
        const cand = candidates[p];
        let separated = true;
        for (let q = 0; q < chosen.length; q++) {
          if (Math.abs(chosen[q].idx - cand.idx) < spacing) {
            separated = false;
            break;
          }
        }
        if (separated) {
          chosen.push(cand);
          if (chosen.length === maxNeighbors) break;
        }
      }
      if (chosen.length < minNeighbors) continue;

      a6Slices.push(
        scoreCrossNeighbors(
          chosen.slice(0, ZODIAC_CROSS_MODELS.a6.neighbors),
          window,
          ZODIAC_CROSS_MODELS.a6.temperature,
          ZODIAC_CROSS_MODELS.a6.priorStrength,
        ),
      );
      a3Slices.push(
        scoreCrossNeighbors(
          chosen.slice(0, ZODIAC_CROSS_MODELS.a3.neighbors),
          window,
          ZODIAC_CROSS_MODELS.a3.temperature,
          ZODIAC_CROSS_MODELS.a3.priorStrength,
        ),
      );
    }

    if (a6Slices.length === 0 || a3Slices.length === 0) continue;

    const a6 = finalizeCrossPrediction(a6Slices, mapping, 'borda', libraryCount);
    const a3 = finalizeCrossPrediction(a3Slices, mapping, 'mean', libraryCount);
    const actual = yearByNo.get(targetNo) ?? null;

    result.set(targetNo, {
      a6,
      a3,
      results: {
        a6: actual ? !a6.selected.includes(actual.zodiac) : null,
        a3: actual ? !a3.selected.includes(actual.zodiac) : null,
      },
      positionResults: {
        a6: a6.selected.map(z => (actual ? z !== actual.zodiac : null)),
        a3: a3.selected.map(z => (actual ? z !== actual.zodiac : null)),
      },
    });
  }

  return result;
}
