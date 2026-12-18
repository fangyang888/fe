import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  buildAdaptiveZodiacObservation,
  ZODIAC_MODELS,
  type AdaptiveZodiacObservation,
  type CrossVectorSummary,
  type PositionKillStat,
  type VectorZodiacSummary,
  type ZodiacBacktestSummary,
  type ZodiacMissStreak,
  type ZodiacModel,
  type ZodiacObservationRow,
} from './lib/adaptiveZodiacObservation';
import {
  ZODIAC_CROSS_MODELS,
  ZODIAC_VECTOR_CONFIG,
  ZODIAC_VECTOR_FEEDBACK_WINDOW,
  ZODIAC_VECTOR_SHORT_HALF_LIFE,
  ZODIAC_VECTOR_SWITCH_WINDOW,
  ZODIAC_VECTOR_TRIAL_START,
  ZODIAC_VECTOR_WINDOWS,
} from './lib/vectorZodiacObservation';
import type {
  CrossVectorZodiacKey,
  CrossVectorZodiacPrediction,
  VectorZodiacDecision,
  VectorZodiacPrediction,
  VectorZodiacScheme,
} from './lib/vectorZodiacObservation';
import './PeakShapeObservation.css';
import './AdaptiveZodiacObservation.css';

const modelLabel = (model: ZodiacModel | null) => model ? ZODIAC_MODELS[model].label : '无法计算';
const vectorLabels: Record<VectorZodiacScheme, string> = {learning: '学习版', short: '短线版'};
const percentage = (value: number, count: number) => count ? `${(value * 100).toFixed(2)}%` : '—';
const streakValue = (value: number | null) => value === null ? '—' : `${value} 期`;
const phase = (no: number) => no <= 180
  ? '初段记录'
  : no <= 200
    ? '确认记录'
    : no <= 254
      ? '近期回看'
      : '后续观察';

function PositionStrip({positions, highlightIndex}: {positions: PositionKillStat[]; highlightIndex?: number}) {
  const labels = ['位1', '位2(中)', '位3'];
  return <div className="azo-pos-strip" role="group" aria-label="1至3位单杀成功率">
    {positions.map((pos, idx) => (
      <span key={labels[idx]} className={highlightIndex === idx ? 'is-highlight' : undefined}>
        <small>{labels[idx]}</small>
        <b>{percentage(pos.successRate, pos.count)}</b>
        <em>{pos.successCount}/{pos.count}</em>
      </span>
    ))}
  </div>;
}

function VectorScore({data, label = '旧向量 · 3 肖不中'}: {data: VectorZodiacSummary; label?: string}) {
  return <div className="azo-vector-score"><small>{label}</small><strong>{percentage(data.successRate, data.count)}</strong>
    <em>{data.successCount}/{data.count}</em></div>;
}

function SummaryCard({label, data, vector, a6, a3, positions, note}: {
  label: string;
  data: ZodiacBacktestSummary;
  vector?: VectorZodiacSummary;
  a6?: CrossVectorSummary;
  a3?: CrossVectorSummary;
  positions?: PositionKillStat[];
  note?: string;
}) {
  return <article className="azo-stat">
    <span>{label}</span>
    <div><small>2肖不中</small><strong>{percentage(data.twoSuccessRate, data.count)}</strong><em>{data.twoSuccessCount}/{data.count}</em></div>
    <div><small>3肖不中</small><strong>{percentage(data.threeSuccessRate, data.count)}</strong><em>{data.threeSuccessCount}/{data.count}</em></div>
    {a6 ? <VectorScore data={a6} label="向量 A6 · 3肖不中" /> : null}
    {a3 ? <VectorScore data={a3} label="向量 A3 · 3肖不中" /> : null}
    {vector ? <VectorScore data={vector} /> : null}
    {positions ? <PositionStrip positions={positions} highlightIndex={2} /> : null}
    {note ? <p>{note}</p> : null}
  </article>;
}

