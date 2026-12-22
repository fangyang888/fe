import {describe, expect, it} from 'vitest';
import {
  buildFiveNoHit,
  FIVE_NO_HIT_VERSION,
  simulateFiveNoHitSnowball,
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

describe('buildFiveNoHit Every-Draw Single-Bet (U12-H90 + Unit85) + Pure79/65 engine', () => {
  it('outputs valid nested 5/6/7 distinct picks for every, pureEvery, and pureGreen', () => {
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
    expect(res.current.anchorVotes?.length).toBe(12);

    for (const row of [...res.rows, res.current]) {
      // Primary every-draw nested 5/6/7
      expect(row.picks5).toHaveLength(5);
      expect(row.picks6).toHaveLength(6);
      expect(row.picks7).toHaveLength(7);
      expect(new Set(row.picks7).size).toBe(7);
      expect(row.picks5.every(n => row.picks6.includes(n))).toBe(true);
      expect(row.picks6.every(n => row.picks7.includes(n))).toBe(true);
      expect(row.picks6.includes(row.extra6)).toBe(true);
      expect(row.picks5.includes(row.extra6)).toBe(false);
      expect(row.picks7.includes(row.extra7)).toBe(true);
      expect(row.picks6.includes(row.extra7)).toBe(false);

      // Pure79 every-draw and Pure65 green strictly exclude recent 3 draws
      const recent3 = new Set(row.dropBrief.excludedRecent3Numbers);
      expect(row.pureEveryPicks5).toHaveLength(5);
      expect(row.pureEveryPicks6).toHaveLength(6);
      expect(row.pureEveryPicks7).toHaveLength(7);
      expect(new Set(row.pureEveryPicks7).size).toBe(7);
      expect(row.pureEveryPicks5.every(n => row.pureEveryPicks6.includes(n))).toBe(true);
      expect(row.pureEveryPicks6.every(n => row.pureEveryPicks7.includes(n))).toBe(true);
      expect(row.pureEveryPicks5.every(n => !recent3.has(n))).toBe(true);

      expect(row.pureGreenPicks5).toHaveLength(5);
      expect(row.pureGreenPicks5.every(n => !recent3.has(n))).toBe(true);
    }

    expect(res.current.sniperReady).toBe(true);
    expect(res.current.pureGreenThreshold80).not.toBeNull();
  });

  it('is strictly causal: truncated forecast equals full-history replay for all three modes', () => {
    const fullHistory = generateSyntheticHistory([
      {year: 2025, count: 365},
      {year: 2026, count: 160},
    ]);
    const cut = 365 + 145;
    const before = buildFiveNoHit(fullHistory.slice(0, cut));
    const after = buildFiveNoHit(fullHistory);

    expect(before.current.year).toBe(2026);
    expect(before.current.No).toBe(146);

    const settled = after.rows.find(r => r.year === 2026 && r.No === 146);
    expect(settled).toBeDefined();

    expect(before.current.picks5).toEqual(settled?.picks5);
    expect(before.current.picks6).toEqual(settled?.picks6);
    expect(before.current.picks7).toEqual(settled?.picks7);

    expect(before.current.pureEveryPicks5).toEqual(settled?.pureEveryPicks5);
    expect(before.current.pureEveryPicks6).toEqual(settled?.pureEveryPicks6);
    expect(before.current.pureEveryPicks7).toEqual(settled?.pureEveryPicks7);

    expect(before.current.pureGreenPicks5).toEqual(settled?.pureGreenPicks5);
    expect(before.current.pureGreenSignal).toEqual(settled?.pureGreenSignal);
    expect(before.current.pureGreenMinScore).toBeCloseTo(settled?.pureGreenMinScore ?? 0, 10);

    const actual = Array.from({length: 7}, (_, i) => Number(fullHistory[cut][`n${i + 1}`]));
    const actSet = new Set(actual);
    expect(settled?.hit5).toBe(before.current.picks5.every(n => !actSet.has(n)));
    expect(settled?.pureEveryHit5).toBe(before.current.pureEveryPicks5.every(n => !actSet.has(n)));
    expect(settled?.pureGreenHit5).toBe(before.current.pureGreenPicks5.every(n => !actSet.has(n)));
  });

  it('simulates 2-step win-streak snowball accurately without martingaling on losses', () => {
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
