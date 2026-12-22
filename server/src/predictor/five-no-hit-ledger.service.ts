import { BadRequestException, Injectable } from '@nestjs/common';
import { createHash } from 'crypto';
import { promises as fs } from 'fs';
import { join, resolve } from 'path';

export const FIVE_NO_HIT_LEDGER_VERSION = 'five-nohit-u12-h90-u85-every-v1';

export type FiveNoHitLedgerPeriod = { year: number; No: number };
export type FiveNoHitLedgerDraw = FiveNoHitLedgerPeriod & { numbers: number[] };
export type FiveNoHitLedgerSignal = 'green' | 'neutral' | 'skip';
export type FiveNoHitLedgerViewKey = 'every' | 'pureEvery' | 'pureGreen';

export type FiveNoHitLedgerNestedPicks = {
  picks5: number[];
  picks6: number[];
  picks7: number[];
};

export type FiveNoHitLedgerGreenPicks = FiveNoHitLedgerNestedPicks & {
  signal: FiveNoHitLedgerSignal;
  score: number;
  threshold80: number | null;
  percentile: number | null;
};

export type FiveNoHitLedgerObservePayload = {
  version: string;
  source: FiveNoHitLedgerPeriod;
  target: FiveNoHitLedgerPeriod;
  historyDigest?: string;
  every: FiveNoHitLedgerNestedPicks;
  pureEvery: FiveNoHitLedgerNestedPicks;
  pureGreen: FiveNoHitLedgerGreenPicks;
};

