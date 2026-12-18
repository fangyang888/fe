// Fixed exploratory rule, discovered using history through 2026-275.
// Historical replay is causal; model selection on that history is not independent validation.
export const VECTOR_VERSION = 'number-cosine-spaced-v1';
export const MID20_NO_SPEC_RULE = {version: 'mid20-nospec-vec-miss-p05-v1', window: 20, specialPenalty: 0.5} as const;
export const DEOVERLAP_VECTOR_RULE = {
  version: 'deoverlap-cosine-s40-k80-v1',
  minLag: 40,
  spacing: 5,
  neighbors: 80,
  warmup: 120,
  temperature: 0.15,
} as const;
export const MID15_DEOV_RULE = {version: 'mid15-nospec-deov-p075-v1', window: 15, specialPenalty: 0.75} as const;
export const DUAL_BLEND_RULE = {version: 'dual-blend-mid20-deov-65-35-v1', midWeight: 0.65, vectorWeight: 0.35} as const;
export const VECTOR_SWAP_WARMUP = 120;
export const VECTOR_NEIGHBOR_WARMUP = 40;
export const VECTOR_NEIGHBOR_SPACING = 5;
export const VECTOR_WEIGHT_TEMPERATURE = 0.15;
type Draw = {year: number; No: number; numbers: number[]};
type Item = {n: number; miss: number; ratio: number};
type Neighbor = {year: number; No: number; similarity: number; weight: number; special: number};
export type VectorDetails = {
  version: string; samples: number; neighbors: Neighbor[]; neighborCount: number; effectiveNeighbors: number;
  guardActive: boolean; meanGain: number | null; standardError: number | null;
  swaps: {from: number; to: number; advantage: number}[];
};
export type VectorState = {
  records: {vector: number[]; year: number; No: number; special: number}[];
  total: number; square: number; mass: number; squaredMass: number;
};
export const createVectorState = (): VectorState => ({records: [], total: 0, square: 0, mass: 0, squaredMass: 0});
const unit = (x: number[]) => {
  let sumSq = 0;
  for (let i = 0; i < x.length; i++) sumSq += x[i] * x[i];
  const norm = Math.max(1e-12, Math.sqrt(sumSq));
  return x.map(n => n / norm);
};
export function dotProduct(a: ArrayLike<number>, b: ArrayLike<number>) {
  let sum = 0;
  for (let i = 0; i < a.length; i++) sum += a[i] * b[i];
  return sum;
}

export function numberContextBlocks(history: Draw[], items: Item[], order: number[]) {
  const rank = new Map(order.map((n, i) => [n, i]));
  const frequency = Array<number>(49).fill(0), special = Array<number>(49).fill(0);
  for (const row of history.slice(-20)) for (const n of row.numbers) frequency[n - 1]++;
  for (const row of history.slice(-40)) special[row.numbers[6] - 1]++;
  return [items.map(x => Math.log1p(Math.min(x.miss, 40))), items.map(x => Math.min(x.ratio, 3)),
    items.map(x => rank.get(x.n)! / 48), frequency, special,
    ...[1, 2].map(lag => items.map(x => Number(history.at(-lag)?.numbers.includes(x.n))))];
}

export function numberContext(history: Draw[], items: Item[], order: number[]) {
  return unit(numberContextBlocks(history, items, order).flatMap(block => {
    const mean = block.reduce((a, b) => a + b, 0) / 49;
    return unit(block.map(x => x - mean));
  }));
}

export function vectorPrediction(history: Draw[], items: Item[], order: number[], state: VectorState) {
  return predictFromVector(numberContext(history, items, order), order, state);
}

