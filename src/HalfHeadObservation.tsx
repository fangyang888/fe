import {useEffect, useMemo, useRef, useState} from 'react';
import {Link, useLocation} from 'react-router-dom';
import {standardColorForNumber, type BallColor} from './lib/colorParityObservation';
import {
  buildHalfHeadObservation,
  HALF_HEAD_H1_CONFIG,
  HALF_HEAD_MODELS,
  HALF_HEAD_YEAR,
  type HalfHeadObservation,
  type HalfHeadTriggerMode,
} from './lib/halfHeadObservation';
import './PeakShapeObservation.css';
import './AdaptiveZodiacObservation.css';
import './ColorParityObservation.css';
import './HalfHeadObservation.css';

const pct = (value: number, count = 1) => (count > 0 ? `${(value * 100).toFixed(2)}%` : '—');
const pad2 = (n: number) => String(n).padStart(2, '0');
const pad3 = (n: number) => String(n).padStart(3, '0');
const streakText = (v: number | null) => (v === null ? '—' : `${v} 期`);
const signedInt = (n: number) => (n > 0 ? `+${n}` : `${n}`);

function ballColorClass(color: BallColor | null | undefined): string {
  if (color === '红') return 'is-red';
  if (color === '绿') return 'is-green';
  if (color === '蓝') return 'is-blue';
  return '';
}

function parityClass(parity: '单' | '双' | undefined): string {
  if (parity === '单') return 'is-odd';
  if (parity === '双') return 'is-even';
  return '';
}

function parityFromLabel(label: string | null | undefined): '单' | '双' | undefined {
  if (!label) return undefined;
  const last = label[label.length - 1];
  if (last === '单' || last === '双') return last;
  return undefined;
}

function triggerLabel(mode: HalfHeadTriggerMode): string {
  if (mode === 'strong-gap5') return '近5期强断档';
  if (mode === 'gap4') return '近4期全断档';
  return '近30期特热回退';
}

function triggerClass(mode: HalfHeadTriggerMode): string {
  if (mode === 'strong-gap5') return 'is-strong-gap';
  if (mode === 'gap4') return 'is-gap';
  return 'is-fallback';
}

function ResultBadge({value, settled, windowComplete}: {value: boolean | null; settled: boolean; windowComplete: boolean}) {
  if (!settled) return <span className="azo-pending">待开奖</span>;
  if (!windowComplete || value === null) return <span className="azo-pending">缺期未计</span>;
  return <span className={value ? 'pso-ok' : 'pso-bad'}>{value ? '排除成功' : '开出失败'}</span>;
}

function HalfHeadChip({label}: {label: string | null | undefined}) {
  if (!label) return <span className="azo-pending">—</span>;
  return <span className={`hho-table-chip ${parityClass(parityFromLabel(label))}`}>{label}</span>;
}

function TriggerPill({mode}: {mode: HalfHeadTriggerMode}) {
  return <span className={`hho-trigger-pill ${triggerClass(mode)}`}>{triggerLabel(mode)}</span>;
}

function DiffBadge({diff}: {diff: number}) {
  return (
    <span className={`cpo-diff-pill ${diff > 0 ? 'is-pos' : diff < 0 ? 'is-neg' : 'is-flat'}`}>
      {signedInt(diff)} 期
    </span>
  );
}