function CrossVectorHeroCard({
  modelKey,
  targetNo,
  prediction,
  total,
  streak,
  midStreak,
  subtitle,
  accentClass,
}: {
  modelKey: CrossVectorZodiacKey;
  targetNo: number;
  prediction: CrossVectorZodiacPrediction | null;
  total: CrossVectorSummary;
  streak: ZodiacMissStreak;
  midStreak: ZodiacMissStreak;
  subtitle: string;
  accentClass: string;
}) {
  const meta = ZODIAC_CROSS_MODELS[modelKey];
  const posTags = ['位1', '位2·中', '位3'];
  return <article className={`azo-cross-card ${accentClass}`} aria-labelledby={`azo-cross-${modelKey}`}>
    <div className="azo-cross-head">
      <div>
        <span className="pso-eyebrow">第 {targetNo} 期 · 跨年全库 ({prediction?.libraryCount ?? 0} 候选)</span>
        <h2 id={`azo-cross-${modelKey}`}>{meta.label}</h2>
        <p className="azo-cross-sub">{subtitle}</p>
      </div>
      <div className="azo-cross-kpi">
        <small>2026 3肖不中</small>
        <strong>{percentage(total.successRate, total.count)}</strong>
        <em>{total.successCount}/{total.count}</em>
      </div>
    </div>

    {prediction ? <div className="azo-cross-picks" role="group" aria-label={`${meta.label} 排除的三个生肖`}>
      {prediction.selected.map((zodiac, idx) => (
        <div key={zodiac} className={idx === 1 ? 'azo-cross-pick is-mid' : 'azo-cross-pick'}>
          <small>{posTags[idx]}</small>
          <strong>{zodiac}<span>肖</span></strong>
        </div>
      ))}
    </div> : <p className="azo-empty-pick">需要连续历史期数及至少 {meta.minimumNeighbors} 个跨年近邻。</p>}

    <PositionStrip positions={total.positions} highlightIndex={1} />

    <dl className="azo-cross-streaks" aria-label={`${meta.label} 连错统计`}>
      <div><dt>3肖当前连错</dt><dd>{streakValue(streak.current)}</dd></div>
      <div><dt>3肖最长连错</dt><dd>{streakValue(streak.allLongest)}</dd></div>
      <div><dt>位2(中)当前连错</dt><dd>{streakValue(midStreak.current)}</dd></div>
      <div><dt>位2(中)最长连错</dt><dd>{streakValue(midStreak.allLongest)}</dd></div>
    </dl>

    {prediction ? <details className="azo-vector-details">
      <summary>查看 {meta.label} 12 肖排序与跨年近邻</summary>
      <p className="pso-muted">强避 5 码本命肖（末尾标注“5码”），仅从 11 个 4 码肖中取前 3 杀。{prediction.windows.map(w => `${w.lookback}期窗 ${w.neighborCount} 邻`).join(' · ')}</p>
      <ol className="azo-vector-ranking" aria-label={`${meta.label} 12 肖排序`}>
        {prediction.scores.map(row => (
          <li key={row.zodiac} className={prediction.selected.includes(row.zodiac) ? 'is-excluded' : undefined}>
            <b>{row.zodiac}肖{row.isFiveBall ? '·5码' : ''}</b>
            <span>{row.rankSum !== undefined ? `秩${row.rankSum} · ` : ''}{percentage(row.score, 1)}</span>
          </li>
        ))}
      </ol>
      <div className="pso-table-wrap azo-neighbor-table" tabIndex={0}>
        <table>
          <thead><tr><th>窗口</th><th>跨年匹配期</th><th>余弦相似度</th><th>对齐后生肖</th><th>权重</th></tr></thead>
          <tbody>{prediction.windows.flatMap(w => w.nearest.map(row => (
            <tr key={`${w.lookback}-${row.year}-${row.No}`}>
              <td>{w.lookback} 期</td>
              <td>{row.year}-{String(row.No).padStart(3, '0')}</td>
              <td>{row.similarity.toFixed(3)}</td>
              <td>{row.alignedZodiac}肖</td>
              <td>{row.weight.toFixed(2)}</td>
            </tr>
          )))}</tbody>
        </table>
      </div>
    </details> : null}
  </article>;
}

function ZodiacPicks({row}: {row: ZodiacObservationRow}) {
  if (row.selected.length < 3) return <div className="azo-empty-pick">数据不足，暂不出肖</div>;
  return <div className="azo-picks" aria-label={`2肖${row.selected.slice(0, 2).join('、')}，补充${row.selected[2]}`}>
    <div className="azo-primary-picks">
      {row.selected.slice(0, 2).map(zodiac => <strong key={zodiac}>{zodiac}<small>肖</small></strong>)}
    </div>
    <div className="azo-plus"><span>＋1</span><b>{row.selected[2]}<small>肖</small></b></div>
  </div>;
}

