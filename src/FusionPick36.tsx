import {useEffect, useMemo, useRef, useState} from 'react';
import {Link, useLocation} from 'react-router-dom';
import type {BallColor} from './lib/colorParityObservation';
import {
  computeTieredStakePlan,
  type FusionKillTag,
  type FusionMetricSummary,
  type FusionModeKey,
  type FusionPick36Result,
  type FusionWeatherLevel,
} from './lib/fusionPick36';
import fusionWorkerUrl from './lib/fusionPick36.worker.ts?worker&url';
import './PeakShapeObservation.css';
import './AdaptiveZodiacObservation.css';
import './ColorParityObservation.css';
import './FusionPick36.css';

const WORKER_URL = new URL(fusionWorkerUrl, import.meta.url);

type LedgerPeriod = {year: number; No: number};
type LedgerRow = {
  target: LedgerPeriod;
  source: LedgerPeriod;
  savedAt: string;
  settledAt: string | null;
  picks: number[];
  excluded: number[];
  pureFinalPicks: number[] | null;
  signalSummary: {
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
  } | null;
  actual: number[] | null;
  special: number | null;
  hit: boolean | null;
  pureHit: boolean | null;
  revised: boolean;
};

type LedgerModeStats = {
  key: FusionModeKey;
  count: number;
  hitCount: number;
  missCount: number;
  hitRate: number;
  pendingCount: number;
  roi47: number;
  roi485: number;
  pureCount?: number;
  pureHitCount?: number;
  pureHitRate?: number;
  pureAvgPickCount?: number;
  pureRoi47?: number;
  pureRoi485?: number;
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
  modes: Record<FusionModeKey, LedgerModeStats>;
};

const pad2 = (n: number) => String(n).padStart(2, '0');
const pad3 = (n: number) => String(n).padStart(3, '0');
const periodText = (p: LedgerPeriod | null | undefined) => (p ? `${p.year}-${pad3(p.No)}` : '—');
const pct = (value: number, count = 1) => (count > 0 ? `${(value * 100).toFixed(2)}%` : '—');
const signedPct = (value: number, count = 1) =>
  count > 0 ? `${value >= 0 ? '+' : ''}${(value * 100).toFixed(2)}%` : '—';
const streakText = (v: number | null) => (v === null ? '—' : `${v} 期`);

function colorClass(color: BallColor | null | undefined): string {
  if (color === '红') return 'is-red';
  if (color === '绿') return 'is-green';
  if (color === '蓝') return 'is-blue';
  return '';
}

const TAG_LABEL: Record<FusionKillTag, string> = {
  anchor: '锚',
  fnh7: '五7',
  mirror: '镜',
  goldTail: '金尾',
  specHot15: '特热',
  specGap34: 'S34',
  specCold66: '冷区',
  zodiac: '肖',
  wave: '波',
  head: '头',
  shieldTail2: '盾·2尾',
  shieldBand7: '盾·七段',
  shieldBig4: '盾·大小',
  shieldHead2: '盾·大头',
};

const BAND7_LABELS = ['1段(01-07)', '2段(08-14)', '3段(15-21)', '4段(22-28)', '5段(29-35)', '6段(36-42)', '7段(43-49)'];

const HEAD_TRIGGER_TEXT: Record<string, string> = {
  'strong-gap5': '近5期强断档',
  gap4: '近4期全断档',
  'spec30-hot': '近30期特热回退',
};

const ODDS_OPTIONS = [47, 47.5, 48, 48.5] as const;
const STAKE_PRESETS = [10, 50, 100, 200] as const;

const WEATHER_META: Record<
  FusionWeatherLevel,
  {label: string; badgeClass: string}
> = {
  tailwind: {label: '顺风局', badgeClass: 'is-good'},
  normal: {label: '正常局', badgeClass: 'is-neutral'},
  scattered: {label: '分散局 · 建议轻仓', badgeClass: 'is-warn'},
};

function fmtYuan(value: number): string {
  if (!Number.isFinite(value)) return '0';
  const rounded = Math.round(value * 10) / 10;
  if (Math.abs(rounded - Math.round(rounded)) < 0.05) {
    return Math.round(rounded).toLocaleString('zh-CN');
  }
  return rounded.toLocaleString('zh-CN', {minimumFractionDigits: 1, maximumFractionDigits: 1});
}

function roiForSummary(s: FusionMetricSummary, odds: number, pickCount: number) {
  if (s.count <= 0) return {roi: 0, netUnits: 0};
  const cost = s.count * pickCount;
  const payout = s.hits * odds;
  return {roi: (payout - cost) / cost, netUnits: payout - cost};
}