export function predictFromVector(context: number[], order: number[], state: VectorState,
  similarity: (a: number[], b: number[], index: number) => number = dotProduct) {
  const i = state.records.length;
  const candidates = state.records.map((record, index) => ({record, index}))
    .filter(x => x.index >= VECTOR_NEIGHBOR_WARMUP && x.index <= i - VECTOR_NEIGHBOR_SPACING)
    .map(x => ({...x, similarity: similarity(x.record.vector, context, x.index)}))
    .sort((a, b) => b.similarity - a.similarity || b.index - a.index);
  const neighbors: typeof candidates = [];
  for (const candidate of candidates) {
    if (neighbors.every(n => Math.abs(n.index - candidate.index) >= VECTOR_NEIGHBOR_SPACING)) neighbors.push(candidate);
    if (neighbors.length === 40) break;
  }
  const rawWeights = neighbors.map(n => Math.exp((n.similarity - neighbors[0].similarity) / VECTOR_WEIGHT_TEMPERATURE));
  const mass = rawWeights.reduce((a, b) => a + b, 0);
  const weights = rawWeights.map(w => w * neighbors.length / mass);
  const score = Array<number>(49).fill(1);
  neighbors.forEach((n, at) => {score[n.record.special - 1] += weights[at];});
  for (let n = 0; n < 49; n++) score[n] /= neighbors.length + 49;
  const rank = new Map(order.map((n, at) => [n, at]));
  const outgoing = order.slice(0, 32).sort((a, b) => score[a - 1] - score[b - 1] || rank.get(b)! - rank.get(a)!);
  const incoming = order.slice(32).sort((a, b) => score[b - 1] - score[a - 1] || rank.get(a)! - rank.get(b)!);
  const picks = order.slice(0, 32), swaps: VectorDetails['swaps'] = [];
  if (i >= VECTOR_SWAP_WARMUP) for (let k = 0; k < 4; k++) {
    const from = outgoing[k], to = incoming[k], advantage = score[to - 1] - score[from - 1];
    if (advantage < 0.003) break;
    picks[picks.indexOf(from)] = to; swaps.push({from, to, advantage});
  }
  const meanGain = state.mass >= 40 ? state.total / state.mass : null;
  const standardError = meanGain === null ? null : Math.sqrt(Math.max(0, state.square / state.mass - meanGain ** 2) / (state.mass ** 2 / state.squaredMass));
  const guardActive = meanGain !== null && standardError !== null && meanGain > 0.75 * standardError;
  const details: VectorDetails = {version: VECTOR_VERSION, samples: i, neighborCount: neighbors.length,
    effectiveNeighbors: weights.length ? neighbors.length ** 2 / weights.reduce((s, w) => s + w * w, 0) : 0,
    neighbors: neighbors.slice(0, 10).map((n, at) => ({year: n.record.year, No: n.record.No, similarity: n.similarity, weight: weights[at], special: n.record.special})),
    swaps, guardActive, meanGain, standardError};
  return {context, picks, guardedPicks: guardActive ? [...picks] : order.slice(0, 32), scores: score, ready: i >= VECTOR_SWAP_WARMUP, details};
}

export function scoreNeighborsFromSimilarities(
  indices: number[],
  similarities: ArrayLike<number>,
  specials: ArrayLike<number>,
  maxNeighbors: number,
  spacing: number,
  temperature: number = VECTOR_WEIGHT_TEMPERATURE,
  preSorted = false,
) {
  const ordered = preSorted ? indices : [...indices].sort((a, b) => similarities[b] - similarities[a] || b - a);
  const chosen: number[] = [];
  for (let p = 0; p < ordered.length; p++) {
    const idx = ordered[p];
    let separated = true;
    for (let q = 0; q < chosen.length; q++) {
      if (Math.abs(chosen[q] - idx) < spacing) {
        separated = false;
        break;
      }
    }
    if (separated) {
      chosen.push(idx);
      if (chosen.length === maxNeighbors) break;
    }
  }
  const scores = new Float64Array(49).fill(1);
  if (chosen.length > 0) {
    const topSim = similarities[chosen[0]];
    const rawWeights = new Float64Array(chosen.length);
    let mass = 0;
    for (let k = 0; k < chosen.length; k++) {
      const w = Math.exp((similarities[chosen[k]] - topSim) / temperature);
      rawWeights[k] = w;
      mass += w;
    }
    const scale = chosen.length / mass;
    for (let k = 0; k < chosen.length; k++) {
      scores[specials[chosen[k]] - 1] += rawWeights[k] * scale;
    }
  }
  const denom = chosen.length + 49;
  for (let n = 0; n < 49; n++) scores[n] /= denom;
  return {scores, neighborCount: chosen.length};
}

export function rankFromVectorScores(scores: ArrayLike<number>, items: Pick<Item, 'n' | 'miss'>[]) {
  return Array.from({length: 49}, (_, i) => i + 1).sort((a, b) => {
    const d = scores[b - 1] - scores[a - 1];
    if (Math.abs(d) > 1e-12) return d;
    return items[b - 1].miss - items[a - 1].miss || a - b;
  });
}

