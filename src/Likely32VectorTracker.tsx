import {useEffect, useId, useMemo, useRef, useState} from 'react';
import {Link} from 'react-router-dom';
import {hitStreaks, issueKey, missStreaks, rowHitForPickCount, trackerStats} from './lib/likely32Tracker';
import type {TrackerModel, TrackerPickCount, TrackerResult, TrackerRow} from './lib/likely32Tracker';
import {parseTrackerCache, serializeTrackerCache, trackerFingerprint, TRACKER_CACHE_KEY} from './lib/likely32TrackerCache';
import trackerWorkerUrl from './lib/likely32Tracker.worker.ts?worker&url';
import './Likely32VectorTracker.css';

const WORKER_URL = new URL(trackerWorkerUrl, import.meta.url);

const schemes: ReadonlyArray<{
  key: TrackerModel;
  name: string;
  label: string;
  description: string;
}> = [
  {
    key: 'vecBoostU12',
    name: '中频15＋12公式 · 向量增强',
    label: '主力 · 32码顶配',
    description: '中频15（含近3期热球扣分）＋12均匀公式＋前2期冷镜像＋85维双向量去相关＋A6最弱2肖单边轻杀。',
  },
  {
    key: 'mid15U12',
    name: '中频15＋12均匀公式',
    label: '极简双核 · 高胜率',
    description: '近15期中频特码去重与12条干净满值域均匀公式直接融合，逻辑极简、跨年稳健。',
  },
  {
    key: 'pureMultiVec',
    name: '0公式多维融合',
    label: '0 公式最强 · 零锚点',
    description: '不用任何公式：C6双窗中频＋A6/A3生肖余弦向量＋H1半头＋C6半波连续融合，4年连错极短。',
  },
  {
    key: 'zodiacA6Vec',
    name: '0公式 A6 生肖纯向量',
    label: '纯向量对照 · 替换旧向量',
    description: '跨年三窗（12/24/36期）12生肖空间去重叠余弦检索，Borda秩共识直排49码，彻底替代稀疏49球旧向量。',
  },
];

const issue = (row: {year: number; No: number}) => `${row.year}-${String(row.No).padStart(3, '0')}`;
const numberText = (n: number) => String(n).padStart(2, '0');
const rateText = (hits: number, count: number) => (count ? `${((hits / count) * 100).toFixed(1)}% · ${hits}/${count}` : '—');
const pctText = (hits: number, count: number) => (count ? `${((hits / count) * 100).toFixed(2)}%` : '—');
const diffText = (hits: number, count: number, baseline: number) => {
  if (!count) return '—';
  const diff = (hits / count - baseline) * 100;
  return `${diff >= 0 ? '+' : ''}${diff.toFixed(2)}%`;
};

type EmbeddingReport = {
  version: 1;
  model: string;
  dimensions: number;
  from: {year: number; No: number};
  through: {year: number; No: number};
  windows: Array<{
    label: string; count: number; embedding: number; vector: number; vectorLearn: number;
    original: number; gains: number; losses: number; pairedP: number;
  }>;
  fusionGate?: {
    windows: Array<{label: string; count: number; gated: number; vector: number; fusion: number; activations: number}>;
  };
};

type StreakSummary = {
  current: number | null; recentLongest: number | null; allLongest: number | null;
  hitCurrent?: number | null; hitRecentLongest?: number | null; hitAllLongest?: number | null;
};

function useEmbeddingArchive(refreshTick: number) {
  const [report, setReport] = useState<EmbeddingReport | null>(null);
  useEffect(() => {
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort('timeout'), 8_000);
    const reportPath = import.meta.env.DEV ? 'public/likely32-embedding-report.json' : 'likely32-embedding-report.json';
    fetch(`${import.meta.env.BASE_URL}${reportPath}`, {
      cache: 'no-store',
      headers: {Accept: 'application/json'},
      signal: controller.signal,
    })
      .then(async response => {
        if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) return;
        const data: EmbeddingReport = await response.json();
        if (data.version === 1 && data.from && data.through && data.windows?.length && !controller.signal.aborted) {
          setReport(data);
        }
      })
      .catch(() => { /* Optional archive; ignore when absent. */ })
      .finally(() => window.clearTimeout(timeout));
    return () => {window.clearTimeout(timeout); controller.abort();};
  }, [refreshTick]);
  return report;
}

