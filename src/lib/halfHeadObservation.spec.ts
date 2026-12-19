import {describe, expect, it} from 'vitest';
import {
  buildHalfHeadObservation,
  HALF_HEAD_CLASSES,
  HALF_HEAD_H1_CONFIG,
  HALF_HEAD_LABELS,
  HALF_HEAD_MODEL_KEYS,
  HALF_HEAD_THEORETICAL_MAX_NOT_RATE,
} from './halfHeadObservation';

function generateSyntheticHistory(count: number, year = 2026, seedInit = 20261219) {
  let seed = seedInit;
  return Array.from({length: count}, (_, index) => {
    const picked = new Set<number>();
    while (picked.size < 7) {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      picked.add((seed % 49) + 1);
    }
    const balls = [...picked];
    return {
      year,
      No: index + 1,
      ...Object.fromEntries(balls.map((num, pos) => [`n${pos + 1}`, num])),
    };
  });
}

describe('H1 10-class half-head (头数×单双) observation engine', () => {
  it('partitions all 49 numbers into 10 half-head classes with 0头双 as 4-ball minimum pool', () => {
    expect(HALF_HEAD_MODEL_KEYS).toEqual(['h1', 'prior']);
    expect(HALF_HEAD_LABELS).toHaveLength(10);
    const allNumbers = HALF_HEAD_CLASSES.flatMap(c => c.numbers);
    expect(allNumbers).toHaveLength(49);
    expect(new Set(allNumbers).size).toBe(49);
    expect(HALF_HEAD_CLASSES.reduce((sum, c) => sum + c.prior, 0)).toBeCloseTo(1, 10);
    expect(HALF_HEAD_THEORETICAL_MAX_NOT_RATE).toBeCloseTo(45 / 49, 10);

    const zeroEven = HALF_HEAD_CLASSES.find(c => c.label === '0头双');
    expect(zeroEven?.numbers).toEqual([2, 4, 6, 8]);
    expect(zeroEven?.ballCount).toBe(4);
    for (const cls of HALF_HEAD_CLASSES.filter(c => c.label !== '0头双')) {
      expect(cls.ballCount).toBe(5);
    }
  });

  it('produces strictly causal H1 primary and runner-up predictions and prioritizes 4-draw gaps', () => {
    const fullInput = generateSyntheticHistory(140);
    const before = buildHalfHeadObservation(fullInput.slice(0, 115));
    const after = buildHalfHeadObservation(fullInput);

    const currentRow = before.current;
    const settledRow = after.rows.find(row => row.targetNo === 116);
    expect(currentRow?.targetNo).toBe(116);
    expect(settledRow).toBeDefined();
    expect(currentRow?.windowComplete).toBe(true);
    expect(currentRow?.forecasts.h1).toEqual(settledRow?.forecasts.h1);

    for (const row of after.rows) {
      const f = row.forecasts.h1;
      expect(f.ranked).toHaveLength(10);
      expect(f.pickLabel).toBe(f.ranked[0].label);
      expect(f.runnerUpLabel).toBe(f.ranked[1].label);
      expect(f.pickLabel).not.toBe(f.runnerUpLabel);
      expect(row.forecasts.prior.pickLabel).toBe('0头双');
      if (f.gap4Count > 0) {
        expect(f.ranked[0].isGap4).toBe(true);
        expect(['gap4', 'strong-gap5']).toContain(f.triggerMode);
      } else {
        expect(f.triggerMode).toBe('spec30-hot');
      }
    }

    const actualSpecial = fullInput[115].n7;
    expect(settledRow?.actual?.specialNumber).toBe(actualSpecial);
    expect(settledRow?.results.h1).toBe(settledRow?.actual?.specialLabel !== currentRow?.forecasts.h1.pickLabel);
    expect(settledRow?.runnerUpResult).toBe(
      settledRow?.actual?.specialLabel !== currentRow?.forecasts.h1.runnerUpLabel,
    );
    expect(after.runnerUpTotals.count).toBe(after.totals.h1.count);
    expect(after.bothExcludedTotals.count).toBe(after.totals.h1.count);
    expect(after.triggerStats.gap4Any.count + after.triggerStats.fallback.count).toBe(after.totals.h1.count);
    expect(before.current?.runnerUpResult).toBeNull();
  });

  it('supports cross-year history so 2026 starts cleanly at period 1 without warmup loss', () => {
    const y2025 = generateSyntheticHistory(365, 2025, 112233);
    const y2026 = generateSyntheticHistory(80, 2026, 445566);
    const result = buildHalfHeadObservation([...y2025, ...y2026]);

    expect(result.validCount).toBe(80);
    expect(result.crossYearCount).toBe(445);
    expect(result.totals.h1.count).toBe(80);
    expect(result.rows[0].targetNo).toBe(1);
    expect(result.yearBreakdowns.map(y => y.year)).toEqual([2025, 2026]);
    expect(result.allHistoryTotals.h1.count).toBe(445 - HALF_HEAD_H1_CONFIG.warmupWindow);
  });

  it('excludes non-contiguous windows containing missing or duplicate periods from backtest totals', () => {
    const input = generateSyntheticHistory(90, 2026, 778899);
    const modified = input.filter(r => r.No !== 70);
    modified.push({...input[74]});

    const result = buildHalfHeadObservation(modified);
    expect(result.integrity.duplicatePeriods).toBe(1);
    expect(result.integrity.missingOrInvalidPeriods).toBe(2);
    expect(result.current?.windowComplete).toBe(false);

    const afterGapRow = result.rows.find(r => r.targetNo === 78);
    expect(afterGapRow?.windowComplete).toBe(false);
    expect(afterGapRow?.results.h1).toBeNull();
    expect(afterGapRow?.runnerUpResult).toBeNull();
  });
});
