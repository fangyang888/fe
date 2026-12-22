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
  greenSignal: FiveNoHitLedgerSignal = 'green',
  everyPicks7 = [4, 5, 8, 23, 44, 45, 22],
  pureEveryPicks7 = [3, 5, 15, 32, 35, 38, 46],
  pureGreenPicks7 = [3, 5, 15, 32, 35, 38, 44],
): FiveNoHitLedgerObservePayload {
  return {
    version: FIVE_NO_HIT_LEDGER_VERSION,
    source: { year: 2026, No: sourceNo },
    target: { year: 2026, No: targetNo },
    historyDigest: 'digest-u85',
    every: {
      picks5: everyPicks7.slice(0, 5),
      picks6: everyPicks7.slice(0, 6),
      picks7: everyPicks7,
    },
    pureEvery: {
      picks5: pureEveryPicks7.slice(0, 5),
      picks6: pureEveryPicks7.slice(0, 6),
      picks7: pureEveryPicks7,
    },
    pureGreen: {
      signal: greenSignal,
      score: greenSignal === 'green' ? 0.52 : 0.14,
      threshold80: 0.44,
      percentile: greenSignal === 'green' ? 91 : 45,
      picks5: pureGreenPicks7.slice(0, 5),
      picks6: pureGreenPicks7.slice(0, 6),
      picks7: pureGreenPicks7,
    },
  };
}

describe('FiveNoHitLedgerService (Every-Draw Single-Bet U12-H90+Unit85)', () => {
  let tempDir: string;
  let originalEnv: string | undefined;

  beforeEach(async () => {
    originalEnv = process.env.FIVE_NO_HIT_LEDGER_DIR;
    tempDir = await fs.mkdtemp(join(tmpdir(), 'five-nohit-u85-ledger-'));
    process.env.FIVE_NO_HIT_LEDGER_DIR = tempDir;
  });

  afterEach(async () => {
    if (originalEnv === undefined) delete process.env.FIVE_NO_HIT_LEDGER_DIR;
    else process.env.FIVE_NO_HIT_LEDGER_DIR = originalEnv;
    await fs.rm(tempDir, { recursive: true, force: true });
  });

  it('archives forward-only snapshot once and settles every / pureEvery / pureGreen independently', async () => {
    const service = new FiveNoHitLedgerService();
    const d354 = { year: 2026, No: 354, numbers: [6, 41, 2, 49, 23, 45, 24] };

    // Archive 355 (pureGreen = green)
    const first = await service.observe([d354], makePayload(354, 355, 'green'));
    expect(first.archivedThisCall).toBe(true);
    expect(first.views.every.pendingCount).toBe(1);
    expect(first.views.pureEvery.pendingCount).toBe(1);
    expect(first.views.pureGreen.pendingCount).toBe(1);

    // Duplicate archive attempt must not overwrite
    const second = await service.observe(
      [d354],
      makePayload(354, 355, 'neutral', [1, 2, 7, 9, 11, 13, 17]),
    );
    expect(second.archivedThisCall).toBe(false);
    expect(second.views.every.rows[0].picks5).toEqual([4, 5, 8, 23, 44]);

    // Draw 355 arrives:
    // - every [4,5,8,23,44] -> 0 appeared (HIT!), extra6 = 45 (MISS on 6)
    // - pureEvery / pureGreen [3,5,15,32,35] -> 15 appeared (MISS)
    const d355 = { year: 2026, No: 355, numbers: [1, 2, 15, 9, 11, 45, 48] };
    // Archive 356 as neutral (excluded from pureGreen, included in every & pureEvery)
    const after355 = await service.observe([d354, d355], makePayload(355, 356, 'neutral'));
    expect(after355.views.every.count).toBe(1);
    expect(after355.views.every.hit5Count).toBe(1);
    expect(after355.views.every.hit6Count).toBe(0);
    expect(after355.views.every.pendingCount).toBe(1);
    expect(after355.views.pureEvery.count).toBe(1);
    expect(after355.views.pureEvery.hit5Count).toBe(0);
    expect(after355.views.pureGreen.count).toBe(1);
    expect(after355.views.pureGreen.pendingCount).toBe(0);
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
    expect(settled1.views.every.hit5Count).toBe(1);
    expect(settled1.views.every.rows[0].revised).toBe(false);

    const mutated = await service.observe([
      ...draws,
      { year: 2026, No: 356, numbers: [4, 2, 7, 9, 11, 14, 17] },
    ]);
    expect(mutated.views.every.hit5Count).toBe(1);
    expect(mutated.views.every.rows[0].revised).toBe(true);
  });

  it('rejects non-nested picks in every, pureEvery, or pureGreen payload', async () => {
    const service = new FiveNoHitLedgerService();
    const base = [{ year: 2026, No: 354, numbers: [6, 41, 2, 49, 23, 45, 24] }];

    const badEvery = makePayload(354, 355, 'green');
    badEvery.every.picks6 = [1, 2, 3, 6, 7, 9];
    await expect(service.observe(base, badEvery)).rejects.toThrow();

    const badPure = makePayload(354, 355, 'green');
    badPure.pureEvery.picks7 = [1, 2, 4, 6, 7, 8, 9];
    await expect(service.observe(base, badPure)).rejects.toThrow();
  });
});