function ResultText({value, settled = false}: {value: boolean | null; settled?: boolean}) {
  return <span className={value === null ? 'azo-pending' : value ? 'pso-ok' : 'pso-bad'}>
    {value === null ? (settled ? '未计算' : '待开奖') : value ? '成功' : '失败'}
  </span>;
}

function VectorDetails({vector}: {vector: VectorZodiacPrediction}) {
  return <details className="azo-vector-details">
    <summary>查看旧版向量 12 肖得分与相似历史</summary>
    <p className="pso-muted">各窗口按本期权重合并得分。历史生肖按本期号码分组换算后参与计分。</p>
    <p className="pso-muted">{vector.windows.map(window => `${window.lookback} 期窗口 ${percentage(window.share, 1)}`).join(' · ')}</p>
    <ol className="azo-vector-ranking" aria-label="本期向量得分，从低到高">
      {vector.scores.map(row => <li key={row.zodiac} className={vector.selected.includes(row.zodiac) ? 'is-excluded' : undefined}>
        <b>{row.zodiac}肖</b><span>{percentage(row.score, 1)}</span>
      </li>)}
    </ol>
    <div className="pso-table-wrap azo-neighbor-table" tabIndex={0} aria-label="各窗口最相似的历史">
      <table><thead><tr><th>窗口</th><th>历史目标期</th><th>余弦相似度</th><th>历史特别码生肖</th><th>对齐后生肖</th><th>权重</th></tr></thead>
        <tbody>{vector.windows.flatMap(window => window.nearest.map(row => <tr key={`${window.lookback}-${row.No}`}>
          <td>{window.lookback} 期</td><td>第 {row.No} 期</td><td>{row.similarity.toFixed(3)}</td>
          <td>{row.zodiac}肖</td><td>{row.alignedZodiac}肖</td><td>{row.weight.toFixed(2)}</td>
        </tr>))}</tbody>
      </table>
    </div>
  </details>;
}

function VectorSwitchComparison({decision}: {decision: VectorZodiacDecision}) {
  const {recent, forecasts} = decision;
  const difference = recent.shortWins - recent.learningWins;
  const explanation = recent.count < ZODIAC_VECTOR_SWITCH_WINDOW ? `近 ${ZODIAC_VECTOR_SWITCH_WINDOW} 期中可对照 ${recent.count} 期，采用学习版。`
    : difference > 0 ? `近 ${ZODIAC_VECTOR_SWITCH_WINDOW} 期短线版净多成功 ${difference} 期，本期采用短线版。`
    : difference < 0 ? `近 ${ZODIAC_VECTOR_SWITCH_WINDOW} 期学习版净多成功 ${-difference} 期，本期采用学习版。`
    : `近 ${ZODIAC_VECTOR_SWITCH_WINDOW} 期成功数持平，本期采用学习版。`;
  return <div className="azo-vector-comparison" role="group" aria-label="两套旧向量同期对照">
    <p>{explanation}</p>
    <dl>
      <div data-current={decision.scheme === 'learning'}><dt>学习版</dt><dd>{forecasts.learning.selected.join(' · ')}<small>{recent.learningWins}/{recent.count} 成功</small></dd></div>
      <div data-current={decision.scheme === 'short'}><dt>短线版</dt><dd>{forecasts.short.selected.join(' · ')}<small>{recent.shortWins}/{recent.count} 成功</small></dd></div>
    </dl>
  </div>;
}

function CrossPickCell({picks, actualZodiac}: {picks: string[] | null; actualZodiac?: string | null}) {
  if (!picks || picks.length < 3) return <>—</>;
  return <span className="azo-cross-cell">
    {picks.map((z, idx) => (
      <span
        key={z}
        className={`${idx === 1 ? 'is-mid' : ''}${actualZodiac && z === actualZodiac ? ' is-hit-fail' : ''}`.trim()}
      >
        {idx > 0 ? ' · ' : ''}{z}
      </span>
    ))}
  </span>;
}

