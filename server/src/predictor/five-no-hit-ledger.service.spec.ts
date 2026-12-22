import { promises as fs } from 'fs';
import { tmpdir } from 'os';
import { join } from 'path';
import {
  FIVE_NO_HIT_LEDGER_VERSION,
  FiveNoHitLedgerObservePayload,
  FiveNoHitLedgerService,
  FiveNoHitLedgerSignal,
} from './five-no-hit-ledger.service';

function makePayload(
  sourceNo: number,
  targetNo: number,
  signal: FiveNoHitLedgerSignal = 'green',
  groupAPicks7 = [3, 5, 15, 25, 26, 35, 43],
  groupBPicks5 = [4, 8, 13, 22, 39],
  greenPicks7 = [10, 12, 18, 28, 30, 36, 44],
): FiveNoHitLedgerObservePayload {
  return {
    version: FIVE_NO_HIT_LEDGER_VERSION,
    source: { year: 2026, No: sourceNo },
    target: { year: 2026, No: targetNo },
    historyDigest: 'digest-dualcore',
    dual: {
      groupAPicks5: groupAPicks7.slice(0, 5),
      groupAPicks6: groupAPicks7.slice(0, 6),
      groupAPicks7,
      groupBPicks5,
    },
    green: {
      signal,
      resonanceScore: signal === 'green' ? 1.82 : 1.12,
      threshold80: 1.65,
      percentile: signal === 'green' ? 91 : 48,
      picks5: greenPicks7.slice(0, 5),
      picks6: greenPicks7.slice(0, 6),
      picks7: greenPicks7,
    },
  };
}

describe('FiveNoHitLedgerService (Dual-Core Split-Hedge + Unit56 Green-Light)', () => {
  let tempDir: string;
  let originalEnv: string | undefined;

  beforeEach(async () => {
    originalEnv = process.env.FIVE_NO_HIT_LEDGER_DIR;
    tempDir = await fs.mkdtemp(join(tmpdir(), 'five-nohit-dualcore-ledger-'));
    process.env.FIVE_NO_HIT_LEDGER_DIR = tempDir;
  });

  afterEach(async () => {
    if (originalEnv === undefined) delete process.env.FIVE_NO_HIT_LEDGER_DIR;
    else process.env.FIVE_NO_HIT_LEDGER_DIR = originalEnv;
    await fs.rm(tempDir, { recursive: true, force: true });
  });

  it('archives forward-only snapshot once and settles dual hedge + green-only stats independently', async () => {
    const service = new FiveNoHitLedgerService();
    const d354 = { year: 2026, No: 354, numbers: [6, 41, 2, 49, 23, 45, 24] };

    // Archive 355 (green-light)
    const first = await service.observe([d354], makePayload(354, 355, 'green'));
    expect(first.archivedThisCall).toBe(true);
    expect(first.dual.pendingCount).toBe(1);
    expect(first.green.pendingCount).toBe(1);

    // Duplicate archive attempt must not overwrite
    const second = await service.observe(
      [d354],
      makePayload(354, 355, 'neutral', [1, 2, 7, 9, 11, 13, 17], [4, 8, 12, 22, 39]),
    );
    expect(second.archivedThisCall).toBe(false);
    expect(second.dual.rows[0].groupAPicks5).toEqual([3, 5, 15, 25, 26]);
    expect(second.green.rows[0].signal).toBe('green');

    // Draw 355 arrives:
    // - Group A5 [3,5,15,25,26] -> 0 appeared (HIT!), A6 hits 35 (MISS)
    // - Group B5 [4,8,13,22,39] -> 8 appeared (MISS) -> hedgeWinCount = 1 (oneHit, +0.05)
    // - Green 5 [10,12,18,28,30] -> 0 appeared (HIT!)
    const d355 = { year: 2026, No: 355, numbers: [1, 2, 8, 9, 11, 35, 48] };
    // Archive 356 as neutral (excluded from green ledger, included in dual ledger)
    const after355 = await service.observe([d354, d355], makePayload(355, 356, 'neutral'));
    expect(after355.dual.count).toBe(1);
    expect(after355.dual.bothHit).toBe(0);
    expect(after355.dual.oneHit).toBe(1);
    expect(after355.dual.bothMiss).toBe(0);
    expect(after355.dual.noLossRate).toBe(1);
    expect(after355.dual.hitA5Count).toBe(1);
    expect(after355.dual.hitA6Count).toBe(0);
    expect(after355.dual.hitB5Count).toBe(0);
    expect(after355.dual.netAt210).toBeCloseTo(0.05, 6);
    expect(after355.dual.pendingCount).toBe(1);

    expect(after355.green.count).toBe(1);
    expect(after355.green.hit5Count).toBe(1);
    expect(after355.green.pendingCount).toBe(0);
  });

  it('refuses to backfill already known periods and flags post-settlement DB edits', async () => {
    const service = new FiveNoHitLedgerService();
    const draws = [
      { year: 2026, No: 354, numbers: [6, 41, 2, 49, 23, 45, 24] },
      { year: 2026, No: 355, numbers: [1, 2, 7, 9, 11, 13, 17] },
    ];

    const skipped = await service.observe(draws, makePayload(354, 355, 'green'));
    expect(skipped.archivedThisCall).toBe(false);
    expect(skipped.skipReason).toContain('不补录');

    await service.observe(draws, makePayload(355, 356, 'green'));
    const settled1 = await service.observe([
      ...draws,
      { year: 2026, No: 356, numbers: [1, 2, 7, 9, 11, 14, 17] },
    ]);
    expect(settled1.dual.bothHit).toBe(1);
    expect(settled1.dual.rows[0].revised).toBe(false);

    const mutated = await service.observe([
      ...draws,
      { year: 2026, No: 356, numbers: [3, 2, 7, 9, 11, 14, 17] },
    ]);
    expect(mutated.dual.bothHit).toBe(1); // settlement remains immutable
    expect(mutated.dual.rows[0].revised).toBe(true);
  });

  it('rejects non-nested picks or overlapping groupBPicks5', async () => {
    const service = new FiveNoHitLedgerService();
    const base = [{ year: 2026, No: 354, numbers: [6, 41, 2, 49, 23, 45, 24] }];

    const badNest = makePayload(354, 355, 'green');
    badNest.dual.groupAPicks6 = [1, 2, 4, 6, 7, 8];
    await expect(service.observe(base, badNest)).rejects.toThrow();

    const badOverlap = makePayload(354, 355, 'green');
    badOverlap.dual.groupBPicks5 = [3, 8, 13, 22, 39]; // overlaps groupAPicks5 ball 3
    await expect(service.observe(base, badOverlap)).rejects.toThrow();

    const badGreen = makePayload(354, 355, 'green');
    badGreen.green.picks6 = [1, 2, 4, 6, 7, 8];
    await expect(service.observe(base, badGreen)).rejects.toThrow();
  });
});
