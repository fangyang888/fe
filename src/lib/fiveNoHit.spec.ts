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

describe('buildFiveNoHit multi-algorithm 5/6/7-no-hit engine', () => {
  it('always outputs valid nested 5/6/7 distinct picks and 3x2 algorithm slots', () => {
    const history = generateSyntheticHistory([{year: 2025, count: 340}]);
    const res = buildFiveNoHit(history);

    expect(res.version).toBe(FIVE_NO_HIT_VERSION);
    expect(res.target).toEqual({year: 2025, No: 341});
    expect(res.canRecordForward).toBe(true);
    expect(res.rows.length).toBe(340 - 290);

    for (const row of [...res.rows, res.current]) {
      for (const mode of ['m4', 'stat3'] as const) {
        const out = row.modes[mode];
        expect(out.algos).toHaveLength(3);
        for (const slot of out.algos) {
          expect(slot.picks).toHaveLength(2);
          expect(new Set(slot.picks).size).toBe(2);
          expect(slot.picks.every(n => n >= 1 && n <= 49)).toBe(true);
        }
        expect(out.picks5).toHaveLength(5);
        expect(out.picks6).toHaveLength(6);
        expect(out.picks7).toHaveLength(7);
        expect(new Set(out.picks7).size).toBe(7);
        expect(out.picks5.every(n => out.picks6.includes(n))).toBe(true);
        expect(out.picks6.every(n => out.picks7.includes(n))).toBe(true);
        expect(out.picks6.includes(out.extra6)).toBe(true);
        expect(out.picks5.includes(out.extra6)).toBe(false);
        expect(out.picks7.includes(out.extra7)).toBe(true);
        expect(out.picks6.includes(out.extra7)).toBe(false);
      }
    }
    expect(res.current.anchorVotes).toHaveLength(23);
  });

  it('is strictly causal: truncated forecast equals full-history replay for the same draw', () => {
    const fullHistory = generateSyntheticHistory([
      {year: 2025, count: 365},
      {year: 2026, count: 40},
    ]);
    const cut = 365 + 25; // through 2026-025, predicting 2026-026
    const before = buildFiveNoHit(fullHistory.slice(0, cut));
    const after = buildFiveNoHit(fullHistory);

    expect(before.current.year).toBe(2026);
    expect(before.current.No).toBe(26);

    const settled = after.rows.find(r => r.year === 2026 && r.No === 26);
    expect(settled).toBeDefined();
    expect(before.current.modes.m4).toEqual(settled?.modes.m4);
    expect(before.current.modes.stat3).toEqual(settled?.modes.stat3);
    expect(before.current.colorTail).toEqual(settled?.colorTail);

    const actual = Array.from({length: 7}, (_, i) => Number(fullHistory[cut][`n${i + 1}`]));
    const actSet = new Set(actual);
    expect(settled?.hits.m4.hit5).toBe(before.current.modes.m4.picks5.every(n => !actSet.has(n)));
    expect(settled?.hits.m4.hit6).toBe(before.current.modes.m4.picks6.every(n => !actSet.has(n)));
    expect(settled?.hits.m4.hit7).toBe(before.current.modes.m4.picks7.every(n => !actSet.has(n)));
  });

  it('simulates 2-step win-streak snowball accurately without martingaling on losses', () => {
    // Win, Win -> +1.1 + 2.1*1.1 = +3.41, then reset to 1x; Loss -> -1.0; Win, Loss -> +1.1 - 2.1 = -1.0
    const stats = simulateFiveNoHitSnowball([true, true, false, true, false], 2.1);
    expect(stats.flatNet).toBeCloseTo(3 * 1.1 - 2, 6);
    expect(stats.snow2Net).toBeCloseTo(1.1 + 2.1 * 1.1 - 1.0 + 1.1 - 2.1, 6);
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
