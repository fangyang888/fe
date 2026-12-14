"""`idiom_studio.web_app` — 历史名人成语由来短视频专属导演工作台（默认端口 8098）。

启动命令：
  uv run python -m langgraph_py.idiom_studio.web_app --port 8098
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile
import threading
import time
from typing import Any
import uuid

from pydantic import BaseModel
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from ..k12_tutor.tts import DEFAULT_AUDIO_CACHE_DIR
from ..story_studio.douyin_helper import prefill_douyin_creator_draft
from ..story_studio.video_providers import DEFAULT_CHROME_CDP_URL, check_chrome_cdp_ready
from .clip_generator import IdiomClipManager
from .exporter import STAGE_HTML_PATH, IdiomVideoExporter, bind_idiom_tts
from .host_library import IdiomHostLibrary
from .pipeline import list_idiom_publish_bundles, run_idiom_pipeline
from .schemas import (
    DEFAULT_IDIOM_ASSETS_DIR,
    IDIOM_CATEGORY_LABELS,
    IDIOM_DIRECTOR_STYLE_SPECS,
    IDIOM_VOICE_SPECS,
    IdiomCategory,
    IdiomDirectorStyle,
    IdiomEpisode,
    IdiomHostPersonaId,
    IdiomVoicePreset,
    auto_select_idiom_host_persona,
)
from .topics_bank import VIRAL_IDIOM_TOPICS
from .writer import IdiomWriter


class WriteScriptReq(BaseModel):
    topic: str
    category: str = IdiomCategory.BATTLE_GLORY.value
    host_persona: str | None = None
    director_style: str = IdiomDirectorStyle.EPIC_CRIMSON_GOLD.value
    voice_preset: str = IdiomVoicePreset.WARM_HISTORIAN.value
    source_notes: str = ""
    use_tts: bool = True
    force_refresh: bool = False


class UpdateSceneReq(BaseModel):
    episode_id: str
    scene_id: str
    narration: str | None = None
    visual_prompt_en: str | None = None
    scene_tag: str | None = None
    use_host_camera: bool | None = None


class RunPipelineReq(BaseModel):
    topic: str
    category: str = IdiomCategory.BATTLE_GLORY.value
    host_persona: str | None = None
    director_style: str = IdiomDirectorStyle.EPIC_CRIMSON_GOLD.value
    voice_preset: str = IdiomVoicePreset.WARM_HISTORIAN.value
    source_notes: str = ""
    video_mode: str = "instant_scroll"  # "google_flow" | "instant_scroll"
    use_tts: bool = True
    force_refresh_script: bool = False


class GenerateHostClipsReq(BaseModel):
    persona_id: str = IdiomHostPersonaId.SCHOLAR_QING.value
    overwrite: bool = False


class SingleSceneFlowReq(BaseModel):
    episode_id: str
    scene_id: str
    overwrite: bool = True


class DouyinPrefillReq(BaseModel):
    bundle_dir: str
    dry_run: bool = False


INDEX_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8" />
<meta name="viewport" content="width=device-width, initial-scale=1.0" />
<title>历史名人成语由来 · 国风短视频导演工作台</title>
<style>
  :root {
    --bg: #120d0b;
    --panel: #1b1411;
    --panel-2: #241b17;
    --border: #3a2b23;
    --gold: #f5c451;
    --seal: #c81e2b;
    --jade: #34d399;
    --text: #faf3e6;
    --muted: #b6a595;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: radial-gradient(circle at 20% 0%, #2c1812 0%, #120d0b 52%, #0a0706 100%);
    color: var(--text);
    font-family: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    min-height: 100vh;
    padding: 16px 20px 44px;
  }
  .wrap { max-width: 1480px; margin: 0 auto; }
  .topbar {
    display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px;
    padding: 14px 18px;
    background: linear-gradient(90deg, rgba(44,22,16,0.94), rgba(27,20,17,0.95));
    border: 1px solid rgba(245,196,81,0.34);
    border-radius: 14px;
    margin-bottom: 14px;
  }
  .brand { display: flex; align-items: center; gap: 12px; }
  .brand-title { font-size: 18px; font-weight: 900; color: var(--gold); letter-spacing: 0.6px; }
  .brand-sub { font-size: 12px; color: var(--muted); margin-top: 2px; }
  .row { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
  .card {
    background: var(--panel);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 16px;
    margin-bottom: 14px;
  }
  .card-title {
    font-size: 14px; font-weight: 800; color: var(--gold);
    margin-bottom: 10px; display: flex; align-items: center; justify-content: space-between; gap: 8px;
  }
  .btn {
    border: 1px solid var(--border);
    background: var(--panel-2);
    color: var(--text);
    padding: 8px 14px;
    border-radius: 10px;
    font-size: 13px;
    font-weight: 700;
    cursor: pointer;
    transition: all 0.15s;
  }
  .btn:hover { border-color: var(--gold); color: #fff; }
  .btn:disabled { opacity: 0.5; cursor: not-allowed; }
  .btn-gold {
    background: linear-gradient(135deg, #d97706, #f5c451);
    color: #191006; border: none;
  }
  .btn-gold:hover { filter: brightness(1.07); color: #120b03; }
  .btn-seal {
    background: linear-gradient(135deg, #991b1b, #c81e2b);
    color: #fff; border: none;
  }
  .btn-seal:hover { filter: brightness(1.1); }
  .btn-jade {
    background: linear-gradient(135deg, #047857, #10b981);
    color: #fff; border: none;
  }
  .btn-sm { padding: 5px 10px; font-size: 12px; border-radius: 8px; }
  input[type="text"], select, textarea {
    background: #130e0c;
    color: var(--text);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 9px 12px;
    font-size: 13px;
    outline: none;
  }
  input[type="text"]:focus, select:focus, textarea:focus { border-color: var(--gold); }
  .status-pill {
    font-size: 12px; padding: 6px 12px; border-radius: 999px;
    background: #211815; border: 1px solid var(--border); color: var(--muted);
  }
  .tabs { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 10px; }
  .tab {
    padding: 5px 12px; border-radius: 999px; font-size: 12px; font-weight: 700;
    background: #211815; border: 1px solid var(--border); color: var(--muted); cursor: pointer;
  }
  .tab.active {
    background: rgba(245,196,81,0.18); border-color: var(--gold); color: var(--gold);
  }
  .topics-grid {
    display: grid; grid-template-columns: repeat(auto-fill, minmax(295px, 1fr)); gap: 8px;
    max-height: 225px; overflow-y: auto; padding-right: 4px;
  }
  .topic-chip {
    background: #211815; border: 1px solid var(--border); border-radius: 10px;
    padding: 9px 11px; cursor: pointer; text-align: left; transition: 0.15s;
  }
  .topic-chip:hover { border-color: var(--gold); background: #2a1e19; }
  .topic-chip .t-head { display: flex; align-items: center; justify-content: space-between; gap: 6px; margin-bottom: 3px; }
  .topic-chip .t-idiom { font-size: 13.5px; font-weight: 900; color: var(--gold); }
  .topic-chip .t-celeb { font-size: 11px; padding: 2px 7px; border-radius: 999px; background: rgba(200,30,43,0.22); color: #fda4af; font-weight: 700; }
  .topic-chip .t-hook { font-size: 11.5px; color: var(--muted); line-height: 1.35; }

  .hosts-grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 12px; }
  @media (max-width: 920px) { .hosts-grid { grid-template-columns: 1fr; } }
  .host-card {
    display: flex; gap: 12px; align-items: center;
    background: #211815; border: 1.5px solid var(--border); border-radius: 12px; padding: 10px 12px;
    cursor: pointer; transition: all 0.16s;
  }
  .host-card:hover { border-color: rgba(245,196,81,0.55); }
  .host-card.active {
    border-color: var(--gold);
    background: linear-gradient(135deg, rgba(245,196,81,0.14), rgba(33,24,21,0.96));
  }
  .host-avatar {
    width: 58px; height: 96px; border-radius: 8px; object-fit: cover; flex-shrink: 0;
    border: 1px solid rgba(245,196,81,0.38); background: #140e0c;
    display: flex; align-items: center; justify-content: center; font-size: 24px;
  }
  .main-grid { display: grid; grid-template-columns: 340px 1fr; gap: 16px; align-items: start; }
  @media (max-width: 980px) { .main-grid { grid-template-columns: 1fr; } }
  .phone-frame {
    width: 300px; height: 533px; margin: 0 auto;
    border-radius: 22px; overflow: hidden;
    border: 2px solid rgba(245,196,81,0.42);
    box-shadow: 0 18px 46px rgba(0,0,0,0.72);
    background: #000;
  }
  .phone-frame iframe { width: 100%; height: 100%; border: none; display: block; }
  .archive-preview {
    background: linear-gradient(155deg, rgba(251,244,226,0.10), rgba(33,24,21,0.94));
    border: 1px solid rgba(245,196,81,0.35);
    border-radius: 12px;
    padding: 12px 14px;
    margin-bottom: 12px;
    font-size: 12.5px;
    line-height: 1.55;
  }
  .scene-list { display: flex; flex-direction: column; gap: 10px; max-height: 540px; overflow-y: auto; padding-right: 4px; }
  .scene-card { background: #211815; border: 1px solid var(--border); border-radius: 12px; padding: 12px; }
  .scene-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; margin-bottom: 6px; }
  .badge { font-size: 11px; font-weight: 800; padding: 3px 8px; border-radius: 6px; background: rgba(245,196,81,0.16); color: var(--gold); }
  .badge-seal { background: rgba(200,30,43,0.22); color: #fda4af; }
  .badge-ok { background: rgba(52,211,153,0.18); color: #6ee7b7; }
  .scene-narr { width: 100%; min-height: 52px; resize: vertical; margin: 4px 0 8px; font-size: 13px; line-height: 1.45; }
  .scene-prompt { width: 100%; min-height: 44px; resize: vertical; font-size: 11.5px; color: var(--muted); }
  .progress-bar { width: 100%; height: 8px; background: #291e19; border-radius: 999px; overflow: hidden; margin: 8px 0; }
  .progress-fill { height: 100%; width: 0%; background: linear-gradient(90deg, #c81e2b, #f5c451); transition: width 0.25s; }
  .log-box {
    background: #100b0a; border: 1px solid var(--border); border-radius: 10px;
    padding: 10px; font-family: ui-monospace, Menlo, monospace; font-size: 11.5px;
    color: #e2d5c8; max-height: 170px; overflow-y: auto; white-space: pre-wrap; line-height: 1.45;
  }
  .bundle-row {
    display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
    background: #211815; border: 1px solid var(--border); border-radius: 12px; padding: 12px 14px;
    margin-bottom: 8px;
  }
</style>
</head>
<body>
<div class="wrap">
  <div class="topbar">
    <div class="brand">
      <div style="font-size:28px;">📜</div>
      <div>
        <div class="brand-title">历史名人成语由来 · 国风短视频导演工作台</div>
        <div class="brand-sub">端口 8098 · data/idiom_studio_assets/ · 60秒全年龄名人成语结构 · 四字书法拆解 + 成语档案卡 · 抖音 4 件套</div>
      </div>
    </div>
    <div class="row">
      <span id="chromePill" class="status-pill">Chrome 未检测</span>
      <button class="btn btn-sm" onclick="checkChrome()">🔗 检测本机 Chrome（Flow / 抖音）</button>
    </div>
  </div>

  <!-- 1. 名人成语爆款选题库 + 创作参数 -->
  <div class="card">
    <div class="card-title">
      <span>一、选择家喻户晓的「历史名人 × 成语」选题（16 篇权威史料库 / 支持自由输入）</span>
      <span style="font-size:12px;color:var(--muted);">全年龄通吃 · 50–70s 黄金完播节奏</span>
    </div>
    <div class="tabs" id="catTabs"></div>
    <div class="topics-grid" id="topicsGrid"></div>

    <div class="row" style="margin-top:12px;">
      <input type="text" id="topicInput" style="flex:1;min-width:260px;" placeholder="输入任意历史名人与成语，如：项羽·破釜沉舟 / 曹操·望梅止渴 / 苏轼·胸有成竹…" />
      <select id="categorySelect"></select>
      <select id="styleSelect"></select>
      <select id="voiceSelect"></select>
    </div>

    <div class="hosts-grid" id="hostsGrid" style="margin-top:12px;"></div>

    <div class="row" style="margin-top:8px;">
      <button class="btn btn-gold" id="btnWrite" onclick="writeScript(false)">✍️ 1. AI 生成分镜脚本</button>
      <button class="btn" id="btnRewrite" onclick="writeScript(true)">🔄 强制重写剧本</button>
      <button class="btn btn-jade" id="btnInstantExport" onclick="runPipeline('instant_scroll')">⚡ 2A. 0积分极速出片（国风丹青画布）</button>
      <button class="btn btn-seal" id="btnFlowExport" onclick="runPipeline('google_flow')">🎬 2B. Google Flow 精装大片出片</button>
      <label style="font-size:12px;color:var(--muted);display:flex;align-items:center;gap:6px;">
        <input type="checkbox" id="useTtsCheck" checked /> 启用 Gemini 免费国风配音
      </label>
    </div>

    <div class="progress-bar"><div class="progress-fill" id="jobFill"></div></div>
    <div class="log-box" id="logBox">就绪：点击上方任意名人成语选题，或输入自定义成语，一键生成 60 秒分镜脚本与成片。</div>
  </div>

  <!-- 2. 9:16 舞台预览 + 逐幕分镜编辑 -->
  <div class="main-grid">
    <div class="card">
      <div class="card-title">
        <span>二、9:16 国风舞台实时预览</span>
        <span id="epDurBadge" class="badge">-- 秒</span>
      </div>
      <div class="phone-frame">
        <iframe id="stageIframe" src="/stage.html"></iframe>
      </div>
      <div class="row" style="justify-content:center;margin-top:10px;">
        <button class="btn btn-sm btn-gold" onclick="togglePlay()">▶ 播放 / 暂停</button>
        <button class="btn btn-sm" onclick="seekPhase('decode')">🖋️ 看四字拆解幕</button>
        <button class="btn btn-sm" onclick="seekPhase('card_outro')">📇 看成语档案卡</button>
      </div>
      <input type="range" id="timeSlider" min="0" max="1000" value="0" style="width:100%;margin-top:8px;" oninput="onSlide(this.value)" />
      <div style="text-align:center;font-size:11.5px;color:var(--muted);margin-top:4px;" id="timeText">0.0s / 0.0s</div>
    </div>

    <div class="card">
      <div class="card-title">
        <span id="epTitleLabel">三、分镜脚本与成语档案（支持逐幕修改台词与 Flow Prompt）</span>
        <span id="epIdLabel" style="font-size:11.5px;color:var(--muted);"></span>
      </div>
      <div class="archive-preview" id="archivePreview">尚未加载剧集</div>
      <div class="scene-list" id="sceneList"></div>
    </div>
  </div>

  <!-- 3. 成品抖音 4 件套发布包 -->
  <div class="card">
    <div class="card-title">
      <span>四、成品与抖音 4 件套发布包（MP4 / 国风封面 / SRT 字幕 / 爆款文案与置顶评论）</span>
      <button class="btn btn-sm" onclick="refreshBundles()">🔄 刷新成品列表</button>
    </div>
    <div id="bundlesList"><div style="font-size:12.5px;color:var(--muted);">暂无成品，点击上方「0积分极速出片」或「Flow 精装出片」即可生成。</div></div>
  </div>
</div>

<script>
let BOOT = null;
let CURRENT_EP = null;
let SELECTED_CAT = 'all';
let SELECTED_PERSONA = 'host_a_scholar_qing';
let PLAYING = false;
let PLAY_T_MS = 0;
let PLAY_LAST_TS = 0;
let STAGE_TOTAL_MS = 1000;
let POLL_TIMER = null;

function appendLog(line) {
  const el = document.getElementById('logBox');
  el.textContent += (el.textContent ? '\n' : '') + line;
  el.scrollTop = el.scrollHeight;
}
function setProgress(pct) {
  document.getElementById('jobFill').style.width = `${Math.max(0, Math.min(100, pct || 0))}%`;
}

async function bootstrap() {
  const r = await fetch('/api/bootstrap');
  BOOT = await r.json();

  // 分类下拉与标签
  const catSel = document.getElementById('categorySelect');
  catSel.innerHTML = Object.entries(BOOT.categories)
    .map(([k, v]) => `<option value="${k}">${v}</option>`).join('');

  const styleSel = document.getElementById('styleSelect');
  styleSel.innerHTML = Object.entries(BOOT.styles)
    .map(([k, v]) => `<option value="${k}">${v.label}</option>`).join('');

  const voiceSel = document.getElementById('voiceSelect');
  voiceSel.innerHTML = Object.entries(BOOT.voices)
    .map(([k, v]) => `<option value="${k}">${v.label}</option>`).join('');

  renderCategoryTabs();
  renderTopics();
  renderHosts();
  if (BOOT.sample_episode) {
    loadEpisodeToUI(BOOT.sample_episode);
  }
  refreshBundles();
}

function renderCategoryTabs() {
  const wrap = document.getElementById('catTabs');
  const entries = [['all', '🌟 全部 16 篇'], ...Object.entries(BOOT.categories)];
  wrap.innerHTML = entries.map(([k, label]) =>
    `<button class="tab ${SELECTED_CAT === k ? 'active' : ''}" onclick="selectCat('${k}')">${label}</button>`
  ).join('');
}

function selectCat(k) {
  SELECTED_CAT = k;
  renderCategoryTabs();
  renderTopics();
}

function renderTopics() {
  const grid = document.getElementById('topicsGrid');
  const rows = SELECTED_CAT === 'all'
    ? BOOT.topics
    : BOOT.topics.filter(t => t.category === SELECTED_CAT);
  grid.innerHTML = rows.map(t => `
    <div class="topic-chip" onclick='pickTopic(${JSON.stringify(t.id)})'>
      <div class="t-head">
        <span class="t-idiom">${t.idiom}</span>
        <span class="t-celeb">${t.dynasty} · ${t.celebrity}</span>
      </div>
      <div class="t-hook">${t.hook_preview}</div>
    </div>
  `).join('');
}

function pickTopic(id) {
  const t = BOOT.topics.find(x => x.id === id);
  if (!t) return;
  document.getElementById('topicInput').value = t.topic;
  document.getElementById('categorySelect').value = t.category;
  document.getElementById('styleSelect').value = t.recommended_style;
  document.getElementById('voiceSelect').value = t.recommended_voice;
  appendLog(`📌 已选定名人成语：${t.celebrity} · 《${t.idiom}》（出处：${t.source}）`);
}

function renderHosts() {
  const grid = document.getElementById('hostsGrid');
  grid.innerHTML = (BOOT.personas || []).map(p => `
    <div class="host-card ${SELECTED_PERSONA === p.id ? 'active' : ''}" onclick="selectPersona('${p.id}')">
      ${p.portrait_ready
        ? `<img class="host-avatar" src="${p.portrait_url}" alt="${p.name}" />`
        : `<div class="host-avatar">🎭</div>`}
      <div style="flex:1;min-width:0;">
        <div style="font-size:13px;font-weight:800;color:var(--gold);">${p.code} · ${p.name}</div>
        <div style="font-size:11.5px;color:var(--muted);margin:3px 0 6px;">${p.tagline}</div>
        <div style="font-size:11px;color:${p.ready_count > 0 ? '#6ee7b7' : '#fbbf24'};">
          通用动作库：${p.ready_count}/${p.total_slots}（0 积分复用）
        </div>
        <div style="margin-top:6px;">
          <button class="btn btn-sm" onclick="event.stopPropagation(); genHostClips('${p.id}')">🎬 生成 4 个通用动作</button>
        </div>
      </div>
    </div>
  `).join('');
}

function selectPersona(pid) {
  SELECTED_PERSONA = pid;
  renderHosts();
}

function loadEpisodeToUI(ep) {
  CURRENT_EP = ep;
  document.getElementById('topicInput').value = ep.topic || '';
  document.getElementById('categorySelect').value = ep.category || 'battle_glory';
  document.getElementById('styleSelect').value = ep.director_style || 'epic_crimson_gold';
  document.getElementById('voiceSelect').value = ep.voice_preset || 'warm_historian';
  SELECTED_PERSONA = ep.host_persona || SELECTED_PERSONA;
  renderHosts();

  const totalSec = ((ep.scenes || []).reduce((a, s) => a + (s.duration_ms || 7000), 0) / 1000).toFixed(1);
  document.getElementById('epDurBadge').textContent = `${totalSec} 秒 · ${(ep.scenes || []).length} 幕`;
  document.getElementById('epTitleLabel').textContent = `三、${ep.title || ep.idiom}`;
  document.getElementById('epIdLabel').textContent = ep.episode_id || '';

  const c = ep.idiom_card || {};
  const bdHtml = (c.literal_breakdown || []).map(b => `<span class="badge" style="margin-right:6px;">${b.term}：${b.meaning}</span>`).join('');
  document.getElementById('archivePreview').innerHTML = `
    <div style="display:flex;justify-content:space-between;flex-wrap:wrap;gap:6px;margin-bottom:6px;">
      <strong style="font-size:15px;color:var(--gold);">${c.idiom || ep.idiom} <span style="font-size:12px;color:var(--muted);">${c.pinyin || ''}</span></strong>
      <span class="badge badge-seal">${c.dynasty || ep.dynasty} · ${c.celebrity || ep.celebrity} · ${c.source || ''}</span>
    </div>
    <div style="margin-bottom:4px;"><strong>原意：</strong>${c.original_meaning || ''}</div>
    <div style="margin-bottom:6px;"><strong>今义：</strong>${c.modern_meaning || ''}</div>
    <div>${bdHtml}</div>
  `;

  const list = document.getElementById('sceneList');
  list.innerHTML = (ep.scenes || []).map(sc => `
    <div class="scene-card" id="card_${sc.scene_id}">
      <div class="scene-head">
        <div class="row">
          <span class="badge">第 ${sc.seq_no} 幕 · ${sc.phase}</span>
          <span class="badge badge-seal">${sc.sfx}</span>
          <span class="badge ${sc.clip_url ? 'badge-ok' : ''}">${sc.visual_source || 'scroll_canvas'} · ${(sc.duration_ms / 1000).toFixed(1)}s</span>
        </div>
        <div class="row">
          <button class="btn btn-sm" onclick="jumpToScene('${sc.scene_id}')">👁 预览本幕</button>
          <button class="btn btn-sm" onclick="saveScene('${sc.scene_id}')">💾 保存修改</button>
          <button class="btn btn-sm btn-seal" onclick="genSingleFlow('${sc.scene_id}')">🎬 Flow 单幕</button>
        </div>
      </div>
      <textarea class="scene-narr" id="narr_${sc.scene_id}">${sc.narration || ''}</textarea>
      <textarea class="scene-prompt" id="prompt_${sc.scene_id}">${sc.visual_prompt_en || ''}</textarea>
    </div>
  `).join('');

  syncEpisodeToStage();
}

function syncEpisodeToStage() {
  const iframe = document.getElementById('stageIframe');
  const win = iframe.contentWindow;
  if (!win || !win.__IDIOM_STAGE__ || !CURRENT_EP) {
    setTimeout(syncEpisodeToStage, 200);
    return;
  }
  const info = win.__IDIOM_STAGE__.loadEpisode(CURRENT_EP);
  STAGE_TOTAL_MS = Math.max(1000, info.totalMs || 1000);
  document.getElementById('timeSlider').max = STAGE_TOTAL_MS;
  PLAY_T_MS = 0;
  renderStageAt(0);
}

function renderStageAt(tMs) {
  const win = document.getElementById('stageIframe').contentWindow;
  if (win && win.__IDIOM_STAGE__) {
    win.__IDIOM_STAGE__.renderAt(tMs, { livePreview: PLAYING });
  }
  document.getElementById('timeSlider').value = Math.min(STAGE_TOTAL_MS, Math.max(0, tMs));
  document.getElementById('timeText').textContent = `${(tMs / 1000).toFixed(1)}s / ${(STAGE_TOTAL_MS / 1000).toFixed(1)}s`;
}

function onSlide(v) {
  PLAY_T_MS = Number(v || 0);
  renderStageAt(PLAY_T_MS);
}

function jumpToScene(sceneId) {
  if (!CURRENT_EP) return;
  let cursor = 0;
  for (const sc of CURRENT_EP.scenes || []) {
    if (sc.scene_id === sceneId) {
      PLAY_T_MS = cursor + Math.min(1800, Math.floor((sc.duration_ms || 5000) * 0.45));
      renderStageAt(PLAY_T_MS);
      return;
    }
    cursor += sc.duration_ms || 7000;
  }
}

function seekPhase(phase) {
  if (!CURRENT_EP) return;
  let cursor = 0;
  for (const sc of CURRENT_EP.scenes || []) {
    if (sc.phase === phase) {
      PLAY_T_MS = cursor + Math.floor((sc.duration_ms || 6000) * 0.65);
      renderStageAt(PLAY_T_MS);
      return;
    }
    cursor += sc.duration_ms || 7000;
  }
}

function togglePlay() {
  PLAYING = !PLAYING;
  if (PLAYING) {
    PLAY_LAST_TS = performance.now();
    requestAnimationFrame(tickPlay);
  }
}

function tickPlay(now) {
  if (!PLAYING) return;
  const dt = now - PLAY_LAST_TS;
  PLAY_LAST_TS = now;
  PLAY_T_MS = (PLAY_T_MS + dt) % STAGE_TOTAL_MS;
  renderStageAt(PLAY_T_MS);
  requestAnimationFrame(tickPlay);
}

async function writeScript(forceRefresh) {
  const topic = document.getElementById('topicInput').value.trim();
  if (!topic) return alert('请先选择或输入名人成语选题');
  appendLog(`✍️ 正在生成剧本：${topic}…`);
  setProgress(25);
  const r = await fetch('/api/write_script', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      topic,
      category: document.getElementById('categorySelect').value,
      host_persona: SELECTED_PERSONA,
      director_style: document.getElementById('styleSelect').value,
      voice_preset: document.getElementById('voiceSelect').value,
      use_tts: document.getElementById('useTtsCheck').checked,
      force_refresh: forceRefresh,
    }),
  });
  const data = await r.json();
  if (!r.ok) {
    appendLog(`❌ 编剧失败：${data.error || r.statusText}`);
    return;
  }
  loadEpisodeToUI(data.episode);
  setProgress(100);
  appendLog(`✅ 剧本就绪：${data.episode.title}（${data.episode.scenes.length} 幕）`);
}

async function saveScene(sceneId) {
  if (!CURRENT_EP) return;
  const narration = document.getElementById(`narr_${sceneId}`).value;
  const visual_prompt_en = document.getElementById(`prompt_${sceneId}`).value;
  const r = await fetch('/api/update_scene', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      episode_id: CURRENT_EP.episode_id,
      scene_id: sceneId,
      narration,
      visual_prompt_en,
    }),
  });
  const data = await r.json();
  if (r.ok && data.episode) {
    loadEpisodeToUI(data.episode);
    appendLog(`💾 已保存第 ${sceneId} 幕修改`);
  }
}

async function runPipeline(videoMode) {
  const topic = document.getElementById('topicInput').value.trim();
  if (!topic) return alert('请先选择或输入名人成语选题');
  appendLog(`🚀 启动全自动流水线（mode=${videoMode}）…`);
  setProgress(8);
  const r = await fetch('/api/run_pipeline', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      topic,
      category: document.getElementById('categorySelect').value,
      host_persona: SELECTED_PERSONA,
      director_style: document.getElementById('styleSelect').value,
      voice_preset: document.getElementById('voiceSelect').value,
      video_mode: videoMode,
      use_tts: document.getElementById('useTtsCheck').checked,
      force_refresh_script: false,
    }),
  });
  const data = await r.json();
  if (!r.ok) return appendLog(`❌ 启动失败：${data.error}`);
  pollJob(data.job_id);
}

async function genHostClips(personaId) {
  appendLog(`🎬 启动主讲人通用动作库生成：${personaId}…`);
  const r = await fetch('/api/generate_host_clips', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ persona_id: personaId, overwrite: false }),
  });
  const data = await r.json();
  if (!r.ok) return appendLog(`❌ 启动失败：${data.error}`);
  pollJob(data.job_id);
}

async function genSingleFlow(sceneId) {
  if (!CURRENT_EP) return;
  appendLog(`🎬 启动单幕 Google Flow 生成：${sceneId}…`);
  const r = await fetch('/api/generate_scene_flow', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ episode_id: CURRENT_EP.episode_id, scene_id: sceneId, overwrite: true }),
  });
  const data = await r.json();
  if (!r.ok) return appendLog(`❌ 启动失败：${data.error}`);
  pollJob(data.job_id);
}

function pollJob(jobId) {
  if (POLL_TIMER) clearInterval(POLL_TIMER);
  let lastLen = 0;
  POLL_TIMER = setInterval(async () => {
    const r = await fetch(`/api/jobs/${jobId}`);
    if (!r.ok) return;
    const job = await r.json();
    const logs = job.logs || [];
    for (let i = lastLen; i < logs.length; i++) appendLog(logs[i]);
    lastLen = logs.length;
    setProgress(job.progress || 0);
    if (job.status === 'done' || job.status === 'failed') {
      clearInterval(POLL_TIMER);
      POLL_TIMER = null;
      if (job.result && job.result.episode) loadEpisodeToUI(job.result.episode);
      refreshBundles();
      bootstrapHostsOnly();
    }
  }, 1200);
}

async function bootstrapHostsOnly() {
  const r = await fetch('/api/bootstrap');
  if (!r.ok) return;
  const data = await r.json();
  BOOT.personas = data.personas;
  renderHosts();
}

async function checkChrome() {
  const pill = document.getElementById('chromePill');
  pill.textContent = '检测中…';
  const r = await fetch('/api/chrome_status');
  const d = await r.json();
  if (d.ready) {
    pill.textContent = `已直连 Chrome ✅ (${d.cdp_url})`;
    pill.style.color = '#6ee7b7';
  } else {
    pill.textContent = 'Chrome 未开启远程调试（仅影响 Flow 与抖音草稿）';
    pill.style.color = '#fbbf24';
  }
}

async function refreshBundles() {
  const r = await fetch('/api/bundles');
  const d = await r.json();
  const wrap = document.getElementById('bundlesList');
  const rows = d.bundles || [];
  if (!rows.length) {
    wrap.innerHTML = '<div style="font-size:12.5px;color:var(--muted);">暂无成品，点击上方出片按钮即可生成。</div>';
    return;
  }
  wrap.innerHTML = rows.map(b => `
    <div class="bundle-row">
      <div style="flex:1;min-width:240px;">
        <div style="font-size:14px;font-weight:800;color:var(--gold);">${b.title}</div>
        <div style="font-size:11.5px;color:var(--muted);margin-top:3px;">
          ${b.bundle_name} · ${b.size_mb} MB · QA: ${b.qa_passed ? '✅ 通过' : '⚠️ 需复查'} · ${b.updated_at}
        </div>
      </div>
      <div class="row">
        <a class="btn btn-sm" href="${b.video_url}" target="_blank">▶ 看成片 MP4</a>
        <a class="btn btn-sm" href="${b.cover_url}" target="_blank">🖼 看海报封面</a>
        <button class="btn btn-sm btn-gold" onclick='prefillDouyin(${JSON.stringify(b.bundle_dir)})'>📤 一键填抖音草稿</button>
      </div>
    </div>
  `).join('');
}

async function prefillDouyin(bundleDir) {
  appendLog(`📤 正在连接本机 Chrome 自动填写抖音草稿（不会自动点发布）…`);
  const r = await fetch('/api/douyin_prefill', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ bundle_dir: bundleDir, dry_run: false }),
  });
  const d = await r.json();
  if (r.ok && d.ok) {
    appendLog(`✅ 抖音草稿已自动填好，请切换 Chrome 核对后手动点击发布！`);
  } else {
    appendLog(`⚠️ 抖音草稿填写失败：${d.error || JSON.stringify(d)}`);
  }
}

bootstrap();
</script>
</body>
</html>
"""


