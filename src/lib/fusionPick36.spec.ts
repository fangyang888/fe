import {describe, expect, it} from 'vitest';
import {
  buildFusionPick36,
  computeTieredStakePlan,
  FUSION_EXCLUDE_COUNT,
  FUSION_PICK_COUNT,
  FUSION_PICK36_VERSION,
} from './fusionPick36';
import {standardColorForNumber} from './colorParityObservation';
import {zodiacForNumber} from './vectorZodiacObservation';

function generateSyntheticHistory(
  specs: Array<{year: number; count: number; mapping: number}>,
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
        numberInfos: balls.map(n => ({
          number: n,
          color: standardColorForNumber(n)!,
          zodiac: zodiacForNumber(spec.mapping, n),
        })),
      });
    }
  }
  return rows;
}

describe('buildFusionPick36 multi-signal 36-number engine', () => {
  it('always outputs exact 36 kept + 13 excluded complementary partitions covering 1..49', () => {
    const history = generateSyntheticHistory([{year: 2025, count: 160, mapping: 5}]);
    const result = buildFusionPick36(history);

    expect(result.version).toBe(FUSION_PICK36_VERSION);
    expect(result.pickCount).toBe(FUSION_PICK_COUNT);
    expect(result.excludeCount).toBe(FUSION_EXCLUDE_COUNT);
    expect(result.target).toEqual({year: 2025, No: 161});
    expect(result.canRecordForward).toBe(true);

    for (const row of [...result.rows, result.current]) {
      for (const mode of ['full5', 'stat4'] as const) {
        const {
          picks,
          excluded,
          secondaryFilterNumbers,
          filteredOutDuplicates,
          pureFinalPicks,
          corePicks,
          protectionPicks,
        } = row.modes[mode];
        expect(picks).toHaveLength(36);
        expect(excluded).toHaveLength(13);
        const union = new Set([...picks, ...excluded]);
        expect(union.size).toBe(49);
        expect(Math.min(...union)).toBe(1);
        expect(Math.max(...union)).toBe(49);
        // Scheme A final picks + filtered duplicates reconstruct exact 36 picks and stay disjoint from anchor+head (full5) / head (stat4)
        expect(pureFinalPicks.length + filteredOutDuplicates.length).toBe(36);
        const filterSet = new Set(secondaryFilterNumbers);
        expect(pureFinalPicks.every(n => !filterSet.has(n))).toBe(true);
        expect(filteredOutDuplicates.every(n => filterSet.has(n))).toBe(true);
        expect(new Set([...pureFinalPicks, ...filteredOutDuplicates]).size).toBe(36);
        // Core (<=0 net kill votes, including shielded balls) + protection (>0 net kill votes) partition pureFinalPicks cleanly
        expect(corePicks.length + protectionPicks.length).toBe(pureFinalPicks.length);
        expect([...corePicks, ...protectionPicks].sort((a, b) => a - b)).toEqual(pureFinalPicks);
      }
      expect(row.mid15Picks).toHaveLength(36);
      if (row.windowComplete) {
        expect(row.signals.anchors).toHaveLength(7);
      } else {
        expect(row.signals.anchors.length).toBeLessThanOrEqual(7);
      }
      expect(row.signals.coreAnchorNumbers.length).toBeLessThanOrEqual(4);
      expect(row.signals.mirrorTop2.length).toBeLessThanOrEqual(2);
      expect(row.signals.specGap34Numbers.length).toBeLessThanOrEqual(2);
    }
    expect(result.current.ballDetails).toHaveLength(49);
    // Verify current ballDetails net vote counts match core/protection split
    const detailsByNum = new Map(result.current.ballDetails!.map(d => [d.number, d]));
    expect(result.current.modes.full5.corePicks.every(n => (detailsByNum.get(n)?.full5Votes ?? 1) <= 0)).toBe(
      true,
    );
    expect(
      result.current.modes.full5.protectionPicks.every(n => (detailsByNum.get(n)?.full5Votes ?? 0) > 0),
    ).toBe(true);
    expect(result.executionGuide.full5.recent20Count).toBeLessThanOrEqual(20);
    expect(result.layerWeights).toHaveLength(10);
    expect(result.layerWeights.every(w => w.dynamicWeight > 0)).toBe(true);
  });

  it('computes exact break-even tiered protection stake plan', () => {
    const plan = computeTieredStakePlan({
      coreCount: 29,
      protectionCount: 4,
      odds: 48.5,
      coreUnitStake: 100,
    });
    expect(plan.protectionRatio).toBeCloseTo(29 / 44.5, 6);
    expect(plan.netIfProtectionHit).toBeCloseTo(0, 6);
    expect(plan.totalStake).toBeLessThan(plan.equalTotalStake);
    expect(plan.netIfCoreHit).toBeGreaterThan(48.5 * 100 - 33 * 100);

    const zeroProt = computeTieredStakePlan({
      coreCount: 33,
      protectionCount: 0,
      odds: 48.5,
      coreUnitStake: 100,
    });
    expect(zeroProt.protectionRatio).toBe(0);
    expect(zeroProt.totalStake).toBe(3300);
    expect(zeroProt.savedStake).toBe(0);
  });

  it('is strictly causal: truncated prediction matches full-history replay for the same draw', () => {
    const fullHistory = generateSyntheticHistory([
      {year: 2025, count: 365, mapping: 5},
      {year: 2026, count: 185, mapping: 6},
    ]);
    const cutIndex = 365 + 170; // through 2026-170, predicting 2026-171
    const before = buildFusionPick36(fullHistory.slice(0, cutIndex));
    const after = buildFusionPick36(fullHistory);

    expect(before.current.year).toBe(2026);
    expect(before.current.No).toBe(171);
    expect(before.current.hasAdaptiveZodiac).toBe(true);
    expect(before.current.signals.anchors).toHaveLength(7);
    expect(before.current.signals.fnh7Numbers).toHaveLength(7);
    expect(before.current.signals.mirrorTop2).toHaveLength(2);
    expect(before.current.signals.specGap34Numbers.length).toBeGreaterThanOrEqual(1);
    expect(before.layerWeights).toHaveLength(10);

    const settled = after.rows.find(r => r.year === 2026 && r.No === 171);
    expect(settled).toBeDefined();
    expect(before.current.modes.full5).toEqual(settled?.modes.full5);
    expect(before.current.modes.stat4).toEqual(settled?.modes.stat4);
    expect(before.current.mid15Picks).toEqual(settled?.mid15Picks);
    expect(before.current.signals).toEqual(settled?.signals);

    const actualSpecial = Number(fullHistory[cutIndex].n7);
    expect(settled?.actual?.special).toBe(actualSpecial);
    expect(settled?.hits.full5).toBe(before.current.modes.full5.picks.includes(actualSpecial));
    expect(settled?.hits.stat4).toBe(before.current.modes.stat4.picks.includes(actualSpecial));
  });

  it('disables forward recording when history has gaps or duplicates and falls back to longest segment', () => {
    const history = generateSyntheticHistory([{year: 2026, count: 180, mapping: 6}], 998877);
    const broken = history.filter(r => r.No !== 175);
    const result = buildFusionPick36(broken);

    expect(result.integrity.missingPeriods).toBe(1);
    expect(result.integrity.droppedAfterGap).toBe(5);
    expect(result.latest).toEqual({year: 2026, No: 174});
    expect(result.canRecordForward).toBe(false);
  });
});
