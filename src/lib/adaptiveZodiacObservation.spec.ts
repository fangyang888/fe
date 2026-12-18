import {describe, expect, it} from 'vitest';
import {buildAdaptiveZodiacObservation, ZODIACS} from './adaptiveZodiacObservation';
import {selectVectorZodiacScheme, zodiacForNumber, ZODIAC_VECTOR_WINDOWS} from './vectorZodiacObservation';

function history(count: number) {
  let seed = 1677;
  return Array.from({length: count}, (_, index) => {
    const numbers = new Set<number>();
    while (numbers.size < 7) {
      seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
      numbers.add(seed % 49 + 1);
    }
    const balls = [...numbers];
    const mapping = ZODIACS.indexOf(index < 47 ? '蛇' : '马');
    return {
      year: 2026, No: index + 1,
      ...Object.fromEntries(balls.map((number, position) => [`n${position + 1}`, number])),
      numberInfos: balls.map(number => ({number, zodiac: zodiacForNumber(mapping, number)})),
    };
  });
}

describe('independent zodiac vector replay', () => {
  it('selects three distinct zodiac signs using only data before the target issue', () => {
    const input = history(190);
    const before = buildAdaptiveZodiacObservation(input.slice(0, 165));
    const after = buildAdaptiveZodiacObservation(input);
    const forecast = before.current?.vector;
    expect(forecast?.selected).toHaveLength(3);
    expect(new Set(forecast?.selected).size).toBe(3);
    expect(forecast?.scores).toHaveLength(12);
    expect(forecast?.scores.reduce((sum, row) => sum + row.score, 0)).toBeCloseTo(1);
    expect(forecast?.windows.map(window => window.lookback)).toEqual(ZODIAC_VECTOR_WINDOWS.map(window => window.lookback));
    expect(forecast?.windows.every(window => window.nearest.every(row => row.No < 166 - window.lookback))).toBe(true);
    const settled = after.rows.find(row => row.targetNo === 166);
    expect(settled?.vector).toEqual(forecast);
    expect(settled?.vectorDecision?.forecasts).toEqual(before.current?.vectorDecision?.forecasts);
    expect(settled?.vectorDecision?.recent).toEqual(before.current?.vectorDecision?.recent);
    expect(settled?.vectorDecision?.scheme).toEqual(before.current?.vectorDecision?.scheme);
    expect(settled?.vectorSuccess).toBe(!forecast?.selected.includes(input[165].numberInfos[6].zodiac));
    expect(after.vectorTotal.count).toBe(40);
  });

  it('pauses the vector forecast when a recent regular ball is missing while preserving the legacy result', () => {
    const input = history(165);
    input[164].numberInfos[0].number = 0;
    const observation = buildAdaptiveZodiacObservation(input);
    expect(observation.integrity.vectorMissingMetadata).toBe(1);
    expect(observation.current?.vector).toBeNull();
    expect(observation.current?.selected).toHaveLength(3);
  });

  it('uses the original vector window when the long window is unavailable', () => {
    const input = history(165);
    input[135].numberInfos[0].number = 0;
    const observation = buildAdaptiveZodiacObservation(input);
    expect(observation.current?.vector?.windows.map(window => window.lookback)).toEqual([ZODIAC_VECTOR_WINDOWS[1].lookback]);
    expect(observation.current?.vector?.selected).toHaveLength(3);
  });

  it('switches only when short wins strictly more of the previous 20 comparable periods', () => {
    expect(selectVectorZodiacScheme({count: 20, learningWins: 16, shortWins: 18})).toBe('short');
    expect(selectVectorZodiacScheme({count: 20, learningWins: 17, shortWins: 16})).toBe('learning');
    expect(selectVectorZodiacScheme({count: 20, learningWins: 17, shortWins: 17})).toBe('learning');
    expect(selectVectorZodiacScheme({count: 19, learningWins: 16, shortWins: 18})).toBe('learning');
  });

  it('computes cross-year A6 and A3 without altering 2026 adaptive observation and always avoids the 5-ball zodiac', () => {
    let seed = 8821;
    const prevYear = Array.from({length: 365}, (_, index) => {
      const numbers = new Set<number>();
      while (numbers.size < 7) {
        seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0;
        numbers.add(seed % 49 + 1);
      }
      const balls = [...numbers];
      // Earlier years intentionally omit numberInfos to match production DB schema.
      return {
        year: 2025,
        No: index + 1,
        ...Object.fromEntries(balls.map((number, position) => [`n${position + 1}`, number])),
      };
    });

    const curYear = history(190);
    const only2026 = buildAdaptiveZodiacObservation(curYear);
    const before = buildAdaptiveZodiacObservation([...prevYear, ...curYear.slice(0, 165)]);
    const after = buildAdaptiveZodiacObservation([...prevYear, ...curYear]);

    // 1. Zero-change guarantee for 15-period adaptive observation and legacy vector
    expect(after.integrity.rejected).toBe(0);
    expect(after.total).toEqual(only2026.total);
    expect(after.rows.map(r => r.selected)).toEqual(only2026.rows.map(r => r.selected));
    expect(after.rows.map(r => r.choice)).toEqual(only2026.rows.map(r => r.choice));
    expect(after.rows.map(r => r.vector?.selected ?? null)).toEqual(only2026.rows.map(r => r.vector?.selected ?? null));

    // 2. Strict causality and 5-ball zodiac avoidance for A6 and A3
    const forecast = before.current?.crossVector;
    expect(forecast).not.toBeNull();
    expect(forecast?.a6.selected).toHaveLength(3);
    expect(forecast?.a3.selected).toHaveLength(3);
    expect(new Set(forecast?.a6.selected).size).toBe(3);
    expect(new Set(forecast?.a3.selected).size).toBe(3);
    expect(forecast?.a6.selected).not.toContain('马');
    expect(forecast?.a3.selected).not.toContain('马');
    expect(forecast?.a6.libraryCount).toBeGreaterThan(365);

    const settled = after.rows.find(row => row.targetNo === 166);
    expect(settled?.crossVector?.a6).toEqual(forecast?.a6);
    expect(settled?.crossVector?.a3).toEqual(forecast?.a3);
    expect(settled?.a6Success).toBe(!forecast?.a6.selected.includes(curYear[165].numberInfos[6].zodiac));
    expect(settled?.a3Success).toBe(!forecast?.a3.selected.includes(curYear[165].numberInfos[6].zodiac));
    expect(after.a6Total.count).toBe(40);
    expect(after.a3Total.count).toBe(40);
    expect(after.a6Total.positions).toHaveLength(3);
    expect(after.a3Total.positions).toHaveLength(3);
  });
});
