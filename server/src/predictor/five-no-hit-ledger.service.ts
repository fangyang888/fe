import { BadRequestException, Injectable } from '@nestjs/common';
import { createHash } from 'crypto';
import { promises as fs } from 'fs';
import { join, resolve } from 'path';

export const FIVE_NO_HIT_LEDGER_VERSION = 'five-nohit-dualcore-m4-u60-hedge-v1';

export type FiveNoHitLedgerPeriod = { year: number; No: number };
export type FiveNoHitLedgerDraw = FiveNoHitLedgerPeriod & { numbers: number[] };
export type FiveNoHitLedgerSignal = 'green' | 'neutral' | 'skip';

export type FiveNoHitLedgerDualPayload = {
  groupAPicks5: number[];
  groupAPicks6: number[];
  groupAPicks7: number[];
  groupBPicks5: number[];
};

export type FiveNoHitLedgerGreenPayload = {
  signal: FiveNoHitLedgerSignal;
  resonanceScore: number;
  threshold80: number | null;
  percentile: number | null;
  picks5: number[];
  picks6: number[];
  picks7: number[];
};

export type FiveNoHitLedgerObservePayload = {
  version: string;
  source: FiveNoHitLedgerPeriod;
  target: FiveNoHitLedgerPeriod;
  historyDigest?: string;
  dual: FiveNoHitLedgerDualPayload;
  green: FiveNoHitLedgerGreenPayload;
};

type Snapshot = {
  version: string;
  target: FiveNoHitLedgerPeriod;
  source: FiveNoHitLedgerPeriod;
  savedAt: string;
  inputHash: string;
  historyDigest: string | null;
  dual: FiveNoHitLedgerDualPayload;
  green: FiveNoHitLedgerGreenPayload;
};

type Settlement = {
  actual: number[];
  settledAt: string;
};

const isValidPeriod = (p: unknown): p is FiveNoHitLedgerPeriod => {
  if (!p || typeof p !== 'object') return false;
  const obj = p as Record<string, unknown>;
  return (
    Number.isInteger(obj.year) &&
    Number(obj.year) >= 2000 &&
    Number.isInteger(obj.No) &&
    Number(obj.No) >= 1
  );
};

const isLeapYear = (year: number) => new Date(Date.UTC(year, 1, 29)).getUTCMonth() === 1;

const nextPeriodAfter = (p: FiveNoHitLedgerPeriod): FiveNoHitLedgerPeriod => {
  const yearLength = isLeapYear(p.year) ? 366 : 365;
  return p.No >= yearLength ? { year: p.year + 1, No: 1 } : { year: p.year, No: p.No + 1 };
};

const periodKey = (p: FiveNoHitLedgerPeriod) => `${p.year}-${String(p.No).padStart(3, '0')}`;

const isDistinctBalls = (arr: unknown, expectedLen: number): arr is number[] =>
  Array.isArray(arr) &&
  arr.length === expectedLen &&
  arr.every((n) => Number.isInteger(n) && n >= 1 && n <= 49) &&
  new Set(arr).size === expectedLen;

const isNestedPicks = (picks5: unknown, picks6: unknown, picks7: unknown): boolean => {
  if (!isDistinctBalls(picks5, 5) || !isDistinctBalls(picks6, 6) || !isDistinctBalls(picks7, 7)) {
    return false;
  }
  const s6 = new Set(picks6);
  const s7 = new Set(picks7);
  return picks5.every((n) => s6.has(n)) && picks6.every((n) => s7.has(n));
};

const isValidSignal = (v: unknown): v is FiveNoHitLedgerSignal =>
  v === 'green' || v === 'neutral' || v === 'skip';

const isValidDualPayload = (dual: unknown): dual is FiveNoHitLedgerDualPayload => {
  if (!dual || typeof dual !== 'object') return false;
  const { groupAPicks5, groupAPicks6, groupAPicks7, groupBPicks5 } = dual as Record<string, unknown>;
  if (!isNestedPicks(groupAPicks5, groupAPicks6, groupAPicks7)) return false;
  if (!isDistinctBalls(groupBPicks5, 5)) return false;
  const aSet = new Set(groupAPicks5 as number[]);
  return groupBPicks5.every((n) => !aSet.has(n));
};

