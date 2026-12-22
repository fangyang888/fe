import {useEffect, useMemo, useRef, useState} from 'react';
import {Link, useLocation} from 'react-router-dom';
import {standardColorForNumber, type BallColor} from './lib/colorParityObservation';
import {
  FIVE_NO_HIT_RAND_2,
  FIVE_NO_HIT_RAND_5,
  FIVE_NO_HIT_RAND_6,
  FIVE_NO_HIT_RAND_7,
  simulateFiveNoHitSnowball,
  type FiveNoHitBallBadge,
  type FiveNoHitModeKey,
  type FiveNoHitResonanceLevel,
  type FiveNoHitResult,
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
  picks5: number[];
  picks6: number[];
  picks7: number[];
  signalSummary: {
    goldTails: number[];
    coldestColor: string;
    coldestWave: string;
    reboundWaves: string[];
    overlapNumbers: number[];
  } | null;
  actual: number[] | null;
  appeared5: number[];
  hit5: boolean | null;
  hit6: boolean | null;
  hit7: boolean | null;
  revised: boolean;
};

type LedgerModeStats = {
  key: FiveNoHitModeKey;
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
  modes: Record<FiveNoHitModeKey, LedgerModeStats>;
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

const BADGE_META: Record<FiveNoHitBallBadge, {label: string; cls: string}> = {
  overlap: {label: '重合', cls: 'is-overlap'},
  goldTail: {label: '金尾', cls: 'is-gold'},
  coldColor: {label: '冷波', cls: 'is-cold'},
  coldWave: {label: '冷半波', cls: 'is-cold'},
  coldGapWave: {label: '续冷波', cls: 'is-cold'},
  mirror: {label: '镜像', cls: 'is-mirror'},
  reboundWave: {label: '反弹雷', cls: 'is-danger'},
  prevDraw: {label: '上期', cls: 'is-warn'},
};

const RESONANCE_META: Record<FiveNoHitResonanceLevel, {label: string; cls: string}> = {
  strong: {label: '强共振 · 顺风', cls: 'is-good'},
  normal: {label: '正常节奏', cls: 'is-neutral'},
  caution: {label: '踩反弹雷 · 谨慎', cls: 'is-warn'},
};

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
  const [mode, setMode] = useState<FiveNoHitModeKey>('m4');
  const [odds5, setOdds5] = useState<number>(2.1);
  const [stakeInput, setStakeInput] = useState<string>('100');
  const [filter, setFilter] = useState<'oos255' | 'year2026' | 'failures' | 'all'>('oos255');
  const [limit, setLimit] = useState(35);
  const [copiedType, setCopiedType] = useState<'p5' | 'p6' | 'p7' | null>(null);

  const otherMode: FiveNoHitModeKey = mode === 'm4' ? 'stat3' : 'm4';
  const modeTitle = mode === 'm4' ? '主推顶配 M4（三路各 2 码 + 色尾护盾）' : '纯统计 3 流派对照（0 锚点）';
  const current = data.current;
  const curOut = current.modes[mode];
  const colorTail = current.colorTail;
  const oos = data.oosSummary[mode];
  const oos1 = data.oosFirstHalfSummary[mode];
  const oos2 = data.oosSecondHalfSummary[mode];
  const threeYear = data.threeYearSummary[mode];
  const guide = data.executionGuide[mode];
  const missRuns = data.missRuns2026[mode];

  const liveMode = ledger?.modes[mode] ?? null;

  const parsedStake = Number(stakeInput);
  const baseUnit = Number.isFinite(parsedStake) && parsedStake > 0 ? parsedStake : 100;
  const recent20PnlAtOdds = guide.recent20Hits5 * odds5 - guide.recent20Count;
  const inBrake = guide.recent20Count >= 20 && recent20PnlAtOdds < 0;
  const isSnowballReady = !inBrake && guide.currentHitStreak5 % 2 === 1;
  const recommendedStake = inBrake ? baseUnit * 0.5 : isSnowballReady ? baseUnit * odds5 : baseUnit;

  // Dynamic snowball backtest at user-selected odds5
  const dynamicSnowball = useMemo(() => {
    const settled = data.rows.filter(r => r.actual !== null && r.warmupReady);
    const oosHits = settled
      .filter(r => r.year === data.focusYear && r.No >= data.oosStartNo)
      .map(r => r.hits[mode].hit5 === true);
    const y3Hits = settled.filter(r => r.year >= 2024).map(r => r.hits[mode].hit5 === true);
    return {
      oos: simulateFiveNoHitSnowball(oosHits, odds5),
      threeYear: simulateFiveNoHitSnowball(y3Hits, odds5),
    };
  }, [data.rows, data.focusYear, data.oosStartNo, mode, odds5]);

  const visibleRows = useMemo(() => {
    const settled = data.rows.filter(r => r.actual !== null && r.warmupReady);
    return [...settled].reverse().filter(row => {
      if (filter === 'oos255') return row.year === data.focusYear && row.No >= data.oosStartNo;
      if (filter === 'year2026') return row.year === data.focusYear;
      if (filter === 'failures') return row.year === data.focusYear && row.hits[mode].hit5 === false;
      return true;
    });
  }, [data.rows, data.focusYear, data.oosStartNo, filter, mode]);

  const handleCopy = async (numbers: number[], type: 'p5' | 'p6' | 'p7') => {
    const text = numbers.map(pad2).join(' ');
    try {
      await navigator.clipboard.writeText(text);
      setCopiedType(type);
      window.setTimeout(() => setCopiedType(prev => (prev === type ? null : prev)), 2000);
    } catch {
      /* Clipboard may be unavailable */
    }
  };

  const resonanceMeta = RESONANCE_META[curOut.resonanceLevel];
  const integrity = data.integrity;
  const hasGapWarning =
    integrity.missingPeriods > 0 ||
    integrity.duplicatePeriods > 0 ||
    integrity.droppedAfterGap > 0 ||
    integrity.rejected > 0;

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
        <div className="fp36-mode-switch" role="group" aria-label="五不中模式切换">
          <button
            type="button"
            aria-pressed={mode === 'm4'}
            className={mode === 'm4' ? 'is-active' : undefined}
            onClick={() => setMode('m4')}
          >
            主推顶配 M4（三路各 2 码 + 色尾护盾）
          </button>
          <button
            type="button"
            aria-pressed={mode === 'stat3'}
            className={mode === 'stat3' ? 'is-active' : undefined}
            onClick={() => setMode('stat3')}
          >
            纯统计 3 流派对照（0 锚点）
          </button>
        </div>
        <span className="pso-muted">
          随机基准：五不中 <b>{pct(FIVE_NO_HIT_RAND_5)}</b> · 六不中 <b>{pct(FIVE_NO_HIT_RAND_6)}</b> · 七不中{' '}
          <b>{pct(FIVE_NO_HIT_RAND_7)}</b> · 本地计算 {data.computeMs} ms
        </span>
      </div>

      {/* 1. Hero 主卡片：核心 5 码 + 6/7 码顺延 + 4 格核心 KPI */}
      <section className="pso-panel fp36-hero fnh-hero">
        <div>
          <div className="fp36-hero-top">
            <div>
              <span className="pso-eyebrow">
                第 {periodText(data.target)} 期 · 待开奖 · {modeTitle}
              </span>
              <h2>下期精选「五不中」核心 5 码（全 7 码不开）</h2>
            </div>
            <div className="fp36-copy-actions">
              <button
                type="button"
                className="fp36-copy-btn"
                onClick={() => void handleCopy(curOut.picks5, 'p5')}
              >
                {copiedType === 'p5' ? '已复制 5 码 ✓' : '一键复制 5 码'}
              </button>
              <button
                type="button"
                className="fp36-copy-btn is-amber"
                onClick={() => void handleCopy(curOut.picks6, 'p6')}
              >
                {copiedType === 'p6' ? '已复制 6 码 ✓' : '复制 6 码'}
              </button>
              <button
                type="button"
                className="fp36-copy-btn fnh-btn-cyan"
                onClick={() => void handleCopy(curOut.picks7, 'p7')}
              >
                {copiedType === 'p7' ? '已复制 7 码 ✓' : '复制 7 码'}
              </button>
            </div>
          </div>

          <div className="fnh-prev2-strip">
            <span>
              上上期{' '}
              <b>
                {periodText(
                  data.rows.length >= 2
                    ? {year: data.rows[data.rows.length - 2].year, No: data.rows[data.rows.length - 2].No}
                    : null,
                )}
              </b>
              ：<code>{current.prev2Numbers.map(pad2).join(' ')}</code>
            </span>
            <span>
              上一期 <b>{periodText(data.latest)}</b>：
              <code>{current.prev1Numbers.map(pad2).join(' ')}</code>
            </span>
            {curOut.overlapNumbers.length > 0 ? (
              <span className="fnh-overlap-pill">
                三路重合：{curOut.overlapNumbers.map(pad2).join('、')}
              </span>
            ) : null}
          </div>

          {/* 核心 5 码大球展示 */}
          <div className="fp36-block-label">
            <span>核心 5 码（五不中主推 · 升序）</span>
            <small>三路各挑 2 码去重精炼，自动绕开断 3+ 期反弹半波</small>
          </div>
          <div className="fnh-big-balls" role="group" aria-label="下期核心五不中 5 个号码">
            {curOut.picks5.map(num => {
              const badges = (curOut.badgesByBall[num] ?? []).slice(0, 3);
              return (
                <div key={num} className="fnh-big-ball-card">
                  <span className={`fnh-big-ball ${colorClass(standardColorForNumber(num))}`}>
                    {pad2(num)}
                  </span>
                  <div className="fnh-badge-row">
                    {badges.length > 0 ? (
                      badges.map(b => (
                        <span key={b} className={`fnh-badge ${BADGE_META[b].cls}`}>
                          {BADGE_META[b].label}
                        </span>
                      ))
                    ) : (
                      <span className="fnh-badge is-plain">主选</span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>

          {/* 6码 / 7码 顺延高赔率扩展条 */}
          <div className="fnh-ext-strip">
            <div className="fnh-ext-row">
              <span className="fnh-ext-title">顺延 6 码（六不中 · ~2.55倍）</span>
              <div className="fnh-ext-nums">
                {curOut.picks6.map(n => (
                  <span
                    key={n}
                    className={`fnh-mini-ball ${colorClass(standardColorForNumber(n))} ${
                      n === curOut.extra6 ? 'is-extra' : ''
                    }`}
                  >
                    {pad2(n)}
                  </span>
                ))}
                <small>+{pad2(curOut.extra6)}</small>
              </div>
            </div>
            <div className="fnh-ext-row">
              <span className="fnh-ext-title">顺延 7 码（七不中 · ~3.05倍）</span>
              <div className="fnh-ext-nums">
                {curOut.picks7.map(n => (
                  <span
                    key={n}
                    className={`fnh-mini-ball ${colorClass(standardColorForNumber(n))} ${
                      n === curOut.extra6 || n === curOut.extra7 ? 'is-extra' : ''
                    }`}
                  >
                    {pad2(n)}
                  </span>
                ))}
                <small>
                  +{pad2(curOut.extra6)} +{pad2(curOut.extra7)}
                </small>
              </div>
            </div>
          </div>
        </div>

        <aside className="cpo-hero-aside" aria-label="五不中核心历史指标">
          <h3>核心历史战绩（五不中）</h3>
          <dl className="cpo-aside-grid">
            <div className="is-accent">
              <dt>写死后真样本外 ({data.oosStartNo}期起)</dt>
              <dd>{pct(oos.k5.hitRate, oos.k5.count)}</dd>
              <small>
                {oos.k5.hits}/{oos.k5.count} · 前50期 {pct(oos1.k5.hitRate, oos1.k5.count)} / 后50期{' '}
                {pct(oos2.k5.hitRate, oos2.k5.count)}
              </small>
            </div>
            <div>
              <dt>样本外最长连错 / 连对</dt>
              <dd>
                {streakText(oos.k5.longestMiss)} / {streakText(oos.k5.longestHit)}
              </dd>
              <small>
                当前连对 {streakText(threeYear.k5.currentHit)} · 当前连错 {streakText(threeYear.k5.currentMiss)}
              </small>
            </div>
            <div>
              <dt>跨年三年总胜率 (2024–{data.focusYear})</dt>
              <dd>{pct(threeYear.k5.hitRate, threeYear.k5.count)}</dd>
              <small>
                {threeYear.k5.hits}/{threeYear.k5.count} · 超随机 {signedPct(threeYear.k5.edge, threeYear.k5.count)}
              </small>
            </div>
            <div>
              <dt>高赔顺延样本外 (6码 / 7码)</dt>
              <dd>
                {pct(oos.k6.hitRate, oos.k6.count)} / {pct(oos.k7.hitRate, oos.k7.count)}
              </dd>
              <small>
                6码连错 {streakText(oos.k6.longestMiss)} · 7码超随机 {signedPct(oos.k7.edge, oos.k7.count)}
              </small>
            </div>
          </dl>
        </aside>
      </section>

      {/* 1.5 实战爆发与风控纪律卡片（赢1滚1 + 近20期刹车 + 颜色尾数共振雷达） */}
      <section className="pso-panel fp36-final-panel fnh-exec-panel" aria-labelledby="fnh-exec-heading">
        <div className="fp36-final-head">
          <div>
            <span className="pso-eyebrow">EXPLOSIVE EXECUTION · 顺风滚仓 · 颜色尾数共振</span>
            <h2 id="fnh-exec-heading">第 {periodText(data.target)} 期 · 实战买法与风控纪律</h2>
            <p className="pso-muted">
              绝不输了翻倍！只用「赢 1 滚 1」顺风吃连中爆发（赢 2 期立刻收菜退回 1 份），配合近 20 期亏钱自动半仓刹车。
            </p>
          </div>
          <span className={`fp36-exec-badge ${resonanceMeta.cls}`}>{resonanceMeta.label}</span>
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
            <span>平时每期基准：</span>
            <div className="fp36-mini-pills" role="group" aria-label="选择平时基准金额">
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
                aria-label="自定义平时每期基准金额"
                value={stakeInput}
                onChange={e => setStakeInput(e.target.value)}
                onBlur={() => {
                  const v = Number(stakeInput);
                  if (!Number.isFinite(v) || v <= 0) setStakeInput('100');
                }}
              />
              <span>元/期</span>
            </label>
          </div>
        </div>

        <div className="fp36-exec-grid">
          {/* 卡1: 赢1滚1 + 20期刹车 */}
          <article className={`fp36-exec-card ${inBrake ? 'is-brake' : isSnowballReady ? 'is-stake' : 'is-ok'}`}>
            <div className="fp36-exec-card-top">
              <span className="fp36-exec-step">① 本期建议下注（赢 1 滚 1 + 刹车）</span>
              <span className={`fp36-exec-badge ${inBrake ? 'is-warn' : isSnowballReady ? 'is-neutral' : 'is-good'}`}>
                {inBrake ? '半仓刹车 50%' : isSnowballReady ? `滚仓 ${odds5}x` : '基准 1x'}
              </span>
            </div>
            <strong>
              {inBrake
                ? `建议只买 ${fmtYuan(recommendedStake)} 元（半仓）`
                : isSnowballReady
                  ? `顺风滚仓 ${fmtYuan(recommendedStake)} 元`
                  : `正常买 ${fmtYuan(recommendedStake)} 元`}
            </strong>
            <p>
              近 {guide.recent20Count} 期中 <b>{guide.recent20Hits5}</b> 期（按 {odds5} 倍
              {recent20PnlAtOdds >= 0 ? '净赚 ' : '净亏 '}
              <b>
                {recent20PnlAtOdds >= 0 ? '+' : ''}
                {recent20PnlAtOdds.toFixed(1)}
              </b>{' '}
              手）。
              {inBrake
                ? '近期手气偏冷，暂停滚仓、减半防守，等近 20 期翻赚再恢复。'
                : isSnowballReady
                  ? `已连中 ${guide.currentHitStreak5} 期，把上期本利滚入打这一手：再中净赚 +${fmtYuan(
                      baseUnit * (odds5 * odds5 - 1),
                    )} 元后立刻退回 ${fmtYuan(baseUnit)} 元！`
                  : `当前连中 ${guide.currentHitStreak5} 期，按 1 份基准开局；中了净赚 +${fmtYuan(
                      baseUnit * (odds5 - 1),
                    )} 元，下期再启动滚仓。`}
            </p>
          </article>

          {/* 卡2: 颜色/尾数共振雷达 */}
          <article
            className={`fp36-exec-card ${
              curOut.resonanceLevel === 'strong'
                ? 'is-ok'
                : curOut.resonanceLevel === 'caution'
                  ? 'is-brake'
                  : ''
            }`}
          >
            <div className="fp36-exec-card-top">
              <span className="fp36-exec-step">② 颜色 / 尾数共振扫描</span>
              <span className={`fp36-exec-badge ${resonanceMeta.cls}`}>
                {curOut.goldTailCountIn5 > 0
                  ? `踩中 ${curOut.goldTailCountIn5} 个金尾`
                  : curOut.reboundCountIn5 > 0
                    ? `避雷 ${curOut.reboundCountIn5} 码`
                    : `${curOut.coldColorCountIn5} 码最冷波`}
              </span>
            </div>
            <strong>
              最冷 {colorTail.coldestColor}波 · {colorTail.coldestWave}
              {colorTail.goldTails.length > 0 ? ` · 金尾 ${colorTail.goldTails.join('/')}尾` : ''}
            </strong>
            <p>
              <b>断 3 期金尾</b>（4年单球 87.0%）：
              {colorTail.goldTails.length > 0 ? colorTail.goldTails.map(t => `${t}尾`).join('、') : '本期无'} ·{' '}
              <b>断 3+ 期反弹半波</b>（必避）：
              {colorTail.reboundWaves.length > 0
                ? colorTail.reboundWaves.map(w => `${w.label}(断${w.gap}期)`).join('、')
                : '无踩雷'}
            </p>
            <small className="fp36-exec-note">
              最热波色（别杀）：{colorTail.hottestColor}波 / {colorTail.hottestWave} · 近20期最热尾：{colorTail.hottestTail20}尾
              {colorTail.burstTails.length > 0 ? ` · 上期3+同尾回吐：${colorTail.burstTails.join('/')}尾` : ''}
            </small>
          </article>

          {/* 卡3: 赢1滚1 & 高赔顺延收益参考 */}
          <article className="fp36-exec-card is-stake">
            <div className="fp36-exec-card-top">
              <span className="fp36-exec-step">③ 爆发力对照（按 {odds5} 倍算）</span>
              <span className="fp36-exec-badge is-neutral">样本外 100 期</span>
            </div>
            <strong>
              平注 {dynamicSnowball.oos.flatNet >= 0 ? '+' : ''}
              {dynamicSnowball.oos.flatNet.toFixed(1)} 手 → 滚仓 {dynamicSnowball.oos.snow2Net >= 0 ? '+' : ''}
              {dynamicSnowball.oos.snow2Net.toFixed(1)} 手
            </strong>
            <p>
              样本外最大回撤：平注 <b>{dynamicSnowball.oos.flatMaxDD.toFixed(1)}</b> 手 vs 赢 1 滚 1{' '}
              <b>{dynamicSnowball.oos.snow2MaxDD.toFixed(1)}</b> 手。
            </p>
            <small className="fp36-exec-note">
              三年 1,085 期：平注 <b>{dynamicSnowball.threeYear.flatNet >= 0 ? '+' : ''}{dynamicSnowball.threeYear.flatNet.toFixed(0)}</b> 手 → 赢 1 滚 1{' '}
              <b>{dynamicSnowball.threeYear.snow2Net >= 0 ? '+' : ''}{dynamicSnowball.threeYear.snow2Net.toFixed(0)}</b> 手（回撤 {dynamicSnowball.threeYear.snow2MaxDD.toFixed(1)} 手）
            </small>
          </article>
        </div>
      </section>

      {/* 2. 三路算法各挑 2 码明细 */}
      <section className="pso-panel">
        <h2>第 {periodText(data.target)} 期 · 三路算法各挑 2 码明细（二不中随机基准 {pct(FIVE_NO_HIT_RAND_2)}）</h2>
        <p className="pso-muted">
          每路算法严格只用 {periodText(data.latest)} 期及以前数据，独立交出自己最稳的前 2 名，再去重合并成 5/6/7 不中。
        </p>

        <div className="fnh-algos-grid">
          {curOut.algos.map((slot, idx) => (
            <article key={slot.key} className="fp36-signal-card fnh-algo-card">
              <div className="fp36-signal-head">
                <h3>{slot.name}</h3>
                <span className="fp36-tag is-wave">挑 2 码</span>
              </div>
              <div className="fnh-algo-picks">
                {slot.picks.map(n => (
                  <span key={n} className={`fp36-ball ${colorClass(standardColorForNumber(n))}`}>
                    {pad2(n)}
                  </span>
                ))}
                <span className="fnh-algo-detail">{slot.details}</span>
              </div>
              <p className="fp36-signal-nums">{slot.description}</p>
              <div className="fnh-algo-rates">
                <span>
                  样本外二不中：<b>{pct(oos.algoHitRates[idx], oos.k5.count)}</b>
                </span>
                <span>
                  三年二不中：<b>{pct(threeYear.algoHitRates[idx], threeYear.k5.count)}</b>
                </span>
              </div>
            </article>
          ))}
        </div>

        {mode === 'm4' && current.anchorVotes ? (
          <details className="fp36-details-49">
            <summary>查看本期 23 个冻结锚点完整投票明细（近 60 期指数准度 & 前 2 期战绩）</summary>
            <div className="pso-table-wrap" tabIndex={0} style={{marginTop: 10}}>
              <table>
                <thead>
                  <tr>
                    <th>锚点名称</th>
                    <th>所属分组</th>
                    <th>本期指向</th>
                    <th>近 60 期指数准度</th>
                    <th>上一期</th>
                    <th>上上期</th>
                  </tr>
                </thead>
                <tbody>
                  {[...current.anchorVotes]
                    .sort((a, b) => b.ewmaAcc - a.ewmaAcc)
                    .map(v => (
                      <tr key={v.name}>
                        <td>
                          <b>{v.name}</b>
                        </td>
                        <td className="pso-muted">
                          {v.group === 'linear' ? '单期满值域' : v.group === 'interact' ? '多期交互' : '非线性'}
                        </td>
                        <td>
                          <span className={`fnh-mini-ball ${colorClass(standardColorForNumber(v.number))}`}>
                            {pad2(v.number)}
                          </span>
                        </td>
                        <td>{pct(v.ewmaAcc)}</td>
                        <td className={v.ok1 ? 'pso-ok' : 'pso-bad'}>{v.ok1 ? '成功' : '失败'}</td>
                        <td className={v.ok2 ? 'pso-ok' : 'pso-bad'}>{v.ok2 ? '成功' : '失败'}</td>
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
                ? `${periodText(ledger.start)} 期起真前瞻实战战绩`
                : '真前瞻实战留档 · 等待首期开奖结算'}
            </h2>
            <p className="pso-muted">
              {ledger?.message ??
                '每期开奖入库前自动在服务端原子落盘 5/6/7 不中快照，开奖后严格按全部 7 个开奖号结算，绝不事后补录。'}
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

        {liveMode ? (
          <>
            <div className="fp36-ledger-kpis">
              <div className="fp36-ledger-kpi is-accent">
                <span>五不中实战胜率</span>
                <strong>{liveMode.count > 0 ? pct(liveMode.hit5Rate) : '待结算'}</strong>
                <small>
                  {liveMode.count > 0
                    ? `命中 ${liveMode.hit5Count}/${liveMode.count} · 2.1倍ROI ${signedPct(liveMode.roi5At210)}`
                    : `已有 ${liveMode.pendingCount} 期留档等待开奖`}
                </small>
              </div>
              <div className="fp36-ledger-kpi">
                <span>六不中实战胜率</span>
                <strong>{liveMode.count > 0 ? pct(liveMode.hit6Rate) : '待结算'}</strong>
                <small>
                  {liveMode.count > 0
                    ? `命中 ${liveMode.hit6Count}/${liveMode.count} · 2.55倍ROI ${signedPct(liveMode.roi6At255)}`
                    : '随机基准 37.5%'}
                </small>
              </div>
              <div className="fp36-ledger-kpi">
                <span>七不中实战胜率</span>
                <strong>{liveMode.count > 0 ? pct(liveMode.hit7Rate) : '待结算'}</strong>
                <small>
                  {liveMode.count > 0
                    ? `命中 ${liveMode.hit7Count}/${liveMode.count} · 3.05倍ROI ${signedPct(liveMode.roi7At305)}`
                    : '随机基准 31.4%'}
                </small>
              </div>
              <div className="fp36-ledger-kpi">
                <span>实战连对 / 最长连错 (5码)</span>
                <strong>
                  {streakText(liveMode.currentHitStreak)} / {streakText(liveMode.longestMissStreak)}
                </strong>
                <small>
                  当前连错 {streakText(liveMode.currentMissStreak)} · 最长连对 {streakText(liveMode.longestHitStreak)}
                </small>
              </div>
            </div>

            {liveMode.rows.length > 0 ? (
              <details className="fp36-details-49" open={liveMode.rows.length <= 10}>
                <summary>查看全部 {liveMode.rows.length} 期真前瞻留档明细（最新在前）</summary>
                <div className="pso-table-wrap" tabIndex={0} style={{marginTop: 10}}>
                  <table>
                    <thead>
                      <tr>
                        <th>目标期</th>
                        <th>留档时间</th>
                        <th>主推 5 码（红标=撞号）</th>
                        <th>顺延 6/7 码</th>
                        <th>开奖全 7 码</th>
                        <th>M4 五不中</th>
                        <th>M4 六/七</th>
                        <th>纯统计对照</th>
                      </tr>
                    </thead>
                    <tbody>
                      {liveMode.rows.map((row, idx) => {
                        const m4Row = ledger?.modes.m4.rows[idx];
                        const stat3Row = ledger?.modes.stat3.rows[idx];
                        const actSet = row.actual ? new Set(row.actual) : null;
                        return (
                          <tr key={periodText(row.target)} className={row.hit5 === false ? 'pso-failure' : ''}>
                            <td>{periodText(row.target)}</td>
                            <td>{new Date(row.savedAt).toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai'})}</td>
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
                              {m4Row?.hit5 === null || m4Row === undefined ? (
                                <span className="azo-pending">待开奖</span>
                              ) : (
                                <span className={m4Row.hit5 ? 'pso-ok' : 'pso-bad'}>
                                  {m4Row.hit5 ? '五不中✓' : `撞 ${m4Row.appeared5.map(pad2).join(',')}`}
                                </span>
                              )}
                            </td>
                            <td>
                              {m4Row?.hit6 === null || m4Row === undefined ? (
                                '—'
                              ) : (
                                <>
                                  <span className={m4Row.hit6 ? 'pso-ok' : 'pso-bad'}>{m4Row.hit6 ? '6✓' : '6×'}</span>
                                  {' / '}
                                  <span className={m4Row.hit7 ? 'pso-ok' : 'pso-bad'}>{m4Row.hit7 ? '7✓' : '7×'}</span>
                                </>
                              )}
                            </td>
                            <td>
                              {stat3Row?.hit5 === null || stat3Row === undefined ? (
                                <span className="azo-pending">待开奖</span>
                              ) : (
                                <span className={stat3Row.hit5 ? 'pso-ok' : 'pso-bad'}>
                                  {stat3Row.hit5 ? '五不中✓' : '未中'}
                                </span>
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
        <h2>多周期与跨年验证（五不中 / 六不中 / 七不中 · 赢 1 滚 1 对照）</h2>
        <p className="pso-muted">
          2026-255 期起为全部 23 个锚点写死之后的真实样本外验证段；同时列出纯统计 3 流派对照，方便客观评估是否衰减。
        </p>
        <div className="cpo-compare-tables">
          <div className="cpo-table-box">
            <h3>分阶段窗口表现（{mode === 'm4' ? '顶配 M4' : '纯统计 3 流派'}）</h3>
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
                    const cur = row[mode];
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
            <h3>分年度跨年对比（M4 vs 纯统计 3 流派）</h3>
            <div className="pso-table-wrap" tabIndex={0}>
              <table>
                <thead>
                  <tr>
                    <th>年份</th>
                    <th>M4 五不中</th>
                    <th>M4 六/七不中</th>
                    <th>纯统计五不中</th>
                    <th>M4 最长连错</th>
                  </tr>
                </thead>
                <tbody>
                  {data.yearRows.map(row => (
                    <tr key={row.year} className={row.year === data.focusYear ? 'is-emphasis-row' : ''}>
                      <td>
                        <b>{row.year} 年</b>
                      </td>
                      <td>
                        <strong className="cpo-hi-rate">{pct(row.m4.k5.hitRate, row.m4.k5.count)}</strong>{' '}
                        <span className="cpo-sub-cnt">
                          ({row.m4.k5.hits}/{row.m4.k5.count})
                        </span>
                      </td>
                      <td>
                        {pct(row.m4.k6.hitRate, row.m4.k6.count)} / {pct(row.m4.k7.hitRate, row.m4.k7.count)}
                      </td>
                      <td>
                        {pct(row.stat3.k5.hitRate, row.stat3.k5.count)}{' '}
                        <span className="cpo-sub-cnt">
                          ({row.stat3.k5.hits}/{row.stat3.k5.count})
                        </span>
                      </td>
                      <td>{streakText(row.m4.k5.longestMiss)}</td>
                    </tr>
                  ))}
                  <tr className="is-emphasis-row">
                    <td>
                      <b>2024–{data.focusYear} 合计</b>
                    </td>
                    <td>
                      <strong className="cpo-hi-rate">
                        {pct(data.threeYearSummary.m4.k5.hitRate, data.threeYearSummary.m4.k5.count)}
                      </strong>{' '}
                      <span className="cpo-sub-cnt">
                        ({data.threeYearSummary.m4.k5.hits}/{data.threeYearSummary.m4.k5.count})
                      </span>
                    </td>
                    <td>
                      {pct(data.threeYearSummary.m4.k6.hitRate, data.threeYearSummary.m4.k6.count)} /{' '}
                      {pct(data.threeYearSummary.m4.k7.hitRate, data.threeYearSummary.m4.k7.count)}
                    </td>
                    <td>{pct(data.threeYearSummary.stat3.k5.hitRate, data.threeYearSummary.stat3.k5.count)}</td>
                    <td>{streakText(data.threeYearSummary.m4.k5.longestMiss)}</td>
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
              查看 {data.focusYear} 年五不中连续未命中记录（≥ 2 期，共 {missRuns.length} 段）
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
            <h2>逐期回测明细（三路各 2 码 → 5/6/7 不中）</h2>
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
              <option value="oos255">{data.focusYear} 写死后真样本外 ({data.oosStartNo}期起)</option>
              <option value="year2026">{data.focusYear} 全年</option>
              <option value="failures">仅 {data.focusYear} 五不中未中期</option>
              <option value="all">全部跨年历史</option>
            </select>
          </label>
        </div>

        <div className="pso-table-wrap" tabIndex={0} aria-label="多维五不中逐期回测明细">
          <table>
            <thead>
              <tr>
                <th>期号</th>
                <th>实际开奖全 7 码</th>
                <th>核心 5 码（红标=撞号）</th>
                <th>+6 / +7</th>
                <th>色尾信号</th>
                <th>五不中</th>
                <th>六 / 七不中</th>
                <th>{otherMode === 'stat3' ? '纯统计对照' : 'M4 对照'}</th>
              </tr>
            </thead>
            <tbody>
              {visibleRows.slice(0, limit).map(row => {
                const out = row.modes[mode];
                const hitObj = row.hits[mode];
                const otherHit = row.hits[otherMode].hit5;
                const actSet = row.actual ? new Set(row.actual) : null;
                return (
                  <tr key={`${row.year}-${row.No}`} className={hitObj.hit5 === false ? 'pso-failure' : ''}>
                    <td>{periodText(row)}</td>
                    <td className="pso-muted">{row.actual ? row.actual.map(pad2).join(' ') : '待开奖'}</td>
                    <td>
                      <div className="fp36-excl-inline">
                        {out.picks5.map(n => (
                          <span key={n} className={actSet?.has(n) ? 'is-killed-special' : undefined}>
                            {pad2(n)}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td>
                      <div className="fp36-excl-inline">
                        <span className={actSet?.has(out.extra6) ? 'is-killed-special' : undefined}>
                          {pad2(out.extra6)}
                        </span>
                        <span className={actSet?.has(out.extra7) ? 'is-killed-special' : undefined}>
                          {pad2(out.extra7)}
                        </span>
                      </div>
                    </td>
                    <td className="pso-muted">
                      冷{row.colorTail.coldestColor}
                      {row.colorTail.goldTails.length > 0 ? ` · 金${row.colorTail.goldTails.join('/')}尾` : ''}
                    </td>
                    <td>
                      <span className={hitObj.hit5 ? 'pso-ok' : 'pso-bad'}>
                        {hitObj.hit5 ? '五不中✓' : `撞 ${hitObj.appeared5.map(pad2).join(',')}`}
                      </span>
                    </td>
                    <td>
                      <span className={hitObj.hit6 ? 'pso-ok' : 'pso-bad'}>{hitObj.hit6 ? '6✓' : '6×'}</span>
                      {' / '}
                      <span className={hitObj.hit7 ? 'pso-ok' : 'pso-bad'}>{hitObj.hit7 ? '7✓' : '7×'}</span>
                    </td>
                    <td>
                      <span className={otherHit ? 'pso-ok' : 'pso-bad'}>{otherHit ? '中' : '未中'}</span>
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
                    goldTails: computed.current.colorTail.goldTails,
                    coldestColor: computed.current.colorTail.coldestColor,
                    coldestWave: computed.current.colorTail.coldestWave,
                    reboundWaves: computed.current.colorTail.reboundWaves.map(w => w.label),
                    overlapNumbers: computed.current.modes.m4.overlapNumbers,
                  },
                  modes: {
                    m4: {
                      picks5: computed.current.modes.m4.picks5,
                      picks6: computed.current.modes.m4.picks6,
                      picks7: computed.current.modes.m4.picks7,
                      algoPicks: computed.current.modes.m4.algos.map(a => a.picks) as [
                        number[],
                        number[],
                        number[],
                      ],
                    },
                    stat3: {
                      picks5: computed.current.modes.stat3.picks5,
                      picks6: computed.current.modes.stat3.picks6,
                      picks7: computed.current.modes.stat3.picks7,
                      algoPicks: computed.current.modes.stat3.algos.map(a => a.picks) as [
                        number[],
                        number[],
                        number[],
                      ],
                    },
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
            <span className="pso-eyebrow">THREE ALGOS × 2 PICKS · 5/6/7 不中 · 真前瞻留档</span>
            <h1>多维五不中（三路融合）</h1>
            <p>
              23 锚点精英 + 12 满值域锚点 + 前 2 期对称镜像（50-x）三路各挑 2 码，叠加颜色/尾数避雷与共振雷达，输出核心 5 码及 6/7 不中顺延，并自动服务端留档验证真前瞻战绩。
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
            正在后台运行三路五不中回测与色尾共振扫描…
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
