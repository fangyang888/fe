import {describe, expect, it} from 'vitest';
import {
  buildColorParityObservation,
  COLOR_PARITY_C6_CONFIG,
  HALF_WAVE_CLASSES,
  HALF_WAVE_LABELS,
  HALF_WAVE_THEORETICAL_MAX_NOT_RATE,
  MODEL_KEYS,
  standardColorForNumber,
} from './colorParityObservation';

function generateSyntheticHistory(count: number, year = 2026, seedInit = 20261127, withNumberInfos = true) {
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
      ...(withNumberInfos
        ? {
            numberInfos: balls.map(num => ({
              number: num,
              color: standardColorForNumber(num)!,
              zodiac: '马',
            })),
          }
        : {}),
    };
  });
}

describe('C6 6-class half-wave color-parity observation engine', () => {
  it('exposes c6 and prior models across all 6 half-waves and marks 9-ball classes as forbidden', () => {
    expect(MODEL_KEYS).toEqual(['c6', 'prior']);
    expect(HALF_WAVE_LABELS).toEqual(['红单', '红双', '绿单', '绿双', '蓝单', '蓝双']);
    const allNumbers = HALF_WAVE_CLASSES.flatMap(c => c.numbers);
    expect(allNumbers).toHaveLength(49);
    expect(new Set(allNumbers).size).toBe(49);
    expect(HALF_WAVE_CLASSES.reduce((sum, c) => sum + c.prior, 0)).toBeCloseTo(1, 10);
    expect(HALF_WAVE_THEORETICAL_MAX_NOT_RATE).toBeCloseTo(42 / 49, 10);

    const forbidden = HALF_WAVE_CLASSES.filter(c => c.forbiddenForC6).map(c => c.label);
    expect(forbidden).toEqual(['红双', '绿单']);
  });

  it('produces strictly causal C6 predictions and never picks 9-ball half-waves', () => {
    const fullInput = generateSyntheticHistory(140);
    const before = buildColorParityObservation(fullInput.slice(0, 115));
    const after = buildColorParityObservation(fullInput);

    const currentRow = before.current;
    const settledRow = after.rows.find(row => row.targetNo === 116);
    expect(currentRow?.targetNo).toBe(116);
    expect(settledRow).toBeDefined();
    expect(currentRow?.windowComplete).toBe(true);
    expect(currentRow?.ballDetails).toHaveLength(49);

    for (const model of MODEL_KEYS) {
      expect(settledRow?.forecasts[model]).toEqual(currentRow?.forecasts[model]);
      const forecast = currentRow!.forecasts[model];
      expect(forecast.probs).toHaveLength(6);
      expect(forecast.probs.reduce((sum, p) => sum + p, 0)).toBeCloseTo(1, 8);
      expect(forecast.pickLabel).toBe(forecast.ranked[0].label);
      expect(HALF_WAVE_LABELS).toContain(forecast.pickLabel);
    }

    // C6 must never select 9-ball classes across all rows.
    for (const row of after.rows) {
      expect(['红双', '绿单']).not.toContain(row.forecasts.c6.pickLabel);
      expect(row.forecasts.c6.ranked[0].ballCount).toBeLessThanOrEqual(COLOR_PARITY_C6_CONFIG.maxAllowedBalls);
      expect(row.forecasts.prior.pickLabel).toBe('绿双');
    }

    const actualSpecial = fullInput[115].n7;
    expect(settledRow?.actual?.specialNumber).toBe(actualSpecial);
    expect(settledRow?.results.c6).toBe(
      settledRow?.actual?.specialLabel !== currentRow?.forecasts.c6.pickLabel,
    );
  });

  it('supports cross-year history without numberInfos so 2026 starts at period 1', () => {
    const y2025 = generateSyntheticHistory(365, 2025, 99123, false);
    const y2026 = generateSyntheticHistory(80, 2026, 44556, true);
    const result = buildColorParityObservation([...y2025, ...y2026]);

    expect(result.validCount).toBe(80);
    expect(result.crossYearCount).toBe(445);
    expect(result.totals.c6.count).toBe(80);
    expect(result.rows[0].targetNo).toBe(1);
    expect(result.yearBreakdowns.map(y => y.year)).toEqual([2025, 2026]);
    expect(result.allHistoryTotals.c6.count).toBe(425);
  });

  it('handles missing and duplicate periods cleanly without contaminating contiguous backtest', () => {
    const input = generateSyntheticHistory(80, 2026, 77331, true).map(row => ({
      ...row,
      number_infos: JSON.stringify(row.numberInfos),
    }));
    const modified = input.filter(r => r.No !== 70);
    modified.push({...input[74]});

    const result = buildColorParityObservation(modified);
    expect(result.integrity.duplicatePeriods).toBe(1);
    expect(result.integrity.missingOrInvalidPeriods).toBe(2);
    expect(result.current?.windowComplete).toBe(false);
    expect(result.current?.forecasts.c6.pickLabel).toBeDefined();
    expect(['红双', '绿单']).not.toContain(result.current?.forecasts.c6.pickLabel);
    // Settled rows after gap within 20 draws should be excluded from strict stats
    const afterGapRow = result.rows.find(r => r.targetNo === 78);
    expect(afterGapRow?.windowComplete).toBe(false);
    expect(afterGapRow?.results.c6).toBeNull();
  });
});