const isValidGreenPayload = (green: unknown): green is FiveNoHitLedgerGreenPayload => {
  if (!green || typeof green !== 'object') return false;
  const obj = green as Record<string, unknown>;
  return (
    isValidSignal(obj.signal) &&
    typeof obj.resonanceScore === 'number' &&
    Number.isFinite(obj.resonanceScore) &&
    isNestedPicks(obj.picks5, obj.picks6, obj.picks7)
  );
};

const computeHitStreaks = (settledChronological: Array<{ hit: boolean }>) => {
  let currentMiss = 0;
  let longestMiss = 0;
  let currentHit = 0;
  let longestHit = 0;
  for (const row of settledChronological) {
    if (row.hit) {
      currentHit += 1;
      currentMiss = 0;
      if (currentHit > longestHit) longestHit = currentHit;
    } else {
      currentMiss += 1;
      currentHit = 0;
      if (currentMiss > longestMiss) longestMiss = currentMiss;
    }
  }
  return {
    currentMissStreak: settledChronological.length > 0 ? currentMiss : null,
    longestMissStreak: settledChronological.length > 0 ? longestMiss : null,
    currentHitStreak: settledChronological.length > 0 ? currentHit : null,
    longestHitStreak: settledChronological.length > 0 ? longestHit : null,
  };
};

/** Immutable per-period forward-only snapshots and settlements for Dual-Core Split-Hedge & Unit56 Green-Light Five-No-Hit. */
@Injectable()
export class FiveNoHitLedgerService {
  private readonly directory: string;

  constructor() {
    this.directory = resolve(
      process.env.FIVE_NO_HIT_LEDGER_DIR || join(process.cwd(), 'data', 'five-no-hit-ledger'),
      FIVE_NO_HIT_LEDGER_VERSION,
    );
  }