function ObservationBody({data}: {data: HalfHeadObservation}) {
  const [filter, setFilter] = useState<'all' | 'failures' | 'runnerUpFailures' | 'gapOnly' | 'switched'>('all');
  const [limit, setLimit] = useState(35);

  const current = data.current;
  const h1Forecast = current?.forecasts.h1 ?? null;
  const diag = data.diagnostics;
  const h1Total = data.totals.h1;
  const priorTotal = data.totals.prior;
  const h1All = data.allHistoryTotals.h1;
  const priorAll = data.allHistoryTotals.prior;
  const h1Streak = data.streaks.h1;
  const w50 = data.windows.find(w => w.window === 50)?.stats.h1;
  const w15 = data.windows.find(w => w.window === 15)?.stats.h1;

  const runnerUpTotal = data.runnerUpTotals;
  const runnerUpAll = data.runnerUpAllHistoryTotals;
  const runnerUpStreak = data.runnerUpStreaks;
  const runnerUpW50 = data.runnerUpWindows.find(w => w.window === 50)?.stats;
  const runnerUpW15 = data.runnerUpWindows.find(w => w.window === 15)?.stats;
  const bothTotal = data.bothExcludedTotals;

  const pickMeta = h1Forecast ? diag.classes.find(item => item.label === h1Forecast.pickLabel) ?? null : null;
  const runnerUpMeta = h1Forecast
    ? diag.classes.find(item => item.label === h1Forecast.runnerUpLabel) ?? null
    : null;
  const pickRankItem = h1Forecast?.ranked[0] ?? null;
  const runnerUpRankItem = h1Forecast?.ranked[1] ?? null;

  const visibleRows = useMemo(
    () =>
      [...data.rows].reverse().filter(row => {
        if (filter === 'failures') return row.results.h1 === false;
        if (filter === 'runnerUpFailures') return row.runnerUpResult === false;
        if (filter === 'gapOnly') {
          return row.forecasts.h1.triggerMode === 'gap4' || row.forecasts.h1.triggerMode === 'strong-gap5';
        }
        if (filter === 'switched') return !row.agreed;
        return true;
      }),
    [data.rows, filter],
  );

  if (!current || !h1Forecast || !pickMeta || !pickRankItem) {
    return (
      <div className="pso-message">
        至少需要 {HALF_HEAD_H1_CONFIG.warmupWindow} 期历史开奖记录才能计算 H1 半头方案。
      </div>
    );
  }

  const integrity = data.integrity;
  const yearDiffRate = (h1Total.successRate - priorTotal.successRate) * 100;
  const allDiffRate = (h1All.successRate - priorAll.successRate) * 100;
  const runnerUpYearDiffRate = (runnerUpTotal.successRate - priorTotal.successRate) * 100;
  const runnerUpAllDiffRate = (runnerUpAll.successRate - priorAll.successRate) * 100;
  const firstYear = data.yearBreakdowns[0]?.year ?? data.year;

  return (
    <>
      {(integrity.missingOrInvalidPeriods > 0 || integrity.duplicatePeriods > 0 || integrity.rejected > 0) && (
        <div className="pso-message pso-warning" role="status">
          数据连续性提示：{data.year} 年检测到 {integrity.missingOrInvalidPeriods} 个缺期
          {integrity.missingYearPeriods.length > 0 && integrity.missingYearPeriods.length <= 10
            ? `（第 ${integrity.missingYearPeriods.map(pad3).join('、')} 期）`
            : ''}
          {integrity.duplicatePeriods > 0 ? `、${integrity.duplicatePeriods} 个重复期` : ''}
          {integrity.rejected > 0 ? `、${integrity.rejected} 条异常记录` : ''}
          。回测统计自动排除跨缺期窗口，当前待开奖期基于最近 {HALF_HEAD_H1_CONFIG.warmupWindow} 条有效记录计算。
        </div>
      )}

      {/* 1. H1 主推排除 + 4 格核心 KPI */}
      <section className="pso-panel cpo-hero cpo-hero-v2 hho-hero-primary">
        <div className="cpo-hero-main">
          <div className="cpo-hero-eyebrow-row">
            <span className="pso-eyebrow">
              第 {data.year}-{pad3(current.targetNo)} 期 · 待开奖 · {HALF_HEAD_MODELS.h1.shortLabel}
            </span>
            <TriggerPill mode={h1Forecast.triggerMode} />
            {!current.windowComplete && <span className="cpo-badge-cap">近30期含缺期 · 参考值</span>}
          </div>
          <h2>下期建议排除半头</h2>

          <div className="cpo-pick-showcase">
            <div className={`cpo-pick-pill hho-pick-pill ${parityClass(pickMeta.parity)}`}>
              <span>H1 主推排除</span>
              <strong>{h1Forecast.pickLabel}</strong>
              <small>
                {triggerLabel(h1Forecast.triggerMode)} · {pickMeta.ballCount} 码
              </small>
            </div>
            <div className="cpo-pick-meta">
              <p className="cpo-rule-summary">
                优先排除近 4 期全部 7 码（28 球）出现 0 次的全断档半头；无断档时自动回退排除近 30 期特码单球频次最高的过热半头（同频优先 4 码 0 头双）。
              </p>
              <div className="cpo-meta-inline">
                <span>
                  近4期7码：<b>{pickRankItem.ballCount4} 次</b>（近5期 {pickRankItem.ballCount5} 次）
                </span>
                <span>
                  近30期特码：<b>{pickRankItem.specCount30} 次</b>
                </span>
                <span>
                  当前遗漏：<b>{pickMeta.currentOmission} 期</b>
                </span>
                <span>
                  次选排除：<b>{h1Forecast.runnerUpLabel}</b>
                </span>
              </div>
              <div className="cpo-ball-chips" aria-label={`${h1Forecast.pickLabel}包含的号码`}>
                {pickMeta.numbers.map(num => (
                  <span key={num} className={`cpo-ball ${ballColorClass(standardColorForNumber(num))}`}>
                    {pad2(num)}
                  </span>
                ))}
              </div>
            </div>
          </div>
        </div>

        <aside className="cpo-hero-aside" aria-label="H1 核心胜率与风控指标">
          <h3>H1 方案核心数据</h3>
          <dl className="cpo-aside-grid">
            <div className="is-accent">
              <dt>{data.year} 年成功率</dt>
              <dd>{pct(h1Total.successRate, h1Total.count)}</dd>
              <small>
                {h1Total.successCount}/{h1Total.count} · 较0头双 {yearDiffRate >= 0 ? '+' : ''}
                {yearDiffRate.toFixed(2)}%
              </small>
            </div>
            <div>
              <dt>近 50 期 / 近 15 期</dt>
              <dd>{pct(w50?.successRate ?? 0, w50?.count ?? 0)}</dd>
              <small>
                近50期 {w50?.successCount ?? 0}/{w50?.count ?? 0} · 近15期 {pct(w15?.successRate ?? 0, w15?.count ?? 0)}
              </small>
            </div>
            <div>
              <dt>当前 / 最长连错 ({data.year})</dt>
              <dd>
                {streakText(h1Streak.current)} / {streakText(h1Streak.allLongest)}
              </dd>
              <small>
                近20期最长 {streakText(h1Streak.recentLongest)} · 跨年最长{' '}
                {streakText(data.allHistoryStreaks.h1.allLongest)}
              </small>
            </div>
            <div>
              <dt>
                跨年总胜率 ({firstYear}～{data.year})
              </dt>
              <dd>{pct(h1All.successRate, h1All.count)}</dd>
              <small>
                {h1All.successCount}/{h1All.count} · 较0头双 {allDiffRate >= 0 ? '+' : ''}
                {allDiffRate.toFixed(2)}%
              </small>
            </div>
          </dl>
        </aside>
      </section>

      {/* 1.5 H1 次选排除 + 4 格核心 KPI */}
      {runnerUpMeta && runnerUpRankItem && (
        <section className="pso-panel cpo-hero cpo-hero-v2 cpo-hero-runner-up">
          <div className="cpo-hero-main">
            <div className="cpo-hero-eyebrow-row">
              <span className="pso-eyebrow cpo-eyebrow-runner">
                第 {data.year}-{pad3(current.targetNo)} 期 · 待开奖 · H1 次选方案
              </span>
              {runnerUpRankItem.isStrongGap5 ? (
                <TriggerPill mode="strong-gap5" />
              ) : runnerUpRankItem.isGap4 ? (
                <TriggerPill mode="gap4" />
              ) : null}
              {!current.windowComplete && <span className="cpo-badge-cap">近30期含缺期 · 参考值</span>}
            </div>
            <h2>下期次选排除半头</h2>

            <div className="cpo-pick-showcase">
              <div className={`cpo-pick-pill hho-pick-pill ${parityClass(runnerUpMeta.parity)}`}>
                <span>H1 次选排除</span>
                <strong>{h1Forecast.runnerUpLabel}</strong>
                <small>
                  理论不开 {pct(runnerUpMeta.theoreticalNotRate)} · {runnerUpMeta.ballCount} 码
                </small>
              </div>
              <div className="cpo-pick-meta">
                <p className="cpo-rule-summary">
                  H1 排序第 2 位的候选半头（若本期有多个近 4 期断档则取第 2 项，否则取近 30 期特码过热次高项），可独立跟踪或与主推组合双半头排除（9～10 码）。
                </p>
                <div className="cpo-meta-inline">
                  <span>
                    近4期7码：<b>{runnerUpRankItem.ballCount4} 次</b>
                  </span>
                  <span>
                    近30期特码：<b>{runnerUpRankItem.specCount30} 次</b>
                  </span>
                  <span>
                    当前遗漏：<b>{runnerUpMeta.currentOmission} 期</b>
                  </span>
                  <span>
                    主+次双排({data.year})：<b>{pct(bothTotal.successRate, bothTotal.count)}</b>（
                    {bothTotal.successCount}/{bothTotal.count}）
                  </span>
                </div>
                <div className="cpo-ball-chips" aria-label={`${h1Forecast.runnerUpLabel}包含的号码`}>
                  {runnerUpMeta.numbers.map(num => (
                    <span key={num} className={`cpo-ball ${ballColorClass(standardColorForNumber(num))}`}>
                      {pad2(num)}
                    </span>
                  ))}
                </div>
              </div>
            </div>
          </div>

          <aside className="cpo-hero-aside" aria-label="H1 次选胜率与风控指标">
            <h3>H1 次选核心数据</h3>
            <dl className="cpo-aside-grid">
              <div className="is-accent-runner">
                <dt>{data.year} 年成功率</dt>
                <dd>{pct(runnerUpTotal.successRate, runnerUpTotal.count)}</dd>
                <small>
                  {runnerUpTotal.successCount}/{runnerUpTotal.count} · 较0头双{' '}
                  {runnerUpYearDiffRate >= 0 ? '+' : ''}
                  {runnerUpYearDiffRate.toFixed(2)}%
                </small>
              </div>
              <div>
                <dt>近 50 期 / 近 15 期</dt>
                <dd>{pct(runnerUpW50?.successRate ?? 0, runnerUpW50?.count ?? 0)}</dd>
                <small>
                  近50期 {runnerUpW50?.successCount ?? 0}/{runnerUpW50?.count ?? 0} · 近15期{' '}
                  {pct(runnerUpW15?.successRate ?? 0, runnerUpW15?.count ?? 0)}
                </small>
              </div>
              <div>
                <dt>当前 / 最长连错 ({data.year})</dt>
                <dd>
                  {streakText(runnerUpStreak.current)} / {streakText(runnerUpStreak.allLongest)}
                </dd>
                <small>
                  近20期最长 {streakText(runnerUpStreak.recentLongest)} · 跨年最长{' '}
                  {streakText(data.runnerUpAllHistoryStreaks.allLongest)}
                </small>
              </div>
              <div>
                <dt>
                  跨年总胜率 ({firstYear}～{data.year})
                </dt>
                <dd>{pct(runnerUpAll.successRate, runnerUpAll.count)}</dd>
                <small>
                  {runnerUpAll.successCount}/{runnerUpAll.count} · 较0头双 {runnerUpAllDiffRate >= 0 ? '+' : ''}
                  {runnerUpAllDiffRate.toFixed(2)}%
                </small>
              </div>
            </dl>
          </aside>
        </section>
      )}

      {/* 2. 触发模式分项表现 + 当期 10 类半头排位 */}
      <section className="pso-panel">
        <div className="cpo-section-head">
          <div>
            <h2>第 {data.year}-{pad3(current.targetNo)} 期 · 10 类半头 H1 排序与断档扫描</h2>
            <p className="pso-muted">
              本期检测到 <b>{h1Forecast.gap4Count}</b> 个近 4 期 7 码全断档半头（其中近 5 期强断档{' '}
              <b>{h1Forecast.strongGap5Count}</b> 个）。绿高亮=主推排除，紫高亮=次选排除，断档信号优先于 30 期特码回退。
            </p>
          </div>
        </div>

        <div className="hho-trigger-grid">
          <article className="hho-trigger-card is-strong">
            <span>近 5 期强断档触发（5期35球0次）</span>
            <strong>{pct(data.triggerStats.strongGap5.successRate, data.triggerStats.strongGap5.count)}</strong>
            <small>
              {data.year}年 {data.triggerStats.strongGap5.successCount}/{data.triggerStats.strongGap5.count} 期 · 跨年{' '}
              {pct(data.allHistoryTriggerStats.strongGap5.successRate, data.allHistoryTriggerStats.strongGap5.count)}（
              {data.allHistoryTriggerStats.strongGap5.successCount}/{data.allHistoryTriggerStats.strongGap5.count}）
            </small>
          </article>
          <article className="hho-trigger-card is-gap">
            <span>全部近 4 期全断档触发（含5期）</span>
            <strong>{pct(data.triggerStats.gap4Any.successRate, data.triggerStats.gap4Any.count)}</strong>
            <small>
              {data.year}年 {data.triggerStats.gap4Any.successCount}/{data.triggerStats.gap4Any.count} 期 · 跨年{' '}
              {pct(data.allHistoryTriggerStats.gap4Any.successRate, data.allHistoryTriggerStats.gap4Any.count)}（
              {data.allHistoryTriggerStats.gap4Any.successCount}/{data.allHistoryTriggerStats.gap4Any.count}）
            </small>
          </article>
          <article className="hho-trigger-card">
            <span>无断档回退（近 30 期特码最热）</span>
            <strong>{pct(data.triggerStats.fallback.successRate, data.triggerStats.fallback.count)}</strong>
            <small>
              {data.year}年 {data.triggerStats.fallback.successCount}/{data.triggerStats.fallback.count} 期 · 跨年{' '}
              {pct(data.allHistoryTriggerStats.fallback.successRate, data.allHistoryTriggerStats.fallback.count)}（
              {data.allHistoryTriggerStats.fallback.successCount}/{data.allHistoryTriggerStats.fallback.count}）
            </small>
          </article>
        </div>

        <div className="hho-rank-grid">
          {h1Forecast.ranked.map((item, idx) => {
            const clsDiag = diag.classes[item.classIdx];
            const cardClass = idx === 0 ? 'is-excluded' : idx === 1 ? 'is-runner-up' : '';
            return (
              <article key={item.label} className={`cpo-rank-card hho-rank-card ${cardClass}`}>
                <div className="cpo-rank-top">
                  <span className="cpo-class-tag">
                    <i className={`hho-dot ${parityClass(item.parity)}`} aria-hidden="true" />
                    {idx + 1}. {item.label}
                  </span>
                  {item.isStrongGap5 ? (
                    <span className="hho-mini-badge is-strong-gap">5期0次</span>
                  ) : item.isGap4 ? (
                    <span className="hho-mini-badge is-gap">4期0次</span>
                  ) : (
                    <span className="hho-mini-badge is-normal">4期{item.ballCount4}次</span>
                  )}
                </div>
                <div className="hho-rank-metrics">
                  <span>
                    近30期特码 <b>{item.specCount30} 次</b>
                  </span>
                  <span>
                    单球热率 <b>{(item.specRate30 * 100).toFixed(0)}%</b>
                  </span>
                </div>
                <div className="cpo-rank-sub">
                  <span>
                    理论 {pct(item.theoreticalNotRate)} ({item.ballCount}码)
                  </span>
                  <span>遗漏 {clsDiag.currentOmission} 期</span>
                </div>
              </article>
            );
          })}
        </div>
      </section>

      {/* 3. 多周期 & 跨年对照双表 */}
      <section className="pso-panel">
        <h2>回测表现总览（H1 方案 vs 静态 0头双基准）</h2>
        <p className="pso-muted">
          所有回测均为严格因果滚动（预测第 N 期只读第 N-30 ～ N-1 期）。{data.year} 年动态切换（选非 0头双）共{' '}
          {data.switchedStats.count} 期，H1 成功 {data.switchedStats.h1Wins} 期（
          {pct(data.switchedStats.h1Rate, data.switchedStats.count)}），同期 0头双为 {data.switchedStats.priorWins} 期。
        </p>
        <div className="cpo-compare-tables">
          <div className="cpo-table-box">
            <h3>按滚动窗口对比</h3>
            <div className="pso-table-wrap" tabIndex={0}>
              <table>
                <thead>
                  <tr>
                    <th>统计区间</th>
                    <th>H1 方案</th>
                    <th>静态0头双</th>
                    <th>净胜</th>
                    <th>H1 连错</th>
                  </tr>
                </thead>
                <tbody>
                  {data.windowComparisons.map(row => (
                    <tr key={row.label} className={row.label.includes('全段') ? 'is-emphasis-row' : ''}>
                      <td>
                        <b>{row.label}</b>
                      </td>
                      <td>
                        <strong className="cpo-hi-rate">{pct(row.h1.successRate, row.h1.count)}</strong>{' '}
                        <span className="cpo-sub-cnt">
                          ({row.h1.successCount}/{row.h1.count})
                        </span>
                      </td>
                      <td>
                        {pct(row.prior.successRate, row.prior.count)}{' '}
                        <span className="cpo-sub-cnt">
                          ({row.prior.successCount}/{row.prior.count})
                        </span>
                      </td>
                      <td>
                        <DiffBadge diff={row.diffWins} />
                      </td>
                      <td>{streakText(row.h1LongestMiss)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="cpo-table-box">
            <h3>分年度验证（样本外稳定性）</h3>
            <div className="pso-table-wrap" tabIndex={0}>
              <table>
                <thead>
                  <tr>
                    <th>年份</th>
                    <th>H1 方案</th>
                    <th>静态0头双</th>
                    <th>净胜</th>
                    <th>最长连错 (H1/0头双)</th>
                  </tr>
                </thead>
                <tbody>
                  {data.yearBreakdowns.map(row => (
                    <tr key={row.year} className={row.year === data.year ? 'is-emphasis-row' : ''}>
                      <td>
                        <b>{row.year} 年</b>
                      </td>
                      <td>
                        <strong className="cpo-hi-rate">{pct(row.h1.successRate, row.h1.count)}</strong>{' '}
                        <span className="cpo-sub-cnt">
                          ({row.h1.successCount}/{row.h1.count})
                        </span>
                      </td>
                      <td>
                        {pct(row.prior.successRate, row.prior.count)}{' '}
                        <span className="cpo-sub-cnt">
                          ({row.prior.successCount}/{row.prior.count})
                        </span>
                      </td>
                      <td>
                        <DiffBadge diff={row.diffWins} />
                      </td>
                      <td>
                        {streakText(row.h1LongestMiss)} / {streakText(row.priorLongestMiss)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>

      {/* 4. 2026 年 10 类半头真实分布表 */}
      <section className="pso-panel">
        <div className="cpo-section-head">
          <div>
            <h2>
              {data.year} 年 10 类半头真实分布（共 {diag.sampleCount} 期）
            </h2>
            <p className="pso-muted">
              01～49 共拆分为 10 类头数×单双，最小号池「0头双」4 码理论不开上限 {pct(diag.theoreticalMaxNotRate)}
              ，其余 9 类各 5 码理论不开 89.80%。
            </p>
          </div>
        </div>
        <div className="pso-table-wrap" tabIndex={0} aria-label="2026年10类半头真实统计">
          <table>
            <thead>
              <tr>
                <th>半头</th>
                <th>码数</th>
                <th>包含号码</th>
                <th>理论不开</th>
                <th>实开 / 期望</th>
                <th>实测不开</th>
                <th>当前遗漏</th>
                <th>最大遗漏</th>
              </tr>
            </thead>
            <tbody>
              {diag.classes.map(cls => (
                <tr key={cls.label}>
                  <td>
                    <HalfHeadChip label={cls.label} />
                  </td>
                  <td>{cls.ballCount} 码</td>
                  <td className="cpo-nums-cell">{cls.numbers.map(pad2).join(' · ')}</td>
                  <td>{pct(cls.theoreticalNotRate)}</td>
                  <td>
                    {cls.actualCount} / {cls.expectedCount.toFixed(1)}
                  </td>
                  <td>
                    <b>{pct(cls.actualNotRate)}</b>
                  </td>
                  <td>{cls.currentOmission} 期</td>
                  <td>{cls.maxOmission} 期</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* 5. 2026 逐期预测明细 */}
      <section className="pso-panel">
        <div className="pso-record-head">
          <div>
            <h2>{data.year} 年逐期预测与回测明细</h2>
          </div>
          <label>
            显示范围{' '}
            <select
              aria-label="显示范围"
              value={filter}
              onChange={event => {
                setFilter(
                  event.target.value as 'all' | 'failures' | 'runnerUpFailures' | 'gapOnly' | 'switched',
                );
                setLimit(35);
              }}
            >
              <option value="all">全部记录</option>
              <option value="failures">仅 H1 失败</option>
              <option value="runnerUpFailures">仅 H1 次选失败</option>
              <option value="gapOnly">仅近4期断档触发期</option>
              <option value="switched">仅动态切换期（非0头双）</option>
            </select>
          </label>
        </div>
        <div className="pso-table-wrap" tabIndex={0} aria-label="H1 半头逐期预测明细">
          <table>
            <thead>
              <tr>
                <th>目标期</th>
                <th>H1 排除半头</th>
                <th>触发模式</th>
                <th>次选</th>
                <th>实际第7码</th>
                <th>H1 结果</th>
                <th>次选结果</th>
                <th>静态0头双对照</th>
              </tr>
            </thead>
            <tbody>
              {visibleRows.slice(0, limit).map(row => (
                <tr key={row.targetNo} className={row.results.h1 === false ? 'pso-failure' : ''}>
                  <td>
                    {data.year}-{pad3(row.targetNo)}
                  </td>
                  <td>
                    <HalfHeadChip label={row.forecasts.h1.pickLabel} />
                    {!row.agreed && <span className="cpo-switch-tag">切换</span>}
                  </td>
                  <td>
                    <TriggerPill mode={row.forecasts.h1.triggerMode} />
                  </td>
                  <td>
                    <HalfHeadChip label={row.forecasts.h1.runnerUpLabel} />
                  </td>
                  <td>
                    {row.actual ? (
                      <>
                        <b>{pad2(row.actual.specialNumber)}</b> · <HalfHeadChip label={row.actual.specialLabel} />
                      </>
                    ) : (
                      <span className="azo-pending">待开奖</span>
                    )}
                  </td>
                  <td>
                    <ResultBadge value={row.results.h1} settled={Boolean(row.actual)} windowComplete={row.windowComplete} />
                  </td>
                  <td>
                    <ResultBadge
                      value={row.runnerUpResult}
                      settled={Boolean(row.actual)}
                      windowComplete={row.windowComplete}
                    />
                  </td>
                  <td>
                    <ResultBadge
                      value={row.results.prior}
                      settled={Boolean(row.actual)}
                      windowComplete={row.windowComplete}
                    />
                  </td>
                </tr>
              ))}
              {visibleRows.length === 0 && (
                <tr>
                  <td colSpan={8}>当前筛选条件下暂无记录。</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="pso-record-footer">
          <span>
            显示 {Math.min(limit, visibleRows.length)} / {visibleRows.length} 条
          </span>
          {limit < visibleRows.length && (
            <button type="button" onClick={() => setLimit(v => v + 50)}>
              再显示 50 条
            </button>
          )}
        </div>
      </section>
    </>
  );
}

export default function HalfHeadObservationPage() {
  const location = useLocation();
  const [rawRecords, setRawRecords] = useState<unknown[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refreshKey, setRefreshKey] = useState(0);
  const [updatedAt, setUpdatedAt] = useState('');
  const lastSnapshot = useRef<string | null>(null);

  useEffect(() => {
    const refreshWhenVisible = () => {
      if (document.visibilityState === 'visible') setRefreshKey(v => v + 1);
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
    const timeout = window.setTimeout(() => controller.abort('timeout'), 15_000);
    async function load() {
      setLoading(true);
      setError('');
      try {
        const response = await fetch('/api/history', {
          cache: 'no-store',
          signal: controller.signal,
        });
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const snapshot = await response.text();
        if (!controller.signal.aborted) {
          if (snapshot !== lastSnapshot.current) {
            setRawRecords(JSON.parse(snapshot));
            lastSnapshot.current = snapshot;
          }
          setUpdatedAt(new Date().toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai'}));
        }
      } catch (reason) {
        if (controller.signal.reason === 'timeout') setError('读取超时');
        else if (!controller.signal.aborted) {
          setError(reason instanceof Error ? reason.message : '读取失败');
        }
      } finally {
        window.clearTimeout(timeout);
        if (!controller.signal.aborted || controller.signal.reason === 'timeout') {
          setLoading(false);
        }
      }
    }
    void load();
    return () => {
      window.clearTimeout(timeout);
      controller.abort();
    };
  }, [refreshKey]);

  const data = useMemo(() => (rawRecords ? buildHalfHeadObservation(rawRecords) : null), [rawRecords]);

  return (
    <main className="pso-page cpo-page hho-page">
      <div className="pso-shell">
        <header className="pso-head">
          <div>
            <span className="pso-eyebrow">{HALF_HEAD_YEAR} · 第 7 码半头排除 · H1 断档优先方案</span>
            <h1>第 7 码头数单双排除</h1>
            <p>
              采用「H1 · 近4期7码断档优先 → 回退近30期特热」方案：将 01～49 拆为 10 类半头（每类 4～5 码），优先锁定近 4 期全部 7 码零出现断档，无断档自动回退近 30 期特码过热回归。
            </p>
          </div>
          <nav className="azo-history-actions" aria-label="开奖更新">
            <Link to={{pathname: '/history', search: location.search}}>去同步开奖</Link>
            <button type="button" disabled={loading} onClick={() => setRefreshKey(v => v + 1)}>
              {loading ? '检查中…' : '刷新数据'}
            </button>
          </nav>
        </header>

        {loading && !data ? (
          <div className="pso-message" role="status">
            正在读取历史开奖记录并计算 H1 半头回测…
          </div>
        ) : null}

        {error ? (
          <div className="pso-message pso-error" role="alert">
            加载失败：{error}。请确认历史接口可用后点击刷新数据重试。
          </div>
        ) : null}

        {data && data.validCount === 0 ? (
          <div className="pso-message">暂无有效的 {HALF_HEAD_YEAR} 年第 7 码开奖记录。</div>
        ) : null}

        {data && data.validCount > 0 ? <ObservationBody data={data} /> : null}

        {data ? (
          <footer className="pso-footer">
            最近检查 {updatedAt} · 跨年样本 {data.crossYearCount} 期 · {data.year} 年有效 {data.validCount} 期 · 最新期号{' '}
            {data.latestNo ?? '—'}
          </footer>
        ) : null}
      </div>
    </main>
  );
}
