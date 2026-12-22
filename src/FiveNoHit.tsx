import {useEffect, useMemo, useRef, useState} from 'react';
import {Link, useLocation} from 'react-router-dom';
import {standardColorForNumber, type BallColor} from './lib/colorParityObservation';
import {
  FIVE_NO_HIT_RAND_2,
  FIVE_NO_HIT_RAND_5,
  FIVE_NO_HIT_RAND_6,
  FIVE_NO_HIT_RAND_7,
  simulateFiveNoHitSnowball,
  simulateSplitHedge,
  type FiveNoHitResult,
  type FiveNoHitSignalLevel,
  type FiveNoHitTabKey,
} from './lib/fiveNoHit';
import fiveNoHitWorkerUrl from './lib/fiveNoHit.worker.ts?worker&url';
import './PeakShapeObservation.css';
import './AdaptiveZodiacObservation.css';
import './ColorParityObservation.css';
import './FusionPick36.css';
import './FiveNoHit.css';

const WORKER_URL = new URL(fiveNoHitWorkerUrl, import.meta.url);

type LedgerPeriod = {year: number; No: number};

type DualLedgerRow = {
  target: LedgerPeriod;
  source: LedgerPeriod;
  savedAt: string;
  settledAt: string | null;
  groupAPicks5: number[];
  groupAPicks6: number[];
  groupAPicks7: number[];
  groupBPicks5: number[];
  actual: number[] | null;
  appearedA5: number[];
  appearedB5: number[];
  hitA5: boolean | null;
  hitA6: boolean | null;
  hitA7: boolean | null;
  hitB5: boolean | null;
  hedgeWinCount: 0 | 1 | 2 | null;
  revised: boolean;
};

type GreenLedgerRow = {
  target: LedgerPeriod;
  source: LedgerPeriod;
  savedAt: string;
  settledAt: string | null;
  signal: FiveNoHitSignalLevel;
  resonanceScore: number;
  threshold80: number | null;
  percentile: number | null;
  picks5: number[];
  picks6: number[];
  picks7: number[];
  actual: number[] | null;
  appeared5: number[];
  hit5: boolean | null;
  hit6: boolean | null;
  hit7: boolean | null;
  revised: boolean;
};

type ForwardLedgerState = {
  status: string;
  version: string;
  start: LedgerPeriod | null;
  latestArchived: LedgerPeriod | null;
  archivedThisCall: boolean;
  skipReason: string | null;
  message: string;
  dual: {
    count: number;
    pendingCount: number;
    bothHit: number;
    oneHit: number;
    bothMiss: number;
    noLossRate: number;
    bothHitRate: number;
    oneHitRate: number;
    fullLossRate: number;
    longestFullLoss: number | null;
    currentFullLoss: number | null;
    longestNoLoss: number | null;
    currentNoLoss: number | null;
    netAt210: number;
    roiAt210: number;
    hitA5Count: number;
    hitA5Rate: number;
    hitA6Count: number;
    hitA6Rate: number;
    hitA7Count: number;
    hitA7Rate: number;
    hitB5Count: number;
    hitB5Rate: number;
    rows: DualLedgerRow[];
  };
  green: {
    count: number;
    pendingCount: number;
    hit5Count: number;
    hit6Count: number;
    hit7Count: number;
    hit5Rate: number;
    hit6Rate: number;
    hit7Rate: number;
    roi5At210: number;
    roi6At255: number;
    roi7At305: number;
    currentMissStreak: number | null;
    longestMissStreak: number | null;
    currentHitStreak: number | null;
    longestHitStreak: number | null;
    rows: GreenLedgerRow[];
  };
};

const pad2 = (n: number) => String(n).padStart(2, '0');
const pad3 = (n: number) => String(n).padStart(3, '0');
const periodText = (p: LedgerPeriod | null | undefined) => (p ? `${p.year}-${pad3(p.No)}` : '—');
const pct = (value: number, count = 1) => (count > 0 ? `${(value * 100).toFixed(1)}%` : '—');
const signedPct = (value: number, count = 1) =>
  count > 0 ? `${value >= 0 ? '+' : ''}${(value * 100).toFixed(1)}%` : '—';
const signedHands = (value: number) => `${value >= 0 ? '+' : ''}${value.toFixed(1)} 手`;
const streakText = (v: number | null) => (v === null ? '—' : `${v} 期`);

function fmtYuan(value: number): string {
  if (!Number.isFinite(value)) return '0';
  const rounded = Math.round(value * 10) / 10;
  if (Math.abs(rounded - Math.round(rounded)) < 0.05) {
    return Math.round(rounded).toLocaleString('zh-CN');
  }
  return rounded.toLocaleString('zh-CN', {minimumFractionDigits: 1, maximumFractionDigits: 1});
}

function colorClass(color: BallColor | null | undefined): string {
  if (color === '红') return 'is-red';
  if (color === '绿') return 'is-green';
  if (color === '蓝') return 'is-blue';
  return '';
}

const ODDS5_OPTIONS = [2.0, 2.05, 2.1, 2.15, 2.2] as const;
const HEDGE_STAKE_PRESETS = [100, 200, 400, 1000] as const;
const GREEN_STAKE_PRESETS = [50, 100, 200, 500] as const;

type CopyKey = 'a5' | 'b5' | 'ab10' | 'a6' | 'a7' | 'g5' | 'g6' | 'g7';

function HedgeOutcomeTag({winCount}: {winCount: 0 | 1 | 2 | null}) {
  if (winCount === null) return <span className="azo-pending">待开奖</span>;
  if (winCount === 2) return <span className="fnh-hedge-pill is-both">双中翻倍 ✓✓</span>;
  if (winCount === 1) return <span className="fnh-hedge-pill is-one">中1保本 ✓</span>;
  return <span className="fnh-hedge-pill is-miss">双挂全亏 ×</span>;
}