  private async createImmutable(name: string, value: unknown): Promise<boolean> {
    const temp = join(
      this.directory,
      `.tmp-${process.pid}-${Date.now()}-${Math.random().toString(36).slice(2)}`,
    );
    await fs.writeFile(temp, JSON.stringify(value), { flag: 'wx' });
    try {
      await fs.link(temp, join(this.directory, name));
      return true;
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code === 'EEXIST') return false;
      throw error;
    } finally {
      await fs.unlink(temp).catch(() => undefined);
    }
  }

  private validatePayload(payload: FiveNoHitLedgerObservePayload) {
    if (!payload || typeof payload !== 'object') {
      throw new BadRequestException('五不中前瞻留档参数无效');
    }
    if (payload.version !== FIVE_NO_HIT_LEDGER_VERSION) {
      throw new BadRequestException('五不中前瞻留档规则版本不匹配');
    }
    if (!isValidPeriod(payload.source) || !isValidPeriod(payload.target)) {
      throw new BadRequestException('五不中前瞻留档期号格式无效');
    }
    if (!isValidDualPayload(payload.dual)) {
      throw new BadRequestException('双注对冲留档号码必须包含嵌套 A 组 5/6/7 码及与 A 组彻底不重号的 B 组 5 码');
    }
    if (!isValidGreenPayload(payload.green)) {
      throw new BadRequestException('绿灯局留档参数必须包含有效信号及嵌套不重复的 5/6/7 码');
    }
  }

  async observe(drawsInput: FiveNoHitLedgerDraw[], candidate?: FiveNoHitLedgerObservePayload) {
    const validDraws = drawsInput
      .filter(
        (row) =>
          isValidPeriod(row) &&
          Array.isArray(row.numbers) &&
          row.numbers.length === 7 &&
          new Set(row.numbers).size === 7 &&
          row.numbers.every((n) => Number.isInteger(n) && n >= 1 && n <= 49),
      )
      .sort((a, b) => a.year - b.year || a.No - b.No);

    await fs.mkdir(this.directory, { recursive: true });

    const byKey = new Map<string, FiveNoHitLedgerDraw>();
    const duplicateKeys = new Set<string>();
    for (const row of validDraws) {
      const k = periodKey(row);
      if (byKey.has(k)) {
        duplicateKeys.add(k);
        byKey.delete(k);
      } else if (!duplicateKeys.has(k)) {
        byKey.set(k, row);
      }
    }

    const uniqueDraws = [...byKey.values()].sort((a, b) => a.year - b.year || a.No - b.No);
    const latest = uniqueDraws.at(-1) ?? null;

    let archivedThisCall = false;
    let skipReason: string | null = null;

    if (candidate) {
      this.validatePayload(candidate);
      if (!latest) {
        skipReason = '数据库暂无有效历史开奖，跳过留档。';
      } else {
        const expectedNext = nextPeriodAfter(latest);
        const targetKey = periodKey(candidate.target);
        const sourceMatches = candidate.source.year === latest.year && candidate.source.No === latest.No;
        const targetMatches =
          candidate.target.year === expectedNext.year && candidate.target.No === expectedNext.No;

        if (byKey.has(targetKey)) {
          skipReason = `目标期 ${targetKey} 已入库，按真前瞻原则不补录。`;
        } else if (!sourceMatches || !targetMatches) {
          skipReason = `数据源最新期为 ${periodKey(latest)}（下一目标期 ${periodKey(expectedNext)}），与提交期号不一致，未留档。`;
        } else {
          const snapshot: Snapshot = {
            version: FIVE_NO_HIT_LEDGER_VERSION,
            target: { year: candidate.target.year, No: candidate.target.No },
            source: { year: candidate.source.year, No: candidate.source.No },
            savedAt: new Date().toISOString(),
            inputHash: createHash('sha256')
              .update(JSON.stringify(uniqueDraws.map((d) => [d.year, d.No, d.numbers])))
              .digest('hex'),
            historyDigest: typeof candidate.historyDigest === 'string' ? candidate.historyDigest : null,
            dual: {
              groupAPicks5: [...candidate.dual.groupAPicks5].sort((a, b) => a - b),
              groupAPicks6: [...candidate.dual.groupAPicks6].sort((a, b) => a - b),
              groupAPicks7: [...candidate.dual.groupAPicks7].sort((a, b) => a - b),
              groupBPicks5: [...candidate.dual.groupBPicks5].sort((a, b) => a - b),
            },
            green: {
              signal: candidate.green.signal,
              resonanceScore: candidate.green.resonanceScore,
              threshold80:
                typeof candidate.green.threshold80 === 'number' &&
                Number.isFinite(candidate.green.threshold80)
                  ? candidate.green.threshold80
                  : null,
              percentile:
                typeof candidate.green.percentile === 'number' &&
                Number.isFinite(candidate.green.percentile)
                  ? candidate.green.percentile
                  : null,
              picks5: [...candidate.green.picks5].sort((a, b) => a - b),
              picks6: [...candidate.green.picks6].sort((a, b) => a - b),
              picks7: [...candidate.green.picks7].sort((a, b) => a - b),
            },
          };
          archivedThisCall = await this.createImmutable(`${targetKey}.prediction.json`, snapshot);
        }
      }
    }

    const fileNames = (await fs.readdir(this.directory))
      .filter((name) => name.endsWith('.prediction.json'))
      .sort();

    const records: Array<Snapshot & { settlement: Settlement | null; revised: boolean }> = [];
    for (const name of fileNames) {
      const snapshot: Snapshot = JSON.parse(await fs.readFile(join(this.directory, name), 'utf8'));
      if (
        snapshot.version !== FIVE_NO_HIT_LEDGER_VERSION ||
        !isValidPeriod(snapshot.target) ||
        !isValidDualPayload(snapshot.dual) ||
        !isValidGreenPayload(snapshot.green)
      ) {
        throw new Error(`实战留档文件 ${name} 校验失败`);
      }

      const key = periodKey(snapshot.target);
      const actual = byKey.get(key);
      const settlementName = `${key}.result.json`;
      if (actual) {
        await this.createImmutable(settlementName, {
          actual: actual.numbers,
          settledAt: new Date().toISOString(),
        });
      }

      let settlement: Settlement | null = null;
      try {
        settlement = JSON.parse(await fs.readFile(join(this.directory, settlementName), 'utf8'));
      } catch (error) {
        if ((error as NodeJS.ErrnoException).code !== 'ENOENT') throw error;
      }

      const revised = Boolean(
        actual && settlement && JSON.stringify(actual.numbers) !== JSON.stringify(settlement.actual),
      );
      records.push({ ...snapshot, settlement, revised });
    }

    // Build Dual-Core Split-Hedge ledger rows & stats
    const dualRowsChron = records.map((record) => {
      const d = record.dual;
      const actual = record.settlement?.actual ?? null;
      const actSet = actual ? new Set(actual) : null;
      const appearedA5 = actSet ? d.groupAPicks5.filter((n) => actSet.has(n)) : [];
      const appearedB5 = actSet ? d.groupBPicks5.filter((n) => actSet.has(n)) : [];
      const hitA5 = actSet ? appearedA5.length === 0 : null;
      const hitA6 = actSet ? d.groupAPicks6.every((n) => !actSet.has(n)) : null;
      const hitA7 = actSet ? d.groupAPicks7.every((n) => !actSet.has(n)) : null;
      const hitB5 = actSet ? appearedB5.length === 0 : null;
      const hedgeWinCount: 0 | 1 | 2 | null =
        hitA5 !== null && hitB5 !== null ? (((hitA5 ? 1 : 0) + (hitB5 ? 1 : 0)) as 0 | 1 | 2) : null;
      return {
        target: record.target,
        source: record.source,
        savedAt: record.savedAt,
        settledAt: record.settlement?.settledAt ?? null,
        groupAPicks5: d.groupAPicks5,
        groupAPicks6: d.groupAPicks6,
        groupAPicks7: d.groupAPicks7,
        groupBPicks5: d.groupBPicks5,
        actual,
        appearedA5,
        appearedB5,
        hitA5,
        hitA6,
        hitA7,
        hitB5,
        hedgeWinCount,
        revised: record.revised,
      };
    });

    const settledDual = dualRowsChron.filter(
      (r): r is typeof r & { hitA5: boolean; hitA6: boolean; hitA7: boolean; hitB5: boolean; hedgeWinCount: 0 | 1 | 2 } =>
        r.hedgeWinCount !== null,
    );
    const dualCount = settledDual.length;
    let bothHit = 0;
    let oneHit = 0;
    let bothMiss = 0;
    let netAt210 = 0;
    let curFullLoss = 0;
    let longestFullLoss = 0;
    let curNoLoss = 0;
    let longestNoLoss = 0;

    for (const r of settledDual) {
      if (r.hedgeWinCount === 2) bothHit += 1;
      else if (r.hedgeWinCount === 1) oneHit += 1;
      else bothMiss += 1;
      netAt210 += r.hedgeWinCount * 0.5 * 2.1 - 1;
      if (r.hedgeWinCount === 0) {
        curFullLoss += 1;
        curNoLoss = 0;
        if (curFullLoss > longestFullLoss) longestFullLoss = curFullLoss;
      } else {
        curNoLoss += 1;
        curFullLoss = 0;
        if (curNoLoss > longestNoLoss) longestNoLoss = curNoLoss;
      }
    }

    const hitA5Count = settledDual.filter((r) => r.hitA5).length;
    const hitA6Count = settledDual.filter((r) => r.hitA6).length;
    const hitA7Count = settledDual.filter((r) => r.hitA7).length;
    const hitB5Count = settledDual.filter((r) => r.hitB5).length;

    // Build Pure Green-Light ledger rows & stats (green signal only)
    const greenRowsChron = records
      .filter((record) => record.green.signal === 'green')
      .map((record) => {
        const g = record.green;
        const actual = record.settlement?.actual ?? null;
        const actSet = actual ? new Set(actual) : null;
        const appeared5 = actSet ? g.picks5.filter((n) => actSet.has(n)) : [];
        const hit5 = actSet ? appeared5.length === 0 : null;
        const hit6 = actSet ? g.picks6.every((n) => !actSet.has(n)) : null;
        const hit7 = actSet ? g.picks7.every((n) => !actSet.has(n)) : null;
        return {
          target: record.target,
          source: record.source,
          savedAt: record.savedAt,
          settledAt: record.settlement?.settledAt ?? null,
          signal: g.signal,
          resonanceScore: g.resonanceScore,
          threshold80: g.threshold80,
          percentile: g.percentile,
          picks5: g.picks5,
          picks6: g.picks6,
          picks7: g.picks7,
          actual,
          appeared5,
          hit5,
          hit6,
          hit7,
          revised: record.revised,
        };
      });

    const settledGreen = greenRowsChron.filter(
      (r): r is typeof r & { hit5: boolean; hit6: boolean; hit7: boolean } => r.hit5 !== null,
    );
    const greenCount = settledGreen.length;
    const gHit5Count = settledGreen.filter((r) => r.hit5).length;
    const gHit6Count = settledGreen.filter((r) => r.hit6).length;
    const gHit7Count = settledGreen.filter((r) => r.hit7).length;
    const greenStreaks = computeHitStreaks(settledGreen.map((r) => ({ hit: r.hit5 })));

    return {
      status: 'ok',
      version: FIVE_NO_HIT_LEDGER_VERSION,
      start: records[0]?.target ?? null,
      latestArchived: records.at(-1)?.target ?? null,
      archivedThisCall,
      skipReason,
      message:
        '每期开奖入库前自动不可变留档「A/B 组不重号双注对冲」与「纯规律绿灯局」实单；开奖后按首次入库全 7 码永久结算，绝不事后补录。',
      dual: {
        count: dualCount,
        pendingCount: dualRowsChron.length - dualCount,
        bothHit,
        oneHit,
        bothMiss,
        noLossRate: dualCount > 0 ? (bothHit + oneHit) / dualCount : 0,
        bothHitRate: dualCount > 0 ? bothHit / dualCount : 0,
        oneHitRate: dualCount > 0 ? oneHit / dualCount : 0,
        fullLossRate: dualCount > 0 ? bothMiss / dualCount : 0,
        longestFullLoss: dualCount > 0 ? longestFullLoss : null,
        currentFullLoss: dualCount > 0 ? curFullLoss : null,
        longestNoLoss: dualCount > 0 ? longestNoLoss : null,
        currentNoLoss: dualCount > 0 ? curNoLoss : null,
        netAt210,
        roiAt210: dualCount > 0 ? netAt210 / dualCount : 0,
        hitA5Count,
        hitA5Rate: dualCount > 0 ? hitA5Count / dualCount : 0,
        hitA6Count,
        hitA6Rate: dualCount > 0 ? hitA6Count / dualCount : 0,
        hitA7Count,
        hitA7Rate: dualCount > 0 ? hitA7Count / dualCount : 0,
        hitB5Count,
        hitB5Rate: dualCount > 0 ? hitB5Count / dualCount : 0,
        rows: [...dualRowsChron].reverse(),
      },
      green: {
        count: greenCount,
        pendingCount: greenRowsChron.length - greenCount,
        hit5Count: gHit5Count,
        hit6Count: gHit6Count,
        hit7Count: gHit7Count,
        hit5Rate: greenCount > 0 ? gHit5Count / greenCount : 0,
        hit6Rate: greenCount > 0 ? gHit6Count / greenCount : 0,
        hit7Rate: greenCount > 0 ? gHit7Count / greenCount : 0,
        roi5At210: greenCount > 0 ? (gHit5Count * 2.1 - greenCount) / greenCount : 0,
        roi6At255: greenCount > 0 ? (gHit6Count * 2.55 - greenCount) / greenCount : 0,
        roi7At305: greenCount > 0 ? (gHit7Count * 3.05 - greenCount) / greenCount : 0,
        ...greenStreaks,
        rows: [...greenRowsChron].reverse(),
      },
    };
  }
}