function LegacyArchiveDetails({report}: {report: EmbeddingReport}) {
  const heading = useId();
  return <details className="v32-embedding">
    <summary>历史 Qwen 融合存档（旧方案参考 · {issue(report.from)} 至 {issue(report.through)}）</summary>
    <p>{report.model} · {report.dimensions} 维。以下为替换前旧方案的离线报告留档，仅供参考对比。</p>
    {report.fusionGate ? <section aria-labelledby={heading}>
      <h3 id={heading}>旧 Qwen 融合门槛回测记录</h3>
      <div className="v32-embedding-table" tabIndex={0} aria-label="旧 Qwen 融合门槛回测">
        <table aria-labelledby={heading}>
          <thead><tr><th scope="col">区间</th><th scope="col">旧 Qwen 门槛</th><th scope="col">旧原向量</th><th scope="col">始终融合</th><th scope="col">启用期数</th></tr></thead>
          <tbody>{report.fusionGate.windows.map(row => <tr key={row.label}>
            <th scope="row">{row.label}</th>
            <td>{rateText(row.gated, row.count)}</td>
            <td>{rateText(row.vector, row.count)}</td>
            <td>{rateText(row.fusion, row.count)}</td>
            <td>{row.count ? `${row.activations}/${row.count}` : '待开奖'}</td>
          </tr>)}</tbody>
        </table>
      </div>
    </section> : null}
  </details>;
}

function Numbers({picks, special, label}: {picks: number[]; special?: number; label?: string}) {
  return <div className="v32-numbers" role="group" aria-label={label ?? `选中的${picks.length}个号码`}>{[...picks].sort((a, b) => a - b).map(n =>
    <span key={n} className={n === special ? 'v32-number is-hit' : 'v32-number'} aria-label={n === special ? `${numberText(n)}，命中特别码` : numberText(n)}>{numberText(n)}</span>,
  )}</div>;
}

function StreakMetrics({stats, label = '连错与连对统计'}: {stats: StreakSummary; label?: string}) {
  const display = (value: number | null | undefined) => value === null || value === undefined ? '—' : `${value} 期`;
  const hasHitStats = stats.hitCurrent !== undefined || stats.hitRecentLongest !== undefined || stats.hitAllLongest !== undefined;
  return <div className="v32-streak-metrics" role="group" aria-label={label}>
    <span>当前连错 <b>{display(stats.current)}</b></span>
    <span>近 20 期最长连错 <b>{display(stats.recentLongest)}</b></span>
    <span>全历史最长连错 <b>{display(stats.allLongest)}</b></span>
    {hasHitStats ? <>
      <span className="is-hit">当前连对 <b>{display(stats.hitCurrent)}</b></span>
      <span className="is-hit">近 20 期最长连对 <b>{display(stats.hitRecentLongest)}</b></span>
      <span className="is-hit">全历史最长连对 <b>{display(stats.hitAllLongest)}</b></span>
    </> : null}
  </div>;
}

function WindowGrid({
  latestYear,
  yearStats,
  recent20,
  recent100,
  allStats,
}: {
  latestYear: number;
  yearStats: {hits: number; count: number};
  recent20: {hits: number; count: number};
  recent100: {hits: number; count: number};
  allStats: {hits: number; count: number};
}) {
  const items = [
    {label: `${latestYear}年`, stats: yearStats},
    {label: '近100期', stats: recent100},
    {label: '近20期', stats: recent20},
    {label: '全历史', stats: allStats},
  ];
  return <div className="v32-window-grid" role="group" aria-label="多周期命中率统计">
    {items.map(item => <div key={item.label}>
      <span>{item.label}</span>
      <strong>{pctText(item.stats.hits, item.stats.count)}</strong>
      <small>{item.stats.count ? `${item.stats.hits}/${item.stats.count}` : '—'}</small>
    </div>)}
  </div>;
}