def create_idiom_studio_app(
    *,
    assets_dir: Path | str = DEFAULT_IDIOM_ASSETS_DIR,
    use_llm: bool = True,
) -> Starlette:
    root = Path(assets_dir)
    episodes_dir = root / "episodes"
    hosts_dir = root / "hosts"
    host_clips_dir = root / "host_clips"
    clips_dir = root / "clips"
    sfx_dir = root / "sfx"
    bgm_dir = root / "bgm"
    publish_dir = root / "publish"
    for d in (episodes_dir, hosts_dir, host_clips_dir, clips_dir, sfx_dir, bgm_dir, publish_dir, DEFAULT_AUDIO_CACHE_DIR):
        d.mkdir(parents=True, exist_ok=True)

    writer = IdiomWriter(episodes_dir=episodes_dir, use_llm=use_llm)
    host_library = IdiomHostLibrary(hosts_dir=hosts_dir, host_clips_dir=host_clips_dir)
    clip_manager = IdiomClipManager(clips_dir=clips_dir, host_library=host_library)
    exporter = IdiomVideoExporter(
        publish_dir=publish_dir,
        clips_dir=clips_dir,
        sfx_dir=sfx_dir,
        bgm_dir=bgm_dir,
    )
    exporter.clip_manager = clip_manager

    executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="idiom_job_")
    jobs_lock = threading.Lock()
    jobs: dict[str, dict[str, Any]] = {}

    def _new_job(kind: str) -> str:
        jid = uuid.uuid4().hex[:10]
        with jobs_lock:
            jobs[jid] = {
                "job_id": jid,
                "kind": kind,
                "status": "running",
                "progress": 5,
                "logs": [],
                "result": None,
                "error": None,
                "created_at": time.time(),
            }
        return jid

    def _update_job(jid: str, *, log: str | None = None, progress: int | None = None, status: str | None = None, result: Any = None, error: str | None = None) -> None:
        with jobs_lock:
            j = jobs.get(jid)
            if not j:
                return
            if log:
                j["logs"].append(log)
            if progress is not None:
                j["progress"] = progress
            if status:
                j["status"] = status
            if result is not None:
                j["result"] = result
            if error is not None:
                j["error"] = error

    async def homepage(_: Request) -> HTMLResponse:
        return HTMLResponse(INDEX_HTML)

    async def stage_page(_: Request) -> FileResponse:
        return FileResponse(STAGE_HTML_PATH)

    async def api_bootstrap(_: Request) -> JSONResponse:
        sample = writer.write(
            VIRAL_IDIOM_TOPICS[0]["topic"],
            category=IdiomCategory.BATTLE_GLORY,
            director_style=IdiomDirectorStyle.EPIC_CRIMSON_GOLD,
            voice_preset=IdiomVoicePreset.EPIC_STORYTELLER,
            force_refresh=False,
        ) if not writer.list_cached_episodes(limit=1) else None
        if sample is None:
            cached_list = writer.list_cached_episodes(limit=1)
            sample = writer.load_episode(cached_list[0]["episode_id"]) if cached_list else None
        if sample is not None:
            sample = clip_manager.bind_existing_clips(sample)
        return JSONResponse(
            {
                "topics": VIRAL_IDIOM_TOPICS,
                "categories": IDIOM_CATEGORY_LABELS,
                "styles": IDIOM_DIRECTOR_STYLE_SPECS,
                "voices": IDIOM_VOICE_SPECS,
                "personas": host_library.list_personas(),
                "cached_episodes": writer.list_cached_episodes(limit=24),
                "sample_episode": sample.model_dump() if sample else None,
            }
        )

    async def api_write_script(req: Request) -> JSONResponse:
        try:
            body = WriteScriptReq.model_validate(await req.json())
            ep = writer.write(
                body.topic,
                category=body.category,
                host_persona=body.host_persona,
                director_style=body.director_style,
                voice_preset=body.voice_preset,
                source_notes=body.source_notes,
                force_refresh=body.force_refresh,
            )
            if body.use_tts:
                ep = bind_idiom_tts(ep, use_tts=True)
            ep = clip_manager.bind_existing_clips(ep)
            writer.save_episode(ep)
            return JSONResponse({"ok": True, "episode": ep.model_dump()})
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def api_update_scene(req: Request) -> JSONResponse:
        try:
            body = UpdateSceneReq.model_validate(await req.json())
            ep = writer.load_episode(body.episode_id)
            if ep is None:
                return JSONResponse({"ok": False, "error": f"找不到剧集：{body.episode_id}"}, status_code=404)
            found = False
            for sc in ep.scenes:
                if sc.scene_id == body.scene_id:
                    if body.narration is not None:
                        sc.narration = body.narration.strip()
                    if body.visual_prompt_en is not None:
                        sc.visual_prompt_en = body.visual_prompt_en.strip()
                    if body.scene_tag is not None:
                        sc.scene_tag = body.scene_tag.strip()[:8]
                    if body.use_host_camera is not None:
                        sc.use_host_camera = body.use_host_camera
                    found = True
                    break
            if not found:
                return JSONResponse({"ok": False, "error": f"找不到分镜：{body.scene_id}"}, status_code=404)
            ep = clip_manager.bind_existing_clips(ep)
            writer.save_episode(ep)
            return JSONResponse({"ok": True, "episode": ep.model_dump()})
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def api_run_pipeline(req: Request) -> JSONResponse:
        try:
            body = RunPipelineReq.model_validate(await req.json())
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

        jid = _new_job("pipeline")

        def _worker() -> None:
            try:
                stage_pct = {"write_script": 18, "generate_clips": 48, "synthesize_audio": 68, "export_and_mix": 92}

                def _cb(stage: str, msg: str) -> None:
                    _update_job(jid, log=f"[{stage}] {msg}", progress=stage_pct.get(stage, 50))

                res = run_idiom_pipeline(
                    body.topic,
                    category=body.category,
                    host_persona=body.host_persona or auto_select_idiom_host_persona(body.category).value,
                    director_style=body.director_style,
                    voice_preset=body.voice_preset,
                    source_notes=body.source_notes,
                    video_mode=body.video_mode,
                    use_tts=body.use_tts,
                    force_refresh_script=body.force_refresh_script,
                    cdp_url=DEFAULT_CHROME_CDP_URL,
                    log_cb=_cb,
                )
                _update_job(jid, status="done", progress=100, result=res, log="🎉 全流程执行完成！")
            except Exception as exc:
                _update_job(jid, status="failed", error=str(exc), log=f"❌ 流水线异常：{exc}")

        executor.submit(_worker)
        return JSONResponse({"ok": True, "job_id": jid})

    async def api_generate_host_clips(req: Request) -> JSONResponse:
        try:
            body = GenerateHostClipsReq.model_validate(await req.json())
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)
        jid = _new_job("host_clips")

        def _worker() -> None:
            try:
                rep = host_library.generate_host_action_clips(
                    body.persona_id,
                    overwrite=body.overwrite,
                    cdp_url=DEFAULT_CHROME_CDP_URL,
                    progress_cb=lambda i, n, m: _update_job(jid, log=m, progress=int(round(i / max(1, n) * 95))),
                )
                _update_job(jid, status="done", progress=100, result=rep)
            except Exception as exc:
                _update_job(jid, status="failed", error=str(exc), log=f"❌ 主讲人动作生成失败：{exc}")

        executor.submit(_worker)
        return JSONResponse({"ok": True, "job_id": jid})

    async def api_generate_scene_flow(req: Request) -> JSONResponse:
        try:
            body = SingleSceneFlowReq.model_validate(await req.json())
            ep = writer.load_episode(body.episode_id)
            if ep is None:
                return JSONResponse({"ok": False, "error": f"找不到剧集：{body.episode_id}"}, status_code=404)
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

        jid = _new_job("scene_flow")

        def _worker() -> None:
            try:
                rep = clip_manager.generate_clips_via_flow(
                    ep,
                    scene_ids=[body.scene_id],
                    overwrite=body.overwrite,
                    cdp_url=DEFAULT_CHROME_CDP_URL,
                    progress_cb=lambda i, n, m: _update_job(jid, log=m, progress=60),
                )
                updated = clip_manager.bind_existing_clips(ep)
                writer.save_episode(updated)
                _update_job(jid, status="done", progress=100, result={"report": rep, "episode": updated.model_dump()})
            except Exception as exc:
                _update_job(jid, status="failed", error=str(exc), log=f"❌ 单幕 Flow 生成失败：{exc}")

        executor.submit(_worker)
        return JSONResponse({"ok": True, "job_id": jid})

    async def api_upload_scene_clip(req: Request) -> JSONResponse:
        try:
            form = await req.form()
            ep_id = str(form.get("episode_id") or "")
            scene_id = str(form.get("scene_id") or "")
            up = form.get("file")
            if not ep_id or not scene_id or up is None:
                return JSONResponse({"ok": False, "error": "缺少 episode_id / scene_id / file"}, status_code=400)
            ep = writer.load_episode(ep_id)
            if ep is None:
                return JSONResponse({"ok": False, "error": "剧集不存在"}, status_code=404)
            data = await up.read()  # type: ignore[union-attr]
            with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tf:
                tf.write(data)
                tmp_p = Path(tf.name)
            try:
                clip_manager.import_scene_clip(ep_id, scene_id, tmp_p)
            finally:
                tmp_p.unlink(missing_ok=True)
            ep = clip_manager.bind_existing_clips(ep)
            writer.save_episode(ep)
            return JSONResponse({"ok": True, "episode": ep.model_dump()})
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def api_job_status(req: Request) -> JSONResponse:
        jid = req.path_params["job_id"]
        with jobs_lock:
            j = jobs.get(jid)
        if not j:
            return JSONResponse({"ok": False, "error": "任务不存在"}, status_code=404)
        return JSONResponse(j)

    async def api_chrome_status(_: Request) -> JSONResponse:
        try:
            ready = bool(check_chrome_cdp_ready(DEFAULT_CHROME_CDP_URL))
        except Exception:
            ready = False
        return JSONResponse({"ready": ready, "cdp_url": DEFAULT_CHROME_CDP_URL})

    async def api_bundles(_: Request) -> JSONResponse:
        return JSONResponse({"bundles": list_idiom_publish_bundles(publish_dir)})

    async def api_douyin_prefill(req: Request) -> JSONResponse:
        try:
            body = DouyinPrefillReq.model_validate(await req.json())
            rep = prefill_douyin_creator_draft(
                Path(body.bundle_dir),
                cdp_url=DEFAULT_CHROME_CDP_URL,
                dry_run=body.dry_run,
            )
            return JSONResponse({"ok": True, "report": rep})
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    routes = [
        Route("/", homepage),
        Route("/stage.html", stage_page),
        Route("/api/bootstrap", api_bootstrap),
        Route("/api/write_script", api_write_script, methods=["POST"]),
        Route("/api/update_scene", api_update_scene, methods=["POST"]),
        Route("/api/run_pipeline", api_run_pipeline, methods=["POST"]),
        Route("/api/generate_host_clips", api_generate_host_clips, methods=["POST"]),
        Route("/api/generate_scene_flow", api_generate_scene_flow, methods=["POST"]),
        Route("/api/upload_scene_clip", api_upload_scene_clip, methods=["POST"]),
        Route("/api/jobs/{job_id}", api_job_status),
        Route("/api/chrome_status", api_chrome_status),
        Route("/api/bundles", api_bundles),
        Route("/api/douyin_prefill", api_douyin_prefill, methods=["POST"]),
        Mount("/idiom_assets", StaticFiles(directory=str(root)), name="idiom_assets"),
        Mount("/k12_audio", StaticFiles(directory=str(DEFAULT_AUDIO_CACHE_DIR)), name="k12_audio"),
    ]
    return Starlette(routes=routes)


def main() -> None:
    parser = argparse.ArgumentParser(description="历史名人成语由来短视频导演工作台（端口 8098）")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8098)
    parser.add_argument("--assets-dir", default=str(DEFAULT_IDIOM_ASSETS_DIR))
    parser.add_argument("--no-llm", action="store_true", help="禁用在线 LLM，仅用内置高质量样板剧本")
    args = parser.parse_args()

    import uvicorn

    app = create_idiom_studio_app(assets_dir=args.assets_dir, use_llm=not args.no_llm)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