export function deoverlapVectorPrediction(
  context: ArrayLike<number>,
  items: Pick<Item, 'n' | 'miss'>[],
  state: VectorState,
) {
  const i = state.records.length;
  const maxIdx = i - DEOVERLAP_VECTOR_RULE.minLag;
  const indices: number[] = [];
  const similarities = new Float64Array(i);
  const specials = new Uint8Array(i);
  for (let idx = VECTOR_NEIGHBOR_WARMUP; idx <= maxIdx; idx++) {
    indices.push(idx);
    similarities[idx] = dotProduct(state.records[idx].vector, context);
    specials[idx] = state.records[idx].special;
  }
  const {scores, neighborCount} = scoreNeighborsFromSimilarities(
    indices,
    similarities,
    specials,
    DEOVERLAP_VECTOR_RULE.neighbors,
    DEOVERLAP_VECTOR_RULE.spacing,
    DEOVERLAP_VECTOR_RULE.temperature,
  );
  const order = rankFromVectorScores(scores, items);
  return {
    order,
    picks: order.slice(0, 32),
    scores,
    neighborCount,
    ready: i >= DEOVERLAP_VECTOR_RULE.warmup,
  };
}

export function midFreqNoSpecRanking(
  history: Draw[],
  items: Pick<Item, 'n' | 'miss'>[],
  vectorScores: ArrayLike<number>,
  vectorReady: boolean,
  window: number,
  specialPenalty: number,
) {
  const start = Math.max(0, history.length - window);
  const length = history.length - start;
  const freq = new Int32Array(49);
  const special = new Int32Array(49);
  for (let t = start; t < history.length; t++) {
    const nums = history[t].numbers;
    for (let k = 0; k < nums.length; k++) freq[nums[k] - 1]++;
    special[nums[6] - 1]++;
  }
  const mean = (length * 7) / 49;
  const dist = new Float64Array(49);
  for (let n = 0; n < 49; n++) dist[n] = Math.abs(freq[n] - mean) + specialPenalty * special[n];
  return Array.from({length: 49}, (_, i) => i + 1).sort((a, b) => {
    const d = dist[a - 1] - dist[b - 1];
    if (Math.abs(d) > 1e-12) return d;
    if (vectorReady) {
      const vd = vectorScores[b - 1] - vectorScores[a - 1];
      if (Math.abs(vd) > 1e-12) return vd;
    }
    return items[b - 1].miss - items[a - 1].miss || a - b;
  });
}

export function mid20NoSpecPrediction(
  history: Draw[],
  items: Pick<Item, 'n' | 'miss'>[],
  vectorScores: ArrayLike<number>,
  vectorReady: boolean,
) {
  return midFreqNoSpecRanking(
    history,
    items,
    vectorScores,
    vectorReady,
    MID20_NO_SPEC_RULE.window,
    MID20_NO_SPEC_RULE.specialPenalty,
  ).slice(0, 32);
}

export function mid15DeovPrediction(
  history: Draw[],
  items: Pick<Item, 'n' | 'miss'>[],
  deovScores: ArrayLike<number>,
  deovReady: boolean,
) {
  return midFreqNoSpecRanking(
    history,
    items,
    deovScores,
    deovReady,
    MID15_DEOV_RULE.window,
    MID15_DEOV_RULE.specialPenalty,
  ).slice(0, 32);
}

export function dualBlendPrediction(
  history: Draw[],
  items: Pick<Item, 'n' | 'miss'>[],
  deovOrder: number[],
  deovScores: ArrayLike<number>,
  deovReady: boolean,
) {
  const midOrder = midFreqNoSpecRanking(
    history,
    items,
    deovScores,
    deovReady,
    MID20_NO_SPEC_RULE.window,
    MID20_NO_SPEC_RULE.specialPenalty,
  );
  const rankMid = new Int32Array(49);
  const rankDeov = new Int32Array(49);
  for (let i = 0; i < 49; i++) {
    rankMid[midOrder[i] - 1] = i;
    rankDeov[deovOrder[i] - 1] = i;
  }
  const {midWeight, vectorWeight} = DUAL_BLEND_RULE;
  return Array.from({length: 49}, (_, i) => i + 1).sort((a, b) => {
    const sa = midWeight * rankMid[a - 1] + vectorWeight * rankDeov[a - 1];
    const sb = midWeight * rankMid[b - 1] + vectorWeight * rankDeov[b - 1];
    if (Math.abs(sa - sb) > 1e-12) return sa - sb;
    return a - b;
  }).slice(0, 32);
}

export function updateVectorState(state: VectorState, context: number[], actual: Draw, original: number[], rawPicks: number[]) {
  const special = actual.numbers[6], delta = Number(rawPicks.includes(special)) - Number(original.includes(special));
  const decay = 0.5 ** (1 / 30);
  state.total = state.total * decay + delta; state.square = state.square * decay + delta * delta;
  state.mass = state.mass * decay + 1; state.squaredMass = state.squaredMass * decay ** 2 + 1;
  state.records.push({vector: context, year: actual.year, No: actual.No, special});
}