export default function Likely32VectorTracker() {
  const [result, setResult] = useState<TrackerResult | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [checkedAt, setCheckedAt] = useState('');
  const [pickCount, setPickCount] = useState<TrackerPickCount>(32);
  const [refresh, setRefresh] = useState({tick: 0, force: false});
  const fingerprint = useRef('');
  const archiveReport = useEmbeddingArchive(refresh.tick);

  useEffect(() => {
    const timer = window.setInterval(() => {
      if (document.visibilityState === 'visible') setRefresh(r => ({tick: r.tick + 1, force: false}));
    }, 60_000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    let disposed = false, worker: Worker | null = null;
    const timeout = window.setTimeout(() => controller.abort(), 20_000);
    async function load() {
      setLoading(true); setError('');
      try {
        const response = await fetch('/api/history', {cache: 'no-store', signal: controller.signal});
        if (!response.ok) throw new Error(`历史数据读取失败（HTTP ${response.status}）`);
        const history: unknown = await response.json();
        window.clearTimeout(timeout);
        if (disposed) return;
        const identified = await trackerFingerprint(history, WORKER_URL.href);
        if (disposed) return;
        const nextFingerprint = identified.fingerprint;
        if (!refresh.force && nextFingerprint === fingerprint.current) {
          setCheckedAt(new Date().toLocaleTimeString('zh-CN', {timeZone: 'Asia/Shanghai'})); setLoading(false); return;
        }
        if (!refresh.force && !import.meta.env.DEV) {
          let cached: TrackerResult | null = null;
          try {cached = parseTrackerCache(localStorage.getItem(TRACKER_CACHE_KEY), nextFingerprint, identified.history);} catch { /* Storage may be disabled. */ }
          if (cached) {
            fingerprint.current = nextFingerprint; setResult(cached);
            setCheckedAt(new Date().toLocaleTimeString('zh-CN', {timeZone: 'Asia/Shanghai'})); setLoading(false); return;
          }
        }
        worker = new Worker(WORKER_URL, {type: 'module'});
        worker.onmessage = (event: MessageEvent<{result?: TrackerResult; error?: string}>) => {
          if (disposed) return;
          if (event.data.result) {
            fingerprint.current = nextFingerprint;
            setResult(event.data.result);
            try {
              if (!import.meta.env.DEV) localStorage.setItem(TRACKER_CACHE_KEY, serializeTrackerCache(nextFingerprint, event.data.result));
            } catch { /* Storage may be disabled. */ }
            setCheckedAt(new Date().toLocaleTimeString('zh-CN', {timeZone: 'Asia/Shanghai'}));
          } else setError(event.data.error ?? '方案计算失败，请重试');
          setLoading(false); worker?.terminate();
        };
        worker.onerror = () => {
          if (!disposed) {setError('方案计算失败，请刷新重试'); setLoading(false);}
          worker?.terminate();
        };
        worker.postMessage({history});
      } catch (e) {
        if (!disposed) {
          setError(controller.signal.aborted ? '读取历史数据超时，请重试' : e instanceof Error ? e.message : '读取失败，请重试');
          setLoading(false);
        }
      } finally {window.clearTimeout(timeout);}
    }
    void load();
    return () => {disposed = true; controller.abort(); worker?.terminate(); window.clearTimeout(timeout);};
  }, [refresh]);

  const rows = useMemo<TrackerRow[]>(() => result?.rows ?? [], [result]);
  const recent20 = useMemo(() => rows.slice(-20), [rows]);
  const recent100 = useMemo(() => rows.slice(-100), [rows]);
  const latestYear = result?.latest.year ?? 2026;
  const yearRows = useMemo(() => rows.filter(r => r.year === latestYear), [rows, latestYear]);
  const baseline = pickCount / 49;

  const metrics = useMemo(() => Object.fromEntries(schemes.map(s => {
    const all = trackerStats(rows, s.key, pickCount, true);
    const year = trackerStats(yearRows, s.key, pickCount, true);
    const r100 = trackerStats(recent100, s.key, pickCount, true);
    const r20 = trackerStats(recent20, s.key, pickCount, false);
    return [s.key, {
      all,
      year,
      r100,
      r20,
      missAll: missStreaks(rows, s.key, pickCount),
      missRecent: missStreaks(recent20, s.key, pickCount),
      hitAll: hitStreaks(rows, s.key, pickCount),
      hitRecent: hitStreaks(recent20, s.key, pickCount),
    }];
  })), [rows, yearRows, recent100, recent20, pickCount]);

  const integrity = result?.integrity;
  const hasGapWarning = Boolean(
    integrity && (integrity.missingPeriods > 0 || integrity.droppedAfterGap > 0 || integrity.duplicatePeriods > 0 || integrity.rejected > 0),
  );

  return <main className="v32-page">
    <header className="v32-header">
      <div>
        <h1>双向量方案追踪</h1>
        <p>全面升级为 4 套纯本地因果方案：主力「中频15＋12公式·向量增强」与极简双核，搭配「0公式多维融合」与「A6生肖纯向量」对照。</p>
      </div>
      <nav aria-label="页面操作">
        <div className="v32-toggle" role="group" aria-label="选码数量切换">
          {([32, 23] as const).map(size => (
            <button
              key={size}
              type="button"
              aria-pressed={pickCount === size}
              className={pickCount === size ? 'is-active' : undefined}
              onClick={() => setPickCount(size)}
            >
              {size} 码
            </button>
          ))}
        </div>
        <Link to="/kill/likely32-optimization-lab">优化实验室 ↗</Link>
        <button type="button" onClick={() => setRefresh(r => ({tick: r.tick + 1, force: false}))} disabled={loading}>
          {loading ? '检查中…' : '刷新开奖'}
        </button>
        <button type="button" disabled={loading} onClick={() => setRefresh(r => ({tick: r.tick + 1, force: true}))}>
          重算本地方案
        </button>
      </nav>
    </header>

    <div className="v32-status" role="status">
      {result ? <span>
        连续历史截至 <b>{issue(result.latest)}</b>（共 {result.integrity.usedCount} 期）· 本地计算 <b>{result.computeMs} ms</b> · {loading ? '正在检查更新' : error ? `上次成功检查 ${checkedAt}` : `最近检查 ${checkedAt}`}
      </span> : loading ? '正在读取开奖并计算 4 套升级方案…' : null}
      <span>理论随机基准：<b>{(baseline * 100).toFixed(2)}%</b>（{pickCount}/49）· 每 60 秒自动检查</span>
    </div>

    {hasGapWarning && integrity ? <p className="v32-warning" role="status">
      数据连续性提示：检测到 {integrity.missingPeriods} 个缺期、{integrity.duplicatePeriods} 个重复期、{integrity.rejected} 条异常记录
      {integrity.droppedAfterGap > 0 && integrity.latestRaw
        ? `（已跳过缺期后的 ${integrity.droppedAfterGap} 期，原始最新期 ${issue(integrity.latestRaw)}）`
        : ''}
      。页面已自动降级使用最长连续历史（截至 {result ? issue(result.latest) : '—'}）正常计算，不再报错中断。
    </p> : null}

    {error ? <p className="v32-error" role="alert">{error}{result ? '。以下保留上次成功计算的数据。' : ''}</p> : null}

    {result ? <>
      <section aria-labelledby="v32-current-title">
        <div className="v32-section-title">
          <h2 id="v32-current-title">下一期待开奖 · 当前 {pickCount} 码（4 套升级方案）</h2>
          <span>根据 {issue(result.latest)} 期及之前数据实时计算 · 已预热 {result.current.warmupCount}/120 期</span>
        </div>
        <div className="v32-grid v32-grid-4">{schemes.map(scheme => {
          const m = metrics[scheme.key];
          const primary = m.year.count > 0 ? m.year : m.all;
          const primaryLabel = m.year.count > 0 ? `${latestYear}年命中` : '全历史命中';
          const currentPicks = result.current.picks[scheme.key].slice(0, pickCount);
          const diff = primary.count ? primary.hits / primary.count - baseline : 0;
          return <article className="v32-current" data-model={scheme.key} key={scheme.key}>
            <span className="v32-eyebrow">{scheme.label}</span>
            <h3>{scheme.name}</h3>
            <p>{scheme.description}</p>
            <div className="v32-score">
              <strong>{primary.count ? `${((primary.hits / primary.count) * 100).toFixed(1)}%` : '—'}</strong>
              <span>
                {primaryLabel} <b>{primary.hits}/{primary.count}</b>
                <em className={diff >= 0 ? 'v32-diff is-pos' : 'v32-diff is-neg'}>
                  较随机 {diffText(primary.hits, primary.count, baseline)}
                </em>
              </span>
            </div>
            <WindowGrid
              latestYear={latestYear}
              yearStats={m.year}
              recent100={m.r100}
              recent20={m.r20}
              allStats={m.all}
            />
            <StreakMetrics stats={{
              current: m.missAll.eligibleCount ? m.missAll.current : null,
              recentLongest: m.missRecent.eligibleCount ? m.missRecent.longest : null,
              allLongest: m.missAll.eligibleCount ? m.missAll.longest : null,
              hitCurrent: m.hitAll.eligibleCount ? m.hitAll.current : null,
              hitRecentLongest: m.hitRecent.eligibleCount ? m.hitRecent.longest : null,
              hitAllLongest: m.hitAll.eligibleCount ? m.hitAll.longest : null,
            }}/>
            <Numbers picks={currentPicks} label={`${scheme.name} 下一期 ${pickCount} 码`}/>
            <div className="v32-card-footer">
              {result.current.warmupReady
                ? `${pickCount}个号码 · 等待开奖`
                : `向量预热 ${result.current.warmupCount}/120期 · 号码仅供预览`}
            </div>
          </article>;
        })}</div>
      </section>

      <section className="v32-streak-history" aria-label="历史连错记录">
        <div className="v32-section-title">
          <h2>历史连错记录（{pickCount} 码）</h2>
          <span>连续至少 2 期未命中记为一段；前 120 期向量预热不计入统计</span>
        </div>
        <div className="v32-grid v32-grid-4">{schemes.map(scheme => {
          const stats = metrics[scheme.key].missAll;
          return <div className="v32-streak-card" key={scheme.key} data-model={scheme.key}>
            <h3>{scheme.name}</h3>
            <p>{stats.eligibleCount ? `已检查 ${stats.eligibleCount} 期，发现 ${stats.runs.length} 段连错，最长 ${stats.longest} 期` : '尚无完成预热的历史记录'}</p>
            {stats.runs.length ? <details>
              <summary>查看全部 {stats.runs.length} 段连错（最新在前）</summary>
              <ol>{[...stats.runs].reverse().map(run => (
                <li key={issueKey(run.from)}>
                  <span>{issue(run.from)} → {issue(run.through)}</span>
                  <b>连错 {run.length} 期{run.ongoing ? ' · 持续中' : ''}</b>
                </li>
              ))}</ol>
            </details> : stats.eligibleCount ? <p>未发现连续 2 期及以上未命中。</p> : null}
          </div>;
        })}</div>
      </section>

      <section className="v32-history" aria-labelledby="v32-history-title">
        <div className="v32-section-title">
          <h2 id="v32-history-title">近 20 期历史结果（{pickCount} 码）</h2>
          <span>最新在前 · 共 {recent20.length} 期 <i className="v32-legend"/> 红色 = 命中特别码</span>
        </div>
        <p className="v32-note">每期严格只使用开奖前历史计算，不存在未来数据穿越。切换顶部「32 码 / 23 码」可实时查看对应排序截断表现。</p>
        <div className="v32-rows">{[...recent20].reverse().map(row => <article className="v32-row" data-issue={issue(row)} key={issue(row)}>
          <header className="v32-row-header">
            <h3>{issue(row)} <span>期</span></h3>
            <div>当期特别码 <strong className="v32-special">{numberText(row.special)}</strong></div>
          </header>
          <div className="v32-grid v32-grid-4">{schemes.map(scheme => {
            const picks = row.picks[scheme.key].slice(0, pickCount);
            const hit = rowHitForPickCount(row, scheme.key, pickCount);
            const misses = metrics[scheme.key].missAll.byIssue[issueKey(row)] ?? 0;
            return <section className="v32-history-model" data-model={scheme.key} key={scheme.key} aria-label={`${issue(row)} ${scheme.name}`}>
              <div className="v32-model-heading">
                <h4>{scheme.name}</h4>
                <span className={hit ? 'v32-outcome is-hit' : misses >= 2 ? 'v32-outcome is-streak' : 'v32-outcome'}>
                  {hit ? '命中特别码' : row.warmupReady ? `未命中 · 连错${misses}期` : '未命中 · 预热'}
                </span>
              </div>
              <Numbers picks={picks} special={row.special}/>
            </section>;
          })}</div>
        </article>)}</div>
      </section>

      {archiveReport ? <LegacyArchiveDetails report={archiveReport}/> : null}
    </> : null}
  </main>;
}