function ObservationContent({data}: {data: AdaptiveZodiacObservation}) {
  const [filter, setFilter] = useState('all');
  const [limit, setLimit] = useState(35);
  const current = data.current;
  const visibleRows = useMemo(() => [...data.rows].reverse().filter(row => {
    if (filter === 'failures') return row.twoSuccess === false;
    if (filter === 'a6-failures') return row.a6Success === false;
    if (filter === 'a6-mid-failures') return row.crossVector?.positionResults.a6[1] === false;
    if (filter === 'a3-failures') return row.a3Success === false;
    if (filter === 'a3-mid-failures') return row.crossVector?.positionResults.a3[1] === false;
    if (filter === 'vector-failures') return row.vectorSuccess === false;
    if (filter === 'switches') return row.switched;
    if (filter === 'recent') return row.choice === 'recent';
    return true;
  }), [data.rows, filter]);

  if (!current) return <div className="pso-message">暂无可计算期数。</div>;

  const rollingLead = current.rolling.recentWins - current.rolling.stableWins;
  const currentConfig = current.choice ? ZODIAC_MODELS[current.choice] : null;
  const integrity = data.integrity;
  const {dimensions, neighbors, minimumNeighbors} = ZODIAC_VECTOR_CONFIG;
  const lookback = ZODIAC_VECTOR_WINDOWS[1].lookback;

  return <>
    {(integrity.rejected > 0 || integrity.duplicatePeriods > 0 || integrity.missingOrInvalidPeriods > 0 || integrity.vectorMissingMetadata > 0) ? <div className="pso-message pso-warning" role="status">
      记录中有 {integrity.rejected} 条异常、{integrity.duplicatePeriods} 个重复期号和 {integrity.missingOrInvalidPeriods} 个缺失或无效期号。
      {integrity.vectorMissingMetadata > 0 ? ` 另有 ${integrity.vectorMissingMetadata} 期普通码生肖数据不完整。` : ''}
      原方案需要此前连续 5 期的特别码生肖，向量方案需要此前连续 {lookback} 期完整数据。
    </div> : null}

    <section className="pso-panel azo-cross-panel" aria-label="跨年升级版向量杀 3 肖（A6 与 A3）">
      <div className="azo-section-head">
        <div>
          <span className="pso-eyebrow">升级版跨年向量杀 3 肖 · 已接入全历史 {data.crossYearCount} 期</span>
          <h2>向量 A6（三窗秩共识）＆ 向量 A3（大近邻 K96）</h2>
        </div>
        <span className="azo-rule-pill">每球归一 · 真实 5/49 先验 · 间隔≥3 · 强避 5 码肖</span>
      </div>
      <div className="azo-cross-grid">
        <CrossVectorHeroCard
          modelKey="a6"
          targetNo={current.targetNo}
          prediction={current.crossVector?.a6 ?? null}
          total={data.a6Total}
          streak={data.a6Streak}
          midStreak={data.a6MidStreak}
          subtitle="综合最稳：12/24/36 期三窗各排 12 肖名次求和（Borda 共识），K=64 去扎堆，强避 5 码本命肖。"
          accentClass="is-a6"
        />
        <CrossVectorHeroCard
          modelKey="a3"
          targetNo={current.targetNo}
          prediction={current.crossVector?.a3 ?? null}
          total={data.a3Total}
          streak={data.a3Streak}
          midStreak={data.a3MidStreak}
          subtitle="偏中间位单杀：跨年大近邻 K=96、间隔≥3，三窗概率平均并强避 5 码本命肖。"
          accentClass="is-a3"
        />
      </div>
    </section>

    <section className="pso-panel azo-hero">
      <div className="azo-hero-copy">
        <span className="pso-eyebrow">第 {current.targetNo} 期 · 当前采用 {modelLabel(current.choice)}（原规则零改动）</span>
        <h2>特别码生肖排除观察</h2>
        <p>前两个生肖为主观察，第三个生肖单独标记为“＋1”。每期从12肖重新排序，不强制排除或保留上期特别码生肖。</p>
        <ZodiacPicks row={current} />
        <div style={{marginTop: 18}}>
          <PositionStrip positions={data.adaptivePositions} highlightIndex={2} />
        </div>
      </div>
      <aside className={`azo-status ${current.choice === 'recent' ? 'is-recent' : ''}`}>
        <span>15期自适应状态</span>
        <strong>{modelLabel(current.choice)}</strong>
        <dl>
          <div><dt>稳定模型</dt><dd>{current.rolling.stableWins}/{current.rolling.count}</dd></div>
          <div><dt>近期模型</dt><dd>{current.rolling.recentWins}/{current.rolling.count}</dd></div>
          <div><dt>当前差值</dt><dd>{rollingLead > 0 ? '+' : ''}{rollingLead}</dd></div>
        </dl>
        <p>{current.rolling.count < data.settings.lookback
          ? `尚需 ${data.settings.lookback - current.rolling.count} 期完成预热，暂用稳定模型。`
          : rollingLead >= data.settings.switchMargin
            ? '近期模型领先至少1次，本期切换到近期参数。'
            : '近期模型未领先，继续采用稳定参数。'}</p>
      </aside>
      <div className="azo-vector-hero" role="group" aria-labelledby="azo-vector-current">
        <div>
          <span className="pso-eyebrow">第 {current.targetNo} 期 · 旧版单年向量对照</span>
          <h2 id="azo-vector-current">旧版向量杀 3 肖</h2>
          {current.vectorDecision && current.vector ? <p className="azo-vector-version">本期采用{vectorLabels[current.vectorDecision.scheme]}
            {current.vector.windows.length !== ZODIAC_VECTOR_WINDOWS.length ? ' · 使用 24 期窗口' : ''}</p> : null}
          {current.vector ? <div className="azo-vector-picks" role="group" aria-label="旧版向量排除的三个生肖">
            {current.vector.selected.map(zodiac => <strong key={zodiac}>{zodiac}<small>肖</small></strong>)}
          </div> : <p className="azo-empty-pick">需要前 {lookback} 期完整生肖数据及至少 {minimumNeighbors} 个历史近邻。</p>}
        </div>
        <dl className="azo-vector-streaks" aria-label="旧版向量杀 3 肖连错统计">
          <div><dt>当前连错</dt><dd>{streakValue(data.vectorStreak.current)}</dd></div>
          <div><dt>近 20 期内最长</dt><dd>{streakValue(data.vectorStreak.recentLongest)}</dd></div>
          <div><dt>全历史最长</dt><dd>{streakValue(data.vectorStreak.allLongest)}</dd></div>
        </dl>
        {current.vectorDecision ? <VectorSwitchComparison decision={current.vectorDecision}/> : null}
      </div>
    </section>

    <section className="pso-panel">
      <div className="azo-section-head"><div><h2>模型与切换规则</h2></div><span className="azo-rule-pill">原方案最近 15 期 · 领先 1 次切换</span></div>
      <div className="azo-models">
        <article className={current.choice === 'stable' ? 'is-active' : ''}>
          <span>稳定模型</span><strong>5期走势 / 60个邻居</strong><p>使用第53期以来的全局生肖比例作为基准，参数变化较慢。</p>
        </article>
        <article className={current.choice === 'recent' ? 'is-active' : ''}>
          <span>近期模型</span><strong>5期走势 / 50个邻居</strong><p>使用最近80期生肖比例作为基准，对近期阶段变化更敏感。</p>
        </article>
        <article className="azo-model-now">
          <span>本期实际参数</span><strong>{currentConfig ? `${currentConfig.neighbors}个相似样本` : '暂不可用'}</strong><p>{current.switched ? '本期发生模型切换。' : '本期延续当前判断。'} 排名只使用目标期之前的数据。</p>
        </article>
        <article className="azo-vector-model">
          <span>旧版独立向量杀 3 肖（仅 2026 当年库）</span><strong>近 {ZODIAC_VECTOR_SWITCH_WINDOW} 期领先切换</strong>
          <p>按号码类别对齐生肖映射。12、24、36 期各建 {dimensions} 维向量，每个窗口匹配最多 {neighbors} 个历史近邻。</p>
          <p>学习版根据前 {ZODIAC_VECTOR_FEEDBACK_WINDOW} 期结果调整窗口权重。短线版另按 {ZODIAC_VECTOR_SHORT_HALF_LIFE} 期半衰期给近期近邻更高权重。</p>
        </article>
      </div>
      {current.vector ? <VectorDetails vector={current.vector}/> : null}
    </section>

    <section className="pso-panel">
      <h2>历史回测对照（2026 · 151 期起）</h2>
      <p className="pso-muted">当期特别码生肖落在所排除的生肖之外，记为成功。每期严格只使用该期之前的开奖记录回放。</p>
      <div className="azo-summary-grid azo-overall-grid-6">
        <article className="azo-stat azo-cross-stat is-a6">
          <span>向量 A6 · 三窗秩共识</span>
          <VectorScore data={data.a6Total} label="A6 · 3 肖不中" />
          <PositionStrip positions={data.a6Total.positions} highlightIndex={1} />
          <p>跨年全库 K=64、间隔≥3、每球归一、强避 5 码肖，三窗名次求和。</p>
        </article>
        <article className="azo-stat azo-cross-stat is-a3">
          <span>向量 A3 · 大近邻 K96</span>
          <VectorScore data={data.a3Total} label="A3 · 3 肖不中" />
          <PositionStrip positions={data.a3Total.positions} highlightIndex={1} />
          <p>跨年全库 K=96、间隔≥3、每球归一、强避 5 码肖，偏中间位单杀。</p>
        </article>
        <article className="azo-stat azo-vector-model">
          <span>旧版自动切换向量 · 151 期起</span><VectorScore data={data.vectorTotal}/>
          <PositionStrip positions={data.vectorPositions} highlightIndex={1} />
          {data.vectorComparison.count ? <p>同期 {data.vectorComparison.count} 期，学习版 {data.vectorComparison.learningWins} 期，短线版 {data.vectorComparison.shortWins} 期。</p> : null}
          {data.vectorTrial.count ? <p>第 {ZODIAC_VECTOR_TRIAL_START} 期起对照 {data.vectorTrial.count} 期，自动切换 {data.vectorTrial.vectorWins} 期。</p> : null}
        </article>
        <SummaryCard label="15期自适应 · 排除观察" data={data.total} positions={data.adaptivePositions} note="原规则零改动" />
        <SummaryCard label="固定稳定模型 · 151期起" data={data.stableTotal} note="始终使用60个相似样本" />
        <SummaryCard label="固定近期模型 · 151期起" data={data.recentTotal} note="始终使用最近80期基准" />
      </div>
    </section>

    <section className="pso-panel">
      <h2>分阶段观察</h2>
      <div className="azo-summary-grid azo-phase-grid">
        {data.ranges.map(range => <SummaryCard key={range.label} label={range.label} data={range} a6={range.a6} a3={range.a3} vector={range.vector} />)}
      </div>
    </section>

    <section className="pso-panel">
      <h2>滚动窗口</h2>
      <p className="pso-muted">按最近已开奖记录取窗口，各方案只统计能计算的期次。</p>
      <div className="azo-summary-grid azo-window-grid">
        {data.windows.map(window => <SummaryCard key={window.window} label={`最近 ${window.window} 条记录`} data={window} a6={window.a6} a3={window.a3} vector={window.vector} />)}
      </div>
    </section>

    <section className="pso-panel">
      <div className="pso-record-head">
        <div><h2>逐期预测与结果</h2></div>
        <label>显示范围 <select value={filter} onChange={event => { setFilter(event.target.value); setLimit(35); }} aria-label="显示范围">
          <option value="all">全部记录</option>
          <option value="a6-failures">仅 A6 3肖失败</option>
          <option value="a6-mid-failures">仅 A6 中间位失败</option>
          <option value="a3-failures">仅 A3 3肖失败</option>
          <option value="a3-mid-failures">仅 A3 中间位失败</option>
          <option value="vector-failures">仅旧向量 3 肖失败</option>
          <option value="failures">仅排除观察 2 肖失败</option>
          <option value="switches">仅切换期</option>
          <option value="recent">采用近期模型</option>
        </select></label>
      </div>
      <div className="pso-table-wrap" tabIndex={0} aria-label="自适应和向量逐期对照">
        <table className="azo-table">
          <thead>
            <tr>
              <th>目标期</th>
              <th>阶段</th>
              <th>采用模型</th>
              <th>2肖</th>
              <th>＋1肖</th>
              <th>实际特别码</th>
              <th>排除观察(2/3肖)</th>
              <th>向量 A6 (中位高亮)</th>
              <th>A6 结果</th>
              <th>向量 A3 (中位高亮)</th>
              <th>A3 结果</th>
              <th>旧向量 3 肖</th>
              <th>旧向量结果</th>
            </tr>
          </thead>
          <tbody>
            {visibleRows.slice(0, limit).map(row => (
              <tr key={row.targetNo} className={row.twoSuccess === false ? 'pso-failure' : row.switched ? 'azo-switch-row' : ''}>
                <td>{data.year}-{String(row.targetNo).padStart(3, '0')}</td>
                <td>{phase(row.targetNo)}</td>
                <td><span className={`azo-model-tag ${row.choice === 'recent' ? 'is-recent' : ''}`}>{modelLabel(row.choice)}</span>{row.switched ? <small className="azo-switch">切换</small> : null}</td>
                <td className="azo-table-picks">{row.selected.slice(0, 2).join(' · ') || '—'}</td>
                <td className="azo-table-plus">{row.selected[2] ?? '—'}</td>
                <td>{row.actual ? `${String(row.actual.specialNumber).padStart(2, '0')} · ${row.actual.zodiac}肖` : '待开奖'}</td>
                <td><ResultText value={row.twoSuccess} /> / <ResultText value={row.threeSuccess} /></td>
                <td><CrossPickCell picks={row.crossVector?.a6.selected ?? null} actualZodiac={row.actual?.zodiac} /></td>
                <td><ResultText value={row.a6Success} settled={!!row.actual} /></td>
                <td><CrossPickCell picks={row.crossVector?.a3.selected ?? null} actualZodiac={row.actual?.zodiac} /></td>
                <td><ResultText value={row.a3Success} settled={!!row.actual} /></td>
                <td className="azo-vector-cell">{row.vector?.selected.join(' · ') ?? '—'}</td>
                <td><ResultText value={row.vectorSuccess} settled={!!row.actual} /></td>
              </tr>
            ))}
            {visibleRows.length === 0 ? <tr><td colSpan={13}>当前范围暂无记录。</td></tr> : null}
          </tbody>
        </table>
      </div>
      <div className="pso-record-footer">
        <span>显示 {Math.min(limit, visibleRows.length)} / {visibleRows.length} 条</span>
        {limit < visibleRows.length ? <button onClick={() => setLimit(value => value + 50)}>再显示 50 条</button> : null}
      </div>
    </section>
  </>;
}

