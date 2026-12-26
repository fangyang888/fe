import { promises as fs } from 'fs';
import { tmpdir } from 'os';
import { join } from 'path';
import {
  FUSION_PICK36_LEDGER_VERSION,
  FusionLedgerObservePayload,
  FusionPick36LedgerService,
} from './fusion-pick36-ledger.service';

describe('FusionPick36LedgerService', () => {
  let directory: string;
  let original: string | undefined;

  beforeEach(async () => {
    directory = await fs.mkdtemp(join(tmpdir(), 'fusion36-ledger-'));
    original = process.env.FUSION_PICK36_LEDGER_DIR;
    process.env.FUSION_PICK36_LEDGER_DIR = directory;
  });

  afterEach(async () => {
    if (original === undefined) delete process.env.FUSION_PICK36_LEDGER_DIR;
    else process.env.FUSION_PICK36_LEDGER_DIR = original;
    await fs.rm(directory, { recursive: true, force: true });
  });

  const draw = (No: number, numbers = [1, 2, 3, 4, 5, 6, 7]) => ({ year: 2026, No, numbers });

  const makePayload = (
    sourceNo: number,
    targetNo: number,
    shift = 0,
  ): FusionLedgerObservePayload => {
    const all = Array.from({ length: 49 }, (_, i) => ((i + shift) % 49) + 1);
    const picks = all.slice(0, 36).sort((a, b) => a - b);
    const excluded = all.slice(36);
    const pureFinalPicks = picks.slice(0, 28);
    return {
      version: FUSION_PICK36_LEDGER_VERSION,
      source: { year: 2026, No: sourceNo },
      target: { year: 2026, No: targetNo },
      historyDigest: 'abc123',
      signalSummary: {
        anchors: [5, 7, 8, 22, 31, 40, 45],
        fnh7: [3, 14, 19, 28, 33, 41, 47],
        mirrorTop2: [12, 31],
        goldTails: [4],
        specHot15: [9, 17],
        specGap34: [24, 38],
        shieldTail2: [1, 6],
        shieldBand7: [2],
        shieldBig4Side: 'big',
        shieldHead2Head: 2,
        zodiacs: ['羊', '猴'],
        waveLabel: '红单',
        headLabel: '0头双',
      },
      modes: {
        full5: { picks, excluded, pureFinalPicks },
        stat4: { picks, excluded, pureFinalPicks },
      },
    };
  };

  it('archives next target once and preserves immutable picks across concurrent saves and restarts', async () => {
    const ledger = new FusionPick36LedgerService();
    const first = await ledger.observe([draw(354)], makePayload(354, 355, 0));
    expect(first.archivedThisCall).toBe(true);
    expect(first.start).toEqual({ year: 2026, No: 355 });
    expect(first.modes.full5.count).toBe(0);
    expect(first.modes.full5.pendingCount).toBe(1);

    await Promise.all([
      ledger.observe([draw(354)], makePayload(354, 355, 10)),
      new FusionPick36LedgerService().observe([draw(354)], makePayload(354, 355, 20)),
    ]);

    const after = await ledger.observe([draw(354)]);
    expect(after.modes.full5.rows[0].picks).toEqual(makePayload(354, 355, 0).modes.full5.picks);
  });

  it('settles only pre-archived draws, tracks streaks, and flags post-settlement DB revisions', async () => {
    const ledger = new FusionPick36LedgerService();
    // Picks 1..36 (excludes 37..49)
    await ledger.observe([draw(354)], makePayload(354, 355, 0));

    // Draw 355 arrives with special=7 (hit), draw 356 arrives without being pre-archived (must not backfill)
    const state = await ledger.observe(
      [draw(354), draw(355, [1, 2, 3, 4, 5, 6, 7]), draw(356, [10, 11, 12, 13, 14, 15, 49])],
      makePayload(356, 357, 0),
    );
    expect(state.modes.full5.count).toBe(1);
    expect(state.modes.full5.hitCount).toBe(1);
    expect(state.modes.full5.pureCount).toBe(1);
    expect(state.modes.full5.pureHitCount).toBe(1);
    expect(state.modes.full5.pendingCount).toBe(1);
    expect(state.modes.full5.currentHitStreak).toBe(1);

    // Draw 357 arrives with special=49 (miss -> excluded!)
    const afterMiss = await ledger.observe([
      draw(354),
      draw(355, [1, 2, 3, 4, 5, 6, 7]),
      draw(356, [10, 11, 12, 13, 14, 15, 49]),
      draw(357, [1, 2, 3, 4, 5, 6, 49]),
    ]);
    expect(afterMiss.modes.full5.count).toBe(2);
    expect(afterMiss.modes.full5.hitCount).toBe(1);
    expect(afterMiss.modes.full5.missCount).toBe(1);
    expect(afterMiss.modes.full5.currentMissStreak).toBe(1);
    expect(afterMiss.modes.full5.longestHitStreak).toBe(1);

    // If draw 355 is later edited in DB, settlement stays locked and revised=true is flagged
    const revised = await ledger.observe([
      draw(354),
      draw(355, [1, 2, 3, 4, 5, 6, 49]),
      draw(356, [10, 11, 12, 13, 14, 15, 49]),
      draw(357, [1, 2, 3, 4, 5, 6, 49]),
    ]);
    const row355 = revised.modes.full5.rows.find((r) => r.target.No === 355);
    expect(row355?.hit).toBe(true);
    expect(row355?.revised).toBe(true);
  });

  it('refuses to backfill already known draws or accept invalid 36/13 partitions', async () => {
    const ledger = new FusionPick36LedgerService();
    const res = await ledger.observe([draw(354)], makePayload(353, 354, 0));
    expect(res.archivedThisCall).toBe(false);
    expect(res.start).toBeNull();

    const invalidPayload = makePayload(354, 355, 0);
    invalidPayload.modes.full5.picks = invalidPayload.modes.full5.picks.slice(0, 35);
    await expect(ledger.observe([draw(354)], invalidPayload)).rejects.toThrow();
  });
});
