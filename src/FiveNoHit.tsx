import {useEffect, useMemo, useRef, useState} from 'react';
import {Link, useLocation} from 'react-router-dom';
import {standardColorForNumber, type BallColor} from './lib/colorParityObservation';
import {
  FIVE_NO_HIT_RAND_2,
  FIVE_NO_HIT_RAND_5,
  FIVE_NO_HIT_RAND_6,
  FIVE_NO_HIT_RAND_7,
  simulateFiveNoHitSnowball,
  type FiveNoHitResult,
  type FiveNoHitSignalLevel,
  type FiveNoHitViewKey,
} from './lib/fiveNoHit';
import fiveNoHitWorkerUrl from './lib/fiveNoHit.worker.ts?worker&url';
import './PeakShapeObservation.css';
import './AdaptiveZodiacObservation.css';
import './ColorParityObservation.css';
import './FusionPick36.css';
import './FiveNoHit.css';

const WORKER_URL = new URL(fiveNoHitWorkerUrl, import.meta.url);

type LedgerPeriod = {year: number; No: number};

type LedgerRow = {
  target: LedgerPeriod;
  source: LedgerPeriod;
  savedAt: string;
  settledAt: string | null;
  signal: FiveNoHitSignalLevel;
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

type LedgerViewStats = {
  key: FiveNoHitViewKey;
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
  rows: LedgerRow[];
};

type ForwardLedgerState = {
  status: string;
  version: string;
  start: LedgerPeriod | null;
  latestArchived: LedgerPeriod | null;
  archivedThisCall: boolean;
  skipReason: string | null;
  message: string;
  views: Record<FiveNoHitViewKey, LedgerViewStats>;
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

const ODDS5_OPTIONS = [2.05, 2.1, 2.15, 2.2] as const;
const STAKE_PRESETS = [50, 100, 200, 500] as const;

type CopyKey = 'p5' | 'p6' | 'p7';

function DashboardBody({
  data,
  ledger,
  ledgerError,
}: {
  data: FiveNoHitResult;
  ledger: ForwardLedgerState | null;
  ledgerError: string;
}) {
  const [view, setView] = useState<FiveNoHitViewKey>('every');
  const [odds5, setOdds5] = useState<number>(2.1);
  const [stakeInput, setStakeInput] = useState<string>('100');
  const [filter, setFilter] = useState<'oos255' | 'year2026' | 'greenOnly' | 'failures' | 'all'>('oos255');
  const [limit, setLimit] = useState(35);
  const [copiedKey, setCopiedKey] = useState<CopyKey | null>(null);

  const current = data.current;
  const brief = current.dropBrief;
  const guide = data.executionGuide;
  const isGreenTab = view === 'pureGreen';
  const isGreenLight = current.pureGreenSignal === 'green';

  const activePicks5 =
    view === 'every' ? current.picks5 : view === 'pureEvery' ? current.pureEveryPicks5 : current.pureGreenPicks5;
  const activePicks6 =
    view === 'every' ? current.picks6 : view === 'pureEvery' ? current.pureEveryPicks6 : current.pureGreenPicks6;
  const activePicks7 =
    view === 'every' ? current.picks7 : view === 'pureEvery' ? current.pureEveryPicks7 : current.pureGreenPicks7;
  const activeExtra6 =
    view === 'every' ? current.extra6 : view === 'pureEvery' ? current.pureEveryExtra6 : current.pureGreenExtra6;
  const activeExtra7 =
    view === 'every' ? current.extra7 : view === 'pureEvery' ? current.pureEveryExtra7 : current.pureGreenExtra7;
  const activeBands = view === 'pureEvery' ? current.pureEveryBands : current.pureGreenBands;

  const viewTitle =
    view === 'every'
      ? '每期单注最优（12 均匀公式 + 镜像 + 85 维规律 · 主推）'
      : view === 'pureEvery'
        ? '0 公式纯规律每期（新 79 维 · 对照）'
        : '纯规律绿灯局（0 公式 · 约 5 期打 1 次）';

  const oos = data.oosSummary[view];
  const threeYear = data.threeYearSummary[view];
  const missRuns = data.missRuns2026[view];
  const liveView = ledger?.views[view] ?? null;

  const parsedStake = Number(stakeInput);
  const baseUnit = Number.isFinite(parsedStake) && parsedStake > 0 ? parsedStake : 100;

  const activeRecentCount =
    view === 'every'
      ? guide.recent20EveryCount
      : view === 'pureEvery'
        ? guide.recent20PureEveryCount
        : guide.recent20PureGreenCount;
  const activeRecentHits =
    view === 'every'
      ? guide.recent20EveryHits
      : view === 'pureEvery'
        ? guide.recent20PureEveryHits
        : guide.recent20PureGreenHits;
  const activeHitStreak =
    view === 'every'
      ? guide.currentEveryHitStreak
      : view === 'pureEvery'
        ? guide.currentPureEveryHitStreak
        : guide.currentPureGreenHitStreak;

  const recent20Pnl = activeRecentHits * odds5 - activeRecentCount;
  const inBrake = activeRecentCount >= 20 && recent20Pnl < 0;
  const shouldPlay = !isGreenTab || isGreenLight;
  const isSnowballReady = shouldPlay && !inBrake && activeHitStreak % 2 === 1;
  const recommendedStake = !shouldPlay
    ? 0
    : inBrake
      ? baseUnit * 0.5
      : isSnowballReady
        ? baseUnit * odds5
        : baseUnit;

  // Dynamic snowball simulation at user-selected odds5
  const dynamicSnowball = useMemo(() => {
    const settled = data.rows.filter(r => r.actual !== null && r.warmupReady);
    const pool =
      view === 'pureGreen'
        ? settled.filter(r => r.sniperReady && r.pureGreenSignal === 'green')
        : settled;
    const hitOf = (r: (typeof settled)[number]) =>
      view === 'every'
        ? r.hit5 === true
        : view === 'pureEvery'
          ? r.pureEveryHit5 === true
          : r.pureGreenHit5 === true;
    const oosHits = pool.filter(r => r.year === data.focusYear && r.No >= data.oosStartNo).map(hitOf);
    const y3Hits = pool.filter(r => r.year >= 2024).map(hitOf);
    return {
      oos: simulateFiveNoHitSnowball(oosHits, odds5),
      threeYear: simulateFiveNoHitSnowball(y3Hits, odds5),
    };
  }, [data.rows, data.focusYear, data.oosStartNo, view, odds5]);

  const visibleRows = useMemo(() => {
    const settled = data.rows.filter(r => r.actual !== null && r.warmupReady);
    return [...settled].reverse().filter(row => {
      const hit5 =
        view === 'every' ? row.hit5 : view === 'pureEvery' ? row.pureEveryHit5 : row.pureGreenHit5;
      if (filter === 'greenOnly') return row.sniperReady && row.pureGreenSignal === 'green';
      if (filter === 'oos255') return row.year === data.focusYear && row.No >= data.oosStartNo;
      if (filter === 'year2026') return row.year === data.focusYear;
      if (filter === 'failures') {
        const matchScope = view === 'pureGreen' ? row.sniperReady && row.pureGreenSignal === 'green' : true;
        return matchScope && row.year === data.focusYear && hit5 === false;
      }
      return true;
    });
  }, [data.rows, data.focusYear, data.oosStartNo, filter, view]);

  const handleCopy = async (numbers: number[], key: CopyKey) => {
    try {
      await navigator.clipboard.writeText(numbers.map(pad2).join(' '));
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
    current.pureGreenPercentile !== null ? Math.min(100, Math.max(4, current.pureGreenPercentile)) : 50;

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
        <div className="fp36-mode-switch" role="group" aria-label="单注模式切换">
          <button
            type="button"
            aria-pressed={view === 'every'}
            className={view === 'every' ? 'is-active' : undefined}
            onClick={() => {
              setView('every');
              setFilter('oos255');
              setLimit(35);
            }}
          >
            每期单注最优（85 维·主推）
          </button>
          <button
            type="button"
            aria-pressed={view === 'pureEvery'}
            className={view === 'pureEvery' ? 'is-active' : undefined}
            onClick={() => {
              setView('pureEvery');
              setFilter('oos255');
              setLimit(35);
            }}
          >
            0 公式纯规律每期（79 维）
          </button>
          <button
            type="button"
            aria-pressed={view === 'pureGreen'}
            className={view === 'pureGreen' ? 'is-active' : undefined}
            onClick={() => {
              setView('pureGreen');
              setFilter('greenOnly');
              setLimit(35);
            }}
          >
            纯规律绿灯局（约 5 期 1 次）
            <span
              className={`fnh-tab-dot ${isGreenLight ? 'is-green' : 'is-wait'}`}
              title={isGreenLight ? '本期绿灯' : '本期灰灯'}
            />
          </button>
        </div>
        <span className="pso-muted">
          随机基准：五不中 <b>{pct(FIVE_NO_HIT_RAND_5)}</b> · 六不中 <b>{pct(FIVE_NO_HIT_RAND_6)}</b> · 七不中{' '}
          <b>{pct(FIVE_NO_HIT_RAND_7)}</b> · 本地计算 {data.computeMs} ms
        </span>
      </div>

      {/* 1. 单注 Hero 主卡片 */}
      <section className="pso-panel fp36-hero fnh-hero">
        <div>
          <div className="fp36-hero-top">
            <div>
              <span className="pso-eyebrow">
                第 {periodText(data.target)} 期 · 待开奖 · {viewTitle}
              </span>
              <h2>
                {view === 'every'
                  ? '下期「五不中」每期单注精选 5 码（一期不落）'
                  : view === 'pureEvery'
                    ? '下期「五不中」0 公式纯规律每期 5 码'
                    : '下期「五不中」纯规律无短板绿灯 5 码'}
              </h2>
            </div>
            <div className="fp36-copy-actions">
              <button
                type="button"
                className="fp36-copy-btn"
                onClick={() => void handleCopy(activePicks5, 'p5')}
              >
                {copiedKey === 'p5' ? '已复制 5 码 ✓' : '一键复制 5 码'}
              </button>
              <button
                type="button"
                className="fp36-copy-btn is-amber"
                onClick={() => void handleCopy(activePicks6, 'p6')}
              >
                {copiedKey === 'p6' ? '已复制 6 码 ✓' : '复制 6 码'}
              </button>
              <button
                type="button"
                className="fp36-copy-btn fnh-btn-cyan"
                onClick={() => void handleCopy(activePicks7, 'p7')}
              >
                {copiedKey === 'p7' ? '已复制 7 码 ✓' : '复制 7 码'}
              </button>
            </div>
          </div>

          {/* 绿灯标签下显示绿灯/灰灯信号条 */}
          {isGreenTab ? (
            <div
              className={`fnh-signal-banner ${isGreenLight ? 'is-green' : 'is-wait'}`}
              role="status"
              aria-label="本期纯规律绿灯信号"
            >
              <div className="fnh-signal-left">
                <span className={`fnh-signal-dot ${isGreenLight ? 'is-green' : 'is-wait'}`} />
                <div className="fnh-signal-text">
                  <strong>
                    {isGreenLight
                      ? '🟢 绿灯出手 · 本期 5 球无短板（前 20% 极稳局）'
                      : '⚪ 灰灯观望 · 距上次绿灯已过 ' + guide.drawsSinceLastPureGreen + ' 期'}
                  </strong>
                  <p>
                    {isGreenLight
                      ? '连最弱的第 5 球都过了高分门槛，符合 0 公式绿灯局出手条件。'
                      : '每期都买请直接看主推标签「每期单注最优（85 维）」。'}
                  </p>
                </div>
              </div>
              <div className="fnh-signal-meter">
                <span>
                  短板分 <b>{(current.pureGreenMinScore * 10).toFixed(2)}</b> / 绿灯线{' '}
                  <b>{current.pureGreenThreshold80 !== null ? (current.pureGreenThreshold80 * 10).toFixed(2) : '—'}</b>
                </span>
                <div className="fnh-signal-bar" aria-hidden="true">
                  <div className="fnh-signal-bar-fill" style={{width: `${greenMeterPercent}%`}} />
                </div>
              </div>
            </div>
          ) : null}

          {/* 本期宏观惯性与核心特征速览条 */}
          <div className="fnh-prev2-strip">
            <span>
              前 3 期特码：
              <b>
                {pad2(brief.s1.number)}({brief.s1.wave}/{brief.s1.zodiac})
              </b>{' '}
              · {pad2(brief.s2.number)}({brief.s2.zodiac}) · {pad2(brief.s3.number)}({brief.s3.zodiac})
            </span>
            <span>{brief.oddMomentumLabel}</span>
            <span>{brief.bigMomentumLabel}</span>
            {brief.hotDropDiffTails.length > 0 ? (
              <span className="fnh-hot-pill">
                落球尾差撞车≥3次：{brief.hotDropDiffTails.map(x => `${x.tail}尾(${x.count}次)`).join('/')}
              </span>
            ) : null}
            {brief.coldZodiacs.length > 0 ? (
              <span className="fnh-hot-pill">
                断4+期冷肖：{brief.coldZodiacs.map(x => `${x.zodiac}(断${x.gap}期)`).join('·')}
              </span>
            ) : null}
            {brief.goldTails.length > 0 ? (
              <span className="fnh-overlap-pill">断 3 期金尾：{brief.goldTails.join('/')}尾</span>
            ) : null}
          </div>

          {/* 核心 5 码大球展示 */}
          <div className="fp36-block-label">
            <span>单注精选 5 码（五不中主推 · 升序）</span>
            <small>
              {view === 'every'
                ? `12 条均匀公式(${brief.u12PoolCount}码·90期平滑) + 冷镜像(${brief.mirrorTop2.map(pad2).join('/')}) → 新 85 维自动规律优中选优留 5 码`
                : `彻底扔掉近 3 期 ${brief.excludedRecent3Count} 个热号，三筐冷区各挑 2 码再踢最弱第 6 码（0 公式）`}
            </small>
          </div>
          <div className="fnh-big-balls" role="group" aria-label="下期五不中单注 5 个号码">
            {activePicks5.map(num => {
              const info = current.ballInfos[num];
              const ballScore =
                view === 'every'
                  ? info?.totalScore ?? 0
                  : view === 'pureEvery'
                    ? info?.u79Score ?? 0
                    : info?.u65Score ?? 0;
              return (
                <div key={num} className="fnh-big-ball-card">
                  <span className={`fnh-big-ball ${colorClass(standardColorForNumber(num))}`}>
                    {pad2(num)}
                  </span>
                  <span className="fnh-ball-meta">
                    {info ? `${info.zodiac} · 遗${info.lag}期 · ${(ballScore * 10).toFixed(1)}分` : ''}
                  </span>
                  <div className="fnh-badge-row">
                    {info?.tags.slice(0, 2).map(tag => (
                      <span
                        key={tag.label}
                        className={`fnh-badge ${
                          tag.tone === 'good' ? 'is-good' : tag.tone === 'warn' ? 'is-warn' : 'is-plain'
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

          {/* 顺延 6 码 / 7 码 */}
          <div className="fnh-ext-strip">
            <div className="fnh-ext-row">
              <span className="fnh-ext-title">顺延 6 码（六不中 · ~2.55倍）</span>
              <div className="fnh-ext-nums">
                {activePicks6.map(n => (
                  <span
                    key={n}
                    className={`fnh-mini-ball ${colorClass(standardColorForNumber(n))} ${
                      n === activeExtra6 ? 'is-extra' : ''
                    }`}
                  >
                    {pad2(n)}
                  </span>
                ))}
                <small>+{pad2(activeExtra6)}</small>
              </div>
            </div>
            <div className="fnh-ext-row">
              <span className="fnh-ext-title">顺延 7 码（七不中 · ~3.05倍）</span>
              <div className="fnh-ext-nums">
                {activePicks7.map(n => (
                  <span
                    key={n}
                    className={`fnh-mini-ball ${colorClass(standardColorForNumber(n))} ${
                      n === activeExtra6 || n === activeExtra7 ? 'is-extra' : ''
                    }`}
                  >
                    {pad2(n)}
                  </span>
                ))}
                <small>
                  +{pad2(activeExtra6)} +{pad2(activeExtra7)}
                </small>
              </div>
            </div>
          </div>
        </div>

        <aside className="cpo-hero-aside" aria-label="单注核心历史战绩">
          <h3>
            单注历史战绩（
            {view === 'every' ? '每期单注最优' : view === 'pureEvery' ? '0 公式每期' : '纯规律绿灯局'}）
          </h3>
          <dl className="cpo-aside-grid">
            <div className="is-accent">
              <dt>跨年三年单注五不中 (2024–{data.focusYear})</dt>
              <dd>{pct(threeYear.k5.hitRate, threeYear.k5.count)}</dd>
              <small>
                {threeYear.k5.hits}/{threeYear.k5.count} · 超随机 {signedPct(threeYear.k5.edge, threeYear.k5.count)}
              </small>
            </div>
            <div>
              <dt>近 100 期真样本外 ({data.oosStartNo}期起)</dt>
              <dd>{pct(oos.k5.hitRate, oos.k5.count)}</dd>
              <small>
                {oos.k5.hits}/{oos.k5.count} · 样本外连错 {streakText(oos.k5.longestMiss)}
              </small>
            </div>
            <div>
              <dt>三年最长连对 / 最长连错</dt>
              <dd>
                {streakText(threeYear.k5.longestHit)} / {streakText(threeYear.k5.longestMiss)}
              </dd>
              <small>
                2.1x 平推 {signedHands(threeYear.snowballAt210.flatNet)} · 最大回撤{' '}
                {threeYear.snowballAt210.flatMaxDD.toFixed(1)} 手
              </small>
            </div>
            <div>
              <dt>六 / 七不中（三年）</dt>
              <dd>
                {pct(threeYear.k6.hitRate, threeYear.k6.count)} / {pct(threeYear.k7.hitRate, threeYear.k7.count)}
              </dd>
              <small>
                样本外：六不中 {pct(oos.k6.hitRate, oos.k6.count)} · 七不中 {pct(oos.k7.hitRate, oos.k7.count)}
              </small>
            </div>
          </dl>
        </aside>
      </section>

      {/* 1.5 单注资金与赢1滚1纪律卡 */}
      <section className="pso-panel fp36-final-panel fnh-exec-panel" aria-labelledby="fnh-exec-heading">
        <div className="fp36-final-head">
          <div>
            <span className="pso-eyebrow">SINGLE-BET DISCIPLINE · 每期单注 · 赢 1 滚 1</span>
            <h2 id="fnh-exec-heading">第 {periodText(data.target)} 期 · 单注买法与盈亏试算</h2>
            <p className="pso-muted">
              每期只买 1 组 5 码单注：平时按基准平推；中了下一期可把本利滚进去打 1 手（赢 1 滚 1），再中立刻落袋退回基准，输了绝不加倍追号。
            </p>
          </div>
          <span className={`fnh-signal-pill ${shouldPlay ? 'is-green' : 'is-wait'}`}>
            {!isGreenTab ? '每期单注直接出手' : isGreenLight ? '🟢 本期绿灯出手' : '⚪ 本期灰灯观望'}
          </span>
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
            <span>单注基准金额：</span>
            <div className="fp36-mini-pills" role="group" aria-label="选择单注基准金额">
              {STAKE_PRESETS.map(val => (
                <button
                  key={val}
                  type="button"
                  className={baseUnit === val && stakeInput === String(val) ? 'is-active' : undefined}
                  onClick={() => setStakeInput(String(val))}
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
                aria-label="自定义单注基准金额"
                value={stakeInput}
                onChange={e => setStakeInput(e.target.value)}
                onBlur={() => {
                  const v = Number(stakeInput);
                  if (!Number.isFinite(v) || v <= 0) setStakeInput('100');
                }}
              />
              <span>元/注</span>
            </label>
          </div>
        </div>

        <div className="fp36-exec-grid">
          <article
            className={`fp36-exec-card ${
              !shouldPlay ? '' : inBrake ? 'is-brake' : isSnowballReady ? 'is-stake' : 'is-ok'
            }`}
          >
            <div className="fp36-exec-card-top">
              <span className="fp36-exec-step">① 本期操作建议</span>
              <span
                className={`fp36-exec-badge ${
                  !shouldPlay ? 'is-neutral' : inBrake ? 'is-warn' : 'is-good'
                }`}
              >
                {!shouldPlay
                  ? '灰灯空仓'
                  : inBrake
                    ? '半仓刹车 50%'
                    : isSnowballReady
                      ? `滚仓 ${odds5}x`
                      : '基准 1x'}
              </span>
            </div>
            <strong>
              {!shouldPlay
                ? '灰灯观望，等下一次绿灯'
                : inBrake
                  ? `近期偏冷 · 减半买 ${fmtYuan(recommendedStake)} 元`
                  : isSnowballReady
                    ? `顺风赢1滚1 · 买 ${fmtYuan(recommendedStake)} 元`
                    : `正常单注出手 · 买 ${fmtYuan(recommendedStake)} 元`}
            </strong>
            <p>
              {!shouldPlay
                ? `当前绿灯模式未过线；如果想每期都买，直接切回主推「每期单注最优」。`
                : isSnowballReady
                  ? `已连中 ${activeHitStreak} 期，把上期本利滚入打这一注：再中合计净赚 +${fmtYuan(
                      baseUnit * (odds5 * odds5 - 1),
                    )} 元后立刻退回 ${fmtYuan(baseUnit)} 元！`
                  : `单注买 ${fmtYuan(baseUnit)} 元，全 7 码不开净赚 +${fmtYuan(
                      baseUnit * (odds5 - 1),
                    )} 元；开中任意 1 个亏 -${fmtYuan(baseUnit)} 元。`}
            </p>
          </article>

          <article className={`fp36-exec-card ${recent20Pnl >= 0 ? 'is-ok' : 'is-brake'}`}>
            <div className="fp36-exec-card-top">
              <span className="fp36-exec-step">② 近 {activeRecentCount} 期实况温度</span>
              <span className={`fp36-exec-badge ${recent20Pnl >= 0 ? 'is-good' : 'is-warn'}`}>
                {recent20Pnl >= 0 ? '近期顺风' : '短期震荡'}
              </span>
            </div>
            <strong>
              近 {activeRecentCount} 次中 {activeRecentHits} 次（{pct(activeRecentHits / Math.max(1, activeRecentCount))}）
            </strong>
            <p>
              按 {odds5.toFixed(2)} 倍平推净盈亏{' '}
              <b className={recent20Pnl >= 0 ? 'pso-ok' : 'pso-bad'}>{signedHands(recent20Pnl)}</b>。
            </p>
            <small className="fp36-exec-note">
              当前连对 {streakText(threeYear.k5.currentHit)} · 当前连错 {streakText(threeYear.k5.currentMiss)}
            </small>
          </article>

          <article className="fp36-exec-card is-stake">
            <div className="fp36-exec-card-top">
              <span className="fp36-exec-step">③ 实测收益模拟（{odds5.toFixed(2)}倍）</span>
              <span className="fp36-exec-badge is-neutral">跨年三年</span>
            </div>
            <strong>
              平推 {signedHands(dynamicSnowball.threeYear.flatNet)} → 滚仓 {signedHands(dynamicSnowball.threeYear.snow2Net)}
            </strong>
            <p>
              三年共出手 <b>{dynamicSnowball.threeYear.count}</b> 次，最大回撤：平推{' '}
              <b>{dynamicSnowball.threeYear.flatMaxDD.toFixed(1)}</b> 手 vs 滚仓{' '}
              <b>{dynamicSnowball.threeYear.snow2MaxDD.toFixed(1)}</b> 手。
            </p>
            <small className="fp36-exec-note">
              近 100 期样本外（{dynamicSnowball.oos.count} 次）：平推 {signedHands(dynamicSnowball.oos.flatNet)} → 滚仓{' '}
              {signedHands(dynamicSnowball.oos.snow2Net)}
            </small>
          </article>
        </div>
      </section>

      {/* 2. 选号透明度 + 85 维规律 Top 榜 */}
      <section className="pso-panel">
        <h2>
          {view === 'every'
            ? `第 ${periodText(data.target)} 期 · 怎么挑出来的（12 均匀公式 + 冷镜像 + 85 维规律）`
            : `第 ${periodText(data.target)} 期 · 0 公式严格黄金三段挑号（彻底扔掉近 3 期）`}
        </h2>
        <p className="pso-muted">
          {view === 'every'
            ? `去掉过拟合的非线性公式，只保留 12 条满值域均匀公式（90 期平滑权重，不追短期噪音）加上前 2 期最冷的 2 个镜像号，再用新升级的 85 维自动规律（含单双惯性、大小 3 期惯性、余 3 惯性、近 5 期热球避雷、断 4 期冷肖、落球 7 位尾差撞车）精筛出 5 码。`
            : `完全不用任何一条公式，电脑自动学习 79/65 维规律并在三个冷区各挑 2 码，踢掉最弱第 6 码（二不中随机基准 ${pct(FIVE_NO_HIT_RAND_2)}）。`}
        </p>

        {view !== 'every' ? (
          <div className="fnh-algos-grid">
            {activeBands.map(band => (
              <article key={band.key} className="fp36-signal-card fnh-algo-card">
                <div className="fp36-signal-head">
                  <h3>{band.name}</h3>
                  <span className="fp36-tag is-wave">候选 {band.poolSize} 码 → 挑 2</span>
                </div>
                <div className="fnh-algo-picks">
                  {band.picks.map(n => (
                    <span key={n} className={`fp36-ball ${colorClass(standardColorForNumber(n))}`}>
                      {pad2(n)}
                    </span>
                  ))}
                  <span className="fnh-algo-detail">{band.details}</span>
                </div>
                <p className="fp36-signal-nums">{band.lagRangeLabel}（彻底避开近 1~3 期刚开过的热号）。</p>
              </article>
            ))}
          </div>
        ) : null}

        <details className="fp36-details-49">
          <summary>查看本期电脑自动学会的 85 维规律 Top 榜（0 手写权重，含最新 4 条宏观惯性规律）</summary>
          <div className="fnh-rules-grid">
            <div>
              <h3 style={{fontSize: 13, margin: '4px 0 8px', color: '#6ee7b7'}}>
                Top 12 自动加分规律（历史最不容易开出）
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
                Top 10 自动避雷红线（历史最容易开出，自动扣分）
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

        {view === 'every' && current.anchorVotes && current.anchorVotes.length > 0 ? (
          <details className="fp36-details-49">
            <summary>查看本期 12 条满值域均匀公式 90 期平滑投票明细</summary>
            <div className="pso-table-wrap" tabIndex={0} style={{marginTop: 10}}>
              <table>
                <thead>
                  <tr>
                    <th>均匀公式</th>
                    <th>分组</th>
                    <th>本期指向号码</th>
                    <th>近 90 期平滑准确度</th>
                    <th>近 2 期状态</th>
                  </tr>
                </thead>
                <tbody>
                  {current.anchorVotes.map(item => (
                    <tr key={item.name}>
                      <td>
                        <b>{item.name}</b>
                      </td>
                      <td className="pso-muted">{item.group === 'linear' ? '主线性' : '交互位'}</td>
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

      {/* 3. 真前瞻实战留档战绩 */}
      <section className="pso-panel fp36-ledger-panel" aria-labelledby="fnh-ledger-heading">
        <div className="fp36-ledger-head">
          <div>
            <span className="pso-eyebrow">STRICT FORWARD-ONLY LIVE LEDGER</span>
            <h2 id="fnh-ledger-heading">
              {ledger?.start
                ? `${periodText(ledger.start)} 期起真前瞻实战战绩（${
                    view === 'every' ? '每期单注最优' : view === 'pureEvery' ? '0 公式每期' : '纯规律绿灯局'
                  }）`
                : '真前瞻实战留档 · 等待首期开奖结算'}
            </h2>
            <p className="pso-muted">
              {ledger?.message ??
                '每期开奖入库前自动在服务端永久锁单留档，开奖后严格按全 7 码结算，绝不事后补录。'}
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

        {liveView ? (
          <>
            <div className="fp36-ledger-kpis">
              <div className="fp36-ledger-kpi is-accent">
                <span>五不中实战胜率</span>
                <strong>{liveView.count > 0 ? pct(liveView.hit5Rate) : '待结算'}</strong>
                <small>
                  {liveView.count > 0
                    ? `命中 ${liveView.hit5Count}/${liveView.count} · 2.1倍ROI ${signedPct(liveView.roi5At210)}`
                    : `已有 ${liveView.pendingCount} 期锁单等待开奖`}
                </small>
              </div>
              <div className="fp36-ledger-kpi">
                <span>六不中实战胜率</span>
                <strong>{liveView.count > 0 ? pct(liveView.hit6Rate) : '待结算'}</strong>
                <small>
                  {liveView.count > 0
                    ? `命中 ${liveView.hit6Count}/${liveView.count} · 2.55倍ROI ${signedPct(liveView.roi6At255)}`
                    : '随机基准 37.5%'}
                </small>
              </div>
              <div className="fp36-ledger-kpi">
                <span>七不中实战胜率</span>
                <strong>{liveView.count > 0 ? pct(liveView.hit7Rate) : '待结算'}</strong>
                <small>
                  {liveView.count > 0
                    ? `命中 ${liveView.hit7Count}/${liveView.count} · 3.05倍ROI ${signedPct(liveView.roi7At305)}`
                    : '随机基准 31.4%'}
                </small>
              </div>
              <div className="fp36-ledger-kpi">
                <span>实战连对 / 最长连错 (5码)</span>
                <strong>
                  {streakText(liveView.currentHitStreak)} / {streakText(liveView.longestMissStreak)}
                </strong>
                <small>
                  当前连错 {streakText(liveView.currentMissStreak)} · 最长连对 {streakText(liveView.longestHitStreak)}
                </small>
              </div>
            </div>

            {liveView.rows.length > 0 ? (
              <details className="fp36-details-49" open={liveView.rows.length <= 10}>
                <summary>查看全部 {liveView.rows.length} 条真前瞻留档明细（最新在前）</summary>
                <div className="pso-table-wrap" tabIndex={0} style={{marginTop: 10}}>
                  <table>
                    <thead>
                      <tr>
                        <th>目标期</th>
                        <th>核心 5 码（红标=撞号）</th>
                        <th>顺延 6/7</th>
                        <th>实际开奖全 7 码</th>
                        <th>五不中</th>
                        <th>六 / 七不中</th>
                      </tr>
                    </thead>
                    <tbody>
                      {liveView.rows.map(row => {
                        const actSet = row.actual ? new Set(row.actual) : null;
                        return (
                          <tr key={periodText(row.target)} className={row.hit5 === false ? 'pso-failure' : ''}>
                            <td>{periodText(row.target)}</td>
                            <td>
                              <div className="fp36-excl-inline">
                                {row.picks5.map(n => (
                                  <span key={n} className={actSet?.has(n) ? 'is-killed-special' : undefined}>
                                    {pad2(n)}
                                  </span>
                                ))}
                              </div>
                            </td>
                            <td className="pso-muted">
                              {row.picks7
                                .filter(n => !row.picks5.includes(n))
                                .map(pad2)
                                .join(' · ')}
                            </td>
                            <td className="pso-muted">
                              {row.actual ? row.actual.map(pad2).join(' ') : <span className="azo-pending">待开奖</span>}
                              {row.revised ? <small className="cpo-switch-tag">数据修订</small> : null}
                            </td>
                            <td>
                              {row.hit5 === null ? (
                                <span className="azo-pending">待开奖</span>
                              ) : (
                                <span className={row.hit5 ? 'pso-ok' : 'pso-bad'}>
                                  {row.hit5 ? '五不中✓' : `撞 ${row.appeared5.map(pad2).join(',')}`}
                                </span>
                              )}
                            </td>
                            <td>
                              {row.hit6 === null ? (
                                '—'
                              ) : (
                                <>
                                  <span className={row.hit6 ? 'pso-ok' : 'pso-bad'}>{row.hit6 ? '6✓' : '6×'}</span>
                                  {' / '}
                                  <span className={row.hit7 ? 'pso-ok' : 'pso-bad'}>{row.hit7 ? '7✓' : '7×'}</span>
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
        <h2>多周期与跨年验证（严格开奖前因果回测 · 每期单注）</h2>
        <p className="pso-muted">
          每一期都严格只用开奖前数据计算，同时对照「每期单注最优（85 维）」「0 公式纯规律每期（79 维）」「纯规律绿灯局」。
        </p>
        <div className="cpo-compare-tables">
          <div className="cpo-table-box">
            <h3>
              分阶段窗口表现（{view === 'every' ? '每期单注最优' : view === 'pureEvery' ? '0 公式每期' : '纯规律绿灯局'}）
            </h3>
            <div className="pso-table-wrap" tabIndex={0}>
              <table>
                <thead>
                  <tr>
                    <th>统计区间</th>
                    <th>五不中 (5码)</th>
                    <th>六不中 (6码)</th>
                    <th>七不中 (7码)</th>
                    <th>连错 / 连对</th>
                    <th>2.1x 平推 (回撤)</th>
                  </tr>
                </thead>
                <tbody>
                  {data.windowRows.map(row => {
                    const cur = row[view];
                    return (
                      <tr key={row.key} className={row.key === 'oos255' ? 'is-emphasis-row' : ''}>
                        <td>
                          <b>{row.label}</b>
                        </td>
                        <td>
                          <strong className="cpo-hi-rate">{pct(cur.k5.hitRate, cur.k5.count)}</strong>{' '}
                          <span className="cpo-sub-cnt">
                            ({cur.k5.hits}/{cur.k5.count})
                          </span>
                        </td>
                        <td>{pct(cur.k6.hitRate, cur.k6.count)}</td>
                        <td>{pct(cur.k7.hitRate, cur.k7.count)}</td>
                        <td>
                          {streakText(cur.k5.longestMiss)} / {streakText(cur.k5.longestHit)}
                        </td>
                        <td className={cur.snowballAt210.flatNet >= 0 ? 'pso-ok' : 'pso-bad'}>
                          {signedHands(cur.snowballAt210.flatNet)} ({cur.snowballAt210.flatMaxDD.toFixed(1)})
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          <div className="cpo-table-box">
            <h3>分年度跨年对比（每期单注最优 vs 0 公式每期 vs 绿灯局）</h3>
            <div className="pso-table-wrap" tabIndex={0}>
              <table>
                <thead>
                  <tr>
                    <th>年份</th>
                    <th>每期单注最优</th>
                    <th>最长连错</th>
                    <th>0 公式每期</th>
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
                        <strong className="cpo-hi-rate">{pct(row.every.k5.hitRate, row.every.k5.count)}</strong>{' '}
                        <span className="cpo-sub-cnt">
                          ({row.every.k5.hits}/{row.every.k5.count})
                        </span>
                      </td>
                      <td>{streakText(row.every.k5.longestMiss)}</td>
                      <td>{pct(row.pureEvery.k5.hitRate, row.pureEvery.k5.count)}</td>
                      <td>
                        {pct(row.pureGreen.k5.hitRate, row.pureGreen.k5.count)}{' '}
                        <span className="cpo-sub-cnt">
                          ({row.pureGreen.k5.hits}/{row.pureGreen.k5.count})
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
                        {pct(data.threeYearSummary.every.k5.hitRate, data.threeYearSummary.every.k5.count)}
                      </strong>{' '}
                      <span className="cpo-sub-cnt">
                        ({data.threeYearSummary.every.k5.hits}/{data.threeYearSummary.every.k5.count})
                      </span>
                    </td>
                    <td>{streakText(data.threeYearSummary.every.k5.longestMiss)}</td>
                    <td>{pct(data.threeYearSummary.pureEvery.k5.hitRate, data.threeYearSummary.pureEvery.k5.count)}</td>
                    <td>
                      {pct(data.threeYearSummary.pureGreen.k5.hitRate, data.threeYearSummary.pureGreen.k5.count)}{' '}
                      <span className="cpo-sub-cnt">
                        ({data.threeYearSummary.pureGreen.k5.hits}/{data.threeYearSummary.pureGreen.k5.count})
                      </span>
                    </td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>

        {missRuns.length > 0 ? (
          <details className="fp36-details-49">
            <summary>
              查看 {data.focusYear} 年连续未命中记录（≥ 2 期，共 {missRuns.length} 段）
            </summary>
            <ul className="fp36-miss-runs" style={{marginTop: 10}}>
              {[...missRuns].reverse().map(run => (
                <li key={periodText(run.from)}>
                  <span>
                    {periodText(run.from)} → {periodText(run.through)}
                  </span>
                  <b>
                    连错 {run.length} 期{run.ongoing ? ' · 持续中' : ''}
                  </b>
                </li>
              ))}
            </ul>
          </details>
        ) : null}
      </section>

      {/* 5. 逐期回测明细表 */}
      <section className="pso-panel">
        <div className="pso-record-head">
          <div>
            <h2>
              逐期回测明细（{view === 'every' ? '每期单注最优' : view === 'pureEvery' ? '0 公式每期' : '纯规律绿灯局'}）
            </h2>
          </div>
          <label>
            显示范围{' '}
            <select
              aria-label="显示范围"
              value={filter}
              onChange={e => {
                setFilter(e.target.value as typeof filter);
                setLimit(35);
              }}
            >
              <option value="oos255">近 100 期真样本外 ({data.oosStartNo}期起)</option>
              <option value="year2026">{data.focusYear} 全年</option>
              {isGreenTab ? <option value="greenOnly">仅看纯规律绿灯局</option> : null}
              <option value="failures">仅 {data.focusYear} 未中期</option>
              <option value="all">全部跨年历史</option>
            </select>
          </label>
        </div>

        <div className="pso-table-wrap" tabIndex={0} aria-label="五不中逐期回测明细">
          <table>
            <thead>
              <tr>
                <th>期号</th>
                <th>实际开奖全 7 码</th>
                <th>单注 5 码（红标=撞号）</th>
                <th>+6 / +7</th>
                <th>五不中</th>
                <th>六 / 七不中</th>
              </tr>
            </thead>
            <tbody>
              {visibleRows.slice(0, limit).map(row => {
                const actSet = row.actual ? new Set(row.actual) : null;
                const p5 =
                  view === 'every' ? row.picks5 : view === 'pureEvery' ? row.pureEveryPicks5 : row.pureGreenPicks5;
                const ex6 =
                  view === 'every' ? row.extra6 : view === 'pureEvery' ? row.pureEveryExtra6 : row.pureGreenExtra6;
                const ex7 =
                  view === 'every' ? row.extra7 : view === 'pureEvery' ? row.pureEveryExtra7 : row.pureGreenExtra7;
                const h5 =
                  view === 'every' ? row.hit5 : view === 'pureEvery' ? row.pureEveryHit5 : row.pureGreenHit5;
                const h6 =
                  view === 'every' ? row.hit6 : view === 'pureEvery' ? row.pureEveryHit6 : row.pureGreenHit6;
                const h7 =
                  view === 'every' ? row.hit7 : view === 'pureEvery' ? row.pureEveryHit7 : row.pureGreenHit7;
                const app5 =
                  view === 'every'
                    ? row.appeared5
                    : view === 'pureEvery'
                      ? row.pureEveryAppeared5
                      : row.pureGreenAppeared5;
                return (
                  <tr key={`${row.year}-${row.No}`} className={h5 === false ? 'pso-failure' : ''}>
                    <td>{periodText(row)}</td>
                    <td className="pso-muted">{row.actual ? row.actual.map(pad2).join(' ') : '待开奖'}</td>
                    <td>
                      <div className="fp36-excl-inline">
                        {p5.map(n => (
                          <span key={n} className={actSet?.has(n) ? 'is-killed-special' : undefined}>
                            {pad2(n)}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td>
                      <div className="fp36-excl-inline">
                        <span className={actSet?.has(ex6) ? 'is-killed-special' : undefined}>{pad2(ex6)}</span>
                        <span className={actSet?.has(ex7) ? 'is-killed-special' : undefined}>{pad2(ex7)}</span>
                      </div>
                    </td>
                    <td>
                      <span className={h5 ? 'pso-ok' : 'pso-bad'}>
                        {h5 ? '五不中✓' : `撞 ${app5.map(pad2).join(',')}`}
                      </span>
                    </td>
                    <td>
                      <span className={h6 ? 'pso-ok' : 'pso-bad'}>{h6 ? '6✓' : '6×'}</span>
                      {' / '}
                      <span className={h7 ? 'pso-ok' : 'pso-bad'}>{h7 ? '7✓' : '7×'}</span>
                    </td>
                  </tr>
                );
              })}
              {visibleRows.length === 0 ? (
                <tr>
                  <td colSpan={6}>当前筛选条件下暂无记录。</td>
                </tr>
              ) : null}
            </tbody>
          </table>
        </div>

        <div className="pso-record-footer">
          <span>
            显示 {Math.min(limit, visibleRows.length)} / {visibleRows.length} 条
          </span>
          {limit < visibleRows.length ? (
            <button type="button" onClick={() => setLimit(v => v + 50)}>
              再显示 50 条
            </button>
          ) : null}
        </div>
      </section>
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
                  every: {
                    picks5: computed.current.picks5,
                    picks6: computed.current.picks6,
                    picks7: computed.current.picks7,
                  },
                  pureEvery: {
                    picks5: computed.current.pureEveryPicks5,
                    picks6: computed.current.pureEveryPicks6,
                    picks7: computed.current.pureEveryPicks7,
                  },
                  pureGreen: {
                    signal: computed.current.pureGreenSignal,
                    score: computed.current.pureGreenMinScore,
                    threshold80: computed.current.pureGreenThreshold80,
                    percentile: computed.current.pureGreenPercentile,
                    picks5: computed.current.pureGreenPicks5,
                    picks6: computed.current.pureGreenPicks6,
                    picks7: computed.current.pureGreenPicks7,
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
            <span className="pso-eyebrow">EVERY-DRAW SINGLE BET · 12 均匀公式 + 85 维自动规律 · 一期不落</span>
            <h1>五不中（每期单注）</h1>
            <p>
              每期都买单注 5 码：由 12 条满值域均匀公式（90 期平滑权重）与前 2 期冷镜像组成候选池，再用 85 维自动规律（含单双/大小/余 3 惯性、近 5 期热球避雷、断冷肖、落球尾差撞车）精挑最稳 5 码；同时保留 0 公式纯规律一键切换。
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
            正在后台运行 85 维自动规律与每期单注五不中回测…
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
