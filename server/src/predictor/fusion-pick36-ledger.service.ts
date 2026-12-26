import { BadRequestException, Injectable } from '@nestjs/common';
import { createHash } from 'crypto';
import { promises as fs } from 'fs';
import { join, resolve } from 'path';

export const FUSION_PICK36_LEDGER_VERSION = 'fusion36-v4-ewma-momentum-shield-v4';

export type LedgerPeriod = { year: number; No: number };
export type LedgerDraw = LedgerPeriod & { numbers: number[] };

export type FusionLedgerModeKey = 'full5' | 'stat4';

export type FusionLedgerModePayload = {
  picks: number[];
  excluded: number[];
  pureFinalPicks?: number[];
};

export type FusionLedgerSignalSummary = {
  anchors: number[];
  fnh7?: number[];
  mirrorTop2?: number[];
  goldTails?: number[];
  specHot15?: number[];
  specGap34?: number[];
  shieldTail2?: number[];
  shieldBand7?: number[];
  shieldBig4Side?: 'big' | 'small' | null;
  shieldHead2Head?: number | null;
  zodiacs: string[];
  waveLabel: string;
  headLabel: string;
};

export type FusionLedgerObservePayload = {
  version: string;
  source: LedgerPeriod;
  target: LedgerPeriod;
  historyDigest?: string;
  signalSummary?: FusionLedgerSignalSummary;
  modes: Record<FusionLedgerModeKey, FusionLedgerModePayload>;
};

type Snapshot = {
  version: string;
  target: LedgerPeriod;
  source: LedgerPeriod;
  savedAt: string;
  inputHash: string;
  historyDigest: string | null;
  signalSummary: FusionLedgerSignalSummary | null;
  modes: Record<FusionLedgerModeKey, FusionLedgerModePayload>;
};

type Settlement = {
  actual: number[];
  special: number;
  settledAt: string;
};