function DashboardBody({
  data,
  ledger,
  ledgerError,
}: {
  data: FusionPick36Result;
  ledger: ForwardLedgerState | null;
  ledgerError: string;
}) {
  const [mode, setMode] = useState<FusionModeKey>('full5');
  const [odds, setOdds] = useState<number>(48.5);
  const [stakeInput, setStakeInput] = useState<string>('100');
  const [filter, setFilter] = useState<'year2026' | 'focus151' | 'oos276' | 'failures' | 'all'>('focus151');
  const [limit, setLimit] = useState(35);
  const [copiedType, setCopiedType] = useState<
    'picks' | 'excluded' | 'pureFinal' | 'corePicks' | 'protectionPicks' | null
  >(null);

  const otherMode: FusionModeKey = mode === 'full5' ? 'stat4' : 'full5';
  const modeTitle = mode === 'full5' ? 'V4 攻防双核（动态权重 + 四重盾）' : 'V4 纯 0 公式双核（不含锚点 / 五不中）';
  const location = useLocation();
  const current = data.current;
  const currentModePicks = current.modes[mode];
  const currentPicks = currentModePicks.picks;
  const currentExcluded = currentModePicks.excluded;
  const currentExcludedTags = currentModePicks.excludedTags;
  const currentAllKills = currentModePicks.allKillNumbers;
  const currentFilteredDups = currentModePicks.filteredOutDuplicates;
  const currentFilteredTags = currentModePicks.filteredTags;
  const currentPureFinal = currentModePicks.pureFinalPicks;
  const currentCorePicks = currentModePicks.corePicks;
  const currentProtectionPicks = currentModePicks.protectionPicks;
  const currentProtectionTags = currentModePicks.protectionTags;
  const pureStats = data.pureSummary[mode];
  const execGuide = data.executionGuide[mode];

  const recent20PnlAtOdds = execGuide.recent20Hits * odds - execGuide.recent20TotalBalls;
  const inHalfBrake = execGuide.recent20Count >= 20 && recent20PnlAtOdds < 0;
  const parsedStake = Number(stakeInput);
  const safeBaseStake = Number.isFinite(parsedStake) && parsedStake > 0 ? parsedStake : 100;
  const effectiveCoreUnit = inHalfBrake ? safeBaseStake * 0.5 : safeBaseStake;
  const stakePlan = useMemo(
    () =>
      computeTieredStakePlan({
        coreCount: currentCorePicks.length,
        protectionCount: currentProtectionPicks.length,
        odds,
        coreUnitStake: effectiveCoreUnit,
      }),
    [currentCorePicks.length, currentProtectionPicks.length, odds, effectiveCoreUnit],
  );
  const weatherMeta = WEATHER_META[execGuide.weather];

  const zodiacSummaryText = useMemo(() => {
    const {a6Mid, a3Mid, adaptivePos3} = current.signals.zodiacSources;
    const parts: string[] = [];
    if (a6Mid && a3Mid && a6Mid === a3Mid) {
      parts.push(`${a6Mid}（A6/A3同选）`);
    } else {
      if (a6Mid) parts.push(`${a6Mid}（A6位2）`);
      if (a3Mid) parts.push(`${a3Mid}（A3位2）`);
    }
    if (adaptivePos3) parts.push(`${adaptivePos3}（自适应位3）`);
    return parts.join('、') || '—';
  }, [current.signals.zodiacSources]);

  const focusFull = data.focusFullSummary[mode];
  const oos = data.oosSummary[mode];
  const threeYear = data.threeYearSummary[mode];
  const yearStreak = data.streaks[mode];
  const focusStreak = data.focusFullStreaks[mode];
  const recent20 = data.windowRows.find(w => w.key === 'recent20')?.[mode];
  const recent50 = data.windowRows.find(w => w.key === 'recent50')?.[mode];

  const liveMode = ledger?.modes[mode] ?? null;
  const liveOther = ledger?.modes[otherMode] ?? null;

  const visibleRows = useMemo(() => {
    const settled = data.rows.filter(r => r.actual !== null && r.windowComplete);
    return [...settled].reverse().filter(row => {
      if (filter === 'focus151') return row.year === data.focusYear && row.No >= 151;
      if (filter === 'oos276') return row.year === data.focusYear && row.No >= 276;
      if (filter === 'year2026') return row.year === data.focusYear;
      if (filter === 'failures') return row.year === data.focusYear && row.hits[mode] === false;
      return true;
    });
  }, [data.rows, data.focusYear, filter, mode]);

  const handleCopy = async (
    numbers: number[],
    type: 'picks' | 'excluded' | 'pureFinal' | 'corePicks' | 'protectionPicks',
  ) => {
    const text = numbers.map(pad2).join(' ');
    try {
      await navigator.clipboard.writeText(text);
      setCopiedType(type);
      window.setTimeout(() => setCopiedType(prev => (prev === type ? null : prev)), 2000);
    } catch {
      /* Clipboard may be unavailable in restricted contexts. */
    }
  };

  const ballColorMap = useMemo(() => {
    const map = new Map<number, BallColor>();
    for (const d of current.ballDetails ?? []) map.set(d.number, d.color);
    return map;
  }, [current.ballDetails]);

  const breakEvenRate = data.pickCount / odds;
  const focusRoi = roiForSummary(focusFull, odds, data.pickCount);
  const oosRoi = roiForSummary(oos, odds, data.pickCount);
  const threeYearRoi = roiForSummary(threeYear, odds, data.pickCount);
  const liveRoi =
    liveMode && liveMode.count > 0
      ? {
          roi: (liveMode.hitCount * odds - liveMode.count * data.pickCount) / (liveMode.count * data.pickCount),
          netUnits: liveMode.hitCount * odds - liveMode.count * data.pickCount,
        }
      : null;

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
          {integrity.rejected} 条异常记录
          {integrity.droppedAfterGap > 0 && integrity.latestRaw
            ? `（已跳过缺期后的 ${integrity.droppedAfterGap} 期，原始最新期 ${periodText(integrity.latestRaw)}）`
            : ''}
          。当前已按最长连续段（截至 {periodText(data.latest)}）计算，并暂停自动写入前瞻实战留档以免污染真前瞻口径。
        </div>
      )}

      {/* 顶部模式切换栏 */}
      <div className="fp36-head-controls">
        <div className="fp36-mode-switch" role="group" aria-label="融合模式切换">
          <button
            type="button"
            aria-pressed={mode === 'full5'}
            className={mode === 'full5' ? 'is-active' : undefined}
            onClick={() => setMode('full5')}
          >
            V4 攻防双核（推荐）
          </button>
          <button
            type="button"
            aria-pressed={mode === 'stat4'}
            className={mode === 'stat4' ? 'is-active' : undefined}
            onClick={() => setMode('stat4')}
          >
            V4 纯 0 公式双核（不含锚点 / 五不中）
          </button>
        </div>
        <span className="pso-muted">
          理论随机基准：<b>{pct(data.randomBaseline)}</b>（36/49） · 本地计算 {data.computeMs} ms
        </span>
      </div>

      {/* 1. Hero 主卡片：36 码保留 + 13 码排除 + 4 格核心 KPI */}
      <section className="pso-panel fp36-hero">
        <div>
          <div className="fp36-hero-top">
            <div>
              <span className="pso-eyebrow">
                第 {periodText(data.target)} 期 · 待开奖 · {modeTitle}
              </span>
              <h2>下期推荐保留 36 码</h2>
            </div>
            <div className="fp36-copy-actions">
              <button
                type="button"
                className="fp36-copy-btn"
                onClick={() => void handleCopy(currentPicks, 'picks')}
              >
                {copiedType === 'picks' ? '已复制 36 码 ✓' : '一键复制 36 码'}
              </button>
              <button
                type="button"
                className="fp36-copy-btn is-secondary"
                onClick={() => void handleCopy(currentExcluded, 'excluded')}
              >
                {copiedType === 'excluded' ? '已复制 13 码 ✓' : '复制排除 13 码'}
              </button>
            </div>
          </div>

          <div className="fp36-source-strip" aria-label="本期 V3 攻防源头与保码盾速览">
            <span className={`fp36-source-chip ${mode === 'stat4' ? 'is-dim' : ''}`}>
              <b>7 洁锚</b>
              <code>[{current.signals.anchorNumbers.map(pad2).join(', ')}]</code>
            </span>
            <span className={`fp36-source-chip ${mode === 'stat4' ? 'is-dim' : ''}`}>
              <b>五不中 7 码</b>
              <code>
                {current.signals.fnh7Numbers.length > 0
                  ? `[${current.signals.fnh7Numbers.map(pad2).join(', ')}]`
                  : '热身中'}
              </code>
            </span>
            <span className="fp36-source-chip">
              <b>冷镜像</b>
              <code>[{current.signals.mirrorTop2.map(pad2).join(', ')}]</code>
            </span>
            <span className="fp36-source-chip">
              <b>断 3 金尾</b>
              <code>
                {current.signals.goldTails.length > 0
                  ? current.signals.goldTails.map(tl => `${tl}尾`).join('、')
                  : '本期无'}
              </code>
            </span>
            <span className="fp36-source-chip">
              <b>特热 / S34</b>
              <code>
                热[{current.signals.specHot15Numbers.map(pad2).join(',') || '无'}] · S34[
                {current.signals.specGap34Numbers.map(pad2).join(',') || '无'}]
              </code>
            </span>
            <span className="fp36-source-chip is-shield-chip">
              <b>四重保码盾</b>
              <code>
                {[
                  current.signals.shieldTail2Tails.length > 0
                    ? `2尾(${current.signals.shieldTail2Tails.join(',')})`
                    : null,
                  current.signals.shieldBand7Bands.length > 0
                    ? `七段(${current.signals.shieldBand7Bands.map(b => b + 1).join(',')})`
                    : null,
                  current.signals.shieldBig4Side
                    ? `连4${current.signals.shieldBig4Side === 'big' ? '大' : '小'}`
                    : null,
                  current.signals.shieldHead2Head !== null
                    ? `连2·${current.signals.shieldHead2Head}头`
                    : null,
                ]
                  .filter(Boolean)
                  .join(' · ') || '本期无触发'}
              </code>
            </span>
            <span className="fp36-source-chip">
              <b>3 肖 / 波 / 头</b>
              <code>
                {zodiacSummaryText} · {current.signals.waveLabel} · {current.signals.headLabel}
              </code>
            </span>
          </div>

          <div className="fp36-block-label">
            <span>保留号码（36 码 · 按号升序）</span>
            <small>72% 因果动态 EWMA 攻防净票 + 28% 连续多向量（Mid15f3 + 12肖A6/A3 + C6全波 + H1全头）双核共振</small>
          </div>
          <div className="fp36-picks-grid" role="group" aria-label="下期保留的 36 个号码">
            {currentPicks.map(num => (
              <span key={num} className={`fp36-ball ${colorClass(ballColorMap.get(num))}`}>
                {pad2(num)}
              </span>
            ))}
          </div>

          <div className="fp36-block-label">
            <span>精准排除号码（13 码 · 杀意由强到弱）</span>
            <small>
              攻：锚=7洁锚 · 五7=五不中 · 镜=冷镜像 · 金尾=断3尾 · 特热=15期特≥2 · S34=前3/4期特 · 冷区=66~95期 · 肖/波/头 ｜ 防：绿标盾=-0.5票
            </small>
          </div>
          <div className="fp36-excluded-grid" role="group" aria-label="下期排除的 13 个号码">
            {currentExcluded.map(num => {
              const tags = currentExcludedTags[num] ?? [];
              return (
                <div key={num} className="fp36-excl-chip">
                  <strong>{pad2(num)}</strong>
                  <div className="fp36-tag-row">
                    {tags.length > 0 ? (
                      tags.map(tag => (
                        <span key={tag} className={`fp36-tag is-${tag}`}>
                          {TAG_LABEL[tag]}
                        </span>
                      ))
                    ) : (
                      <span className="fp36-tag is-tail">尾</span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        <aside className="cpo-hero-aside" aria-label="36 码核心回测指标">
          <h3>核心历史指标（36 码）</h3>
          <dl className="cpo-aside-grid">
            <div className="is-accent">
              <dt>{data.focusYear} 融合段（151期起）</dt>
              <dd>{pct(focusFull.hitRate, focusFull.count)}</dd>
              <small>
                {focusFull.hits}/{focusFull.count} · 超随机 {signedPct(focusFull.edge, focusFull.count)}
              </small>
            </div>
            <div>
              <dt>样本外 (276期起) / 近20期</dt>
              <dd>{pct(oos.hitRate, oos.count)}</dd>
              <small>
                276期起 {oos.hits}/{oos.count} · 近20期 {pct(recent20?.hitRate ?? 0, recent20?.count ?? 0)}
              </small>
            </div>
            <div>
              <dt>当前 / 最长连错 ({data.focusYear})</dt>
              <dd>
                {streakText(yearStreak.currentMiss)} / {streakText(yearStreak.allLongestMiss)}
              </dd>
              <small>
                151期起最长连错 {streakText(focusStreak.allLongestMiss)} · 当前连对 {streakText(yearStreak.currentHit)}
              </small>
            </div>
            <div>
              <dt>跨年三年胜率 (2024–{data.focusYear})</dt>
              <dd>{pct(threeYear.hitRate, threeYear.count)}</dd>
              <small>
                {threeYear.hits}/{threeYear.count} · 48.5倍ROI {signedPct(threeYear.roi485, threeYear.count)}
              </small>
            </div>
          </dl>
        </aside>
      </section>

      {/* 1.5 方案 A 最终结果 + 实盘买法与仓位提醒 */}
      <section className="pso-panel fp36-final-panel" aria-labelledby="fp36-final-heading">
        <div className="fp36-final-head">
          <div>
            <span className="pso-eyebrow">
              第 {periodText(data.target)} 期 · 方案 A 最终结果 ·{' '}
              {mode === 'full5' ? '二次滤 4 核心锚点 + 半头 + 冷镜像' : '二次滤半头 + 冷镜像'}
            </span>
            <h2 id="fp36-final-heading">
              最终结果与实盘买法（方案 A · 共 {currentPureFinal.length} 码）
            </h2>
            <p className="pso-muted">
              {mode === 'full5'
                ? '从 V4 双核 36 码里去掉与「4 核心锚点 / 半头 / 冷镜像」重复的号码后，再把剩下的号拆成「核心号（买满）」和「保护号（少买一点刚好保本）」。'
                : 'V4 纯 0 公式双核从 36 码里去掉与「半头 / 冷镜像」重复的号码后，再拆成「核心号（买满）」和「保护号（刚好保本）」。'}
            </p>
          </div>
          <button
            type="button"
            className="fp36-copy-btn"
            onClick={() => void handleCopy(currentPureFinal, 'pureFinal')}
          >
            {copiedType === 'pureFinal'
              ? `已复制全部 ${currentPureFinal.length} 码 ✓`
              : `一键复制全部 ${currentPureFinal.length} 码`}
          </button>
        </div>

        {/* 赔率与单码基准金额快捷栏 */}
        <div className="fp36-exec-toolbar">
          <div className="fp36-exec-control">
            <span>赔率：</span>
            <div className="fp36-mini-pills" role="group" aria-label="方案 A 赔率选择">
              {ODDS_OPTIONS.map(val => (
                <button
                  key={val}
                  type="button"
                  className={odds === val ? 'is-active' : undefined}
                  onClick={() => setOdds(val)}
                >
                  {val} 倍
                </button>
              ))}
            </div>
          </div>
          <div className="fp36-exec-control">
            <span>平时每码基准：</span>
            <div className="fp36-mini-pills" role="group" aria-label="平时每码基准金额">
              {STAKE_PRESETS.map(val => (
                <button
                  key={val}
                  type="button"
                  className={safeBaseStake === val && stakeInput === String(val) ? 'is-active' : undefined}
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
                aria-label="自定义平时每码基准金额"
                value={stakeInput}
                onChange={e => setStakeInput(e.target.value)}
                onBlur={() => {
                  const v = Number(stakeInput);
                  if (!Number.isFinite(v) || v <= 0) setStakeInput('100');
                }}
              />
              <span>元/码</span>
            </label>
          </div>
        </div>

        {/* 3 张大白话实盘状态卡：近20期仓位红绿灯 + 顺逆风天气 + 本期怎么分钱 */}
        <div className="fp36-exec-grid" aria-label="本期仓位、天气与分钱建议">
          <article className={`fp36-exec-card ${inHalfBrake ? 'is-brake' : 'is-ok'}`}>
            <div className="fp36-exec-card-top">
              <span className="fp36-exec-step">① 仓位提醒（看近 20 期）</span>
              <span className={`fp36-exec-badge ${inHalfBrake ? 'is-warn' : 'is-good'}`}>
                {inHalfBrake ? '半仓 50%' : '全仓 100%'}
              </span>
            </div>
            <strong>{inHalfBrake ? '建议半仓刹车（买一半）' : '正常全仓买'}</strong>
            <p>
              {execGuide.recent20Count > 0 ? (
                <>
                  近 {execGuide.recent20Count} 期中 <b>{execGuide.recent20Hits}</b> 期（按 {odds} 倍
                  {recent20PnlAtOdds >= 0 ? '净赚 ' : '净亏 '}
                  <b>
                    {recent20PnlAtOdds >= 0 ? '+' : ''}
                    {recent20PnlAtOdds.toFixed(1)}
                  </b>{' '}
                  份）。
                  {inHalfBrake
                    ? '近期偏冷，下方每码金额已自动减半，等近 20 期翻赚再恢复正常。'
                    : '手气正常，按平时基准买就行。'}
                </>
              ) : (
                '历史样本不足 20 期，默认按正常全仓参考。'
              )}
            </p>
            {execGuide.isOverheated && !inHalfBrake ? (
              <small className="fp36-exec-note is-warm">
                提醒：近 20 期胜率偏热（{execGuide.recent20Hits}/{execGuide.recent20Count}），稳住基准，千万别加倍重仓。
              </small>
            ) : null}
          </article>

          <article className={`fp36-exec-card is-weather-${execGuide.weather}`}>
            <div className="fp36-exec-card-top">
              <span className="fp36-exec-step">② 顺逆风（看杀码齐不齐心）</span>
              <span className={`fp36-exec-badge ${weatherMeta.badgeClass}`}>{weatherMeta.label}</span>
            </div>
            <strong>
              {execGuide.weather === 'tailwind'
                ? '多路意见集中 · 顺风局'
                : execGuide.weather === 'scattered'
                  ? '各杀各的 · 分散局'
                  : '杀码重合度正常'}
            </strong>
            <p>
              {execGuide.weather === 'tailwind' ? (
                <>
                  有多达 <b>{execGuide.multiKillCount}</b> 个号被两路以上同时杀到
                  {execGuide.isStrongHeadGap ? '，且触发半头强断档' : ''}，历史表现最稳，可放心按计划买。
                </>
              ) : execGuide.weather === 'scattered' ? (
                <>
                  只有 <b>{execGuide.multiKillCount}</b> 个号有重合杀码，各路分歧较大，历史容易翻车，建议少买一点、别上头。
                </>
              ) : (
                <>
                  有 <b>{execGuide.multiKillCount}</b> 个号被两路以上共杀，按正常节奏买就行。
                </>
              )}
            </p>
          </article>

          <article className="fp36-exec-card is-stake">
            <div className="fp36-exec-card-top">
              <span className="fp36-exec-step">③ 本期怎么买钱（自动算好）</span>
              <span className="fp36-exec-badge is-neutral">
                {currentProtectionPicks.length > 0
                  ? `保护比例 ${(stakePlan.protectionRatio * 100).toFixed(1)}%`
                  : '全为核心号'}
              </span>
            </div>
            <strong>
              {currentProtectionPicks.length > 0 ? (
                <>
                  核心 {fmtYuan(effectiveCoreUnit)} 元/码 · 保护 {fmtYuan(stakePlan.protectionUnitStake)} 元/码
                </>
              ) : (
                <>全部 {fmtYuan(effectiveCoreUnit)} 元/码</>
              )}
            </strong>
            <p>
              共投入 <b>{fmtYuan(stakePlan.totalStake)} 元</b>
              {currentProtectionPicks.length > 0 ? (
                <>
                  （比全平均买省 <b>{fmtYuan(stakePlan.savedStake)} 元</b>）
                </>
              ) : null}
              {inHalfBrake ? ' · 已按半仓自动减半' : ''}
            </p>
            <small className="fp36-exec-note">
              {currentProtectionPicks.length > 0 ? (
                <>
                  中核心赚 <b>+{fmtYuan(stakePlan.netIfCoreHit)} 元</b> · 中保护约<b>平本不亏</b> · 没中少亏{' '}
                  <b>{fmtYuan(stakePlan.savedStake)} 元</b>
                </>
              ) : (
                <>
                  本期无保护号，命中净赚 <b>+{fmtYuan(stakePlan.netIfCoreHit)} 元</b>
                </>
              )}
            </small>
          </article>
        </div>

        <div className="fp36-filtered-row">
          <span>
            从 36 码中二次过滤掉与{mode === 'full5' ? '「锚点 / 半头 / 冷镜像」' : '「半头 / 冷镜像」'}重复的{' '}
            <b>{currentFilteredDups.length} 码</b>：
          </span>
          {currentFilteredDups.length > 0 ? (
            currentFilteredDups.map(num => {
              const tags = currentFilteredTags[num] ?? [];
              return (
                <span key={num} className="fp36-dup-pill">
                  {pad2(num)}
                  <small>({tags.map(t => TAG_LABEL[t]).join('+') || '滤'})</small>
                </span>
              );
            })
          ) : (
            <span className="pso-muted">
              本期 36 码与{mode === 'full5' ? '锚点 / 半头 / 冷镜像' : '半头 / 冷镜像'}零重叠，最终保留全部 36 码。
            </span>
          )}
        </div>

        {/* 核心号分组 */}
        <div className="fp36-tier-box is-core">
          <div className="fp36-tier-head">
            <div>
              <strong>核心号（{currentCorePicks.length} 码 · 净杀票 ≤ 0 最稳）</strong>
              <small>
                建议每码买 <b>{fmtYuan(effectiveCoreUnit)} 元</b>（共{' '}
                {fmtYuan(currentCorePicks.length * effectiveCoreUnit)} 元 · 含保码盾免疫号）
              </small>
            </div>
            <button
              type="button"
              className="fp36-copy-btn fp36-copy-sm"
              onClick={() => void handleCopy(currentCorePicks, 'corePicks')}
            >
              {copiedType === 'corePicks'
                ? `已复制核心 ${currentCorePicks.length} 码 ✓`
                : `复制核心 ${currentCorePicks.length} 码`}
            </button>
          </div>
          <div className="fp36-picks-grid" role="group" aria-label={`核心 ${currentCorePicks.length} 个号码`}>
            {currentCorePicks.map(num => (
              <span key={num} className={`fp36-ball ${colorClass(ballColorMap.get(num))}`}>
                {pad2(num)}
              </span>
            ))}
          </div>
        </div>

        {/* 保护号分组 */}
        <div className="fp36-tier-box is-prot">
          <div className="fp36-tier-head">
            <div>
              <strong>保护号（{currentProtectionPicks.length} 码 · 净杀票 &gt; 0 兜底防连错）</strong>
              <small>
                {currentProtectionPicks.length > 0 ? (
                  <>
                    建议每码买 <b>{fmtYuan(stakePlan.protectionUnitStake)} 元</b>（保本比例{' '}
                    {(stakePlan.protectionRatio * 100).toFixed(1)}%，中了刚好不亏，共{' '}
                    {fmtYuan(currentProtectionPicks.length * stakePlan.protectionUnitStake)} 元）
                  </>
                ) : (
                  '本期没有轻票保护号，上方核心号直接均注即可。'
                )}
              </small>
            </div>
            {currentProtectionPicks.length > 0 ? (
              <button
                type="button"
                className="fp36-copy-btn fp36-copy-sm is-amber"
                onClick={() => void handleCopy(currentProtectionPicks, 'protectionPicks')}
              >
                {copiedType === 'protectionPicks'
                  ? `已复制保护 ${currentProtectionPicks.length} 码 ✓`
                  : `复制保护 ${currentProtectionPicks.length} 码`}
              </button>
            ) : null}
          </div>
          {currentProtectionPicks.length > 0 ? (
            <div
              className="fp36-prot-grid"
              role="group"
              aria-label={`保护 ${currentProtectionPicks.length} 个号码`}
            >
              {currentProtectionPicks.map(num => {
                const tags = currentProtectionTags[num] ?? [];
                return (
                  <div key={num} className="fp36-prot-chip">
                    <span className={`fp36-ball ${colorClass(ballColorMap.get(num))}`}>{pad2(num)}</span>
                    <div className="fp36-tag-row">
                      {tags.map(tag => (
                        <span key={tag} className={`fp36-tag is-${tag}`}>
                          {TAG_LABEL[tag]}
                        </span>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          ) : null}
        </div>

        <div className="fp36-final-kpis" aria-label="过滤重复后最终结果历史回测指标">
          <div className="fp36-final-kpi">
            <span>{data.focusYear} 融合段 (151期起)</span>
            <strong>{pct(pureStats.focusFull.hitRate, pureStats.focusFull.count)}</strong>
            <small>
              {pureStats.focusFull.hits}/{pureStats.focusFull.count} · 均 {pureStats.focusFull.avgPickCount.toFixed(1)} 码 · 超随机{' '}
              {signedPct(pureStats.focusFull.edge, pureStats.focusFull.count)}
            </small>
            <small>
              最长连错 {streakText(pureStats.focusFull.longestMiss)} · 48.5倍ROI{' '}
              {signedPct(pureStats.focusFull.roi485, pureStats.focusFull.count)}
            </small>
          </div>
          <div className="fp36-final-kpi">
            <span>{data.focusYear} 样本外 (276期起)</span>
            <strong>{pct(pureStats.oos.hitRate, pureStats.oos.count)}</strong>
            <small>
              {pureStats.oos.hits}/{pureStats.oos.count} · 均 {pureStats.oos.avgPickCount.toFixed(1)} 码 · 超随机{' '}
              {signedPct(pureStats.oos.edge, pureStats.oos.count)}
            </small>
            <small>
              最长连错 {streakText(pureStats.oos.longestMiss)} · 48.5倍ROI{' '}
              {signedPct(pureStats.oos.roi485, pureStats.oos.count)}
            </small>
          </div>
          <div className="fp36-final-kpi">
            <span>近 50 期 / 近 20 期</span>
            <strong>{pct(pureStats.recent50.hitRate, pureStats.recent50.count)}</strong>
            <small>
              近50期 {pureStats.recent50.hits}/{pureStats.recent50.count} · 近20期{' '}
              {pct(pureStats.recent20.hitRate, pureStats.recent20.count)} ({pureStats.recent20.hits}/
              {pureStats.recent20.count})
            </small>
            <small>
              近50期最长连错 {streakText(pureStats.recent50.longestMiss)}
            </small>
          </div>
          <div className="fp36-final-kpi">
            <span>跨年三年 (2024–{data.focusYear})</span>
            <strong>{pct(pureStats.threeYear.hitRate, pureStats.threeYear.count)}</strong>
            <small>
              {pureStats.threeYear.hits}/{pureStats.threeYear.count} · 均 {pureStats.threeYear.avgPickCount.toFixed(1)} 码 · 超随机{' '}
              {signedPct(pureStats.threeYear.edge, pureStats.threeYear.count)}
            </small>
            <small>
              47倍ROI {signedPct(pureStats.threeYear.roi47, pureStats.threeYear.count)} · 48.5倍ROI{' '}
              {signedPct(pureStats.threeYear.roi485, pureStats.threeYear.count)}
            </small>
          </div>
        </div>
      </section>

      {/* 2. 真前瞻实战留档战绩（后端不可变落盘） */}
      <section className="pso-panel fp36-ledger-panel" aria-labelledby="fp36-ledger-heading">
        <div className="fp36-ledger-head">
          <div>
            <span className="pso-eyebrow">STRICT FORWARD-ONLY LIVE LEDGER</span>
            <h2 id="fp36-ledger-heading">
              {ledger?.start ? `${periodText(ledger.start)} 期起真前瞻实战战绩` : '真前瞻实战留档 · 等待首期开奖结算'}
            </h2>
            <p className="pso-muted">
              {ledger?.message ??
                '每期开奖入库前自动在服务端原子落盘 36 码预测快照，开奖后严格按首次入库结果结算，绝不事后补录。'}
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
            留档接口提示：{ledgerError}（不影响上方本地实时计算与历史回测）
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
                <span>{mode === 'full5' ? 'V4 攻防双核' : 'V4 0 公式'}实战胜率</span>
                <strong>{liveMode.count > 0 ? pct(liveMode.hitRate) : '待结算'}</strong>
                <small>
                  {liveMode.count > 0
                    ? `命中 ${liveMode.hitCount}/${liveMode.count} · 较随机 ${signedPct(liveMode.hitRate - data.randomBaseline)}`
                    : `已有 ${liveMode.pendingCount} 期留档等待开奖`}
                </small>
              </div>
              <div className="fp36-ledger-kpi">
                <span>方案 A 最终结果实战</span>
                <strong>
                  {liveMode.pureCount && liveMode.pureCount > 0
                    ? pct(liveMode.pureHitRate ?? 0)
                    : liveOther && liveOther.count > 0
                      ? pct(liveOther.hitRate)
                      : '待结算'}
                </strong>
                <small>
                  {liveMode.pureCount && liveMode.pureCount > 0
                    ? `命中 ${liveMode.pureHitCount}/${liveMode.pureCount} · 均 ${(liveMode.pureAvgPickCount ?? 0).toFixed(1)} 码`
                    : `${otherMode === 'full5' ? 'V4 攻防双核' : 'V4 0 公式'}对照 · 待开奖 ${liveOther?.pendingCount ?? 0} 期`}
                </small>
              </div>
              <div className="fp36-ledger-kpi">
                <span>实战当前 / 最长连错</span>
                <strong>
                  {streakText(liveMode.currentMissStreak)} / {streakText(liveMode.longestMissStreak)}
                </strong>
                <small>
                  当前连对 {streakText(liveMode.currentHitStreak)} · 最长连对 {streakText(liveMode.longestHitStreak)}
                </small>
              </div>
              <div className="fp36-ledger-kpi">
                <span>实战折算 ROI（{odds} 倍）</span>
                <strong>{liveRoi ? signedPct(liveRoi.roi) : '—'}</strong>
                <small>
                  {liveRoi
                    ? `累计净盈亏 ${liveRoi.netUnits >= 0 ? '+' : ''}${liveRoi.netUnits.toFixed(1)} 份（每码1份）`
                    : `盈亏平衡需 ${pct(breakEvenRate)}`}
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
                        <th>当期排除 13 码</th>
                        <th>信号摘要</th>
                        <th>开奖特码</th>
                        <th>V4 双核 (36码)</th>
                        <th>方案 A 最终</th>
                        <th>V4 0 公式</th>
                      </tr>
                    </thead>
                    <tbody>
                      {liveMode.rows.map((row, idx) => {
                        const full5Row = ledger?.modes.full5.rows[idx];
                        const stat4Row = ledger?.modes.stat4.rows[idx];
                        return (
                          <tr key={periodText(row.target)} className={row.hit === false ? 'pso-failure' : ''}>
                            <td>{periodText(row.target)}</td>
                            <td>{new Date(row.savedAt).toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai'})}</td>
                            <td>
                              <div className="fp36-excl-inline">
                                {row.excluded.map(n => (
                                  <span key={n} className={row.special === n ? 'is-killed-special' : undefined}>
                                    {pad2(n)}
                                  </span>
                                ))}
                              </div>
                            </td>
                            <td className="pso-muted">
                              {row.signalSummary
                                ? `${row.signalSummary.zodiacs.join('/')}肖 · ${row.signalSummary.waveLabel} · ${row.signalSummary.headLabel}`
                                : '—'}
                            </td>
                            <td>
                              {row.special !== null ? <b>{pad2(row.special)}</b> : <span className="azo-pending">待开奖</span>}
                              {row.revised ? <small className="cpo-switch-tag">数据修订</small> : null}
                            </td>
                            <td>
                              {full5Row?.hit === null || full5Row === undefined ? (
                                <span className="azo-pending">待开奖</span>
                              ) : (
                                <span className={full5Row.hit ? 'pso-ok' : 'pso-bad'}>
                                  {full5Row.hit ? '命中' : '未中'}
                                </span>
                              )}
                            </td>
                            <td>
                              {row.pureHit === null || row.pureHit === undefined ? (
                                <span className="azo-pending">
                                  {row.pureFinalPicks ? `${row.pureFinalPicks.length}码·待开` : '—'}
                                </span>
                              ) : (
                                <span className={row.pureHit ? 'pso-ok' : 'pso-bad'}>
                                  {row.pureHit ? '命中' : '未中'}
                                  {row.pureFinalPicks ? `(${row.pureFinalPicks.length}码)` : ''}
                                </span>
                              )}
                            </td>
                            <td>
                              {stat4Row?.hit === null || stat4Row === undefined ? (
                                <span className="azo-pending">待开奖</span>
                              ) : (
                                <span className={stat4Row.hit ? 'pso-ok' : 'pso-bad'}>
                                  {stat4Row.hit ? '命中' : '未中'}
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

      {/* 3. 本期 V4 攻防源头明细 + 四重保码盾 + 因果动态权重 + 7 洁锚健康度 */}
      <section className="pso-panel">
        <h2>第 {periodText(data.target)} 期 · V4 攻防源头、四重盾与因果动态权重</h2>
        <p className="pso-muted">
          所有攻防信号与 EWMA 层权重严格只读 {periodText(data.latest)} 期及之前数据（共去重攻杀候选 <b>{currentAllKills.length}</b> 码），按 72/28 双核共振。近 {data.anchorHealth.window} 期 7 洁锚合并特码不中率：
          <b>{pct(data.anchorHealth.combinedSpecialMissRate, data.anchorHealth.combinedCount)}</b>（
          {data.anchorHealth.combinedSpecialMissCount}/{data.anchorHealth.combinedCount}）。
        </p>

        <div className="fp36-ewma-strip" aria-label="各攻杀层当前因果动态权重">
          <span className="fp36-ewma-title">当前 EWMA 动态票重：</span>
          {data.layerWeights.map(item => (
            <span
              key={item.key}
              className={`fp36-ewma-pill ${mode === 'stat4' && (item.key === 'anchor' || item.key === 'fnh7') ? 'is-dim' : ''}`}
            >
              {item.label} <b>{item.dynamicWeight.toFixed(2)}</b>
            </span>
          ))}
        </div>

        <div className="fp36-signals-grid">
          <article className={`fp36-signal-card ${mode === 'stat4' ? 'is-muted' : ''}`}>
            <div className="fp36-signal-head">
              <h3>① 7 码干净锚点 (+1票/条)</h3>
              <span className="fp36-tag is-anchor">{mode === 'full5' ? '已启用' : '0公式未用'}</span>
            </div>
            <div className="fp36-signal-value">{current.signals.anchorNumbers.map(pad2).join(' · ')}</div>
            <div className="fp36-health-list">
              {data.anchorHealth.items.map(item => {
                const detail = current.signals.anchors.find(a => a.key === item.key);
                return (
                  <div key={item.key} className="fp36-health-item">
                    <span>
                      <i className={`fp36-health-dot is-${item.status}`} aria-hidden="true" />
                      {item.label} <b>{detail ? pad2(detail.number) : '—'}</b>
                    </span>
                    <span>
                      特{item.specialMissCount}/{item.count}
                    </span>
                  </div>
                );
              })}
            </div>
          </article>

          <article className={`fp36-signal-card ${mode === 'stat4' ? 'is-muted' : ''}`}>
            <div className="fp36-signal-head">
              <h3>② 五不中 v2 · 7 码 (+1票)</h3>
              <span className="fp36-tag is-fnh7">{mode === 'full5' ? '跨策略协同' : '0公式未用'}</span>
            </div>
            <div className="fp36-signal-value">
              {current.signals.fnh7Numbers.length > 0
                ? current.signals.fnh7Numbers.map(pad2).join(' · ')
                : '热身中'}
            </div>
            <div className="fp36-signal-nums">
              <div>来源：五不中三向量融合顺延前 7 码（单码杀特效率全库最高档）</div>
              <div>
                <Link to={{pathname: '/kill/five-no-hit', search: location.search}}>
                  查看五不中 v2 详细拆解 →
                </Link>
              </div>
            </div>
          </article>

          <article className="fp36-signal-card">
            <div className="fp36-signal-head">
              <h3>③ 特码专属杀项 & 冷镜 / 金尾</h3>
              <span className="fp36-tag is-specHot15">双模式共用</span>
            </div>
            <div className="fp36-signal-value">
              镜 {current.signals.mirrorTop2.map(pad2).join('·') || '—'} ｜ S34{' '}
              {current.signals.specGap34Numbers.map(pad2).join('·') || '—'}
            </div>
            <div className="fp36-signal-nums">
              <div>
                15期特码热球 (+1)：
                <b>
                  {current.signals.specHot15Numbers.length > 0
                    ? current.signals.specHot15Numbers.map(pad2).join(' ')
                    : '本期无'}
                </b>
              </div>
              <div>
                断3期金尾 (+1)：
                <b>
                  {current.signals.goldTails.length > 0
                    ? current.signals.goldTails.map(tl => `${tl}尾`).join('、')
                    : '本期无'}
                </b>
                {current.signals.goldTailNumbers.length > 0
                  ? `（${current.signals.goldTailNumbers.map(pad2).join(' ')}）`
                  : ''}
              </div>
              <div>
                66~95期冷区 (+0.5 · {current.signals.specCold66Numbers.length}码)：
                {current.signals.specCold66Numbers.map(pad2).join(' ') || '无'}
              </div>
            </div>
          </article>

          <article className="fp36-signal-card is-shield-card">
            <div className="fp36-signal-head">
              <h3>④ 四重保码免疫盾 (-0.5票/项)</h3>
              <span className="fp36-tag is-shieldTail2">反弹 + 顺势双防</span>
            </div>
            <div className="fp36-signal-value">
              {[
                current.signals.shieldTail2Tails.length > 0
                  ? current.signals.shieldTail2Tails.map(tl => `${tl}尾`).join('·')
                  : '无2尾',
                current.signals.shieldBand7Bands.length > 0
                  ? current.signals.shieldBand7Bands.map(b => `${b + 1}段`).join('·')
                  : '无断七段',
                current.signals.shieldBig4Side
                  ? `连4${current.signals.shieldBig4Side === 'big' ? '大' : '小'}`
                  : null,
                current.signals.shieldHead2Head !== null
                  ? `连2·${current.signals.shieldHead2Head}头`
                  : null,
              ]
                .filter(Boolean)
                .join(' ｜ ')}
            </div>
            <div className="fp36-signal-nums">
              <div>
                断2期尾反弹盾（{current.signals.shieldTail2Numbers.length}码）：
                {current.signals.shieldTail2Numbers.map(pad2).join(' ') || '本期无'}
              </div>
              <div>
                七段断3+期反弹盾（
                {current.signals.shieldBand7Bands.map(b => BAND7_LABELS[b]).join('、') || '本期无'}）：
                {current.signals.shieldBand7Numbers.map(pad2).join(' ') || '本期无'}
              </div>
              <div>
                双顺势盾：连4同大小{' '}
                <b>
                  {current.signals.shieldBig4Side === 'big'
                    ? '大码(25-49)'
                    : current.signals.shieldBig4Side === 'small'
                      ? '小码(01-24)'
                      : '未触发'}
                </b>{' '}
                · 连2同大头{' '}
                <b>
                  {current.signals.shieldHead2Head !== null
                    ? `${current.signals.shieldHead2Head}头(${current.signals.shieldHead2Numbers.map(pad2).join(' ')})`
                    : '未触发'}
                </b>
              </div>
            </div>
          </article>

          <article className="fp36-signal-card">
            <div className="fp36-signal-head">
              <h3>⑤ 3 肖高亮 (+1票) & 12 肖向量</h3>
              <span className="fp36-tag is-zodiac">去重 {current.signals.zodiacs.length} 肖</span>
            </div>
            <div className="fp36-signal-value">{current.signals.zodiacs.join(' · ') || '—'}</div>
            <div className="fp36-signal-nums">
              <div>
                A6 位2(中)：<b>{current.signals.zodiacSources.a6Mid ?? '—'}</b> · A3 位2(中)：
                <b>{current.signals.zodiacSources.a3Mid ?? '—'}</b> · 自适应 位3：
                <b>{current.signals.zodiacSources.adaptivePos3 ?? '—'}</b>
              </div>
              <div>覆盖（{current.signals.zodiacNumbers.length}码）：{current.signals.zodiacNumbers.map(pad2).join(' ')}</div>
            </div>
          </article>

          <article className="fp36-signal-card">
            <div className="fp36-signal-head">
              <h3>⑥ C6 半波 & H1 半头 (+1票)</h3>
              <span className="fp36-tag is-head">{HEAD_TRIGGER_TEXT[current.signals.headTriggerMode] ?? ''}</span>
            </div>
            <div className="fp36-signal-value">
              {current.signals.waveLabel} ｜ {current.signals.headLabel}
            </div>
            <div className="fp36-signal-nums">
              <div>
                C6 半波（{current.signals.waveNumbers.length}码 · 不开概率 {pct(current.signals.waveExcludeProb)}）：
                {current.signals.waveNumbers.map(pad2).join(' ')}
              </div>
              <div>
                H1 半头（{current.signals.headNumbers.length}码）：{current.signals.headNumbers.map(pad2).join(' ')}
              </div>
            </div>
          </article>
        </div>

        {current.ballDetails ? (
          <details className="fp36-details-49">
            <summary>查看本期 01～49 全部号码 V4 双核排位与动态攻防票明细</summary>
            <div className="pso-table-wrap" tabIndex={0} style={{marginTop: 10}}>
              <table>
                <thead>
                  <tr>
                    <th>双核排名</th>
                    <th>号码</th>
                    <th>波色 / 生肖</th>
                    <th>双核分</th>
                    <th>动态净票</th>
                    <th>命中攻防标签</th>
                    <th>36 码结论</th>
                  </tr>
                </thead>
                <tbody>
                  {[...current.ballDetails]
                    .sort((a, b) => (mode === 'full5' ? a.full5Rank - b.full5Rank : a.stat4Rank - b.stat4Rank))
                    .map(ball => {
                      const kept = mode === 'full5' ? ball.keptFull5 : ball.keptStat4;
                      const votes = mode === 'full5' ? ball.full5Votes : ball.stat4Votes;
                      const score = mode === 'full5' ? ball.full5Score : ball.stat4Score;
                      const rank = mode === 'full5' ? ball.full5Rank : ball.stat4Rank;
                      const activeTags =
                        mode === 'full5'
                          ? ball.tags
                          : ball.tags.filter(t => t !== 'anchor' && t !== 'fnh7');
                      const voteStr = votes.toFixed(2);
                      return (
                        <tr key={ball.number} className={!kept ? 'fp36-row-excluded' : undefined}>
                          <td>#{rank}</td>
                          <td>
                            <b>{pad2(ball.number)}</b>
                          </td>
                          <td>
                            {ball.color} · {ball.zodiac ? `${ball.zodiac}肖` : '—'}
                          </td>
                          <td>{score >= 0 ? `+${score.toFixed(2)}` : score.toFixed(2)}</td>
                          <td>{votes > 0 ? `+${voteStr}` : voteStr} 票</td>
                          <td>
                            <div className="fp36-tag-row" style={{justifyContent: 'flex-start'}}>
                              {activeTags.length > 0
                                ? activeTags.map(tag => (
                                    <span key={tag} className={`fp36-tag is-${tag}`}>
                                      {TAG_LABEL[tag]}
                                    </span>
                                  ))
                                : '无'}
                            </div>
                          </td>
                          <td>
                            <span className={kept ? 'pso-ok' : 'pso-bad'}>{kept ? '保留' : '排除'}</span>
                          </td>
                        </tr>
                      );
                    })}
                </tbody>
              </table>
            </div>
          </details>
        ) : null}
      </section>

      {/* 4. 多周期 & 跨年样本外对照双表 */}
      <section className="pso-panel">
        <h2>多周期与跨年样本外验证（36 码 · 随机基准 {pct(data.randomBaseline)}）</h2>
        <p className="pso-muted">
          2026-151 期起四路信号（含自适应生肖位3）完整齐备；2026-276 期起为向量模型研究截止后的真实样本外区间。
        </p>
        <div className="cpo-compare-tables">
          <div className="cpo-table-box">
            <h3>{data.focusYear} 年分阶段回测</h3>
            <div className="pso-table-wrap" tabIndex={0}>
              <table>
                <thead>
                  <tr>
                    <th>统计区间</th>
                    <th>{mode === 'full5' ? 'V4 攻防双核' : 'V4 0 公式'}</th>
                    <th>单用 15 期中频</th>
                    <th>较随机超额</th>
                    <th>最长连错</th>
                  </tr>
                </thead>
                <tbody>
                  {data.windowRows.map(row => {
                    const cur = row[mode];
                    const longestMiss = mode === 'full5' ? row.full5LongestMiss : row.stat4LongestMiss;
                    return (
                      <tr key={row.key} className={row.key === 'full151' ? 'is-emphasis-row' : ''}>
                        <td>
                          <b>{row.label}</b>
                        </td>
                        <td>
                          <strong className="cpo-hi-rate">{pct(cur.hitRate, cur.count)}</strong>{' '}
                          <span className="cpo-sub-cnt">
                            ({cur.hits}/{cur.count})
                          </span>
                        </td>
                        <td>
                          {pct(row.mid15.hitRate, row.mid15.count)}{' '}
                          <span className="cpo-sub-cnt">
                            ({row.mid15.hits}/{row.mid15.count})
                          </span>
                        </td>
                        <td>{signedPct(cur.edge, cur.count)}</td>
                        <td>{streakText(longestMiss)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          <div className="cpo-table-box">
            <h3>分年度跨年验证（2023–{data.focusYear}）</h3>
            <div className="pso-table-wrap" tabIndex={0}>
              <table>
                <thead>
                  <tr>
                    <th>年份</th>
                    <th>V4 攻防双核 (36码)</th>
                    <th>V4 0 公式双核</th>
                    <th>单用 15 期中频</th>
                    <th>最长连错 (双核/0公式)</th>
                  </tr>
                </thead>
                <tbody>
                  {data.yearRows.map(row => (
                    <tr key={row.year} className={row.year === data.focusYear ? 'is-emphasis-row' : ''}>
                      <td>
                        <b>{row.year} 年</b>
                      </td>
                      <td>
                        <strong className="cpo-hi-rate">{pct(row.full5.hitRate, row.full5.count)}</strong>{' '}
                        <span className="cpo-sub-cnt">
                          ({row.full5.hits}/{row.full5.count})
                        </span>
                      </td>
                      <td>
                        {pct(row.stat4.hitRate, row.stat4.count)}{' '}
                        <span className="cpo-sub-cnt">
                          ({row.stat4.hits}/{row.stat4.count})
                        </span>
                      </td>
                      <td>{pct(row.mid15.hitRate, row.mid15.count)}</td>
                      <td>
                        {streakText(row.full5LongestMiss)} / {streakText(row.stat4LongestMiss)}
                      </td>
                    </tr>
                  ))}
                  <tr className="is-emphasis-row">
                    <td>
                      <b>2024–{data.focusYear} 合计</b>
                    </td>
                    <td>
                      <strong className="cpo-hi-rate">
                        {pct(data.threeYearSummary.full5.hitRate, data.threeYearSummary.full5.count)}
                      </strong>{' '}
                      <span className="cpo-sub-cnt">
                        ({data.threeYearSummary.full5.hits}/{data.threeYearSummary.full5.count})
                      </span>
                    </td>
                    <td>
                      {pct(data.threeYearSummary.stat4.hitRate, data.threeYearSummary.stat4.count)}{' '}
                      <span className="cpo-sub-cnt">
                        ({data.threeYearSummary.stat4.hits}/{data.threeYearSummary.stat4.count})
                      </span>
                    </td>
                    <td>{pct(data.threeYearSummary.mid15.hitRate, data.threeYearSummary.mid15.count)}</td>
                    <td>近50期 {pct(recent50?.hitRate ?? 0, recent50?.count ?? 0)}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>

      {/* 5. 赔率盈亏试算 + 历史连错记录 */}
      <section className="pso-panel fp36-odds-panel">
        <div>
          <h2>赔率盈亏平衡与均注试算（36 码）</h2>
          <p className="pso-muted">
            当前赔率 <b>{odds} 倍</b> 下，每期均注 36 码需达到 <b>{pct(breakEvenRate)}</b> 胜率方能打平；中一期净赚{' '}
            <b>+{(odds - data.pickCount).toFixed(1)}</b> 份，错一期亏 <b>-{data.pickCount}</b> 份。
          </p>
          <div className="fp36-odds-pills" role="group" aria-label="选择赔率">
            {ODDS_OPTIONS.map(val => (
              <button
                key={val}
                type="button"
                className={odds === val ? 'is-active' : undefined}
                onClick={() => setOdds(val)}
              >
                {val} 倍
              </button>
            ))}
          </div>
          <div className="fp36-roi-grid">
            <div className="fp36-roi-card">
              <span>{data.focusYear} 完整融合段 (151期起)</span>
              <strong className={focusRoi.roi >= 0 ? 'is-pos' : 'is-neg'}>
                {signedPct(focusRoi.roi, focusFull.count)}
              </strong>
              <small>
                模拟净盈亏 {focusRoi.netUnits >= 0 ? '+' : ''}
                {focusRoi.netUnits.toFixed(1)} 份 ({focusFull.count} 期)
              </small>
            </div>
            <div className="fp36-roi-card">
              <span>{data.focusYear} 研究后样本外 (276期起)</span>
              <strong className={oosRoi.roi >= 0 ? 'is-pos' : 'is-neg'}>
                {signedPct(oosRoi.roi, oos.count)}
              </strong>
              <small>
                模拟净盈亏 {oosRoi.netUnits >= 0 ? '+' : ''}
                {oosRoi.netUnits.toFixed(1)} 份 ({oos.count} 期)
              </small>
            </div>
            <div className="fp36-roi-card">
              <span>跨年三年汇总 (2024–{data.focusYear})</span>
              <strong className={threeYearRoi.roi >= 0 ? 'is-pos' : 'is-neg'}>
                {signedPct(threeYearRoi.roi, threeYear.count)}
              </strong>
              <small>
                模拟净盈亏 {threeYearRoi.netUnits >= 0 ? '+' : ''}
                {threeYearRoi.netUnits.toFixed(1)} 份 ({threeYear.count} 期)
              </small>
            </div>
            <div className="fp36-roi-card">
              <span>真前瞻实战留档</span>
              <strong className={liveRoi && liveRoi.roi >= 0 ? 'is-pos' : liveRoi ? 'is-neg' : undefined}>
                {liveRoi ? signedPct(liveRoi.roi) : '待开奖'}
              </strong>
              <small>
                {liveRoi && liveMode
                  ? `净盈亏 ${liveRoi.netUnits >= 0 ? '+' : ''}${liveRoi.netUnits.toFixed(1)} 份 (${liveMode.count} 期)`
                  : '首个留档开奖后自动统计'}
              </small>
            </div>
          </div>
        </div>

        <div>
          <h2>{data.focusYear} 年连续未命中记录（≥ 2 期）</h2>
          <p className="pso-muted">
            {data.focusYear} 全年最长连错 <b>{streakText(yearStreak.allLongestMiss)}</b>，151 期起完整融合段最长连错{' '}
            <b>{streakText(focusStreak.allLongestMiss)}</b>，共出现 <b>{yearStreak.missRuns.length}</b> 段连错。
          </p>
          {yearStreak.missRuns.length > 0 ? (
            <ul className="fp36-miss-runs">
              {[...yearStreak.missRuns].reverse().map(run => (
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
          ) : (
            <p className="pso-muted" style={{marginTop: 12}}>
              暂未出现连续 2 期及以上未命中。
            </p>
          )}
        </div>
      </section>

      {/* 6. 逐期预测与回测明细表 */}
      <section className="pso-panel">
        <div className="pso-record-head">
          <div>
            <h2>逐期回测明细（36 码保留 / 13 码排除）</h2>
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
              <option value="focus151">{data.focusYear} 完整融合段 (151期起)</option>
              <option value="oos276">{data.focusYear} 样本外 (276期起)</option>
              <option value="year2026">{data.focusYear} 全年</option>
              <option value="failures">仅 {data.focusYear} 未命中期</option>
              <option value="all">全部跨年历史 (2023–{data.focusYear})</option>
            </select>
          </label>
        </div>

        <div className="pso-table-wrap" tabIndex={0} aria-label="多维融合 36 码逐期明细">
          <table>
            <thead>
              <tr>
                <th>期号</th>
                <th>实际特码</th>
                <th>7 洁锚 / 冷镜</th>
                <th>3 肖高亮</th>
                <th>半波 / 半头</th>
                <th>排除的 13 码（红标=误杀特码）</th>
                <th>{mode === 'full5' ? 'V4 36码' : '0公式 36码'}</th>
                <th>方案 A 最终</th>
                <th>对照</th>
              </tr>
            </thead>
            <tbody>
              {visibleRows.slice(0, limit).map(row => {
                const special = row.actual?.special ?? null;
                const excl = row.modes[mode].excluded;
                const pureCount = row.modes[mode].pureFinalPicks.length;
                const hit = row.hits[mode];
                const pureHit = mode === 'full5' ? row.hits.pureFull5 : row.hits.pureStat4;
                const otherHit = row.hits[otherMode];
                return (
                  <tr key={`${row.year}-${row.No}`} className={hit === false ? 'pso-failure' : ''}>
                    <td>{periodText(row)}</td>
                    <td>
                      {row.actual ? (
                        <>
                          <b>{pad2(row.actual.special)}</b> · {row.actual.specialColor}
                          {row.actual.specialZodiac ?? ''}
                        </>
                      ) : (
                        '待开奖'
                      )}
                    </td>
                    <td className="pso-muted">
                      {row.signals.anchorNumbers.map(pad2).join(' ')}
                      {row.signals.mirrorTop2.length > 0 ? (
                        <div>镜 {row.signals.mirrorTop2.map(pad2).join(' ')}</div>
                      ) : null}
                    </td>
                    <td>{row.signals.zodiacs.join('·') || '—'}</td>
                    <td>
                      {row.signals.waveLabel} / {row.signals.headLabel}
                    </td>
                    <td>
                      <div className="fp36-excl-inline">
                        {excl.map(n => (
                          <span key={n} className={special === n ? 'is-killed-special' : undefined}>
                            {pad2(n)}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td>
                      <span className={hit ? 'pso-ok' : 'pso-bad'}>{hit ? '命中' : '未中'}</span>
                    </td>
                    <td>
                      <span className={pureHit ? 'pso-ok' : 'pso-bad'}>
                        {pureHit ? '命中' : '未中'}({pureCount}码)
                      </span>
                    </td>
                    <td>
                      <span className={otherHit ? 'pso-ok' : 'pso-bad'}>{otherHit ? '命中' : '未中'}</span>
                    </td>
                  </tr>
                );
              })}
              {visibleRows.length === 0 ? (
                <tr>
                  <td colSpan={9}>当前筛选条件下暂无记录。</td>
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

export default function FusionPick36Page() {
  const location = useLocation();
  const [result, setResult] = useState<FusionPick36Result | null>(null);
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

    async function syncLedger(computed: FusionPick36Result | null) {
      try {
        const res =
          computed && computed.canRecordForward
            ? await fetch('/api/kill/fusion-pick36/ledger/observe', {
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
                    anchors: computed.current.signals.anchorNumbers,
                    fnh7: computed.current.signals.fnh7Numbers,
                    mirrorTop2: computed.current.signals.mirrorTop2,
                    goldTails: computed.current.signals.goldTails,
                    specHot15: computed.current.signals.specHot15Numbers,
                    specGap34: computed.current.signals.specGap34Numbers,
                    shieldTail2: computed.current.signals.shieldTail2Tails,
                    shieldBand7: computed.current.signals.shieldBand7Bands,
                    shieldBig4Side: computed.current.signals.shieldBig4Side,
                    shieldHead2Head: computed.current.signals.shieldHead2Head,
                    zodiacs: computed.current.signals.zodiacs,
                    waveLabel: computed.current.signals.waveLabel,
                    headLabel: computed.current.signals.headLabel,
                  },
                  modes: {
                    full5: {
                      picks: computed.current.modes.full5.picks,
                      excluded: computed.current.modes.full5.excluded,
                      pureFinalPicks: computed.current.modes.full5.pureFinalPicks,
                    },
                    stat4: {
                      picks: computed.current.modes.stat4.picks,
                      excluded: computed.current.modes.stat4.excluded,
                      pureFinalPicks: computed.current.modes.stat4.pureFinalPicks,
                    },
                  },
                }),
              })
            : await fetch('/api/kill/fusion-pick36/ledger', {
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
        worker.onmessage = (event: MessageEvent<{result?: FusionPick36Result; error?: string}>) => {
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
    <main className="pso-page fp36-page">
      <div className="pso-shell">
        <header className="pso-head">
          <div>
            <span className="pso-eyebrow">ROUTE 2 · V4 动态权重 + 四重盾双核 · 真前瞻留档</span>
            <h1>多维融合 36 码（V4 攻防双核）</h1>
            <p>
              72% 因果动态 EWMA 攻防净票（7 洁锚 + 五不中 7 码 + 冷镜像 + 断 3 金尾 + 15期特热/S34/66~95冷区 + 3肖/C6/H1，配断2期尾、七段断3+、连4同大小、连2同大头四重保码免疫盾）与 28% 连续多向量双核共振，每期精准排除 13 码、保留 36 码并自动落盘统计真前瞻战绩。
            </p>
          </div>
          <nav className="azo-history-actions" aria-label="页面操作">
            <Link to={{pathname: '/history', search: location.search}}>去同步开奖</Link>
            <button type="button" disabled={loading} onClick={() => setRefreshTick(v => v + 1)}>
              {loading ? '计算中…' : '刷新数据'}
            </button>
          </nav>
        </header>

        {loading && !result ? (
          <div className="pso-message" role="status">
            正在读取跨年开奖数据并后台运行 V4 动态权重双核回测…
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
