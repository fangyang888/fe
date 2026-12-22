import {describe, expect, it} from 'vitest';
import {
  buildFiveNoHit,
  FIVE_NO_HIT_VERSION,
  simulateFiveNoHitSnowball,
  simulateSplitHedge,
} from './fiveNoHit';

function generateSyntheticHistory(
  specs: Array<{year: number; count: number}>,
  seedInit = 20261222,
) {
  let seed = seedInit;
  const rows: Array<Record<string, unknown>> = [];
  for (const spec of specs) {
    for (let no = 1; no <= spec.count; no++) {
      const picked = new Set<number>();
      while (picked.size < 7) {
        seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
        picked.add((seed % 49) + 1);
      }
      const balls = [...picked];
      rows.push({
        year: spec.year,
        No: no,
        ...Object.fromEntries(balls.map((n, idx) => [`n${idx + 1}`, n])),
      });
    }
  }
  return rows;
}

describe('buildFiveNoHit Dual-Core M4+Unit60 Split-Hedge + Unit56 Green-Light engine', () => {
  it('outputs valid nested A 5/6/7, strictly disjoint B 5 (excluding recent 3 draws), and preserved green 5/6/7', () => {
    const history = generateSyntheticHistory([
      {year: 2025, count: 365},
      {year: 2026, count: 140},
    ]);
    const res = buildFiveNoHit(history);

    expect(res.version).toBe(FIVE_NO_HIT_VERSION);
    expect(res.target).toEqual({year: 2026, No: 141});
    expect(res.canRecordForward).toBe(true);
    expect(res.rows.length).toBe(365 + 140 - 290);
    expect(res.topPositiveRules.length).toBeGreaterThan(0);
    expect(res.topNegativeRules.length).toBeGreaterThan(0);
    expect(res.current.anchorVotes?.length).toBe(23);

    for (const row of [...res.rows, res.current]) {
      // Group A: nested distinct 5 / 6 / 7
      expect(row.groupAPicks5).toHaveLength(5);
      expect(row.groupAPicks6).toHaveLength(6);
      expect(row.groupAPicks7).toHaveLength(7);
      expect(new Set(row.groupAPicks7).size).toBe(7);
      expect(row.groupAPicks5.every(n => row.groupAPicks6.includes(n))).toBe(true);
      expect(row.groupAPicks6.every(n => row.groupAPicks7.includes(n))).toBe(true);
      expect(row.groupAPicks6.includes(row.groupAExtra6)).toBe(true);
      expect(row.groupAPicks5.includes(row.groupAExtra6)).toBe(false);
      expect(row.groupAPicks7.includes(row.groupAExtra7)).toBe(true);
      expect(row.groupAPicks6.includes(row.groupAExtra7)).toBe(false);

      // Group B: strictly disjoint from Group A 5-picks AND excludes recent 3 draws
      expect(row.groupBPicks5).toHaveLength(5);
      expect(new Set(row.groupBPicks5).size).toBe(5);
      expect(row.groupBPicks5.every(n => !row.groupAPicks5.includes(n))).toBe(true);
      const recent3 = new Set(row.dropBrief.excludedRecent3Numbers);
      expect(row.groupBPicks5.every(n => !recent3.has(n))).toBe(true);

      // Preserved Unit56 Green-Light tab: nested distinct 5 / 6 / 7 & excludes recent 3 draws
      expect(row.greenBands).toHaveLength(3);
      expect(row.greenPicks5).toHaveLength(5);
      expect(row.greenPicks6).toHaveLength(6);
      expect(row.greenPicks7).toHaveLength(7);
      expect(new Set(row.greenPicks7).size).toBe(7);
      expect(row.greenPicks5.every(n => row.greenPicks6.includes(n))).toBe(true);
      expect(row.greenPicks6.every(n => row.greenPicks7.includes(n))).toBe(true);
      expect(row.greenPicks5.every(n => !recent3.has(n))).toBe(true);
      expect(row.greenPicks6.every(n => !recent3.has(n))).toBe(true);
    }

    expect(res.current.sniperReady).toBe(true);
    expect(res.current.greenThreshold80).not.toBeNull();
  });

  it('is strictly causal: truncated forecast equals full-history replay for both hedge and green outputs', () => {
    const fullHistory = generateSyntheticHistory([
      {year: 2025, count: 365},
      {year: 2026, count: 160},
    ]);
    const cut = 365 + 145; // through 2026-145, predicting 2026-146
    const before = buildFiveNoHit(fullHistory.slice(0, cut));
    const after = buildFiveNoHit(fullHistory);

    expect(before.current.year).toBe(2026);
    expect(before.current.No).toBe(146);

    const settled = after.rows.find(r => r.year === 2026 && r.No === 146);
    expect(settled).toBeDefined();
    expect(before.current.groupAPicks5).toEqual(settled?.groupAPicks5);
    expect(before.current.groupAPicks6).toEqual(settled?.groupAPicks6);
    expect(before.current.groupAPicks7).toEqual(settled?.groupAPicks7);
    expect(before.current.groupBPicks5).toEqual(settled?.groupBPicks5);

    expect(before.current.greenPicks5).toEqual(settled?.greenPicks5);
    expect(before.current.greenPicks6).toEqual(settled?.greenPicks6);
    expect(before.current.greenPicks7).toEqual(settled?.greenPicks7);
    expect(before.current.greenSignal).toEqual(settled?.greenSignal);
    expect(before.current.greenResonanceScore).toBeCloseTo(settled?.greenResonanceScore ?? 0, 10);
    expect(before.current.greenThreshold80).toBeCloseTo(settled?.greenThreshold80 ?? 0, 10);

    const actual = Array.from({length: 7}, (_, i) => Number(fullHistory[cut][`n${i + 1}`]));
    const actSet = new Set(actual);
    const expectA5 = before.current.groupAPicks5.every(n => !actSet.has(n));
    const expectB5 = before.current.groupBPicks5.every(n => !actSet.has(n));
    expect(settled?.hitA5).toBe(expectA5);
    expect(settled?.hitB5).toBe(expectB5);
    expect(settled?.hedgeWinCount).toBe((expectA5 ? 1 : 0) + (expectB5 ? 1 : 0));
    expect(settled?.greenHit5).toBe(before.current.greenPicks5.every(n => !actSet.has(n)));
  });

  it('simulates 0.5/0.5 split hedge and 2-step win-streak snowball accurately', () => {
    const hedge = simulateSplitHedge(
      [
        {hitA: true, hitB: true}, // +1.10
        {hitA: true, hitB: false}, // +0.05
        {hitA: false, hitB: false}, // -1.00
        {hitA: false, hitB: false}, // -1.00 (2-streak full loss)
        {hitA: false, hitB: true}, // +0.05
      ],
      2.1,
    );
    expect(hedge.bothHit).toBe(1);
    expect(hedge.oneHit).toBe(2);
    expect(hedge.bothMiss).toBe(2);
    expect(hedge.noLossRate).toBeCloseTo(3 / 5, 6);
    expect(hedge.longestFullLoss).toBe(2);
    expect(hedge.currentNoLoss).toBe(1);
    expect(hedge.netAtOdds).toBeCloseTo(1.1 + 0.05 - 1 - 1 + 0.05, 6);
    expect(hedge.maxDDAtOdds).toBeCloseTo(2.0, 6);

    const snow = simulateFiveNoHitSnowball([true, true, false, true, false], 2.1);
    expect(snow.flatNet).toBeCloseTo(3 * 1.1 - 2, 6);
    expect(snow.snow2Net).toBeCloseTo(1.1 + 2.1 * 1.1 - 1.0 + 1.1 - 2.1, 6);
  });

  it('disables forward recording when history has a missing period gap', () => {
    const history = generateSyntheticHistory([{year: 2025, count: 340}], 778899);
    const broken = history.filter(r => r.No !== 330);
    const res = buildFiveNoHit(broken);
    expect(res.integrity.missingPeriods).toBe(1);
    expect(res.integrity.droppedAfterGap).toBe(10);
    expect(res.latest).toEqual({year: 2025, No: 329});
    expect(res.canRecordForward).toBe(false);
  });
});
