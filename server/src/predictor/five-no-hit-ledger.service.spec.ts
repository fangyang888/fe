import { promises as fs } from 'fs';
import { tmpdir } from 'os';
import { join } from 'path';
import {
  FIVE_NO_HIT_LEDGER_VERSION,
  FiveNoHitLedgerObservePayload,
  FiveNoHitLedgerService,
} from './five-no-hit-ledger.service';

function makePayload(
  sourceNo: number,
  targetNo: number,
  m4Picks7 = [2, 4, 5, 8, 22, 23, 48],
  stat3Picks7 = [4, 10, 14, 21, 34, 42, 48],
): FiveNoHitLedgerObservePayload {
  return {
    version: FIVE_NO_HIT_LEDGER_VERSION,
    source: { year: 2026, No: sourceNo },
    target: { year: 2026, No: targetNo },
    historyDigest: 'digest-1',
    signalSummary: {
      goldTails: [8],
      coldestColor: '蓝',
      coldestWave: '蓝双',
      reboundWaves: [],
      overlapNumbers: [8],
    },
    modes: {
      m4: {
        picks5: m4Picks7.slice(0, 5),
        picks6: m4Picks7.slice(0, 6),
        picks7: m4Picks7,
      },
      stat3: {
        picks5: stat3Picks7.slice(0, 5),
        picks6: stat3Picks7.slice(0, 6),
        picks7: stat3Picks7,
      },
    },
  };
}

describe('FiveNoHitLedgerService', () => {
  let tempDir: string;
  let originalEnv: string | undefined;

  beforeEach(async () => {
    originalEnv = process.env.FIVE_NO_HIT_LEDGER_DIR;
    tempDir = await fs.mkdtemp(join(tmpdir(), 'five-nohit-ledger-'));
    process.env.FIVE_NO_HIT_LEDGER_DIR = tempDir;
  });

  afterEach(async () => {
    if (originalEnv === undefined) delete process.env.FIVE_NO_HIT_LEDGER_DIR;
    else process.env.FIVE_NO_HIT_LEDGER_DIR = originalEnv;
    await fs.rm(tempDir, { recursive: true, force: true });
  });

  it('archives forward-only snapshot once and settles against all 7 drawn numbers', async () => {
    const service = new FiveNoHitLedgerService();
    const baseDraws = [{ year: 2026, No: 354, numbers: [6, 41, 2, 49, 23, 45, 24] }];

    const first = await service.observe(baseDraws, makePayload(354, 355));
    expect(first.archivedThisCall).toBe(true);
    expect(first.modes.m4.pendingCount).toBe(1);

    // Second attempt for same period must not overwrite
    const second = await service.observe(
      baseDraws,
      makePayload(354, 355, [1, 3, 7, 9, 11, 13, 15]),
    );
    expect(second.archivedThisCall).toBe(false);
    expect(second.modes.m4.rows[0].picks5).toEqual([2, 4, 5, 8, 22]);

    // Draw 355 arrives: contains 23 (the 6th pick of m4), none of picks5 [2,4,5,8,22]!
    const afterDraws = [
      ...baseDraws,
      { year: 2026, No: 355, numbers: [1, 3, 7, 9, 11, 23, 30] },
    ];
    const settled = await service.observe(afterDraws);
    expect(settled.modes.m4.count).toBe(1);
    expect(settled.modes.m4.hit5Count).toBe(1);
    expect(settled.modes.m4.hit6Count).toBe(0);
    expect(settled.modes.m4.hit7Count).toBe(0);
    expect(settled.modes.m4.rows[0].appeared5).toEqual([]);
  });

  it('refuses to backfill already known periods and flags post-settlement DB edits', async () => {
    const service = new FiveNoHitLedgerService();
    const draws = [
      { year: 2026, No: 354, numbers: [6, 41, 2, 49, 23, 45, 24] },
      { year: 2026, No: 355, numbers: [1, 3, 7, 9, 11, 13, 15] },
    ];

    // Cannot archive 355 when 355 already exists
    const skipped = await service.observe(draws, makePayload(354, 355));
    expect(skipped.archivedThisCall).toBe(false);
    expect(skipped.skipReason).toContain('不补录');

    // Archive 356, settle it, then mutate 356 in DB -> must lock original result & mark revised
    await service.observe(draws, makePayload(355, 356));
    const settled1 = await service.observe([
      ...draws,
      { year: 2026, No: 356, numbers: [1, 3, 7, 9, 11, 13, 15] },
    ]);
    expect(settled1.modes.m4.hit5Count).toBe(1);
    expect(settled1.modes.m4.rows[0].revised).toBe(false);

    const mutated = await service.observe([
      ...draws,
      { year: 2026, No: 356, numbers: [2, 3, 7, 9, 11, 13, 15] },
    ]);
    expect(mutated.modes.m4.hit5Count).toBe(1);
    expect(mutated.modes.m4.rows[0].revised).toBe(true);
  });

  it('rejects non-nested or malformed pick payloads', async () => {
    const service = new FiveNoHitLedgerService();
    const bad = makePayload(354, 355);
    bad.modes.m4.picks6 = [1, 2, 3, 4, 5, 6]; // not a superset of picks5 [2,4,5,8,22]
    await expect(
      service.observe([{ year: 2026, No: 354, numbers: [6, 41, 2, 49, 23, 45, 24] }], bad),
    ).rejects.toThrow();
  });
});