type Snapshot = {
  version: string;
  target: FiveNoHitLedgerPeriod;
  source: FiveNoHitLedgerPeriod;
  savedAt: string;
  inputHash: string;
  historyDigest: string | null;
  every: FiveNoHitLedgerNestedPicks;
  pureEvery: FiveNoHitLedgerNestedPicks;
  pureGreen: FiveNoHitLedgerGreenPicks;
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

const isValidNestedPicks = (val: unknown): val is FiveNoHitLedgerNestedPicks => {
  if (!val || typeof val !== 'object') return false;
  const { picks5, picks6, picks7 } = val as Record<string, unknown>;
  if (!isDistinctBalls(picks5, 5) || !isDistinctBalls(picks6, 6) || !isDistinctBalls(picks7, 7)) {
    return false;
  }
  const s6 = new Set(picks6);
  const s7 = new Set(picks7);
  return picks5.every((n) => s6.has(n)) && picks6.every((n) => s7.has(n));
};

const isValidSignal = (v: unknown): v is FiveNoHitLedgerSignal =>
  v === 'green' || v === 'neutral' || v === 'skip';

const isValidGreenPicks = (val: unknown): val is FiveNoHitLedgerGreenPicks => {
  if (!isValidNestedPicks(val)) return false;
  const obj = val as Record<string, unknown>;
  return isValidSignal(obj.signal) && typeof obj.score === 'number' && Number.isFinite(obj.score);
};

const sanitizeNested = (src: FiveNoHitLedgerNestedPicks): FiveNoHitLedgerNestedPicks => ({
  picks5: [...src.picks5].sort((a, b) => a - b),
  picks6: [...src.picks6].sort((a, b) => a - b),
  picks7: [...src.picks7].sort((a, b) => a - b),
});

const sanitizeGreen = (src: FiveNoHitLedgerGreenPicks): FiveNoHitLedgerGreenPicks => ({
  ...sanitizeNested(src),
  signal: src.signal,
  score: src.score,
  threshold80: typeof src.threshold80 === 'number' && Number.isFinite(src.threshold80) ? src.threshold80 : null,
  percentile: typeof src.percentile === 'number' && Number.isFinite(src.percentile) ? src.percentile : null,
});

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

/** Immutable per-period forward-only snapshots and settlements for Every-Draw Single-Bet Five-No-Hit (U12-H90 + Unit85). */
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
    if (!isValidNestedPicks(payload.every)) {
      throw new BadRequestException('每期单注主推留档号码必须包含嵌套且不重复的 5/6/7 码');
    }
    if (!isValidNestedPicks(payload.pureEvery)) {
      throw new BadRequestException('纯规律每期留档号码必须包含嵌套且不重复的 5/6/7 码');
    }
    if (!isValidGreenPicks(payload.pureGreen)) {
      throw new BadRequestException('纯规律绿灯局留档参数无效');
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
            every: sanitizeNested(candidate.every),
            pureEvery: sanitizeNested(candidate.pureEvery),
            pureGreen: sanitizeGreen(candidate.pureGreen),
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
        !isValidNestedPicks(snapshot.every) ||
        !isValidNestedPicks(snapshot.pureEvery) ||
        !isValidGreenPicks(snapshot.pureGreen)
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

    const buildView = (viewKey: FiveNoHitLedgerViewKey) => {
      const filtered =
        viewKey === 'pureGreen'
          ? records.filter((record) => record.pureGreen.signal === 'green')
          : records;

      const rowsChron = filtered.map((record) => {
        const item =
          viewKey === 'every'
            ? record.every
            : viewKey === 'pureEvery'
              ? record.pureEvery
              : record.pureGreen;
        const actual = record.settlement?.actual ?? null;
        const actSet = actual ? new Set(actual) : null;
        const appeared5 = actSet ? item.picks5.filter((n) => actSet.has(n)) : [];
        const hit5 = actSet ? appeared5.length === 0 : null;
        const hit6 = actSet ? item.picks6.every((n) => !actSet.has(n)) : null;
        const hit7 = actSet ? item.picks7.every((n) => !actSet.has(n)) : null;
        return {
          target: record.target,
          source: record.source,
          savedAt: record.savedAt,
          settledAt: record.settlement?.settledAt ?? null,
          signal: viewKey === 'pureGreen' ? record.pureGreen.signal : ('green' as FiveNoHitLedgerSignal),
          picks5: item.picks5,
          picks6: item.picks6,
          picks7: item.picks7,
          actual,
          appeared5,
          hit5,
          hit6,
          hit7,
          revised: record.revised,
        };
      });

      const settledChron = rowsChron.filter(
        (r): r is typeof r & { hit5: boolean; hit6: boolean; hit7: boolean } => r.hit5 !== null,
      );
      const count = settledChron.length;
      const hit5Count = settledChron.filter((r) => r.hit5).length;
      const hit6Count = settledChron.filter((r) => r.hit6).length;
      const hit7Count = settledChron.filter((r) => r.hit7).length;
      const streaks = computeHitStreaks(settledChron.map((r) => ({ hit: r.hit5 })));

      return {
        key: viewKey,
        count,
        pendingCount: rowsChron.length - count,
        hit5Count,
        hit6Count,
        hit7Count,
        hit5Rate: count > 0 ? hit5Count / count : 0,
        hit6Rate: count > 0 ? hit6Count / count : 0,
        hit7Rate: count > 0 ? hit7Count / count : 0,
        roi5At210: count > 0 ? (hit5Count * 2.1 - count) / count : 0,
        roi6At255: count > 0 ? (hit6Count * 2.55 - count) / count : 0,
        roi7At305: count > 0 ? (hit7Count * 3.05 - count) / count : 0,
        ...streaks,
        rows: [...rowsChron].reverse(),
      };
    };

    return {
      status: 'ok',
      version: FIVE_NO_HIT_LEDGER_VERSION,
      start: records[0]?.target ?? null,
      latestArchived: records.at(-1)?.target ?? null,
      archivedThisCall,
      skipReason,
      message:
        '每期开奖入库前自动永久锁单留档「每期单注最优（85 维）」与「0 公式纯规律」单注实单；开奖后按全 7 码自动结算，绝不事后补录。',
      views: {
        every: buildView('every'),
        pureEvery: buildView('pureEvery'),
        pureGreen: buildView('pureGreen'),
      },
    };
  }
}