function DashboardBody({
  data,
  ledger,
  ledgerError,
}: {
  data: FiveNoHitResult;
  ledger: ForwardLedgerState | null;
  ledgerError: string;
}) {
  const [tab, setTab] = useState<FiveNoHitTabKey>('hedge');
  const [odds5, setOdds5] = useState<number>(2.1);
  const [totalStakeInput, setTotalStakeInput] = useState<string>('200');
  const [greenStakeInput, setGreenStakeInput] = useState<string>('100');
  const [hedgeFilter, setHedgeFilter] = useState<'oos255' | 'year2026' | 'fullLoss' | 'all'>('oos255');
  const [greenFilter, setGreenFilter] = useState<'greenOnly' | 'oos255' | 'year2026' | 'failures' | 'all'>('greenOnly');
  const [limit, setLimit] = useState(35);
  const [copiedKey, setCopiedKey] = useState<CopyKey | null>(null);

  const current = data.current;
  const brief = current.dropBrief;
  const guide = data.executionGuide;
  const isGreenLight = current.greenSignal === 'green';

  const parsedTotalStake = Number(totalStakeInput);
  const totalStake = Number.isFinite(parsedTotalStake) && parsedTotalStake > 0 ? parsedTotalStake : 200;
  const halfStake = totalStake / 2;
  const bothHitReturn = totalStake * odds5;
  const bothHitProfit = bothHitReturn - totalStake;
  const oneHitReturn = halfStake * odds5;
  const oneHitProfit = oneHitReturn - totalStake;

  const parsedGreenStake = Number(greenStakeInput);
  const greenUnit = Number.isFinite(parsedGreenStake) && parsedGreenStake > 0 ? parsedGreenStake : 100;

  // Dynamic simulations at user-selected odds5
  const dynamicDual = useMemo(() => {
    const settled = data.rows.filter(r => r.actual !== null && r.warmupReady);
    const oosRows = settled.filter(r => r.year === data.focusYear && r.No >= data.oosStartNo);
    const y3Rows = settled.filter(r => r.year >= 2024);
    const recent20 = settled.slice(-20);
    return {
      oosHedge: simulateSplitHedge(
        oosRows.map(r => ({hitA: r.hitA5 === true, hitB: r.hitB5 === true})),
        odds5,
      ),
      y3Hedge: simulateSplitHedge(
        y3Rows.map(r => ({hitA: r.hitA5 === true, hitB: r.hitB5 === true})),
        odds5,
      ),
      recent20Hedge: simulateSplitHedge(
        recent20.map(r => ({hitA: r.hitA5 === true, hitB: r.hitB5 === true})),
        odds5,
      ),
      oosASnow: simulateFiveNoHitSnowball(
        oosRows.map(r => r.hitA5 === true),
        odds5,
      ),
      y3ASnow: simulateFiveNoHitSnowball(
        y3Rows.map(r => r.hitA5 === true),
        odds5,
      ),
    };
  }, [data.rows, data.focusYear, data.oosStartNo, odds5]);

  const dynamicGreen = useMemo(() => {
    const settled = data.rows.filter(
      r => r.actual !== null && r.warmupReady && r.sniperReady && r.greenSignal === 'green',
    );
    const oosHits = settled
      .filter(r => r.year === data.focusYear && r.No >= data.oosStartNo)
      .map(r => r.greenHit5 === true);
    const y3Hits = settled.filter(r => r.year >= 2024).map(r => r.greenHit5 === true);
    const recent20 = settled.slice(-20);
    const recent20Hits = recent20.filter(r => r.greenHit5 === true).length;
    return {
      oos: simulateFiveNoHitSnowball(oosHits, odds5),
      threeYear: simulateFiveNoHitSnowball(y3Hits, odds5),
      recent20Count: recent20.length,
      recent20Hits,
      recent20Net: recent20Hits * odds5 - recent20.length,
    };
  }, [data.rows, data.focusYear, data.oosStartNo, odds5]);

  const visibleHedgeRows = useMemo(() => {
    const settled = data.rows.filter(r => r.actual !== null && r.warmupReady);
    return [...settled].reverse().filter(row => {
      if (hedgeFilter === 'oos255') return row.year === data.focusYear && row.No >= data.oosStartNo;
      if (hedgeFilter === 'year2026') return row.year === data.focusYear;
      if (hedgeFilter === 'fullLoss') return row.year === data.focusYear && row.hedgeWinCount === 0;
      return true;
    });
  }, [data.rows, data.focusYear, data.oosStartNo, hedgeFilter]);

  const visibleGreenRows = useMemo(() => {
    const settled = data.rows.filter(r => r.actual !== null && r.warmupReady);
    return [...settled].reverse().filter(row => {
      if (greenFilter === 'greenOnly') return row.sniperReady && row.greenSignal === 'green';
      if (greenFilter === 'oos255') return row.year === data.focusYear && row.No >= data.oosStartNo;
      if (greenFilter === 'year2026') return row.year === data.focusYear;
      if (greenFilter === 'failures') {
        return row.sniperReady && row.greenSignal === 'green' && row.year === data.focusYear && row.greenHit5 === false;
      }
      return true;
    });
  }, [data.rows, data.focusYear, data.oosStartNo, greenFilter]);

  const handleCopy = async (text: string, key: CopyKey) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey(prev => (prev === key ? null : prev)), 2000);
    } catch {
      /* Clipboard may be unavailable */
    }
  };

  const integrity = data.integrity;
  const hasGapWarning =
    integrity.missingPeriods > 0 ||
    integrity.duplicatePeriods > 0 ||
    integrity.droppedAfterGap > 0 ||
    integrity.rejected > 0;

  const greenMeterPercent =
    current.greenPercentile !== null ? Math.min(100, Math.max(4, current.greenPercentile)) : 50;
  const greenHitStreak = data.threeYearGreen.k5.currentHit ?? 0;
  const greenInBrake = dynamicGreen.recent20Count >= 20 && dynamicGreen.recent20Net < 0;
  const greenSnowballReady = isGreenLight && !greenInBrake && greenHitStreak % 2 === 1;
  const greenRecommendedStake = !isGreenLight
    ? 0
    : greenInBrake
      ? greenUnit * 0.5
      : greenSnowballReady
        ? greenUnit * odds5
        : greenUnit;

  return (
    <>
      {hasGapWarning && (
        <div className="pso-message pso-warning" role="status">
          数据连续性提示：检测到 {integrity.missingPeriods} 个缺期、{integrity.duplicatePeriods} 个重复期、
          {integrity.rejected} 条异常记录。当前已按最长连续段（截至 {periodText(data.latest)}）计算，并暂停自动写入前瞻留档。
        </div>
      )}

      {/* 顶部模式切换栏 */}
      <div className="fp36-head-controls">
        <div className="fp36-mode-switch" role="group" aria-label="玩法模式切换">
          <button
            type="button"
            aria-pressed={tab === 'hedge'}
            className={tab === 'hedge' ? 'is-active' : undefined}
            onClick={() => {
              setTab('hedge');
              setLimit(35);
            }}
          >
            双注对冲（0.5 A + 0.5 B · 每期最稳·主推）
          </button>
          <button
            type="button"
            aria-pressed={tab === 'green'}
            className={tab === 'green' ? 'is-active' : undefined}
            onClick={() => {
              setTab('green');
              setLimit(35);
            }}
          >
            纯规律绿灯局（0 锚点 · 约 5 期打 1 次）
            <span
              className={`fnh-tab-dot ${isGreenLight ? 'is-green' : 'is-wait'}`}
              title={isGreenLight ? '本期触发绿灯' : '本期灰灯观望'}
            />
          </button>
        </div>
        <span className="pso-muted">
          随机基准：五不中 <b>{pct(FIVE_NO_HIT_RAND_5)}</b> · 六不中 <b>{pct(FIVE_NO_HIT_RAND_6)}</b> · 七不中{' '}
          <b>{pct(FIVE_NO_HIT_RAND_7)}</b> · 本地计算 {data.computeMs} ms
        </span>
      </div>

      {tab === 'hedge' ? (
        <>
          {/* ======================== 主推视图：双核 0.5 + 0.5 不重号双注对冲 ======================== */}
          <section className="pso-panel fp36-hero fnh-hero">
            <div>
              <div className="fp36-hero-top">
                <div>
                  <span className="pso-eyebrow">
                    第 {periodText(data.target)} 期 · 待开奖 · 每期都打 · 10 球彻底不重号
                  </span>
                  <h2>下期「五不中」双注对冲（A 组买一半 + B 组买一半）</h2>
                </div>
                <div className="fp36-copy-actions">
                  <button
                    type="button"
                    className="fp36-copy-btn"
                    onClick={() => void handleCopy(current.groupAPicks5.map(pad2).join(' '), 'a5')}
                  >
                    {copiedKey === 'a5' ? '已复制 A 组 ✓' : '复制 A 组 5 码'}
                  </button>
                  <button
                    type="button"
                    className="fp36-copy-btn fnh-btn-cyan"
                    onClick={() => void handleCopy(current.groupBPicks5.map(pad2).join(' '), 'b5')}
                  >
                    {copiedKey === 'b5' ? '已复制 B 组 ✓' : '复制 B 组 5 码'}
                  </button>
                  <button
                    type="button"
                    className="fp36-copy-btn is-amber"
                    onClick={() =>
                      void handleCopy(
                        `A组(0.5注): ${current.groupAPicks5.map(pad2).join(' ')}\nB组(0.5注): ${current.groupBPicks5
                          .map(pad2)
                          .join(' ')}`,
                        'ab10',
                      )
                    }
                  >
                    {copiedKey === 'ab10' ? '已复制双组 ✓' : '一键复制 A+B'}
                  </button>
                </div>
              </div>

              {/* 上期观察速览条 */}
              <div className="fnh-prev2-strip">
                <span>
                  前 3 期特码：
                  <b>
                    {pad2(brief.s1.number)}({brief.s1.wave}/{brief.s1.zodiac})
                  </b>{' '}
                  · {pad2(brief.s2.number)}({brief.s2.zodiac}) · {pad2(brief.s3.number)}({brief.s3.zodiac})
                </span>
                <span>
                  尾差 <code>{brief.tailDiff12}尾</code> · 尾和 <code>{brief.tailSum12}尾</code>
                </span>
                {brief.hotDropDiffTails.length > 0 ? (
                  <span className="fnh-hot-pill">
                    落球 7 位尾差撞车≥3次：
                    {brief.hotDropDiffTails.map(x => `${x.tail}尾(${x.count}次)`).join(' / ')}
                  </span>
                ) : null}
                {brief.goldTails.length > 0 ? (
                  <span className="fnh-overlap-pill">断 3 期金尾：{brief.goldTails.join('/')}尾</span>
                ) : null}
              </div>

              {/* A 组 + B 组 并排大卡片 */}
              <div className="fnh-dual-grid">
                {/* A 组卡片 */}
                <article className="fnh-dual-card" aria-label="A 组主力 5 码">
                  <div className="fnh-dual-card-head">
                    <div className="fnh-dual-card-title">
                      <strong>A 组 5 码 · 主力高胜率（买一半）</strong>
                      <small>多路定位先挑 7 个冷号 → 再用电脑自动规律优中选优留 5 个</small>
                    </div>
                    <span className="fnh-dual-stake-chip">0.5 注 · {fmtYuan(halfStake)} 元</span>
                  </div>
                  <div className="fnh-dual-balls">
                    {current.groupAPicks5.map(num => {
                      const info = current.ballInfos[num];
                      return (
                        <div key={num} className="fnh-dual-ball-cell">
                          <span className={`fnh-dual-ball-num ${colorClass(standardColorForNumber(num))}`}>
                            {pad2(num)}
                          </span>
                          <span className="fnh-dual-ball-sub">
                            {info ? `${info.zodiac}·遗${info.lag}期` : ''}
                          </span>
                          <div className="fnh-badge-row">
                            {info?.tags.slice(0, 2).map(tag => (
                              <span
                                key={tag.label}
                                className={`fnh-badge ${
                                  tag.tone === 'good'
                                    ? 'is-good'
                                    : tag.tone === 'warn'
                                      ? 'is-warn'
                                      : 'is-plain'
                                }`}
                              >
                                {tag.label}
                              </span>
                            ))}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </article>

                {/* B 组卡片 */}
                <article className="fnh-dual-card is-group-b" aria-label="B 组不重号 5 码">
                  <div className="fnh-dual-card-head">
                    <div className="fnh-dual-card-title">
                      <strong>B 组 5 码 · 不重号护盾（买另一半）</strong>
                      <small>避开近 3 期热号且与 A 组 0 重复，从三段冷区挑 5 个</small>
                    </div>
                    <span className="fnh-dual-stake-chip">0.5 注 · {fmtYuan(halfStake)} 元</span>
                  </div>
                  <div className="fnh-dual-balls">
                    {current.groupBPicks5.map(num => {
                      const info = current.ballInfos[num];
                      return (
                        <div key={num} className="fnh-dual-ball-cell">
                          <span className={`fnh-dual-ball-num ${colorClass(standardColorForNumber(num))}`}>
                            {pad2(num)}
                          </span>
                          <span className="fnh-dual-ball-sub">
                            {info ? `${info.zodiac}·遗${info.lag}期` : ''}
                          </span>
                          <div className="fnh-badge-row">
                            {info?.tags.slice(0, 2).map(tag => (
                              <span
                                key={tag.label}
                                className={`fnh-badge ${
                                  tag.tone === 'good'
                                    ? 'is-good'
                                    : tag.tone === 'warn'
                                      ? 'is-warn'
                                      : 'is-plain'
                                }`}
                              >
                                {tag.label}
                              </span>
                            ))}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </article>
              </div>

              {/* A 组顺延 6/7 码高赔率参考 */}
              <div className="fnh-ext-strip">
                <div className="fnh-ext-row">
                  <span className="fnh-ext-title">A 组顺延 6 码（六不中 · ~2.55倍）</span>
                  <div className="fnh-ext-nums">
                    {current.groupAPicks6.map(n => (
                      <span
                        key={n}
                        className={`fnh-mini-ball ${colorClass(standardColorForNumber(n))} ${
                          n === current.groupAExtra6 ? 'is-extra' : ''
                        }`}
                      >
                        {pad2(n)}
                      </span>
                    ))}
                    <small>+{pad2(current.groupAExtra6)}</small>
                    <button
                      type="button"
                      className="fp36-copy-btn"
                      style={{padding: '3px 8px', fontSize: 11}}
                      onClick={() => void handleCopy(current.groupAPicks6.map(pad2).join(' '), 'a6')}
                    >
                      {copiedKey === 'a6' ? '已复制 ✓' : '复制 6 码'}
                    </button>
                  </div>
                </div>
                <div className="fnh-ext-row">
                  <span className="fnh-ext-title">A 组顺延 7 码（七不中 · ~3.05倍）</span>
                  <div className="fnh-ext-nums">
                    {current.groupAPicks7.map(n => (
                      <span
                        key={n}
                        className={`fnh-mini-ball ${colorClass(standardColorForNumber(n))} ${
                          n === current.groupAExtra6 || n === current.groupAExtra7 ? 'is-extra' : ''
                        }`}
                      >
                        {pad2(n)}
                      </span>
                    ))}
                    <small>
                      +{pad2(current.groupAExtra6)} +{pad2(current.groupAExtra7)}
                    </small>
                    <button
                      type="button"
                      className="fp36-copy-btn fnh-btn-cyan"
                      style={{padding: '3px 8px', fontSize: 11}}
                      onClick={() => void handleCopy(current.groupAPicks7.map(pad2).join(' '), 'a7')}
                    >
                      {copiedKey === 'a7' ? '已复制 ✓' : '复制 7 码'}
                    </button>
                  </div>
                </div>
              </div>
            </div>

            <aside className="cpo-hero-aside" aria-label="双注对冲核心历史战绩">
              <h3>双注对冲核心战绩（每期都打）</h3>
              <dl className="cpo-aside-grid">
                <div className="is-accent">
                  <dt>近 100 期样本外不亏钱率</dt>
                  <dd>{pct(data.oosDual.hedge.noLossRate, data.oosDual.hedge.count)}</dd>
                  <small>
                    双中 {data.oosDual.hedge.bothHit} · 中1保本 {data.oosDual.hedge.oneHit} · 双挂{' '}
                    {data.oosDual.hedge.bothMiss}
                  </small>
                </div>
                <div>
                  <dt>最长连续全亏（样本外 / 三年）</dt>
                  <dd>
                    {streakText(data.oosDual.hedge.longestFullLoss)} /{' '}
                    {streakText(data.threeYearDual.hedge.longestFullLoss)}
                  </dd>
                  <small>
                    当前连不亏 {streakText(data.threeYearDual.hedge.currentNoLoss)} · 最长连不亏{' '}
                    {streakText(data.threeYearDual.hedge.longestNoLoss)}
                  </small>
                </div>
                <div>
                  <dt>跨年三年不亏钱率 (2024–{data.focusYear})</dt>
                  <dd>{pct(data.threeYearDual.hedge.noLossRate, data.threeYearDual.hedge.count)}</dd>
                  <small>
                    {data.threeYearDual.hedge.bothHit + data.threeYearDual.hedge.oneHit}/{data.threeYearDual.hedge.count} · 2.1倍{' '}
                    {signedHands(data.threeYearDual.hedge.netAtOdds)}
                  </small>
                </div>
                <div>
                  <dt>A 组单注五不中（样本外 / 三年）</dt>
                  <dd>
                    {pct(data.oosDual.groupA5.hitRate, data.oosDual.groupA5.count)} /{' '}
                    {pct(data.threeYearDual.groupA5.hitRate, data.threeYearDual.groupA5.count)}
                  </dd>
                  <small>
                    三年最长连对 {streakText(data.threeYearDual.groupA5.longestHit)} · 样本外连错{' '}
                    {streakText(data.oosDual.groupA5.longestMiss)}
                  </small>
                </div>
              </dl>
            </aside>
          </section>

          {/* 1.5 大白话分仓算账卡片 */}
          <section className="pso-panel fp36-final-panel fnh-exec-panel" aria-labelledby="fnh-hedge-exec-heading">
            <div className="fp36-final-head">
              <div>
                <span className="pso-eyebrow">SIMPLE SPLIT CALCULATOR · 一看就懂的分仓账本</span>
                <h2 id="fnh-hedge-exec-heading">第 {periodText(data.target)} 期 · 大白话买法与盈亏试算</h2>
                <p className="pso-muted">
                  把每期打算花的钱平均切成两半，分别买上面完全不重复的 A 组 5 码和 B 组 5 码。只要赔率 ≥ 2.0 倍，中 1 组就能保本甚至微赚，两组都中直接翻倍！
                </p>
              </div>
              <span className="fnh-signal-pill is-green">每期可打 · 稳控连亏</span>
            </div>

            <div className="fp36-exec-toolbar">
              <div className="fp36-exec-control">
                <span>五不中赔率：</span>
                <div className="fp36-mini-pills" role="group" aria-label="选择五不中赔率">
                  {ODDS5_OPTIONS.map(val => (
                    <button
                      key={val}
                      type="button"
                      className={odds5 === val ? 'is-active' : undefined}
                      onClick={() => setOdds5(val)}
                    >
                      {val.toFixed(2)} 倍
                    </button>
                  ))}
                </div>
              </div>
              <div className="fp36-exec-control">
                <span>每期总本金（自动对半分）：</span>
                <div className="fp36-mini-pills" role="group" aria-label="选择每期总本金">
                  {HEDGE_STAKE_PRESETS.map(val => (
                    <button
                      key={val}
                      type="button"
                      className={totalStake === val && totalStakeInput === String(val) ? 'is-active' : undefined}
                      onClick={() => setTotalStakeInput(String(val))}
                    >
                      {val} 元
                    </button>
                  ))}
                </div>
                <label className="fp36-stake-input-wrap">
                  <input
                    type="number"
                    min={2}
                    max={200000}
                    step={20}
                    aria-label="自定义每期总本金"
                    value={totalStakeInput}
                    onChange={e => setTotalStakeInput(e.target.value)}
                    onBlur={() => {
                      const v = Number(totalStakeInput);
                      if (!Number.isFinite(v) || v <= 0) setTotalStakeInput('200');
                    }}
                  />
                  <span>元/期</span>
                </label>
              </div>
            </div>

            <div className="fp36-exec-grid">
              {/* 卡1：本期三结果算账 */}
              <article className="fp36-exec-card is-ok">
                <div className="fp36-exec-card-top">
                  <span className="fp36-exec-step">① 本期怎么下注（总本金 {fmtYuan(totalStake)} 元）</span>
                  <span className="fp36-exec-badge is-good">50% + 50%</span>
                </div>
                <strong>
                  A 组买 {fmtYuan(halfStake)} 元 + B 组买 {fmtYuan(halfStake)} 元
                </strong>
                <ul className="fnh-outcome-list">
                  <li>
                    <span>两组全中（历史约 {pct(data.threeYearDual.hedge.bothHitRate)}）</span>
                    <b className="pso-ok">
                      拿回 {fmtYuan(bothHitReturn)} 元（净赚 +{fmtYuan(bothHitProfit)} 元）
                    </b>
                  </li>
                  <li>
                    <span>只中 1 组（历史约 {pct(data.threeYearDual.hedge.oneHitRate)}）</span>
                    <b style={{color: '#fde68a'}}>
                      拿回 {fmtYuan(oneHitReturn)} 元（{oneHitProfit >= 0 ? `微赚 +${fmtYuan(oneHitProfit)}` : `亏 ${fmtYuan(oneHitProfit)}`} 元）
                    </b>
                  </li>
                  <li>
                    <span>两组全挂（历史约 {pct(data.threeYearDual.hedge.fullLossRate)}）</span>
                    <b className="pso-bad">全亏 -{fmtYuan(totalStake)} 元</b>
                  </li>
                </ul>
              </article>

              {/* 卡2：近 20 期实况温度 */}
              <article className={`fp36-exec-card ${dynamicDual.recent20Hedge.netAtOdds >= 0 ? 'is-ok' : 'is-brake'}`}>
                <div className="fp36-exec-card-top">
                  <span className="fp36-exec-step">② 近 {guide.recent20Count} 期实况温度计</span>
                  <span
                    className={`fp36-exec-badge ${
                      dynamicDual.recent20Hedge.netAtOdds >= 0 ? 'is-good' : 'is-warn'
                    }`}
                  >
                    {dynamicDual.recent20Hedge.netAtOdds >= 0 ? '近期顺风' : '近期小震荡'}
                  </span>
                </div>
                <strong>
                  近 {guide.recent20Count} 期有 {guide.recent20NoLoss} 期没亏钱（
                  {pct(guide.recent20NoLoss / Math.max(1, guide.recent20Count))}）
                </strong>
                <p>
                  近 {guide.recent20Count} 期明细：双中 <b>{guide.recent20BothHit}</b> 次、中 1 保本{' '}
                  <b>{guide.recent20NoLoss - guide.recent20BothHit}</b> 次、双挂仅 <b>{guide.recent20FullLoss}</b> 次；按{' '}
                  {odds5.toFixed(2)} 倍净盈亏{' '}
                  <b className={dynamicDual.recent20Hedge.netAtOdds >= 0 ? 'pso-ok' : 'pso-bad'}>
                    {signedHands(dynamicDual.recent20Hedge.netAtOdds)}
                  </b>
                  。
                </p>
                <small className="fp36-exec-note">
                  当前状态：{guide.currentFullLossStreak > 0
                    ? `连续全亏 ${guide.currentFullLossStreak} 期`
                    : `已连续 ${guide.currentNoLossStreak} 期没亏钱`}
                  ；同时 A 组单注近 20 期中 {guide.recent20AHits5} 次。
                </small>
              </article>

              {/* 卡3：按当前赔率动态测算收益 */}
              <article className="fp36-exec-card is-stake">
                <div className="fp36-exec-card-top">
                  <span className="fp36-exec-step">③ 实测收益参考（按 {odds5.toFixed(2)} 倍算）</span>
                  <span className="fp36-exec-badge is-neutral">每期平推 1 份总本金</span>
                </div>
                <strong>
                  近 100 期样本外：{signedHands(dynamicDual.oosHedge.netAtOdds)}（回撤{' '}
                  {dynamicDual.oosHedge.maxDDAtOdds.toFixed(1)} 手）
                </strong>
                <p>
                  跨年三年共 <b>{dynamicDual.y3Hedge.count}</b> 期，平推双注对冲累计净赚{' '}
                  <b className={dynamicDual.y3Hedge.netAtOdds >= 0 ? 'pso-ok' : 'pso-bad'}>
                    {signedHands(dynamicDual.y3Hedge.netAtOdds)}
                  </b>{' '}
                  （ROI {signedPct(dynamicDual.y3Hedge.roiAtOdds)}），最大回撤仅{' '}
                  <b>{dynamicDual.y3Hedge.maxDDAtOdds.toFixed(1)}</b> 手。
                </p>
                <small className="fp36-exec-note">
                  若更看重爆发力、单打 A 组（不拆 B 组）：三年平推 {signedHands(dynamicDual.y3ASnow.flatNet)} / 赢1滚1{' '}
                  {signedHands(dynamicDual.y3ASnow.snow2Net)}（样本外平推 {signedHands(dynamicDual.oosASnow.flatNet)}）。
                </small>
              </article>
            </div>
          </section>

          {/* 2. 号码怎么挑出来的（A 组来源 + B 组三筐 + 可折叠规律透明表） */}
          <section className="pso-panel">
            <h2>第 {periodText(data.target)} 期 · A 组与 B 组怎么挑出来的（全透明）</h2>
            <p className="pso-muted">
              两套不同角度的选号互相补位：A 组用多路历史定位先圈出 7 个最稳冷号，再用电脑自动学的 60 维规律（包含最新发现的「落球 7 位尾差撞车」规律）精挑最硬 5 个；B 组彻底避开近 3 期和 A 组，从三个冷区间各挑冷号组盾。
            </p>

            <h3 className="fnh-sub-heading">A 组 · 多路定位候选池（共筛出 7 码，再经电脑规律打分留 5 码）</h3>
            <div className="fnh-algos-grid">
              {current.m4RawAlgos.map(algo => (
                <article key={algo.key} className="fp36-signal-card fnh-algo-card">
                  <div className="fp36-signal-head">
                    <h3>{algo.name}</h3>
                    <span className="fp36-tag is-wave">提供 {algo.picks.length} 码</span>
                  </div>
                  <div className="fnh-algo-picks">
                    {algo.picks.map(n => (
                      <span key={n} className={`fp36-ball ${colorClass(standardColorForNumber(n))}`}>
                        {pad2(n)}
                      </span>
                    ))}
                  </div>
                  <p className="fp36-signal-nums">{algo.details}</p>
                </article>
              ))}
            </div>

            <h3 className="fnh-sub-heading">
              B 组 · 严格黄金三段不重号护盾（排除近 3 期 {brief.excludedRecent3Count} 个热号与 A 组 5 码，二不中随机基准{' '}
              {pct(FIVE_NO_HIT_RAND_2)}）
            </h3>
            <div className="fnh-algos-grid">
              {current.groupBBands.map(band => (
                <article key={band.key} className="fp36-signal-card fnh-algo-card">
                  <div className="fp36-signal-head">
                    <h3>{band.name}</h3>
                    <span className="fp36-tag is-wave">剩余 {band.poolSize} 码 → 挑 2</span>
                  </div>
                  <div className="fnh-algo-picks">
                    {band.picks.map(n => (
                      <span key={n} className={`fp36-ball ${colorClass(standardColorForNumber(n))}`}>
                        {pad2(n)}
                      </span>
                    ))}
                    <span className="fnh-algo-detail">{band.details}</span>
                  </div>
                  <p className="fp36-signal-nums">
                    {band.lagRangeLabel}，与 A 组 0 重合；三筐共 6 球，踢掉最弱 1 球即得 B 组 5 码。
                  </p>
                </article>
              ))}
            </div>

            <details className="fp36-details-49">
              <summary>查看本期电脑自动学会的 60 维规律 Top 榜（0 手写权重，含「落球 7 位尾差撞车」规律）</summary>
              <div className="fnh-rules-grid">
                <div>
                  <h3 style={{fontSize: 13, margin: '4px 0 8px', color: '#6ee7b7'}}>
                    Top 10 自动加分规律（历史最不容易开出）
                  </h3>
                  <div className="pso-table-wrap" tabIndex={0}>
                    <table>
                      <thead>
                        <tr>
                          <th>类别</th>
                          <th>电脑自动查出的规律</th>
                          <th>规律强度</th>
                          <th>历史单球不中率</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.topPositiveRules.map(rule => (
                          <tr key={rule.cellIndex}>
                            <td className="pso-muted">{rule.category}</td>
                            <td>
                              <b>{rule.label}</b>
                            </td>
                            <td className="pso-ok">+{(rule.weight * 100).toFixed(1)}</td>
                            <td>
                              {pct(rule.allMissRate)} <small className="pso-muted">(n={rule.sampleCount})</small>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                <div>
                  <h3 style={{fontSize: 13, margin: '4px 0 8px', color: '#fca5a5'}}>
                    Top 8 自动避雷红线（历史最容易开出，自动扣分）
                  </h3>
                  <div className="pso-table-wrap" tabIndex={0}>
                    <table>
                      <thead>
                        <tr>
                          <th>类别</th>
                          <th>自动避雷规律</th>
                          <th>避雷扣分</th>
                          <th>历史单球不中率</th>
                        </tr>
                      </thead>
                      <tbody>
                        {data.topNegativeRules.map(rule => (
                          <tr key={rule.cellIndex}>
                            <td className="pso-muted">{rule.category}</td>
                            <td>
                              <b>{rule.label}</b>
                            </td>
                            <td className="pso-bad">{(rule.weight * 100).toFixed(1)}</td>
                            <td>
                              {pct(rule.allMissRate)} <small className="pso-muted">(n={rule.sampleCount})</small>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </div>
            </details>

            {current.anchorVotes && current.anchorVotes.length > 0 ? (
              <details className="fp36-details-49">
                <summary>查看本期 A 组 23 路定位实时投票明细（按近期不中表现动态加权）</summary>
                <div className="pso-table-wrap" tabIndex={0} style={{marginTop: 10}}>
                  <table>
                    <thead>
                      <tr>
                        <th>定位公式</th>
                        <th>分组</th>
                        <th>本期指向号码</th>
                        <th>近况准确度</th>
                        <th>近 2 期连对状态</th>
                      </tr>
                    </thead>
                    <tbody>
                      {current.anchorVotes.map(item => (
                        <tr key={item.name}>
                          <td>
                            <b>{item.name}</b>
                          </td>
                          <td className="pso-muted">
                            {item.group === 'linear' ? '主线性' : item.group === 'interact' ? '交互位' : '非线性'}
                          </td>
                          <td>
                            <span className={`fnh-mini-ball ${colorClass(standardColorForNumber(item.number))}`}>
                              {pad2(item.number)}
                            </span>
                          </td>
                          <td>{pct(item.ewmaAcc)}</td>
                          <td className="pso-muted">
                            上期 {item.ok1 ? '✓' : '×'} · 上上期 {item.ok2 ? '✓' : '×'}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </details>
            ) : null}
          </section>

          {/* 3. 真前瞻实战留档战绩（双注对冲） */}
          <section className="pso-panel fp36-ledger-panel" aria-labelledby="fnh-dual-ledger-heading">
            <div className="fp36-ledger-head">
              <div>
                <span className="pso-eyebrow">STRICT FORWARD-ONLY LIVE LEDGER</span>
                <h2 id="fnh-dual-ledger-heading">
                  {ledger?.start
                    ? `${periodText(ledger.start)} 期起真前瞻实战战绩（双注对冲）`
                    : '真前瞻实战留档 · 等待首期开奖结算'}
                </h2>
                <p className="pso-muted">
                  {ledger?.message ??
                    '每期开奖入库前自动在服务端永久锁单留档 A/B 两组 5 码，开奖后按全 7 码自动结算，绝不事后补录或篡改。'}
                </p>
              </div>
              <span
                className={`fp36-ledger-status ${
                  ledgerError ? 'is-warn' : ledger?.latestArchived ? 'is-ok' : ''
                }`}
              >
                {ledgerError
                  ? '服务端留档暂不可用'
                  : ledger?.archivedThisCall
                    ? `已新留档第 ${periodText(ledger.latestArchived)} 期`
                    : ledger?.latestArchived
                      ? `最新留档：第 ${periodText(ledger.latestArchived)} 期`
                      : '尚未写入留档'}
              </span>
            </div>

            {ledgerError ? (
              <p className="pso-muted" style={{marginTop: 10}}>
                留档接口提示：{ledgerError}（不影响本地实时计算与历史回测）
              </p>
            ) : null}
            {ledger?.skipReason ? (
              <p className="pso-muted" style={{marginTop: 8}}>
                本次留档说明：{ledger.skipReason}
              </p>
            ) : null}

            {ledger ? (
              <>
                <div className="fp36-ledger-kpis">
                  <div className="fp36-ledger-kpi is-accent">
                    <span>双注实战不亏钱率</span>
                    <strong>{ledger.dual.count > 0 ? pct(ledger.dual.noLossRate) : '待结算'}</strong>
                    <small>
                      {ledger.dual.count > 0
                        ? `不亏 ${ledger.dual.bothHit + ledger.dual.oneHit}/${ledger.dual.count} · 2.1倍 ${signedHands(ledger.dual.netAt210)}`
                        : `已有 ${ledger.dual.pendingCount} 期锁单等待开奖`}
                    </small>
                  </div>
                  <div className="fp36-ledger-kpi">
                    <span>双中 / 中1保本 / 双挂</span>
                    <strong>
                      {ledger.dual.count > 0
                        ? `${ledger.dual.bothHit} / ${ledger.dual.oneHit} / ${ledger.dual.bothMiss}`
                        : '—'}
                    </strong>
                    <small>
                      {ledger.dual.count > 0
                        ? `双中率 ${pct(ledger.dual.bothHitRate)} · 实盘ROI ${signedPct(ledger.dual.roiAt210)}`
                        : '开奖后自动结算三档结果'}
                    </small>
                  </div>
                  <div className="fp36-ledger-kpi">
                    <span>最长连亏 / 当前连不亏</span>
                    <strong>
                      {streakText(ledger.dual.longestFullLoss)} / {streakText(ledger.dual.currentNoLoss)}
                    </strong>
                    <small>
                      当前连亏 {streakText(ledger.dual.currentFullLoss)} · 最长连不亏{' '}
                      {streakText(ledger.dual.longestNoLoss)}
                    </small>
                  </div>
                  <div className="fp36-ledger-kpi">
                    <span>A 组单注实战 (5 / 6 / 7码)</span>
                    <strong>
                      {ledger.dual.count > 0
                        ? `${pct(ledger.dual.hitA5Rate)} / ${pct(ledger.dual.hitA6Rate)}`
                        : '待结算'}
                    </strong>
                    <small>
                      {ledger.dual.count > 0
                        ? `A5 ${ledger.dual.hitA5Count}/${ledger.dual.count} · B5 ${pct(ledger.dual.hitB5Rate)} · A7 ${pct(ledger.dual.hitA7Rate)}`
                        : '同步记录 A 组 5/6/7 码与 B 组 5 码'}
                    </small>
                  </div>
                </div>

                {ledger.dual.rows.length > 0 ? (
                  <details className="fp36-details-49" open={ledger.dual.rows.length <= 10}>
                    <summary>查看全部 {ledger.dual.rows.length} 条双注对冲真前瞻留档明细（最新在前）</summary>
                    <div className="pso-table-wrap" tabIndex={0} style={{marginTop: 10}}>
                      <table>
                        <thead>
                          <tr>
                            <th>目标期</th>
                            <th>A 组 5 码（红标=撞号）</th>
                            <th>B 组 5 码（红标=撞号）</th>
                            <th>实际开奖全 7 码</th>
                            <th>双注结果</th>
                            <th>A 组 5/6/7</th>
                          </tr>
                        </thead>
                        <tbody>
                          {ledger.dual.rows.map(row => {
                            const actSet = row.actual ? new Set(row.actual) : null;
                            return (
                              <tr key={periodText(row.target)} className={row.hedgeWinCount === 0 ? 'pso-failure' : ''}>
                                <td>{periodText(row.target)}</td>
                                <td>
                                  <div className="fp36-excl-inline">
                                    {row.groupAPicks5.map(n => (
                                      <span key={n} className={actSet?.has(n) ? 'is-killed-special' : undefined}>
                                        {pad2(n)}
                                      </span>
                                    ))}
                                  </div>
                                </td>
                                <td>
                                  <div className="fp36-excl-inline">
                                    {row.groupBPicks5.map(n => (
                                      <span key={n} className={actSet?.has(n) ? 'is-killed-special' : undefined}>
                                        {pad2(n)}
                                      </span>
                                    ))}
                                  </div>
                                </td>
                                <td className="pso-muted">
                                  {row.actual ? row.actual.map(pad2).join(' ') : <span className="azo-pending">待开奖</span>}
                                  {row.revised ? <small className="cpo-switch-tag">数据修订</small> : null}
                                </td>
                                <td>
                                  <HedgeOutcomeTag winCount={row.hedgeWinCount} />
                                </td>
                                <td>
                                  {row.hitA5 === null ? (
                                    '—'
                                  ) : (
                                    <>
                                      <span className={row.hitA5 ? 'pso-ok' : 'pso-bad'}>{row.hitA5 ? '5✓' : '5×'}</span>
                                      {' / '}
                                      <span className={row.hitA6 ? 'pso-ok' : 'pso-bad'}>{row.hitA6 ? '6✓' : '6×'}</span>
                                      {' / '}
                                      <span className={row.hitA7 ? 'pso-ok' : 'pso-bad'}>{row.hitA7 ? '7✓' : '7×'}</span>
                                    </>
                                  )}
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  </details>
                ) : null}
              </>
            ) : null}
          </section>

          {/* 4. 多周期 & 分年度对比双表 */}
          <section className="pso-panel">
            <h2>多周期与跨年验证（严格开奖前因果回测 · 2.1 倍赔率）</h2>
            <p className="pso-muted">
              每一期都只用开奖前数据自动推算 A/B 两组，绝无偷看未来数据；你可以同时对照「每期双注对冲」「A 组单注」「纯规律绿灯局」三年真实表现。
            </p>
            <div className="cpo-compare-tables">
              <div className="cpo-table-box">
                <h3>分阶段窗口表现（双注对冲 · 每期都打）</h3>
                <div className="pso-table-wrap" tabIndex={0}>
                  <table>
                    <thead>
                      <tr>
                        <th>统计区间</th>
                        <th>不亏钱率</th>
                        <th>双中 / 中1 / 双挂</th>
                        <th>最长连亏</th>
                        <th>2.1倍净赚</th>
                        <th>A 组五不中</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.windowRows.map(row => {
                        const h = row.dual.hedge;
                        const a5 = row.dual.groupA5;
                        return (
                          <tr key={row.key} className={row.key === 'oos255' ? 'is-emphasis-row' : ''}>
                            <td>
                              <b>{row.label.split(' / ')[0]}</b>
                            </td>
                            <td>
                              <strong className="cpo-hi-rate">{pct(h.noLossRate, h.count)}</strong>{' '}
                              <span className="cpo-sub-cnt">({h.bothHit + h.oneHit}/{h.count})</span>
                            </td>
                            <td className="pso-muted">
                              {h.bothHit} / {h.oneHit} / {h.bothMiss}
                            </td>
                            <td>{streakText(h.longestFullLoss)}</td>
                            <td className={h.netAtOdds >= 0 ? 'pso-ok' : 'pso-bad'}>{signedHands(h.netAtOdds)}</td>
                            <td>{pct(a5.hitRate, a5.count)}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>

              <div className="cpo-table-box">
                <h3>分年度跨年对比（双注对冲 vs A 组单注 vs 绿灯局）</h3>
                <div className="pso-table-wrap" tabIndex={0}>
                  <table>
                    <thead>
                      <tr>
                        <th>年份</th>
                        <th>双注不亏钱率</th>
                        <th>最长连亏</th>
                        <th>双注2.1x净赚</th>
                        <th>A 组五不中</th>
                        <th>纯规律绿灯局</th>
                      </tr>
                    </thead>
                    <tbody>
                      {data.yearRows.map(row => (
                        <tr key={row.year} className={row.year === data.focusYear ? 'is-emphasis-row' : ''}>
                          <td>
                            <b>{row.year} 年</b>
                          </td>
                          <td>
                            <strong className="cpo-hi-rate">
                              {pct(row.dual.hedge.noLossRate, row.dual.hedge.count)}
                            </strong>
                          </td>
                          <td>{streakText(row.dual.hedge.longestFullLoss)}</td>
                          <td className={row.dual.hedge.netAtOdds >= 0 ? 'pso-ok' : 'pso-bad'}>
                            {signedHands(row.dual.hedge.netAtOdds)}
                          </td>
                          <td>{pct(row.dual.groupA5.hitRate, row.dual.groupA5.count)}</td>
                          <td>
                            {pct(row.green.k5.hitRate, row.green.k5.count)}{' '}
                            <span className="cpo-sub-cnt">
                              ({row.green.k5.hits}/{row.green.k5.count})
                            </span>
                          </td>
                        </tr>
                      ))}
                      <tr className="is-emphasis-row">
                        <td>
                          <b>2024–{data.focusYear} 合计</b>
                        </td>
                        <td>
                          <strong className="cpo-hi-rate">
                            {pct(data.threeYearDual.hedge.noLossRate, data.threeYearDual.hedge.count)}
                          </strong>
                        </td>
                        <td>{streakText(data.threeYearDual.hedge.longestFullLoss)}</td>
                        <td className={data.threeYearDual.hedge.netAtOdds >= 0 ? 'pso-ok' : 'pso-bad'}>
                          {signedHands(data.threeYearDual.hedge.netAtOdds)}
                        </td>
                        <td>{pct(data.threeYearDual.groupA5.hitRate, data.threeYearDual.groupA5.count)}</td>
                        <td>
                          {pct(data.threeYearGreen.k5.hitRate, data.threeYearGreen.k5.count)}{' '}
                          <span className="cpo-sub-cnt">
                            ({data.threeYearGreen.k5.hits}/{data.threeYearGreen.k5.count})
                          </span>
                        </td>
                      </tr>
                    </tbody>
                  </table>
                </div>
              </div>
            </div>

            {data.fullLossRuns2026.length > 0 ? (
              <details className="fp36-details-49">
                <summary>
                  查看 {data.focusYear} 年连续「双挂全亏」记录（≥ 2 期，共 {data.fullLossRuns2026.length} 段）
                </summary>
                <ul className="fp36-miss-runs" style={{marginTop: 10}}>
                  {[...data.fullLossRuns2026].reverse().map(run => (
                    <li key={periodText(run.from)}>
                      <span>
                        {periodText(run.from)} → {periodText(run.through)}
                      </span>
                      <b>
                        连亏 {run.length} 期{run.ongoing ? ' · 持续中' : ''}
                      </b>
                    </li>
                  ))}
                </ul>
              </details>
            ) : (
              <p className="pso-muted" style={{marginTop: 10}}>
                {data.focusYear} 年目前没有出现连续 2 期以上的双挂全亏。
              </p>
            )}
          </section>

          {/* 5. 双注对冲逐期回测明细表 */}
          <section className="pso-panel">
            <div className="pso-record-head">
              <div>
                <h2>逐期回测明细（双核不重号双注对冲）</h2>
              </div>
              <label>
                显示范围{' '}
                <select
                  aria-label="显示范围"
                  value={hedgeFilter}
                  onChange={e => {
                    setHedgeFilter(e.target.value as typeof hedgeFilter);
                    setLimit(35);
                  }}
                >
                  <option value="oos255">近 100 期真样本外 ({data.oosStartNo}期起)</option>
                  <option value="year2026">{data.focusYear} 全年</option>
                  <option value="fullLoss">仅 {data.focusYear} 双挂全亏期</option>
                  <option value="all">全部跨年历史</option>
                </select>
              </label>
            </div>

            <div className="pso-table-wrap" tabIndex={0} aria-label="双注对冲逐期回测明细">
              <table>
                <thead>
                  <tr>
                    <th>期号</th>
                    <th>实际开奖全 7 码</th>
                    <th>A 组 5 码（红标=撞号）</th>
                    <th>B 组 5 码（红标=撞号）</th>
                    <th>双注结果</th>
                    <th>A 组 5 / 6 / 7</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleHedgeRows.slice(0, limit).map(row => {
                    const actSet = row.actual ? new Set(row.actual) : null;
                    return (
                      <tr key={`${row.year}-${row.No}`} className={row.hedgeWinCount === 0 ? 'pso-failure' : ''}>
                        <td>{periodText(row)}</td>
                        <td className="pso-muted">{row.actual ? row.actual.map(pad2).join(' ') : '待开奖'}</td>
                        <td>
                          <div className="fp36-excl-inline">
                            {row.groupAPicks5.map(n => (
                              <span key={n} className={actSet?.has(n) ? 'is-killed-special' : undefined}>
                                {pad2(n)}
                              </span>
                            ))}
                          </div>
                        </td>
                        <td>
                          <div className="fp36-excl-inline">
                            {row.groupBPicks5.map(n => (
                              <span key={n} className={actSet?.has(n) ? 'is-killed-special' : undefined}>
                                {pad2(n)}
                              </span>
                            ))}
                          </div>
                        </td>
                        <td>
                          <HedgeOutcomeTag winCount={row.hedgeWinCount} />
                        </td>
                        <td>
                          <span className={row.hitA5 ? 'pso-ok' : 'pso-bad'}>{row.hitA5 ? '5✓' : '5×'}</span>
                          {' / '}
                          <span className={row.hitA6 ? 'pso-ok' : 'pso-bad'}>{row.hitA6 ? '6✓' : '6×'}</span>
                          {' / '}
                          <span className={row.hitA7 ? 'pso-ok' : 'pso-bad'}>{row.hitA7 ? '7✓' : '7×'}</span>
                        </td>
                      </tr>
                    );
                  })}
                  {visibleHedgeRows.length === 0 ? (
                    <tr>
                      <td colSpan={6}>当前筛选条件下暂无记录。</td>
                    </tr>
                  ) : null}
                </tbody>
              </table>
            </div>

            <div className="pso-record-footer">
              <span>
                显示 {Math.min(limit, visibleHedgeRows.length)} / {visibleHedgeRows.length} 条
              </span>
              {limit < visibleHedgeRows.length ? (
                <button type="button" onClick={() => setLimit(v => v + 50)}>
                  再显示 50 条
                </button>
              ) : null}
            </div>
          </section>
        </>
      ) : (
        <>
          {/* ======================== 副视图：保留原纯规律绿灯狙击局（0 锚点） ======================== */}
          <section className="pso-panel fp36-hero fnh-hero">
            <div>
              <div className="fp36-hero-top">
                <div>
                  <span className="pso-eyebrow">
                    第 {periodText(data.target)} 期 · 0 锚点纯规律狙击 · 约每 5 期出手 1 次
                  </span>
                  <h2>下期「纯规律绿灯局」精选 5 码（全 7 码不开）</h2>
                </div>
                <div className="fp36-copy-actions">
                  <button
                    type="button"
                    className="fp36-copy-btn"
                    onClick={() => void handleCopy(current.greenPicks5.map(pad2).join(' '), 'g5')}
                  >
                    {copiedKey === 'g5' ? '已复制 5 码 ✓' : '一键复制 5 码'}
                  </button>
                  <button
                    type="button"
                    className="fp36-copy-btn is-amber"
                    onClick={() => void handleCopy(current.greenPicks6.map(pad2).join(' '), 'g6')}
                  >
                    {copiedKey === 'g6' ? '已复制 6 码 ✓' : '复制 6 码'}
                  </button>
                  <button
                    type="button"
                    className="fp36-copy-btn fnh-btn-cyan"
                    onClick={() => void handleCopy(current.greenPicks7.map(pad2).join(' '), 'g7')}
                  >
                    {copiedKey === 'g7' ? '已复制 7 码 ✓' : '复制 7 码'}
                  </button>
                </div>
              </div>

              <div
                className={`fnh-signal-banner ${isGreenLight ? 'is-green' : 'is-wait'}`}
                role="status"
                aria-label="本期绿灯狙击信号"
              >
                <div className="fnh-signal-left">
                  <span className={`fnh-signal-dot ${isGreenLight ? 'is-green' : 'is-wait'}`} />
                  <div className="fnh-signal-text">
                    <strong>
                      {isGreenLight
                        ? '🟢 绿灯出手 · 本期触发前 20% 极强共振局'
                        : current.greenSignal === 'skip'
                          ? '⚪ 灰灯观望 · 规律较分散（建议等绿灯或回主推双注对冲）'
                          : '⚪ 灰灯观望 · 普通共振局（未到前 20% 绿灯线）'}
                    </strong>
                    <p>
                      {isGreenLight
                        ? '完全不依赖固定锚点，多条自动规律同时指向这 5 个号；可单独按「赢 1 滚 1」狙击，或叠加主推「双注对冲」。'
                        : `距上次绿灯局已过 ${guide.drawsSinceLastGreen} 期（平均约 5 期亮 1 次绿灯）；平时每期直接用主推「双注对冲」即可。`}
                    </p>
                  </div>
                </div>
                <div className="fnh-signal-meter">
                  <span>
                    共振强度 <b>{(current.greenResonanceScore * 10).toFixed(2)}</b> / 绿灯线{' '}
                    <b>{current.greenThreshold80 !== null ? (current.greenThreshold80 * 10).toFixed(2) : '—'}</b>
                    {current.greenPercentile !== null ? `（前 ${Math.max(1, 100 - current.greenPercentile)}%）` : ''}
                  </span>
                  <div className="fnh-signal-bar" aria-hidden="true">
                    <div className="fnh-signal-bar-fill" style={{width: `${greenMeterPercent}%`}} />
                  </div>
                </div>
              </div>

              <div className="fp36-block-label">
                <span>纯规律核心 5 码（升序）</span>
                <small>彻底扔掉近 3 期热号，从 4~6 / 7~10 / 11+ 三筐冷号各挑 2 码再踢最弱第 6 码</small>
              </div>
              <div className="fnh-big-balls" role="group" aria-label="纯规律绿灯局 5 个号码">
                {current.greenPicks5.map(num => {
                  const info = current.ballInfos[num];
                  return (
                    <div key={num} className="fnh-big-ball-card">
                      <span className={`fnh-big-ball ${colorClass(standardColorForNumber(num))}`}>
                        {pad2(num)}
                      </span>
                      <span className="fnh-ball-meta">
                        {info ? `${info.zodiac} · 遗${info.lag}期` : ''}
                      </span>
                      <div className="fnh-badge-row">
                        {info?.tags.slice(0, 2).map(tag => (
                          <span
                            key={tag.label}
                            className={`fnh-badge ${
                              tag.tone === 'good'
                                ? 'is-good'
                                : tag.tone === 'warn'
                                  ? 'is-warn'
                                  : 'is-plain'
                            }`}
                          >
                            {tag.label}
                          </span>
                        ))}
                      </div>
                    </div>
                  );
                })}
              </div>

              <div className="fnh-ext-strip">
                <div className="fnh-ext-row">
                  <span className="fnh-ext-title">完整三筐 6 码（六不中 · ~2.55倍）</span>
                  <div className="fnh-ext-nums">
                    {current.greenPicks6.map(n => (
                      <span
                        key={n}
                        className={`fnh-mini-ball ${colorClass(standardColorForNumber(n))} ${
                          n === current.greenExtra6 ? 'is-extra' : ''
                        }`}
                      >
                        {pad2(n)}
                      </span>
                    ))}
                    <small>+{pad2(current.greenExtra6)}</small>
                  </div>
                </div>
                <div className="fnh-ext-row">
                  <span className="fnh-ext-title">顺延 7 码（七不中 · ~3.05倍）</span>
                  <div className="fnh-ext-nums">
                    {current.greenPicks7.map(n => (
                      <span
                        key={n}
                        className={`fnh-mini-ball ${colorClass(standardColorForNumber(n))} ${
                          n === current.greenExtra6 || n === current.greenExtra7 ? 'is-extra' : ''
                        }`}
                      >
                        {pad2(n)}
                      </span>
                    ))}
                    <small>
                      +{pad2(current.greenExtra6)} +{pad2(current.greenExtra7)}
                    </small>
                  </div>
                </div>
              </div>
            </div>

            <aside className="cpo-hero-aside" aria-label="纯规律绿灯局核心战绩">
              <h3>纯规律绿灯局战绩（仅绿灯出手）</h3>
              <dl className="cpo-aside-grid">
                <div className="is-accent">
                  <dt>样本外五不中 ({data.oosStartNo}期起)</dt>
                  <dd>{pct(data.oosGreen.k5.hitRate, data.oosGreen.k5.count)}</dd>
                  <small>
                    {data.oosGreen.k5.hits}/{data.oosGreen.k5.count} · 超随机{' '}
                    {signedPct(data.oosGreen.k5.edge, data.oosGreen.k5.count)}
                  </small>
                </div>
                <div>
                  <dt>三年最长连对 / 最长连错</dt>
                  <dd>
                    {streakText(data.threeYearGreen.k5.longestHit)} /{' '}
                    {streakText(data.threeYearGreen.k5.longestMiss)}
                  </dd>
                  <small>
                    样本外连错 {streakText(data.oosGreen.k5.longestMiss)} · 当前连对{' '}
                    {streakText(data.threeYearGreen.k5.currentHit)}
                  </small>
                </div>
                <div>
                  <dt>跨年三年五不中 (2024–{data.focusYear})</dt>
                  <dd>{pct(data.threeYearGreen.k5.hitRate, data.threeYearGreen.k5.count)}</dd>
                  <small>
                    {data.threeYearGreen.k5.hits}/{data.threeYearGreen.k5.count} · 超随机{' '}
                    {signedPct(data.threeYearGreen.k5.edge, data.threeYearGreen.k5.count)}
                  </small>
                </div>
                <div>
                  <dt>六不中战绩 (三年 / 样本外)</dt>
                  <dd>
                    {pct(data.threeYearGreen.k6.hitRate, data.threeYearGreen.k6.count)} /{' '}
                    {pct(data.oosGreen.k6.hitRate, data.oosGreen.k6.count)}
                  </dd>
                  <small>
                    七不中样本外 {pct(data.oosGreen.k7.hitRate, data.oosGreen.k7.count)}
                  </small>
                </div>
              </dl>
            </aside>
          </section>

          {/* 绿灯局赢1滚1资金纪律 */}
          <section className="pso-panel fp36-final-panel fnh-exec-panel">
            <div className="fp36-final-head">
              <div>
                <span className="pso-eyebrow">GREEN-LIGHT SNIPER · 只打绿灯 + 赢 1 滚 1</span>
                <h2>第 {periodText(data.target)} 期 · 绿灯局买法参考</h2>
                <p className="pso-muted">
                  只在前 20% 极强共振亮绿灯时出手；中了下一把用利润滚仓一次，再中立刻落袋退回基准，绝不输了加倍。
                </p>
              </div>
              <span className={`fnh-signal-pill ${isGreenLight ? 'is-green' : 'is-wait'}`}>
                {isGreenLight ? '🟢 本期绿灯出手' : '⚪ 本期灰灯观望'}
              </span>
            </div>

            <div className="fp36-exec-toolbar">
              <div className="fp36-exec-control">
                <span>五不中赔率：</span>
                <div className="fp36-mini-pills">
                  {ODDS5_OPTIONS.map(val => (
                    <button
                      key={val}
                      type="button"
                      className={odds5 === val ? 'is-active' : undefined}
                      onClick={() => setOdds5(val)}
                    >
                      {val.toFixed(2)} 倍
                    </button>
                  ))}
                </div>
              </div>
              <div className="fp36-exec-control">
                <span>绿灯基准金额：</span>
                <div className="fp36-mini-pills">
                  {GREEN_STAKE_PRESETS.map(val => (
                    <button
                      key={val}
                      type="button"
                      className={greenUnit === val && greenStakeInput === String(val) ? 'is-active' : undefined}
                      onClick={() => setGreenStakeInput(String(val))}
                    >
                      {val} 元
                    </button>
                  ))}
                </div>
                <label className="fp36-stake-input-wrap">
                  <input
                    type="number"
                    min={1}
                    max={100000}
                    step={10}
                    aria-label="自定义绿灯基准金额"
                    value={greenStakeInput}
                    onChange={e => setGreenStakeInput(e.target.value)}
                    onBlur={() => {
                      const v = Number(greenStakeInput);
                      if (!Number.isFinite(v) || v <= 0) setGreenStakeInput('100');
                    }}
                  />
                  <span>元/次</span>
                </label>
              </div>
            </div>

            <div className="fp36-exec-grid">
              <article
                className={`fp36-exec-card ${
                  !isGreenLight ? '' : greenInBrake ? 'is-brake' : greenSnowballReady ? 'is-stake' : 'is-ok'
                }`}
              >
                <div className="fp36-exec-card-top">
                  <span className="fp36-exec-step">① 本期绿灯建议</span>
                  <span className={`fp36-exec-badge ${!isGreenLight ? 'is-neutral' : 'is-good'}`}>
                    {!isGreenLight
                      ? '灰灯空仓'
                      : greenInBrake
                        ? '半仓 50%'
                        : greenSnowballReady
                          ? `滚仓 ${odds5}x`
                          : '基准 1x'}
                  </span>
                </div>
                <strong>
                  {!isGreenLight
                    ? '灰灯观望（每期实战请看主推「双注对冲」）'
                    : `绿灯亮起 · 建议买 ${fmtYuan(greenRecommendedStake)} 元`}
                </strong>
                <p>
                  近 {dynamicGreen.recent20Count} 次绿灯中 <b>{dynamicGreen.recent20Hits}</b> 次（按{' '}
                  {odds5.toFixed(2)} 倍净盈亏 <b>{signedHands(dynamicGreen.recent20Net)}</b>）。
                </p>
              </article>

              <article className="fp36-exec-card is-stake">
                <div className="fp36-exec-card-top">
                  <span className="fp36-exec-step">② 绿灯局收益模拟 ({odds5.toFixed(2)}倍)</span>
                  <span className="fp36-exec-badge is-neutral">近 100 期样本外</span>
                </div>
                <strong>
                  平推 {signedHands(dynamicGreen.oos.flatNet)} → 滚仓 {signedHands(dynamicGreen.oos.snow2Net)}
                </strong>
                <p>
                  样本外共 <b>{dynamicGreen.oos.count}</b> 次绿灯，最大回撤：平推{' '}
                  <b>{dynamicGreen.oos.flatMaxDD.toFixed(1)}</b> 手 vs 滚仓{' '}
                  <b>{dynamicGreen.oos.snow2MaxDD.toFixed(1)}</b> 手。
                </p>
                <small className="fp36-exec-note">
                  三年共 {dynamicGreen.threeYear.count} 次绿灯：平推 {signedHands(dynamicGreen.threeYear.flatNet)} → 滚仓{' '}
                  {signedHands(dynamicGreen.threeYear.snow2Net)}
                </small>
              </article>

              <article className="fp36-exec-card">
                <div className="fp36-exec-card-top">
                  <span className="fp36-exec-step">③ 纯规律三筐来源</span>
                  <span className="fp36-exec-badge is-neutral">0 锚点纯统计</span>
                </div>
                <strong>完全不靠固定公式，纯靠电脑自动学规律</strong>
                <p>
                  4~6 期挑 <b>{current.greenBands[0].picks.map(pad2).join(' / ')}</b>、7~10 期挑{' '}
                  <b>{current.greenBands[1].picks.map(pad2).join(' / ')}</b>、11+ 期挑{' '}
                  <b>{current.greenBands[2].picks.map(pad2).join(' / ')}</b>，踢掉最弱 1 码成 5 码。
                </p>
              </article>
            </div>
          </section>

          {/* 绿灯局真前瞻实战留档 */}
          <section className="pso-panel fp36-ledger-panel">
            <div className="fp36-ledger-head">
              <div>
                <span className="pso-eyebrow">STRICT FORWARD-ONLY GREEN LEDGER</span>
                <h2>
                  {ledger?.start
                    ? `${periodText(ledger.start)} 期起真前瞻实战战绩（仅统计绿灯局）`
                    : '纯规律绿灯局真前瞻留档 · 等待首期绿灯'}
                </h2>
              </div>
            </div>
            {ledger ? (
              <div className="fp36-ledger-kpis">
                <div className="fp36-ledger-kpi is-accent">
                  <span>绿灯五不中实战胜率</span>
                  <strong>{ledger.green.count > 0 ? pct(ledger.green.hit5Rate) : '待结算'}</strong>
                  <small>
                    {ledger.green.count > 0
                      ? `命中 ${ledger.green.hit5Count}/${ledger.green.count} · 2.1倍ROI ${signedPct(ledger.green.roi5At210)}`
                      : `已有 ${ledger.green.pendingCount} 期绿灯待开奖`}
                  </small>
                </div>
                <div className="fp36-ledger-kpi">
                  <span>绿灯六不中实战</span>
                  <strong>{ledger.green.count > 0 ? pct(ledger.green.hit6Rate) : '待结算'}</strong>
                  <small>
                    {ledger.green.count > 0 ? `命中 ${ledger.green.hit6Count}/${ledger.green.count}` : '随机基准 37.5%'}
                  </small>
                </div>
                <div className="fp36-ledger-kpi">
                  <span>绿灯七不中实战</span>
                  <strong>{ledger.green.count > 0 ? pct(ledger.green.hit7Rate) : '待结算'}</strong>
                  <small>
                    {ledger.green.count > 0 ? `命中 ${ledger.green.hit7Count}/${ledger.green.count}` : '随机基准 31.4%'}
                  </small>
                </div>
                <div className="fp36-ledger-kpi">
                  <span>绿灯连对 / 最长连错</span>
                  <strong>
                    {streakText(ledger.green.currentHitStreak)} / {streakText(ledger.green.longestMissStreak)}
                  </strong>
                  <small>最长连对 {streakText(ledger.green.longestHitStreak)}</small>
                </div>
              </div>
            ) : null}
          </section>

          {/* 绿灯局逐期回测表 */}
          <section className="pso-panel">
            <div className="pso-record-head">
              <div>
                <h2>纯规律绿灯局 · 逐期回测明细</h2>
              </div>
              <label>
                显示范围{' '}
                <select
                  aria-label="绿灯局显示范围"
                  value={greenFilter}
                  onChange={e => {
                    setGreenFilter(e.target.value as typeof greenFilter);
                    setLimit(35);
                  }}
                >
                  <option value="greenOnly">仅看绿灯狙击局（前 20%）</option>
                  <option value="oos255">近 100 期样本外 ({data.oosStartNo}期起·含灰灯)</option>
                  <option value="year2026">{data.focusYear} 全年</option>
                  <option value="failures">仅 {data.focusYear} 绿灯未中期</option>
                  <option value="all">全部跨年历史</option>
                </select>
              </label>
            </div>

            <div className="pso-table-wrap" tabIndex={0}>
              <table>
                <thead>
                  <tr>
                    <th>期号</th>
                    <th>信号</th>
                    <th>共振分</th>
                    <th>实际开奖全 7 码</th>
                    <th>核心 5 码（红标=撞号）</th>
                    <th>+6 / +7</th>
                    <th>五不中</th>
                    <th>六 / 七不中</th>
                  </tr>
                </thead>
                <tbody>
                  {visibleGreenRows.slice(0, limit).map(row => {
                    const actSet = row.actual ? new Set(row.actual) : null;
                    return (
                      <tr key={`${row.year}-${row.No}`} className={row.greenHit5 === false ? 'pso-failure' : ''}>
                        <td>{periodText(row)}</td>
                        <td>
                          <span className={`fnh-signal-pill ${row.greenSignal === 'green' ? 'is-green' : 'is-wait'}`}>
                            {row.greenSignal === 'green' ? '绿灯' : '灰灯'}
                          </span>
                        </td>
                        <td className="pso-muted">
                          {(row.greenResonanceScore * 10).toFixed(2)}
                          {row.greenThreshold80 !== null ? ` / ${(row.greenThreshold80 * 10).toFixed(1)}` : ''}
                        </td>
                        <td className="pso-muted">{row.actual ? row.actual.map(pad2).join(' ') : '待开奖'}</td>
                        <td>
                          <div className="fp36-excl-inline">
                            {row.greenPicks5.map(n => (
                              <span key={n} className={actSet?.has(n) ? 'is-killed-special' : undefined}>
                                {pad2(n)}
                              </span>
                            ))}
                          </div>
                        </td>
                        <td>
                          <div className="fp36-excl-inline">
                            <span className={actSet?.has(row.greenExtra6) ? 'is-killed-special' : undefined}>
                              {pad2(row.greenExtra6)}
                            </span>
                            <span className={actSet?.has(row.greenExtra7) ? 'is-killed-special' : undefined}>
                              {pad2(row.greenExtra7)}
                            </span>
                          </div>
                        </td>
                        <td>
                          <span className={row.greenHit5 ? 'pso-ok' : 'pso-bad'}>
                            {row.greenHit5 ? '五不中✓' : `撞 ${row.greenAppeared5.map(pad2).join(',')}`}
                          </span>
                        </td>
                        <td>
                          <span className={row.greenHit6 ? 'pso-ok' : 'pso-bad'}>{row.greenHit6 ? '6✓' : '6×'}</span>
                          {' / '}
                          <span className={row.greenHit7 ? 'pso-ok' : 'pso-bad'}>{row.greenHit7 ? '7✓' : '7×'}</span>
                        </td>
                      </tr>
                    );
                  })}
                  {visibleGreenRows.length === 0 ? (
                    <tr>
                      <td colSpan={8}>当前筛选条件下暂无记录。</td>
                    </tr>
                  ) : null}
                </tbody>
              </table>
            </div>

            <div className="pso-record-footer">
              <span>
                显示 {Math.min(limit, visibleGreenRows.length)} / {visibleGreenRows.length} 条
              </span>
              {limit < visibleGreenRows.length ? (
                <button type="button" onClick={() => setLimit(v => v + 50)}>
                  再显示 50 条
                </button>
              ) : null}
            </div>
          </section>
        </>
      )}
    </>
  );
}

export default function FiveNoHitPage() {
  const location = useLocation();
  const [result, setResult] = useState<FiveNoHitResult | null>(null);
  const [ledger, setLedger] = useState<ForwardLedgerState | null>(null);
  const [ledgerError, setLedgerError] = useState('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refreshTick, setRefreshTick] = useState(0);
  const [updatedAt, setUpdatedAt] = useState('');
  const lastSnapshot = useRef<string | null>(null);

  useEffect(() => {
    const refreshWhenVisible = () => {
      if (document.visibilityState === 'visible') setRefreshTick(v => v + 1);
    };
    const timer = window.setInterval(refreshWhenVisible, 60_000);
    document.addEventListener('visibilitychange', refreshWhenVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', refreshWhenVisible);
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let disposed = false;
    let worker: Worker | null = null;
    const timeout = window.setTimeout(() => controller.abort('timeout'), 25_000);

    async function syncLedger(computed: FiveNoHitResult | null) {
      try {
        const res =
          computed && computed.canRecordForward
            ? await fetch('/api/kill/five-no-hit/ledger/observe', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                cache: 'no-store',
                signal: controller.signal,
                body: JSON.stringify({
                  version: computed.version,
                  source: computed.latest,
                  target: computed.target,
                  historyDigest: computed.historyDigest,
                  dual: {
                    groupAPicks5: computed.current.groupAPicks5,
                    groupAPicks6: computed.current.groupAPicks6,
                    groupAPicks7: computed.current.groupAPicks7,
                    groupBPicks5: computed.current.groupBPicks5,
                  },
                  green: {
                    signal: computed.current.greenSignal,
                    resonanceScore: computed.current.greenResonanceScore,
                    threshold80: computed.current.greenThreshold80,
                    percentile: computed.current.greenPercentile,
                    picks5: computed.current.greenPicks5,
                    picks6: computed.current.greenPicks6,
                    picks7: computed.current.greenPicks7,
                  },
                }),
              })
            : await fetch('/api/kill/five-no-hit/ledger', {
                cache: 'no-store',
                signal: controller.signal,
              });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const json = (await res.json()) as ForwardLedgerState;
        if (!disposed) {
          setLedger(json);
          setLedgerError('');
        }
      } catch (err) {
        if (!disposed && !controller.signal.aborted) {
          setLedgerError(err instanceof Error ? err.message : '留档接口请求失败');
        }
      }
    }

    async function load() {
      setLoading(true);
      setError('');
      try {
        const response = await fetch('/api/history', {cache: 'no-store', signal: controller.signal});
        if (!response.ok) throw new Error(`历史数据读取失败（HTTP ${response.status}）`);
        const snapshotText = await response.text();
        if (disposed) return;

        if (snapshotText === lastSnapshot.current && result) {
          await syncLedger(result);
          if (!disposed) {
            setUpdatedAt(new Date().toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai'}));
            setLoading(false);
          }
          return;
        }

        const parsedHistory: unknown = JSON.parse(snapshotText);
        worker = new Worker(WORKER_URL, {type: 'module'});
        worker.onmessage = (event: MessageEvent<{result?: FiveNoHitResult; error?: string}>) => {
          if (disposed) return;
          worker?.terminate();
          if (event.data.result) {
            const computed = event.data.result;
            lastSnapshot.current = snapshotText;
            setResult(computed);
            setUpdatedAt(new Date().toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai'}));
            void syncLedger(computed).finally(() => {
              if (!disposed) setLoading(false);
            });
          } else {
            setError(event.data.error ?? '计算失败，请刷新重试');
            setLoading(false);
          }
        };
        worker.onerror = () => {
          if (!disposed) {
            setError('后台计算异常，请刷新重试');
            setLoading(false);
          }
          worker?.terminate();
        };
        worker.postMessage({history: parsedHistory});
      } catch (reason) {
        if (!disposed) {
          setError(
            controller.signal.reason === 'timeout'
              ? '读取超时，请点击刷新重试'
              : reason instanceof Error
                ? reason.message
                : '加载失败',
          );
          setLoading(false);
        }
      } finally {
        window.clearTimeout(timeout);
      }
    }

    void load();
    return () => {
      disposed = true;
      window.clearTimeout(timeout);
      controller.abort();
      worker?.terminate();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [refreshTick]);

  return (
    <main className="pso-page fp36-page fnh-page">
      <div className="pso-shell">
        <header className="pso-head">
          <div>
            <span className="pso-eyebrow">DUAL-CORE SPLIT HEDGE · 0.5 + 0.5 不重号双注对冲 · 每期最稳</span>
            <h1>五不中（双核对冲）</h1>
            <p>
              每期挑出 2 组完全不重号的 5 码（共 10 球），把本金对半分「A 组买一半 + B 组买一半」：只要中 1 组就能保本微赚、两组全中直接翻倍，把连续全亏牢牢压住；同时保留「纯规律绿灯局」一键切换。
            </p>
          </div>
          <nav className="azo-history-actions" aria-label="页面操作">
            <Link to={{pathname: '/kill/fusion-pick36', search: location.search}}>多维 36 码</Link>
            <Link to={{pathname: '/history', search: location.search}}>去同步开奖</Link>
            <button type="button" disabled={loading} onClick={() => setRefreshTick(v => v + 1)}>
              {loading ? '计算中…' : '刷新数据'}
            </button>
          </nav>
        </header>

        {loading && !result ? (
          <div className="pso-message" role="status">
            正在后台运行双核精筛与 0.5 + 0.5 不重号双注对冲回测…
          </div>
        ) : null}

        {error ? (
          <div className="pso-message pso-error" role="alert">
            加载失败：{error}
          </div>
        ) : null}

        {result ? <DashboardBody data={result} ledger={ledger} ledgerError={ledgerError} /> : null}

        {result ? (
          <footer className="pso-footer">
            最近检查 {updatedAt} · 连续历史截至 {periodText(result.latest)}（共 {result.integrity.usedCount} 期） · 规则版本 {result.version}
          </footer>
        ) : null}
      </div>
    </main>
  );
}
