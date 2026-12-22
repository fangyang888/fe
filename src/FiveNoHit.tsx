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
  resonanceScore: number;
  threshold80: number | null;
  percentile: number | null;
  picks5: number[];
  picks6: number[];
  picks7: number[];
  splitB5: number[];
  actual: number[] | null;
  appeared5: number[];
  hit5: boolean | null;
  hit6: boolean | null;
  hit7: boolean | null;
  splitHitB5: boolean | null;
  revised: boolean;
};

type LedgerViewStats = {
  key: FiveNoHitViewKey;
  count: number;
  hit5Count: number;
  hit6Count: number;
  hit7Count: number;
  hit5Rate: number;
  hit6Rate: number;
  hit7Rate: number;
  pendingCount: number;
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

function DashboardBody({
  data,
  ledger,
  ledgerError,
}: {
  data: FiveNoHitResult;
  ledger: ForwardLedgerState | null;
  ledgerError: string;
}) {
  const [view, setView] = useState<FiveNoHitViewKey>('green');
  const [odds5, setOdds5] = useState<number>(2.1);
  const [stakeInput, setStakeInput] = useState<string>('100');
  const [filter, setFilter] = useState<'greenOnly' | 'oos255' | 'year2026' | 'failures' | 'all'>('greenOnly');
  const [limit, setLimit] = useState(35);
  const [copiedType, setCopiedType] = useState<'p5' | 'p6' | 'p7' | 'splitB' | null>(null);

  const current = data.current;
  const sp = current.specialBrief;
  const isGreenLight = current.signal === 'green';
  const viewTitle = view === 'green' ? '绿灯狙击局（前 20% 极强共振 · 主推）' : '全部期次对照（每期都看）';

  const oos = data.oosSummary[view];
  const threeYear = data.threeYearSummary[view];
  const guide = data.executionGuide;
  const missRuns = data.missRuns2026[view];
  const liveView = ledger?.views[view] ?? null;

  const parsedStake = Number(stakeInput);
  const baseUnit = Number.isFinite(parsedStake) && parsedStake > 0 ? parsedStake : 100;
  const activeRecentCount = view === 'green' ? guide.recent20GreenCount : guide.recent20AllCount;
  const activeRecentHits = view === 'green' ? guide.recent20GreenHits5 : guide.recent20AllHits5;
  const recent20PnlAtOdds = activeRecentHits * odds5 - activeRecentCount;
  const activeHitStreak = view === 'green' ? guide.currentGreenHitStreak : guide.currentAllHitStreak;
  const inBrake = activeRecentCount >= 20 && recent20PnlAtOdds < 0;
  const isSnowballReady = isGreenLight && !inBrake && activeHitStreak % 2 === 1;
  const recommendedStake = !isGreenLight
    ? 0
    : inBrake
      ? baseUnit * 0.5
      : isSnowballReady
        ? baseUnit * odds5
        : baseUnit;

  // Dynamic snowball simulation at user-selected odds5
  const dynamicSnowball = useMemo(() => {
    const settled = data.rows.filter(r => r.actual !== null && r.warmupReady);
    const pool = view === 'green' ? settled.filter(r => r.sniperReady && r.signal === 'green') : settled;
    const oosHits = pool
      .filter(r => r.year === data.focusYear && r.No >= data.oosStartNo)
      .map(r => r.hit5 === true);
    const y3Hits = pool.filter(r => r.year >= 2024).map(r => r.hit5 === true);
    return {
      oos: simulateFiveNoHitSnowball(oosHits, odds5),
      threeYear: simulateFiveNoHitSnowball(y3Hits, odds5),
    };
  }, [data.rows, data.focusYear, data.oosStartNo, view, odds5]);

  const visibleRows = useMemo(() => {
    const settled = data.rows.filter(r => r.actual !== null && r.warmupReady);
    return [...settled].reverse().filter(row => {
      if (filter === 'greenOnly') return row.sniperReady && row.signal === 'green';
      if (filter === 'oos255') return row.year === data.focusYear && row.No >= data.oosStartNo;
      if (filter === 'year2026') return row.year === data.focusYear;
      if (filter === 'failures') {
        const matchScope = view === 'green' ? row.sniperReady && row.signal === 'green' : true;
        return matchScope && row.year === data.focusYear && row.hit5 === false;
      }
      return true;
    });
  }, [data.rows, data.focusYear, data.oosStartNo, filter, view]);

  const handleCopy = async (numbers: number[], type: 'p5' | 'p6' | 'p7' | 'splitB') => {
    const text = numbers.map(pad2).join(' ');
    try {
      await navigator.clipboard.writeText(text);
      setCopiedType(type);
      window.setTimeout(() => setCopiedType(prev => (prev === type ? null : prev)), 2000);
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

  const meterPercent = current.percentile !== null ? Math.min(100, Math.max(4, current.percentile)) : 50;

  return (
    <>
      {hasGapWarning && (
        <div className="pso-message pso-warning" role="status">
          数据连续性提示：检测到 {integrity.missingPeriods} 个缺期、{integrity.duplicatePeriods} 个重复期、
          {integrity.rejected} 条异常记录。当前已按最长连续段（截至 {periodText(data.latest)}）计算，并暂停自动写入前瞻留档。
        </div>
      )}

      {/* 顶部视图切换栏 */}
      <div className="fp36-head-controls">
        <div className="fp36-mode-switch" role="group" aria-label="统计口径切换">
          <button
            type="button"
            aria-pressed={view === 'green'}
            className={view === 'green' ? 'is-active' : undefined}
            onClick={() => {
              setView('green');
              setFilter('greenOnly');
              setLimit(35);
            }}
          >
            绿灯狙击局（前 20% · 主推）
          </button>
          <button
            type="button"
            aria-pressed={view === 'all'}
            className={view === 'all' ? 'is-active' : undefined}
            onClick={() => {
              setView('all');
              setFilter('oos255');
              setLimit(35);
            }}
          >
            全部期次对照（每期都看）
          </button>
        </div>
        <span className="pso-muted">
          随机基准：五不中 <b>{pct(FIVE_NO_HIT_RAND_5)}</b> · 六不中 <b>{pct(FIVE_NO_HIT_RAND_6)}</b> · 七不中{' '}
          <b>{pct(FIVE_NO_HIT_RAND_7)}</b> · 本地计算 {data.computeMs} ms
        </span>
      </div>

      {/* 1. Hero 主卡片：绿灯/灰灯信号 + 核心 5 码 + 6/7 码顺延 + 4 格核心 KPI */}
      <section className="pso-panel fp36-hero fnh-hero">
        <div>
          <div className="fp36-hero-top">
            <div>
              <span className="pso-eyebrow">
                第 {periodText(data.target)} 期 · 待开奖 · {viewTitle}
              </span>
              <h2>下期「五不中」自动规律精选 5 码（全 7 码不开）</h2>
            </div>
            <div className="fp36-copy-actions">
              <button
                type="button"
                className="fp36-copy-btn"
                onClick={() => void handleCopy(current.picks5, 'p5')}
              >
                {copiedType === 'p5' ? '已复制 5 码 ✓' : '一键复制 5 码'}
              </button>
              <button
                type="button"
                className="fp36-copy-btn is-amber"
                onClick={() => void handleCopy(current.picks6, 'p6')}
              >
                {copiedType === 'p6' ? '已复制 6 码 ✓' : '复制 6 码'}
              </button>
              <button
                type="button"
                className="fp36-copy-btn fnh-btn-cyan"
                onClick={() => void handleCopy(current.picks7, 'p7')}
              >
                {copiedType === 'p7' ? '已复制 7 码 ✓' : '复制 7 码'}
              </button>
            </div>
          </div>

          {/* 绿灯出手 / 灰灯观望 大信号条 */}
          <div
            className={`fnh-signal-banner ${isGreenLight ? 'is-green' : 'is-wait'}`}
            role="status"
            aria-label="本期共振出击信号"
          >
            <div className="fnh-signal-left">
              <span className={`fnh-signal-dot ${isGreenLight ? 'is-green' : 'is-wait'}`} />
              <div className="fnh-signal-text">
                <strong>
                  {isGreenLight
                    ? '🟢 绿灯出手 · 本期触发前 20% 极强共振局'
                    : current.signal === 'skip'
                      ? '⚪ 灰灯观望 · 规律较分散（建议空仓等绿灯）'
                      : '⚪ 灰灯观望 · 普通共振局（未到前 20% 狙击线）'}
                </strong>
                <p>
                  {isGreenLight
                    ? '多条自动查出的规律同时撞在这 5 个号上，符合主推狙击条件；若想更稳可顺延看 6 码或配防连错双注。'
                    : `距上次绿灯局已过 ${guide.drawsSinceLastGreen} 期（平均约 5 期出现 1 次绿灯）。如果仍想参与本期，建议减仓或用下方「双注分仓」。`}
                </p>
              </div>
            </div>
            <div className="fnh-signal-meter">
              <span>
                共振强度 <b>{(current.resonanceScore * 10).toFixed(2)}</b> / 绿灯线{' '}
                <b>{current.threshold80 !== null ? (current.threshold80 * 10).toFixed(2) : '—'}</b>
                {current.percentile !== null ? `（前 ${Math.max(1, 100 - current.percentile)}%）` : ''}
              </span>
              <div className="fnh-signal-bar" aria-hidden="true">
                <div className="fnh-signal-bar-fill" style={{width: `${meterPercent}%`}} />
              </div>
            </div>
          </div>

          {/* 前 3 期特别码观察速览条 */}
          <div className="fnh-prev2-strip">
            <span>
              前 3 期特码：
              <b>
                {pad2(sp.s1.number)}({sp.s1.wave}/{sp.s1.zodiac})
              </b>{' '}
              · {pad2(sp.s2.number)}({sp.s2.zodiac}) · {pad2(sp.s3.number)}({sp.s3.zodiac})
            </span>
            <span>
              尾差 <code>{sp.tailDiff12}尾</code> · 尾和 <code>{sp.tailSum12}尾</code> · 上期总和尾{' '}
              <code>{sp.prevSum7Tail}尾</code>
            </span>
            <span>
              已自动扔掉近 3 期 <b>{sp.excludedRecent3Count}</b> 个热号
            </span>
            {sp.goldTails.length > 0 ? (
              <span className="fnh-overlap-pill">断 3 期金尾：{sp.goldTails.join('/')}尾</span>
            ) : null}
          </div>

          {/* 核心 5 码大球展示 */}
          <div className="fp36-block-label">
            <span>核心 5 码（五不中主推 · 升序）</span>
            <small>严格从 4~6 期 / 7~10 期 / 11+ 期三筐各挑 2 码，踢掉最弱第 6 码（0 手写权重）</small>
          </div>
          <div className="fnh-big-balls" role="group" aria-label="下期核心五不中 5 个号码">
            {current.picks5.map(num => {
              const info = current.ballInfos[num];
              return (
                <div key={num} className="fnh-big-ball-card">
                  <span className={`fnh-big-ball ${colorClass(standardColorForNumber(num))}`}>
                    {pad2(num)}
                  </span>
                  <span className="fnh-ball-meta">
                    {info ? `${info.zodiac} · 遗${info.lag}期 · ${(info.score * 10).toFixed(1)}分` : ''}
                  </span>
                  <div className="fnh-badge-row">
                    {info?.tags.map(tag => (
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

          {/* 6码 / 7码 顺延高赔率扩展条 */}
          <div className="fnh-ext-strip">
            <div className="fnh-ext-row">
              <span className="fnh-ext-title">完整三筐 6 码（六不中 · ~2.55倍）</span>
              <div className="fnh-ext-nums">
                {current.picks6.map(n => (
                  <span
                    key={n}
                    className={`fnh-mini-ball ${colorClass(standardColorForNumber(n))} ${
                      n === current.extra6 ? 'is-extra' : ''
                    }`}
                  >
                    {pad2(n)}
                  </span>
                ))}
                <small>+{pad2(current.extra6)}</small>
              </div>
            </div>
            <div className="fnh-ext-row">
              <span className="fnh-ext-title">顺延 7 码（七不中 · ~3.05倍）</span>
              <div className="fnh-ext-nums">
                {current.picks7.map(n => (
                  <span
                    key={n}
                    className={`fnh-mini-ball ${colorClass(standardColorForNumber(n))} ${
                      n === current.extra6 || n === current.extra7 ? 'is-extra' : ''
                    }`}
                  >
                    {pad2(n)}
                  </span>
                ))}
                <small>
                  +{pad2(current.extra6)} +{pad2(current.extra7)}
                </small>
              </div>
            </div>
          </div>
        </div>

        <aside className="cpo-hero-aside" aria-label="三窗自动规律向量核心历史指标">
          <h3>核心历史战绩（{view === 'green' ? '仅绿灯狙击局' : '全部期次'}）</h3>
          <dl className="cpo-aside-grid">
            <div className="is-accent">
              <dt>近 100 期样本外 ({data.oosStartNo}期起)</dt>
              <dd>{pct(oos.k5.hitRate, oos.k5.count)}</dd>
              <small>
                {oos.k5.hits}/{oos.k5.count} · 超随机 {signedPct(oos.k5.edge, oos.k5.count)}
              </small>
            </div>
            <div>
              <dt>三年最长连对 / 最长连错</dt>
              <dd>
                {streakText(threeYear.k5.longestHit)} / {streakText(threeYear.k5.longestMiss)}
              </dd>
              <small>
                样本外连错 {streakText(oos.k5.longestMiss)} · 当前连对 {streakText(threeYear.k5.currentHit)}
              </small>
            </div>
            <div>
              <dt>跨年三年五不中 (2024–{data.focusYear})</dt>
              <dd>{pct(threeYear.k5.hitRate, threeYear.k5.count)}</dd>
              <small>
                {threeYear.k5.hits}/{threeYear.k5.count} · 超随机 {signedPct(threeYear.k5.edge, threeYear.k5.count)}
              </small>
            </div>
            <div>
              <dt>六不中战绩 (三年 / 样本外)</dt>
              <dd>
                {pct(threeYear.k6.hitRate, threeYear.k6.count)} / {pct(oos.k6.hitRate, oos.k6.count)}
              </dd>
              <small>
                三年六不中超随机 {signedPct(threeYear.k6.edge, threeYear.k6.count)} · 七不中{' '}
                {pct(oos.k7.hitRate, oos.k7.count)}
              </small>
            </div>
          </dl>
        </aside>
      </section>

      {/* 1.5 实战操作与防连错纪律卡片 */}
      <section className="pso-panel fp36-final-panel fnh-exec-panel" aria-labelledby="fnh-exec-heading">
        <div className="fp36-final-head">
          <div>
            <span className="pso-eyebrow">GREEN-LIGHT DISCIPLINE · 绿灯狙击 · 可选防连错双注</span>
            <h2 id="fnh-exec-heading">第 {periodText(data.target)} 期 · 大白话买法与资金纪律</h2>
            <p className="pso-muted">
              平时灰灯耐心空仓等机会，绿灯亮起才按基准或「赢 1 滚 1」出手；如果不想等绿灯、想稳控回撤，可用下方不重号「双注分仓」。
            </p>
          </div>
          <span className={`fnh-signal-pill ${isGreenLight ? 'is-green' : 'is-wait'}`}>
            {isGreenLight ? '🟢 本期绿灯出手' : '⚪ 本期灰灯观望'}
          </span>
        </div>

        {/* 赔率 & 基准金额快捷栏 */}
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
                  {val} 倍
                </button>
              ))}
            </div>
          </div>
          <div className="fp36-exec-control">
            <span>每次出手基准：</span>
            <div className="fp36-mini-pills" role="group" aria-label="选择每次出手基准金额">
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
                aria-label="自定义每次出手基准金额"
                value={stakeInput}
                onChange={e => setStakeInput(e.target.value)}
                onBlur={() => {
                  const v = Number(stakeInput);
                  if (!Number.isFinite(v) || v <= 0) setStakeInput('100');
                }}
              />
              <span>元/次</span>
            </label>
          </div>
        </div>

        <div className="fp36-exec-grid">
          {/* 卡1: 本期动手指令 */}
          <article
            className={`fp36-exec-card ${
              !isGreenLight ? '' : inBrake ? 'is-brake' : isSnowballReady ? 'is-stake' : 'is-ok'
            }`}
          >
            <div className="fp36-exec-card-top">
              <span className="fp36-exec-step">① 本期操作建议（绿灯 + 赢 1 滚 1）</span>
              <span
                className={`fp36-exec-badge ${
                  !isGreenLight ? 'is-neutral' : inBrake ? 'is-warn' : 'is-good'
                }`}
              >
                {!isGreenLight
                  ? '灰灯空仓'
                  : inBrake
                    ? '半仓刹车 50%'
                    : isSnowballReady
                      ? `滚仓 ${odds5}x`
                      : '基准 1x'}
              </span>
            </div>
            <strong>
              {!isGreenLight
                ? '建议观望，本期不下重注'
                : inBrake
                  ? `绿灯但近况偏冷 · 买 ${fmtYuan(recommendedStake)} 元`
                  : isSnowballReady
                    ? `绿灯顺风滚仓 · 买 ${fmtYuan(recommendedStake)} 元`
                    : `绿灯正常出手 · 买 ${fmtYuan(recommendedStake)} 元`}
            </strong>
            <p>
              近 {activeRecentCount} 次{view === 'green' ? '绿灯出手' : '开奖'}中 <b>{activeRecentHits}</b> 次（按{' '}
              {odds5} 倍{recent20PnlAtOdds >= 0 ? '净赚 ' : '净亏 '}
              <b>
                {recent20PnlAtOdds >= 0 ? '+' : ''}
                {recent20PnlAtOdds.toFixed(1)}
              </b>{' '}
              手）。
              {!isGreenLight
                ? '主推策略只打前 20% 极强共振局，耐心等下一盏绿灯更省子弹。'
                : isSnowballReady
                  ? `已连中 ${activeHitStreak} 次，把上次本利滚入打这一手：再中净赚 +${fmtYuan(
                      baseUnit * (odds5 * odds5 - 1),
                    )} 元后立刻退回 ${fmtYuan(baseUnit)} 元！`
                  : `按 1 份基准出手；中了净赚 +${fmtYuan(baseUnit * (odds5 - 1))} 元，下一次绿灯再启动滚仓。`}
            </p>
          </article>

          {/* 卡2: 可选防连错双注分仓 */}
          <article className="fp36-exec-card">
            <div className="fp36-exec-card-top">
              <span className="fp36-exec-step">② 可选·防连错双注分仓（0.5 + 0.5）</span>
              <button
                type="button"
                className="fp36-copy-btn"
                style={{padding: '3px 9px', fontSize: 11}}
                onClick={() => void handleCopy(current.splitB5, 'splitB')}
              >
                {copiedType === 'splitB' ? '已复制 B 组 ✓' : '复制 B 组 5 码'}
              </button>
            </div>
            <strong>
              A 组买 {fmtYuan(baseUnit * 0.5)} 元 + 不重号 B 组买 {fmtYuan(baseUnit * 0.5)} 元
            </strong>
            <div className="fnh-split-balls">
              <span className="pso-muted" style={{fontSize: 11}}>
                不重号 B 组：
              </span>
              {current.splitB5.map(n => (
                <span key={n} className={`fnh-mini-ball ${colorClass(standardColorForNumber(n))}`}>
                  {pad2(n)}
                </span>
              ))}
            </div>
            <p>
              按 {odds5} 倍算，只要 A/B 中 1 组就拿回 <b>{fmtYuan(baseUnit * 0.5 * odds5)} 元</b>（保本微赚）。三年不亏钱率{' '}
              <b>{pct(threeYear.splitHedge.noLossRate, threeYear.splitHedge.count)}</b>，最长连续全亏仅{' '}
              <b>{streakText(threeYear.splitHedge.longestFullLoss)}</b>。
            </p>
          </article>

          {/* 卡3: 爆发力收益参考 */}
          <article className="fp36-exec-card is-stake">
            <div className="fp36-exec-card-top">
              <span className="fp36-exec-step">③ 收益模拟（{view === 'green' ? '绿灯局' : '全部期'} · {odds5}倍）</span>
              <span className="fp36-exec-badge is-neutral">近 100 期样本外</span>
            </div>
            <strong>
              平推 {dynamicSnowball.oos.flatNet >= 0 ? '+' : ''}
              {dynamicSnowball.oos.flatNet.toFixed(1)} 手 → 滚仓 {dynamicSnowball.oos.snow2Net >= 0 ? '+' : ''}
              {dynamicSnowball.oos.snow2Net.toFixed(1)} 手
            </strong>
            <p>
              样本外共 <b>{dynamicSnowball.oos.count}</b> 次出手，最大回撤：平推{' '}
              <b>{dynamicSnowball.oos.flatMaxDD.toFixed(1)}</b> 手 vs 赢 1 滚 1{' '}
              <b>{dynamicSnowball.oos.snow2MaxDD.toFixed(1)}</b> 手。
            </p>
            <small className="fp36-exec-note">
              三年共 {dynamicSnowball.threeYear.count} 次：平推{' '}
              <b>
                {dynamicSnowball.threeYear.flatNet >= 0 ? '+' : ''}
                {dynamicSnowball.threeYear.flatNet.toFixed(1)}
              </b>{' '}
              手 → 赢 1 滚 1{' '}
              <b>
                {dynamicSnowball.threeYear.snow2Net >= 0 ? '+' : ''}
                {dynamicSnowball.threeYear.snow2Net.toFixed(1)}
              </b>{' '}
              手（回撤 {dynamicSnowball.threeYear.snow2MaxDD.toFixed(1)} 手）
            </small>
          </article>
        </div>
      </section>

      {/* 2. 严格黄金三段各挑 2 码明细 + 56 维自动规律透明度抽屉 */}
      <section className="pso-panel">
        <h2>第 {periodText(data.target)} 期 · 严格黄金三段各挑 2 码（彻底扔掉近 3 期）</h2>
        <p className="pso-muted">
          完全不靠人工写死权重：电脑用「近 240 期 + 近 540 期 + 全部历史」三窗自动翻旧账算出 56 维单位向量，按得分从三个黄金冷区各挑最硬的 2 个号（二不中随机基准 {pct(FIVE_NO_HIT_RAND_2)}），再踢掉分最低的第 6 码得出核心 5 码。
        </p>

        <div className="fnh-algos-grid">
          {current.bands.map((band, idx) => (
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
              <p className="fp36-signal-nums">
                {band.lagRangeLabel}（严格排除近 1~3 期刚开过的热号），不跨筐重复、不从外补位。
              </p>
              <div className="fnh-algo-rates">
                <span>
                  样本外二不中：<b>{pct(oos.bandHitRates[idx], oos.k5.count)}</b>
                </span>
                <span>
                  三年二不中：<b>{pct(threeYear.bandHitRates[idx], threeYear.k5.count)}</b>
                </span>
              </div>
            </article>
          ))}
        </div>

        <details className="fp36-details-49">
          <summary>查看本期电脑自动算出的 56 维规律权重 Top 榜（0 手写权重，每开一期自动更新）</summary>
          <div className="fnh-rules-grid">
            <div>
              <h3 style={{fontSize: 13, margin: '4px 0 8px', color: '#6ee7b7'}}>
                Top 10 自动加分规律（历史最不容易开出）
              </h3>
              <div className="pso-table-wrap" tabIndex={0}>
                <table>
                  <thead>
                    <tr>
                      <th>维度</th>
                      <th>自动查出的规律</th>
                      <th>三窗向量权重</th>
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
                      <th>维度</th>
                      <th>自动避雷规律</th>
                      <th>三窗向量权重</th>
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
      </section>

      {/* 3. 真前瞻实战留档战绩 */}
      <section className="pso-panel fp36-ledger-panel" aria-labelledby="fnh-ledger-heading">
        <div className="fp36-ledger-head">
          <div>
            <span className="pso-eyebrow">STRICT FORWARD-ONLY LIVE LEDGER</span>
            <h2 id="fnh-ledger-heading">
              {ledger?.start
                ? `${periodText(ledger.start)} 期起真前瞻实战战绩（${view === 'green' ? '仅统计绿灯局' : '全部留档期'}）`
                : '真前瞻实战留档 · 等待首期开奖结算'}
            </h2>
            <p className="pso-muted">
              {ledger?.message ??
                '每期开奖入库前自动在服务端原子落盘 5/6/7 不中与绿灯信号，开奖后严格按全部 7 个开奖号结算，绝不事后补录。'}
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
                    : `已有 ${liveView.pendingCount} 期等待开奖`}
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

            {ledger && ledger.views.all.rows.length > 0 ? (
              <details className="fp36-details-49" open={ledger.views.all.rows.length <= 10}>
                <summary>
                  查看全部 {liveView.rows.length} 条真前瞻留档明细（{view === 'green' ? '仅绿灯局' : '全部期'}，最新在前）
                </summary>
                <div className="pso-table-wrap" tabIndex={0} style={{marginTop: 10}}>
                  <table>
                    <thead>
                      <tr>
                        <th>目标期</th>
                        <th>信号</th>
                        <th>共振分</th>
                        <th>核心 5 码（红标=撞号）</th>
                        <th>顺延 6/7 码</th>
                        <th>开奖全 7 码</th>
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
                              <span className={`fnh-signal-pill ${row.signal === 'green' ? 'is-green' : 'is-wait'}`}>
                                {row.signal === 'green' ? '绿灯' : '灰灯'}
                              </span>
                            </td>
                            <td className="pso-muted">{(row.resonanceScore * 10).toFixed(2)}</td>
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
                      {liveView.rows.length === 0 ? (
                        <tr>
                          <td colSpan={8}>暂无符合当前筛选条件的真前瞻留档记录。</td>
                        </tr>
                      ) : null}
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
        <h2>多周期与跨年验证（绿灯狙击局 vs 全部期次）</h2>
        <p className="pso-muted">
          所有历史回测均严格因果（每期只用开奖前数据自动算三窗向量与滚动 250 期绿灯门槛），无任何事后手调权重。
        </p>
        <div className="cpo-compare-tables">
          <div className="cpo-table-box">
            <h3>分阶段窗口表现（{view === 'green' ? '仅绿灯狙击局' : '全部期次'}）</h3>
            <div className="pso-table-wrap" tabIndex={0}>
              <table>
                <thead>
                  <tr>
                    <th>统计区间</th>
                    <th>五不中 (5码)</th>
                    <th>六不中 (6码)</th>
                    <th>七不中 (7码)</th>
                    <th>连错 / 连对</th>
                    <th>2.1x 滚仓净赚</th>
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
                        <td className={cur.snowballAt210.snow2Net >= 0 ? 'pso-ok' : 'pso-bad'}>
                          {cur.snowballAt210.snow2Net >= 0 ? '+' : ''}
                          {cur.snowballAt210.snow2Net.toFixed(1)} 手
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          <div className="cpo-table-box">
            <h3>分年度跨年对比（绿灯狙击局 vs 全部期次）</h3>
            <div className="pso-table-wrap" tabIndex={0}>
              <table>
                <thead>
                  <tr>
                    <th>年份</th>
                    <th>绿灯五不中</th>
                    <th>绿灯六不中</th>
                    <th>绿灯连对/连错</th>
                    <th>全部期五不中</th>
                  </tr>
                </thead>
                <tbody>
                  {data.yearRows.map(row => (
                    <tr key={row.year} className={row.year === data.focusYear ? 'is-emphasis-row' : ''}>
                      <td>
                        <b>{row.year} 年</b>
                      </td>
                      <td>
                        <strong className="cpo-hi-rate">{pct(row.green.k5.hitRate, row.green.k5.count)}</strong>{' '}
                        <span className="cpo-sub-cnt">
                          ({row.green.k5.hits}/{row.green.k5.count})
                        </span>
                      </td>
                      <td>{pct(row.green.k6.hitRate, row.green.k6.count)}</td>
                      <td>
                        {streakText(row.green.k5.longestHit)} / {streakText(row.green.k5.longestMiss)}
                      </td>
                      <td>
                        {pct(row.all.k5.hitRate, row.all.k5.count)}{' '}
                        <span className="cpo-sub-cnt">
                          ({row.all.k5.hits}/{row.all.k5.count})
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
                        {pct(data.threeYearSummary.green.k5.hitRate, data.threeYearSummary.green.k5.count)}
                      </strong>{' '}
                      <span className="cpo-sub-cnt">
                        ({data.threeYearSummary.green.k5.hits}/{data.threeYearSummary.green.k5.count})
                      </span>
                    </td>
                    <td>{pct(data.threeYearSummary.green.k6.hitRate, data.threeYearSummary.green.k6.count)}</td>
                    <td>
                      {streakText(data.threeYearSummary.green.k5.longestHit)} /{' '}
                      {streakText(data.threeYearSummary.green.k5.longestMiss)}
                    </td>
                    <td>{pct(data.threeYearSummary.all.k5.hitRate, data.threeYearSummary.all.k5.count)}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>

        {/* 2026 连错明细 */}
        {missRuns.length > 0 ? (
          <details className="fp36-details-49">
            <summary>
              查看 {data.focusYear} 年五不中连续未命中记录（{view === 'green' ? '绿灯局' : '全部期'}，≥ 2 期，共{' '}
              {missRuns.length} 段）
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
            <h2>逐期回测明细（三窗自动规律向量 · 严格黄金三段）</h2>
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
              <option value="greenOnly">仅看绿灯狙击局（前 20% 主推）</option>
              <option value="oos255">近 100 期样本外 ({data.oosStartNo}期起·含灰灯)</option>
              <option value="year2026">{data.focusYear} 全年</option>
              <option value="failures">仅 {data.focusYear} 五不中未中期</option>
              <option value="all">全部跨年历史</option>
            </select>
          </label>
        </div>

        <div className="pso-table-wrap" tabIndex={0} aria-label="三窗自动规律向量五不中逐期回测明细">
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
              {visibleRows.slice(0, limit).map(row => {
                const actSet = row.actual ? new Set(row.actual) : null;
                return (
                  <tr key={`${row.year}-${row.No}`} className={row.hit5 === false ? 'pso-failure' : ''}>
                    <td>{periodText(row)}</td>
                    <td>
                      <span className={`fnh-signal-pill ${row.signal === 'green' ? 'is-green' : 'is-wait'}`}>
                        {row.signal === 'green' ? '绿灯' : '灰灯'}
                      </span>
                    </td>
                    <td className="pso-muted">
                      {(row.resonanceScore * 10).toFixed(2)}
                      {row.threshold80 !== null ? ` / ${(row.threshold80 * 10).toFixed(1)}` : ''}
                    </td>
                    <td className="pso-muted">{row.actual ? row.actual.map(pad2).join(' ') : '待开奖'}</td>
                    <td>
                      <div className="fp36-excl-inline">
                        {row.picks5.map(n => (
                          <span key={n} className={actSet?.has(n) ? 'is-killed-special' : undefined}>
                            {pad2(n)}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td>
                      <div className="fp36-excl-inline">
                        <span className={actSet?.has(row.extra6) ? 'is-killed-special' : undefined}>
                          {pad2(row.extra6)}
                        </span>
                        <span className={actSet?.has(row.extra7) ? 'is-killed-special' : undefined}>
                          {pad2(row.extra7)}
                        </span>
                      </div>
                    </td>
                    <td>
                      <span className={row.hit5 ? 'pso-ok' : 'pso-bad'}>
                        {row.hit5 ? '五不中✓' : `撞 ${row.appeared5.map(pad2).join(',')}`}
                      </span>
                    </td>
                    <td>
                      <span className={row.hit6 ? 'pso-ok' : 'pso-bad'}>{row.hit6 ? '6✓' : '6×'}</span>
                      {' / '}
                      <span className={row.hit7 ? 'pso-ok' : 'pso-bad'}>{row.hit7 ? '7✓' : '7×'}</span>
                    </td>
                  </tr>
                );
              })}
              {visibleRows.length === 0 ? (
                <tr>
                  <td colSpan={8}>当前筛选条件下暂无记录。</td>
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
                  signalSummary: {
                    signal: computed.current.signal,
                    resonanceScore: computed.current.resonanceScore,
                    threshold80: computed.current.threshold80,
                    percentile: computed.current.percentile,
                    tailDiff12: computed.current.specialBrief.tailDiff12,
                    tailSum12: computed.current.specialBrief.tailSum12,
                    goldTails: computed.current.specialBrief.goldTails,
                    reboundWaves: computed.current.specialBrief.reboundWaves.map(w => w.label),
                  },
                  unit56: {
                    picks5: computed.current.picks5,
                    picks6: computed.current.picks6,
                    picks7: computed.current.picks7,
                    splitB5: computed.current.splitB5,
                    bandPicks: computed.current.bands.map(b => b.picks) as [number[], number[], number[]],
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
            <span className="pso-eyebrow">UNIT56 THREE-WINDOW AUTO VECTOR · 0 手写权重 · 绿灯狙击</span>
            <h1>五不中（三窗自动规律向量）</h1>
            <p>
              彻底扔掉近 3 期热号，由电脑每期自动翻查「近 240 期 + 近 540 期 + 全部历史」56 维相对规律，从 4~6 期 / 7~10 期 / 11+ 期三筐各挑 2 码精炼出 5/6/7 不中，并自动亮「绿灯出手 / 灰灯观望」信号。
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
            正在后台运行三窗自动规律向量回测与绿灯共振扫描…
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
