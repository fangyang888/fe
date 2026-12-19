import {useEffect, useMemo, useRef, useState} from 'react';
import {Link, useLocation} from 'react-router-dom';
import {
  buildColorParityObservation,
  COLOR_PARITY_C6_CONFIG,
  COLOR_PARITY_MODELS,
  COLOR_PARITY_YEAR,
  HALF_WAVE_CLASSES,
  type BallC6Detail,
  type BallColor,
  type ColorParityObservation,
} from './lib/colorParityObservation';
import './PeakShapeObservation.css';
import './AdaptiveZodiacObservation.css';
import './ColorParityObservation.css';

const pct = (value: number, count = 1) => (count > 0 ? `${(value * 100).toFixed(2)}%` : '—');
const pad2 = (n: number) => String(n).padStart(2, '0');
const pad3 = (n: number) => String(n).padStart(3, '0');
const streakText = (v: number | null) => (v === null ? '—' : `${v} 期`);
const signedInt = (n: number) => (n > 0 ? `+${n}` : `${n}`);

function colorClass(color: BallColor | undefined): string {
  if (color === '红') return 'is-red';
  if (color === '绿') return 'is-green';
  if (color === '蓝') return 'is-blue';
  return '';
}

function colorFromLabel(label: string | undefined | null): BallColor | undefined {
  if (!label) return undefined;
  const first = label[0];
  if (first === '红' || first === '绿' || first === '蓝') return first;
  return undefined;
}

function ResultBadge({value, settled, windowComplete}: {value: boolean | null; settled: boolean; windowComplete: boolean}) {
  if (!settled) return <span className="azo-pending">待开奖</span>;
  if (!windowComplete || value === null) return <span className="azo-pending">缺期未计</span>;
  return <span className={value ? 'pso-ok' : 'pso-bad'}>{value ? '排除成功' : '开出失败'}</span>;
}

function WaveChip({label}: {label: string | null | undefined}) {
  if (!label) return <span className="azo-pending">—</span>;
  return <span className={`cpo-table-chip ${colorClass(colorFromLabel(label))}`}>{label}</span>;
}

function DiffBadge({diff}: {diff: number}) {
  return (
    <span className={`cpo-diff-pill ${diff > 0 ? 'is-pos' : diff < 0 ? 'is-neg' : 'is-flat'}`}>
      {signedInt(diff)} 期
    </span>
  );
}