export default function AdaptiveZodiacObservationPage() {
  const [data, setData] = useState<AdaptiveZodiacObservation | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [refreshKey, setRefreshKey] = useState(0);
  const [updatedAt, setUpdatedAt] = useState('');
  const lastSnapshot = useRef<string | null>(null);

  useEffect(() => {
    const refreshWhenVisible = () => {
      if (document.visibilityState === 'visible') setRefreshKey(value => value + 1);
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
        // Fetch full cross-year history so A6 and A3 can leverage 2023~2026 slot vectors;
        // the 15-period adaptive observation still filters strictly to 2026 without modification.
        const response = await fetch('/api/history', {cache: 'no-store', signal: controller.signal});
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const snapshot = await response.text();
        if (!controller.signal.aborted) {
          if (snapshot !== lastSnapshot.current) {
            setData(buildAdaptiveZodiacObservation(JSON.parse(snapshot)));
            lastSnapshot.current = snapshot;
          }
          setUpdatedAt(new Date().toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai'}));
        }
      } catch (reason) {
        if (controller.signal.reason === 'timeout') setError('读取超时');
        else if (!controller.signal.aborted) setError(reason instanceof Error ? reason.message : '读取失败');
      } finally {
        window.clearTimeout(timeout);
        if (!controller.signal.aborted || controller.signal.reason === 'timeout') setLoading(false);
      }
    }
    void load();
    return () => {window.clearTimeout(timeout); controller.abort();};
  }, [refreshKey]);

  return <main className="pso-page azo-page"><div className="pso-shell">
    <header className="pso-head">
      <div>
        <span className="pso-eyebrow">2026 · 特别码生肖</span>
        <h1>生肖观察 · 向量 A6 / A3 ＆ 自适应排除</h1>
        <p>新增跨年全库向量 A6（三窗秩共识）与向量 A3（K96 大近邻），并保留原 15 期自适应排除观察与旧版向量对照。</p>
      </div>
      <nav className="azo-history-actions" aria-label="开奖更新">
        <Link to="/history">去同步开奖</Link>
        <button disabled={loading} onClick={() => setRefreshKey(value => value + 1)}>{loading ? '检查中…' : '刷新数据'}</button>
      </nav>
    </header>
    {loading && !data ? <div className="pso-message" role="status">正在读取跨年开奖记录并逐期回算…</div> : null}
    {error ? <div className="pso-message pso-error" role="alert">加载失败：{error}。可点击刷新数据重试。</div> : null}
    {data && data.validCount === 0 ? <div className="pso-message">暂无有效的2026年特别码生肖数据。</div> : null}
    {data && data.validCount > 0 ? <ObservationContent data={data} /> : null}
    {data ? <footer className="pso-footer">最近检查 {updatedAt} · 跨年样本 {data.crossYearCount} 期 · 2026 最新期号 {data.latestNo ?? '—'} · A6/A3 已回测 {data.a6Total.count} 期</footer> : null}
  </div></main>;
}