const isValidPeriod = (p: unknown): p is LedgerPeriod => {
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

const nextPeriodAfter = (p: LedgerPeriod): LedgerPeriod => {
  const yearLength = isLeapYear(p.year) ? 366 : 365;
  return p.No >= yearLength ? { year: p.year + 1, No: 1 } : { year: p.year, No: p.No + 1 };
};

const periodKey = (p: LedgerPeriod) => `${p.year}-${String(p.No).padStart(3, '0')}`;

const isValidPartition = (mode: unknown): mode is FusionLedgerModePayload => {
  if (!mode || typeof mode !== 'object') return false;
  const { picks, excluded, pureFinalPicks } = mode as Record<string, unknown>;
  if (!Array.isArray(picks) || !Array.isArray(excluded)) return false;
  if (picks.length !== 36 || excluded.length !== 13) return false;
  const all = [...picks, ...excluded];
  if (all.some((n) => !Number.isInteger(n) || n < 1 || n > 49)) return false;
  if (new Set(all).size !== 49) return false;
  if (pureFinalPicks !== undefined) {
    if (!Array.isArray(pureFinalPicks)) return false;
    const pickSet = new Set(picks);
    if (
      pureFinalPicks.some((n) => !Number.isInteger(n) || !pickSet.has(n)) ||
      new Set(pureFinalPicks).size !== pureFinalPicks.length
    ) {
      return false;
    }
  }
  return true;
};

const computeStreaks = (settledChronological: Array<{ hit: boolean }>) => {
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

/** Immutable per-period forward-only snapshots and settlements for Fusion Pick 36. */
@Injectable()
export class FusionPick36LedgerService {
  private readonly directory: string;

  constructor() {
    this.directory = resolve(
      process.env.FUSION_PICK36_LEDGER_DIR || join(process.cwd(), 'data', 'fusion-pick36-ledger'),
      FUSION_PICK36_LEDGER_VERSION,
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

  private validatePayload(payload: FusionLedgerObservePayload) {
    if (!payload || typeof payload !== 'object') {
      throw new BadRequestException('前瞻留档参数无效');
    }
    if (payload.version !== FUSION_PICK36_LEDGER_VERSION) {
      throw new BadRequestException('前瞻留档规则版本不匹配');
    }
    if (!isValidPeriod(payload.source) || !isValidPeriod(payload.target)) {
      throw new BadRequestException('前瞻留档期号格式无效');
    }
    if (
      !payload.modes ||
      !isValidPartition(payload.modes.full5) ||
      !isValidPartition(payload.modes.stat4)
    ) {
      throw new BadRequestException('留档号码必须为 36 码保留 + 13 码排除的完整 1～49 划分');
    }
  }

  async observe(drawsInput: LedgerDraw[], candidate?: FusionLedgerObservePayload) {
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

    const byKey = new Map<string, LedgerDraw>();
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
            version: FUSION_PICK36_LEDGER_VERSION,
            target: { year: candidate.target.year, No: candidate.target.No },
            source: { year: candidate.source.year, No: candidate.source.No },
            savedAt: new Date().toISOString(),
            inputHash: createHash('sha256')
              .update(JSON.stringify(uniqueDraws.map((d) => [d.year, d.No, d.numbers])))
              .digest('hex'),
            historyDigest: typeof candidate.historyDigest === 'string' ? candidate.historyDigest : null,
            signalSummary: candidate.signalSummary ?? null,
            modes: {
              full5: {
                picks: [...candidate.modes.full5.picks].sort((a, b) => a - b),
                excluded: [...candidate.modes.full5.excluded],
                ...(candidate.modes.full5.pureFinalPicks
                  ? { pureFinalPicks: [...candidate.modes.full5.pureFinalPicks].sort((a, b) => a - b) }
                  : {}),
              },
              stat4: {
                picks: [...candidate.modes.stat4.picks].sort((a, b) => a - b),
                excluded: [...candidate.modes.stat4.excluded],
                ...(candidate.modes.stat4.pureFinalPicks
                  ? { pureFinalPicks: [...candidate.modes.stat4.pureFinalPicks].sort((a, b) => a - b) }
                  : {}),
              },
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
        snapshot.version !== FUSION_PICK36_LEDGER_VERSION ||
        !isValidPeriod(snapshot.target) ||
        !isValidPartition(snapshot.modes?.full5) ||
        !isValidPartition(snapshot.modes?.stat4)
      ) {
        throw new Error(`实战留档文件 ${name} 校验失败`);
      }

      const key = periodKey(snapshot.target);
      const actual = byKey.get(key);
      const settlementName = `${key}.result.json`;
      if (actual) {
        await this.createImmutable(settlementName, {
          actual: actual.numbers,
          special: actual.numbers[6],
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

    const buildModeStats = (modeKey: FusionLedgerModeKey) => {
      const entries = records.map((record) => {
        const mode = record.modes[modeKey];
        const special = record.settlement?.special ?? null;
        const hit = special !== null ? mode.picks.includes(special) : null;
        const purePicks = mode.pureFinalPicks ?? null;
        const pureHit = special !== null && purePicks !== null ? purePicks.includes(special) : null;
        return {
          target: record.target,
          source: record.source,
          savedAt: record.savedAt,
          settledAt: record.settlement?.settledAt ?? null,
          picks: mode.picks,
          excluded: mode.excluded,
          pureFinalPicks: purePicks,
          signalSummary: record.signalSummary,
          actual: record.settlement?.actual ?? null,
          special,
          hit,
          pureHit,
          revised: record.revised,
        };
      });

      const settledChronological = entries.filter(
        (e): e is typeof e & { hit: boolean } => e.hit !== null,
      );
      const count = settledChronological.length;
      const hitCount = settledChronological.filter((e) => e.hit).length;
      const hitRate = count > 0 ? hitCount / count : 0;
      const streaks = computeStreaks(settledChronological);

      const pureSettled = entries.filter(
        (e): e is typeof e & { pureHit: boolean; pureFinalPicks: number[] } =>
          e.pureHit !== null && Array.isArray(e.pureFinalPicks),
      );
      const pureCount = pureSettled.length;
      const pureHitCount = pureSettled.filter((e) => e.pureHit).length;
      const pureTotalBalls = pureSettled.reduce((sum, e) => sum + e.pureFinalPicks.length, 0);

      return {
        key: modeKey,
        count,
        hitCount,
        missCount: count - hitCount,
        hitRate,
        pendingCount: entries.length - count,
        roi47: count > 0 ? (hitRate * 47) / 36 - 1 : 0,
        roi485: count > 0 ? (hitRate * 48.5) / 36 - 1 : 0,
        pureCount,
        pureHitCount,
        pureHitRate: pureCount > 0 ? pureHitCount / pureCount : 0,
        pureAvgPickCount: pureCount > 0 ? pureTotalBalls / pureCount : 0,
        pureRoi47: pureTotalBalls > 0 ? (pureHitCount * 47 - pureTotalBalls) / pureTotalBalls : 0,
        pureRoi485: pureTotalBalls > 0 ? (pureHitCount * 48.5 - pureTotalBalls) / pureTotalBalls : 0,
        ...streaks,
        rows: [...entries].reverse(),
      };
    };

    return {
      status: 'ok',
      version: FUSION_PICK36_LEDGER_VERSION,
      start: records[0]?.target ?? null,
      latestArchived: records.at(-1)?.target ?? null,
      archivedThisCall,
      skipReason,
      message:
        '仅统计开奖入库前已不可变留档的预测；未访问页面的期次绝不补录。已结算记录按首次入库开奖号永久锁存。',
      modes: {
        full5: buildModeStats('full5'),
        stat4: buildModeStats('stat4'),
      },
    };
  }
}
