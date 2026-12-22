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
  picks7 = [3, 5, 15, 25, 26, 35, 43],
  splitB5 = [4, 8, 13, 22, 39],
): FiveNoHitLedgerObservePayload {
  return {
    version: FIVE_NO_HIT_LEDGER_VERSION,
    source: { year: 2026, No: sourceNo },
    target: { year: 2026, No: targetNo },
    historyDigest: 'digest-u56',
    signalSummary: {
      signal,
      resonanceScore: signal === 'green' ? 1.82 : 1.12,
      threshold80: 1.65,
      percentile: signal === 'green' ? 91 : 48,
      tailDiff12: 3,
      tailSum12: 5,
      goldTails: [5],
      reboundWaves: [],
    },
    unit56: {
      picks5: picks7.slice(0, 5),
      picks6: picks7.slice(0, 6),
      picks7,
      splitB5,
    },
  };
}

describe('FiveNoHitLedgerService (Unit56 three-window auto-vector)', () => {
  let tempDir: string;
  let originalEnv: string | undefined;

  beforeEach(async () => {
    originalEnv = process.env.FIVE_NO_HIT_LEDGER_DIR;
    tempDir = await fs.mkdtemp(join(tmpdir(), 'five-nohit-u56-ledger-'));
    process.env.FIVE_NO_HIT_LEDGER_DIR = tempDir;
  });

  afterEach(async () => {
    if (originalEnv === undefined) delete process.env.FIVE_NO_HIT_LEDGER_DIR;
    else process.env.FIVE_NO_HIT_LEDGER_DIR = originalEnv;
    await fs.rm(tempDir, { recursive: true, force: true });
  });

  it('archives forward-only snapshot once and separates green-light vs all-draws settlement', async () => {
    const service = new FiveNoHitLedgerService();
    const d354 = { year: 2026, No: 354, numbers: [6, 41, 2, 49, 23, 45, 24] };

    // Archive 355 (green-light)
    const first = await service.observe([d354], makePayload(354, 355, 'green'));
    expect(first.archivedThisCall).toBe(true);
    expect(first.views.green.pendingCount).toBe(1);
    expect(first.views.all.pendingCount).toBe(1);

    // Duplicate archive attempt must not overwrite
    const second = await service.observe(
      [d354],
      makePayload(354, 355, 'neutral', [1, 2, 7, 9, 11, 13, 17], [4, 8, 12, 22, 39]),
    );
    expect(second.archivedThisCall).toBe(false);
    expect(second.views.all.rows[0].picks5).toEqual([3, 5, 15, 25, 26]);
    expect(second.views.all.rows[0].signal).toBe('green');

    // Draw 355 arrives: hits 35 (the 6th pick), misses picks5 [3,5,15,25,26]
    const d355 = { year: 2026, No: 355, numbers: [1, 2, 7, 9, 11, 35, 48] };
    // Also archive 356 as neutral (gray wait)
    const after355 = await service.observe([d354, d355], makePayload(355, 356, 'neutral'));
    expect(after355.views.green.count).toBe(1);
    expect(after355.views.green.hit5Count).toBe(1);
    expect(after355.views.green.hit6Count).toBe(0);
    expect(after355.views.green.pendingCount).toBe(0);
    expect(after355.views.all.pendingCount).toBe(1);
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
      { year: 2026, No: 356, numbers: [1, 2, 7, 9, 11, 13, 17] },
    ]);
    expect(settled1.views.green.hit5Count).toBe(1);
    expect(settled1.views.green.rows[0].revised).toBe(false);

    const mutated = await service.observe([
      ...draws,
      { year: 2026, No: 356, numbers: [3, 2, 7, 9, 11, 13, 17] },
    ]);
    expect(mutated.views.green.hit5Count).toBe(1);
    expect(mutated.views.green.rows[0].revised).toBe(true);
  });

  it('rejects non-nested picks or overlapping splitB5', async () => {
    const service = new FiveNoHitLedgerService();
    const base = [{ year: 2026, No: 354, numbers: [6, 41, 2, 49, 23, 45, 24] }];

    const badNest = makePayload(354, 355, 'green');
    badNest.unit56.picks6 = [1, 2, 4, 6, 7, 8];
    await expect(service.observe(base, badNest)).rejects.toThrow();

    const badSplit = makePayload(354, 355, 'green');
    badSplit.unit56.splitB5 = [3, 8, 13, 22, 39]; // overlaps picks5 ball 3
    await expect(service.observe(base, badSplit)).rejects.toThrow();
  });
});