function BallDetailsPanel({balls, pickedLabel}: {balls: BallC6Detail[] | undefined; pickedLabel: string}) {
  if (!balls || balls.length === 0) return null;
  const grouped = HALF_WAVE_CLASSES.map(meta => ({
    meta,
    items: balls
      .filter(b => b.label === meta.label)
      .sort((a, b) => b.distance - a.distance || a.number - b.number),
  }));
  return (
    <details className="cpo-details">
      <summary>查看本期 49 码中频偏离明细（按 6 类半波分组）</summary>
      <p className="pso-muted">
        偏离分越高表示该号码越远离近 15/20 期中频均值或近期已多次开出特码/极热，单球开出概率越低；半波内全部号码单球概率求和即该半波开出概率。
      </p>
      <div className="cpo-ball-groups">
        {grouped.map(({meta, items}) => (
          <div
            key={meta.label}
            className={`cpo-ball-group ${meta.label === pickedLabel ? 'is-picked' : ''} ${meta.forbiddenForC6 ? 'is-forbidden' : ''}`}
          >
            <div className="cpo-ball-group-head">
              <WaveChip label={meta.label} />
              <span>
                {meta.ballCount} 码{meta.forbiddenForC6 ? ' · 禁杀大类' : ''}
              </span>
            </div>
            <table className="cpo-mini-table">
              <thead>
                <tr>
                  <th>号</th>
                  <th>15期(特)</th>
                  <th>20期(特)</th>
                  <th>3期</th>
                  <th>偏离分</th>
                  <th>单球概率</th>
                </tr>
              </thead>
              <tbody>
                {items.map(b => (
                  <tr key={b.number}>
                    <td><b>{pad2(b.number)}</b></td>
                    <td>{b.freq15}({b.spec15})</td>
                    <td>{b.freq20}({b.spec20})</td>
                    <td>{b.freq3}</td>
                    <td>{b.distance.toFixed(2)}</td>
                    <td>{(b.openProb * 100).toFixed(2)}%</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
      </div>
    </details>
  );
}

function ObservationBody({data}: {data: ColorParityObservation}) {
  const [filter, setFilter] = useState<'all' | 'failures' | 'switched'>('all');
  const [limit, setLimit] = useState(35);

  const current = data.current;
  const c6Forecast = current?.forecasts.c6 ?? null;
  const diag = data.diagnostics;
  const c6Total = data.totals.c6;
  const priorTotal = data.totals.prior;
  const c6All = data.allHistoryTotals.c6;
  const priorAll = data.allHistoryTotals.prior;
  const c6Streak = data.streaks.c6;
  const w50 = data.windows.find(w => w.window === 50)?.stats.c6;
  const w20 = data.windows.find(w => w.window === 15)?.stats.c6;
  const pickMeta = c6Forecast
    ? diag.classes.find(item => item.label === c6Forecast.pickLabel) ?? null
    : null;

  const visibleRows = useMemo(
    () =>
      [...data.rows].reverse().filter(row => {
        if (filter === 'failures') return row.results.c6 === false;
        if (filter === 'switched') return !row.agreed;
        return true;
      }),
    [data.rows, filter],
  );

  if (!current || !c6Forecast || !pickMeta) {
    return <div className="pso-message">至少需要 {COLOR_PARITY_C6_CONFIG.longWindow} 期历史开奖记录才能计算 C6 方案。</div>;
  }

  const integrity = data.integrity;
  const yearDiffRate = (c6Total.successRate - priorTotal.successRate) * 100;
  const allDiffRate = (c6All.successRate - priorAll.successRate) * 100;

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
          。回测统计自动排除跨缺期窗口，当前待开奖期基于最近 {COLOR_PARITY_C6_CONFIG.longWindow} 条有效记录计算。
        </div>
      )}

      {/* 1. 核心预测 + 4 格核心 KPI */}
      <section className="pso-panel cpo-hero cpo-hero-v2">
        <div className="cpo-hero-main">
          <div className="cpo-hero-eyebrow-row">
            <span className="pso-eyebrow">
              第 {data.year}-{pad3(current.targetNo)} 期 · 待开奖 · {COLOR_PARITY_MODELS.c6.shortLabel}
            </span>
            {!current.windowComplete && <span className="cpo-badge-cap">近20期含缺期 · 参考值</span>}
          </div>
          <h2>下期建议排除半波</h2>

          <div className="cpo-pick-showcase">
            <div className={`cpo-pick-pill ${colorClass(pickMeta.color)}`}>
              <span>C6 主推排除</span>
              <strong>{c6Forecast.pickLabel}</strong>
              <small>
                预测不开 {pct(c6Forecast.ranked[0].excludeProb)} · {pickMeta.ballCount} 码
              </small>
            </div>
            <div className="cpo-pick-meta">
              <p className="cpo-rule-summary">
                49 码近 15/20 期双窗中频＋特码防重＋避 3 期极热聚合，强禁杀 9 码红双/绿单，仅在 7～8 码半波择优。
              </p>
              <div className="cpo-meta-inline">
                <span>次选排除：<b>{c6Forecast.runnerUpLabel}</b>（{pct(c6Forecast.ranked[1].excludeProb)}）</span>
                <span>当前遗漏：<b>{pickMeta.currentOmission} 期</b></span>
                <span>与绿双对比：<b>{current.agreed ? '同选绿双' : '动态切换'}</b></span>
              </div>
              <div className="cpo-ball-chips" aria-label={`${c6Forecast.pickLabel}包含的号码`}>
                {pickMeta.numbers.map(num => (
                  <span key={num} className={`cpo-ball ${colorClass(pickMeta.color)}`}>
                    {pad2(num)}
                  </span>
                ))}
              </div>
            </div>
          </div>
        </div>

        <aside className="cpo-hero-aside" aria-label="C6 核心胜率与风控指标">
          <h3>C6 方案核心数据</h3>
          <dl className="cpo-aside-grid">
            <div className="is-accent">
              <dt>{data.year} 年成功率</dt>
              <dd>{pct(c6Total.successRate, c6Total.count)}</dd>
              <small>
                {c6Total.successCount}/{c6Total.count} · 较绿双 {yearDiffRate >= 0 ? '+' : ''}{yearDiffRate.toFixed(2)}%
              </small>
            </div>
            <div>
              <dt>近 50 期 / 近 15 期</dt>
              <dd>{pct(w50?.successRate ?? 0, w50?.count ?? 0)}</dd>
              <small>
                近50期 {w50?.successCount ?? 0}/{w50?.count ?? 0} · 近15期 {pct(w20?.successRate ?? 0, w20?.count ?? 0)}
              </small>
            </div>
            <div>
              <dt>当前 / 最长连错 ({data.year})</dt>
              <dd>{streakText(c6Streak.current)} / {streakText(c6Streak.allLongest)}</dd>
              <small>
                近20期最长 {streakText(c6Streak.recentLongest)} · 跨年最长 {streakText(data.allHistoryStreaks.c6.allLongest)}
              </small>
            </div>
            <div>
              <dt>跨年总胜率 ({data.yearBreakdowns[0]?.year ?? data.year}～{data.year})</dt>
              <dd>{pct(c6All.successRate, c6All.count)}</dd>
              <small>
                {c6All.successCount}/{c6All.count} · 较绿双 {allDiffRate >= 0 ? '+' : ''}{allDiffRate.toFixed(2)}%
              </small>
            </div>
          </dl>
        </aside>
      </section>

      {/* 2. 6 类半波当期不开概率排序 */}
      <section className="pso-panel">
        <div className="cpo-section-head">
          <div>
            <h2>第 {data.year}-{pad3(current.targetNo)} 期 · 6 类半波不开概率排序</h2>
            <p className="pso-muted">
              前 4 项为 7～8 码可选候选（绿高亮=主推排除，紫高亮=次选）；后 2 项为 9 码大类（红双/绿单），已强禁杀不参与选排。
            </p>
          </div>
        </div>
        <div className="cpo-rank-grid">
          {c6Forecast.ranked.map((item, idx) => {
            const clsDiag = diag.classes[item.classIdx];
            const cardClass = !item.eligible
              ? 'is-forbidden'
              : idx === 0
                ? 'is-excluded'
                : idx === 1
                  ? 'is-runner-up'
                  : '';
            return (
              <article key={item.label} className={`cpo-rank-card ${cardClass}`}>
                <div className="cpo-rank-top">
                  <span className="cpo-class-tag">
                    <i className={`cpo-dot ${colorClass(item.color)}`} aria-hidden="true" />
                    {item.eligible ? `${idx + 1}. ` : ''}{item.label}
                    {!item.eligible && <span className="cpo-forbid-tag">禁杀9码</span>}
                  </span>
                  <span className="cpo-rank-prob">{pct(item.excludeProb)}</span>
                </div>
                <div className="cpo-bar-track" aria-hidden="true">
                  <div
                    className="cpo-bar-fill"
                    style={{width: `${Math.max(4, Math.min(100, ((item.excludeProb - 0.72) / 0.28) * 100))}%`}}
                  />
                </div>
                <div className="cpo-rank-sub">
                  <span>理论 {pct(item.theoreticalNotRate)} ({item.ballCount}码)</span>
                  <span>当前遗漏 {clsDiag.currentOmission} 期</span>
                </div>
              </article>
            );
          })}
        </div>
        <BallDetailsPanel balls={current.ballDetails} pickedLabel={c6Forecast.pickLabel} />
      </section>

      {/* 3. 多周期 & 跨年对照清晰双表 */}
      <section className="pso-panel">
        <h2>回测表现总览（C6 方案 vs 静态绿双基准）</h2>
        <p className="pso-muted">
          所有回测均为严格因果滚动（预测第 N 期只读第 N-20 ～ N-1 期）。{data.year} 年动态切换（选非绿双）共 {data.switchedStats.count} 期，C6 成功 {data.switchedStats.c6Wins} 期（{pct(data.switchedStats.c6Rate, data.switchedStats.count)}），同期绿双仅 {data.switchedStats.priorWins} 期。
        </p>
        <div className="cpo-compare-tables">
          <div className="cpo-table-box">
            <h3>按滚动窗口对比</h3>
            <div className="pso-table-wrap" tabIndex={0}>
              <table>
                <thead>
                  <tr>
                    <th>统计区间</th>
                    <th>C6 方案</th>
                    <th>静态绿双</th>
                    <th>净胜</th>
                    <th>C6 连错</th>
                  </tr>
                </thead>
                <tbody>
                  {data.windowComparisons.map(row => (
                    <tr key={row.label} className={row.label.includes('全段') ? 'is-emphasis-row' : ''}>
                      <td><b>{row.label}</b></td>
                      <td>
                        <strong className="cpo-hi-rate">{pct(row.c6.successRate, row.c6.count)}</strong>{' '}
                        <span className="cpo-sub-cnt">({row.c6.successCount}/{row.c6.count})</span>
                      </td>
                      <td>
                        {pct(row.prior.successRate, row.prior.count)}{' '}
                        <span className="cpo-sub-cnt">({row.prior.successCount}/{row.prior.count})</span>
                      </td>
                      <td><DiffBadge diff={row.diffWins} /></td>
                      <td>{streakText(row.c6LongestMiss)}</td>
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
                    <th>C6 方案</th>
                    <th>静态绿双</th>
                    <th>净胜</th>
                    <th>最长连错 (C6/绿双)</th>
                  </tr>
                </thead>
                <tbody>
                  {data.yearBreakdowns.map(row => (
                    <tr key={row.year} className={row.year === data.year ? 'is-emphasis-row' : ''}>
                      <td><b>{row.year} 年</b></td>
                      <td>
                        <strong className="cpo-hi-rate">{pct(row.c6.successRate, row.c6.count)}</strong>{' '}
                        <span className="cpo-sub-cnt">({row.c6.successCount}/{row.c6.count})</span>
                      </td>
                      <td>
                        {pct(row.prior.successRate, row.prior.count)}{' '}
                        <span className="cpo-sub-cnt">({row.prior.successCount}/{row.prior.count})</span>
                      </td>
                      <td><DiffBadge diff={row.diffWins} /></td>
                      <td>{streakText(row.c6LongestMiss)} / {streakText(row.priorLongestMiss)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>

      {/* 4. 2026 年 6 类半波真实分布表 */}
      <section className="pso-panel">
        <div className="cpo-section-head">
          <div>
            <h2>{data.year} 年 6 类半波真实分布（共 {diag.sampleCount} 期）</h2>
            <p className="pso-muted">
              边际均匀性 χ² = {diag.marginalChi2.toFixed(2)}（阈值 {diag.marginalCritical05}） · 一阶转移 χ² = {diag.markovChi2.toFixed(2)}（阈值 {diag.markovCritical05}） · 理论最小号池「绿双」7 码不开上限 {pct(diag.theoreticalMaxNotRate)}。
            </p>
          </div>
        </div>
        <div className="pso-table-wrap" tabIndex={0} aria-label="2026年6类半波真实统计">
          <table>
            <thead>
              <tr>
                <th>半波</th>
                <th>属性</th>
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
                  <td><WaveChip label={cls.label} /></td>
                  <td>
                    {cls.ballCount} 码
                    {cls.forbiddenForC6 ? <span className="cpo-forbid-tag" style={{marginLeft: 6}}>禁杀</span> : null}
                  </td>
                  <td className="cpo-nums-cell">{cls.numbers.map(pad2).join(' · ')}</td>
                  <td>{pct(cls.theoreticalNotRate)}</td>
                  <td>{cls.actualCount} / {cls.expectedCount.toFixed(1)}</td>
                  <td><b>{pct(cls.actualNotRate)}</b></td>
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
                setFilter(event.target.value as 'all' | 'failures' | 'switched');
                setLimit(35);
              }}
            >
              <option value="all">全部记录</option>
              <option value="failures">仅 C6 失败</option>
              <option value="switched">仅动态切换期（非绿双）</option>
            </select>
          </label>
        </div>
        <div className="pso-table-wrap" tabIndex={0} aria-label="C6 半波逐期预测明细">
          <table>
            <thead>
              <tr>
                <th>目标期</th>
                <th>C6 排除半波</th>
                <th>预测不开</th>
                <th>次选</th>
                <th>实际第7码</th>
                <th>C6 结果</th>
                <th>静态绿双对照</th>
              </tr>
            </thead>
            <tbody>
              {visibleRows.slice(0, limit).map(row => (
                <tr key={row.targetNo} className={row.results.c6 === false ? 'pso-failure' : ''}>
                  <td>{data.year}-{pad3(row.targetNo)}</td>
                  <td>
                    <WaveChip label={row.forecasts.c6.pickLabel} />
                    {!row.agreed && <span className="cpo-switch-tag">切换</span>}
                  </td>
                  <td>{pct(row.forecasts.c6.ranked[0].excludeProb)}</td>
                  <td><WaveChip label={row.forecasts.c6.runnerUpLabel} /></td>
                  <td>
                    {row.actual ? (
                      <>
                        <b>{pad2(row.actual.specialNumber)}</b> · <WaveChip label={row.actual.specialLabel} />
                      </>
                    ) : (
                      <span className="azo-pending">待开奖</span>
                    )}
                  </td>
                  <td>
                    <ResultBadge value={row.results.c6} settled={Boolean(row.actual)} windowComplete={row.windowComplete} />
                  </td>
                  <td>
                    <ResultBadge value={row.results.prior} settled={Boolean(row.actual)} windowComplete={row.windowComplete} />
                  </td>
                </tr>
              ))}
              {visibleRows.length === 0 && (
                <tr>
                  <td colSpan={7}>当前筛选条件下暂无记录。</td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
        <div className="pso-record-footer">
          <span>显示 {Math.min(limit, visibleRows.length)} / {visibleRows.length} 条</span>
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

export default function ColorParityObservationPage() {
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
        // Fetch full cross-year history so 2026 No.1 starts cleanly without warmup loss
        // and multi-year out-of-sample performance is visible side by side.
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

  const data = useMemo(
    () => (rawRecords ? buildColorParityObservation(rawRecords) : null),
    [rawRecords],
  );

  return (
    <main className="pso-page cpo-page">
      <div className="pso-shell">
        <header className="pso-head">
          <div>
            <span className="pso-eyebrow">{COLOR_PARITY_YEAR} · 第 7 码半波排除 · C6 升级版</span>
            <h1>第 7 码波色单双排除</h1>
            <p>
              全面切换至「C6 · 49码中频聚合（禁杀9码）」方案：逐球评估近 15/20 期中频与特码防重后聚合半波，仅从 7～8 码半波择优排除。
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
            正在读取历史开奖记录并计算 C6 半波回测…
          </div>
        ) : null}

        {error ? (
          <div className="pso-message pso-error" role="alert">
            加载失败：{error}。请确认历史接口可用后点击刷新数据重试。
          </div>
        ) : null}

        {data && data.validCount === 0 ? (
          <div className="pso-message">暂无有效的 {COLOR_PARITY_YEAR} 年第 7 码开奖记录。</div>
        ) : null}

        {data && data.validCount > 0 ? <ObservationBody data={data} /> : null}

        {data ? (
          <footer className="pso-footer">
            最近检查 {updatedAt} · 跨年样本 {data.crossYearCount} 期 · {data.year} 年有效 {data.validCount} 期 · 最新期号 {data.latestNo ?? '—'}
          </footer>
        ) : null}
      </div>
    </main>
  );
}
