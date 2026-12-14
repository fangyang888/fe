"""`mystery_studio.web_app` — 暗黑历史阳谋 & 细思极恐冷知识 专属导演工作台（默认端口 8096）。

启动命令：
  uv run python -m langgraph_py.mystery_studio.web_app --port 8096
"""

from __future__ import annotations

import argparse
import asyncio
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

from ..k12_tutor.tts import DEFAULT_AUDIO_CACHE_DIR, build_default_tts
from ..story_studio.douyin_helper import prefill_douyin_creator_draft
from ..story_studio.video_providers import DEFAULT_CHROME_CDP_URL, check_chrome_cdp_ready
from .clip_generator import MysteryClipManager
from .exporter import STAGE_HTML_PATH, MysteryVideoExporter, bind_mystery_tts
from .host_library import MysteryHostLibrary
from .pipeline import list_mystery_publish_bundles, run_mystery_pipeline
from .schemas import (
    CATEGORY_LABELS,
    DEFAULT_MYSTERY_ASSETS_DIR,
    DEFAULT_MYSTERY_CLIPS_DIR,
    DEFAULT_MYSTERY_EPISODES_DIR,
    DEFAULT_MYSTERY_HOST_CLIPS_DIR,
    DEFAULT_MYSTERY_HOSTS_DIR,
    DEFAULT_MYSTERY_PUBLISH_DIR,
    DIRECTOR_STYLE_SPECS,
    MYSTERY_VOICE_SPECS,
    DirectorStyle,
    HostPersonaId,
    MysteryCategory,
    MysteryEpisode,
    MysteryVoicePreset,
    auto_select_host_persona,
)
from .topics_bank import VIRAL_MYSTERY_TOPICS
from .writer import MysteryWriter


class WriteScriptReq(BaseModel):
    topic: str
    category: str = MysteryCategory.YANGMOU.value
    host_persona: str | None = None
    director_style: str = DirectorStyle.DARK_INK_CINEMA.value
    voice_preset: str = MysteryVoicePreset.DEEP_STORYTELLER.value
    source_notes: str = ""
    use_tts: bool = True
    force_refresh: bool = False


class RunPipelineReq(BaseModel):
    topic: str
    category: str = MysteryCategory.YANGMOU.value
    host_persona: str | None = None
    director_style: str = DirectorStyle.DARK_INK_CINEMA.value
    voice_preset: str = MysteryVoicePreset.DEEP_STORYTELLER.value
    source_notes: str = ""
    video_mode: str = "google_flow"  # "google_flow" | "instant_cinema"
    use_tts: bool = True
    force_refresh_script: bool = False


class GenerateHostClipsReq(BaseModel):
    persona_id: str = HostPersonaId.STRATEGIST_A.value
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
<title>暗黑历史阳谋 & 细思极恐 · 专属短视频工作台</title>
<style>
  :root {
    --bg: #08080c;
    --panel: #111118;
    --panel-2: #171722;
    --border: #272738;
    --gold: #f5c451;
    --crimson: #e11d48;
    --text: #f3f0e8;
    --muted: #9494a8;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    background: radial-gradient(circle at 20% 0%, #1c1114 0%, #08080c 48%, #050508 100%);
    color: var(--text);
    font-family: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", sans-serif;
    min-height: 100vh;
    padding: 16px 20px 44px;
  }
  .wrap { max-width: 1460px; margin: 0 auto; }
  .topbar {
    display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 12px;
    padding: 14px 18px;
    background: linear-gradient(90deg, rgba(24,14,17,0.92), rgba(15,15,24,0.94));
    border: 1px solid rgba(245,196,81,0.28);
    border-radius: 14px;
    margin-bottom: 14px;
  }
  .brand { display: flex; align-items: center; gap: 12px; }
  .brand-title { font-size: 18px; font-weight: 900; color: var(--gold); letter-spacing: 0.5px; }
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
    margin-bottom: 10px; display: flex; align-items: center; justify-content: space-between;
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
    color: #140f06;
    border: none;
  }
  .btn-gold:hover { filter: brightness(1.08); color: #0a0702; }
  .btn-crimson {
    background: linear-gradient(135deg, #9f1239, #e11d48);
    color: #fff;
    border: none;
  }
  .btn-crimson:hover { filter: brightness(1.1); }
  .btn-blue {
    background: linear-gradient(135deg, #1d4ed8, #2563eb);
    color: #fff;
    border: none;
  }
  .btn-sm { padding: 5px 10px; font-size: 12px; border-radius: 8px; }
  input[type="text"], select, textarea {
    background: #0c0c12;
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
    background: #14141e; border: 1px solid var(--border); color: var(--muted);
  }
  .tabs { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 10px; }
  .tab {
    padding: 5px 12px; border-radius: 999px; font-size: 12px; font-weight: 700;
    background: #14141e; border: 1px solid var(--border); color: var(--muted); cursor: pointer;
  }
  .tab.active {
    background: rgba(245,196,81,0.16); border-color: var(--gold); color: var(--gold);
  }
  .topics-grid {
    display: grid; grid-template-columns: repeat(auto-fill, minmax(290px, 1fr)); gap: 8px;
    max-height: 220px; overflow-y: auto; padding-right: 4px;
  }
  .hosts-grid {
    display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin-bottom: 12px;
  }
  @media (max-width: 920px) { .hosts-grid { grid-template-columns: 1fr; } }
  .host-card {
    display: flex; gap: 12px; align-items: center;
    background: #14141e; border: 1.5px solid var(--border); border-radius: 12px; padding: 10px 12px;
    cursor: pointer; transition: all 0.16s;
  }
  .host-card:hover { border-color: rgba(245,196,81,0.55); background: #191825; }
  .host-card.active {
    border-color: var(--gold);
    background: linear-gradient(135deg, rgba(245,196,81,0.12), rgba(20,20,30,0.96));
    box-shadow: 0 0 0 1px rgba(245,196,81,0.28);
  }
  .host-thumb {
    width: 62px; height: 110px; border-radius: 8px; object-fit: cover; flex-shrink: 0;
    border: 1px solid rgba(245,196,81,0.35); background: #09090e;
  }
  .topic-chip {
    background: #14141e; border: 1px solid var(--border); border-radius: 10px;
    padding: 9px 11px; cursor: pointer; text-align: left; transition: 0.15s;
  }
  .topic-chip:hover { border-color: var(--gold); background: #1a1824; }
  .topic-chip .t-title { font-size: 12.5px; font-weight: 800; color: #f6f3ec; line-height: 1.35; }
  .topic-chip .t-hook { font-size: 11px; color: var(--muted); margin-top: 4px; line-height: 1.35; }
  .main-grid {
    display: grid; grid-template-columns: 340px 1fr; gap: 16px; align-items: start;
  }
  @media (max-width: 980px) { .main-grid { grid-template-columns: 1fr; } }
  .phone-frame {
    width: 300px; height: 533px; margin: 0 auto;
    border-radius: 22px; overflow: hidden;
    border: 2px solid rgba(245,196,81,0.38);
    box-shadow: 0 18px 46px rgba(0,0,0,0.75);
    background: #000;
  }
  .phone-frame iframe { width: 100%; height: 100%; border: none; display: block; }
  .scene-list { display: flex; flex-direction: column; gap: 10px; max-height: 580px; overflow-y: auto; padding-right: 4px; }
  .scene-card {
    background: #14141e; border: 1px solid var(--border); border-radius: 12px; padding: 12px;
  }
  .scene-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; margin-bottom: 6px; }
  .badge {
    font-size: 11px; font-weight: 800; padding: 3px 8px; border-radius: 6px;
    background: rgba(245,196,81,0.16); color: var(--gold);
  }
  .badge-red { background: rgba(225,29,72,0.18); color: #fb7185; }
  .badge-ok { background: rgba(34,197,94,0.16); color: #4ade80; }
  .scene-narr { font-size: 13.5px; line-height: 1.5; color: #f6f3ec; margin: 4px 0 8px; }
  .scene-prompt { font-size: 11px; color: var(--muted); background: #0c0c12; padding: 6px 8px; border-radius: 8px; line-height: 1.4; }
  .progress-bar { width: 100%; height: 8px; background: #1e1e2c; border-radius: 999px; overflow: hidden; margin: 8px 0; }
  .progress-fill { height: 100%; width: 0%; background: linear-gradient(90deg, #e11d48, #f5c451); transition: width 0.25s; }
  .log-box {
    background: #09090e; border: 1px solid var(--border); border-radius: 10px;
    padding: 10px; font-family: ui-monospace, Menlo, monospace; font-size: 11.5px;
    color: #cbd5e1; max-height: 170px; overflow-y: auto; white-space: pre-wrap; line-height: 1.45;
  }
  .bundle-row {
    display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap;
    background: #14141e; border: 1px solid var(--border); border-radius: 12px; padding: 12px 14px;
    margin-bottom: 8px;
  }
  .modal-mask {
    position: fixed; inset: 0; background: rgba(0,0,0,0.75);
    display: none; align-items: center; justify-content: center; z-index: 99; padding: 20px;
  }
  .modal-box {
    background: #13131d; border: 1px solid var(--gold); border-radius: 14px;
    max-width: 680px; width: 100%; padding: 18px; max-height: 84vh; overflow-y: auto;
  }
</style>
</head>
<body>
<div class="wrap">
  <div class="topbar">
    <div class="brand">
      <div style="font-size:28px;">♟️</div>
      <div>
        <div class="brand-title">暗黑历史阳谋 &amp; 细思极恐 · 专属工作台</div>
        <div class="brand-sub">独立目录 data/mystery_studio_assets/ · 40秒高完播悬疑结构 · 暗黑水墨 Flow 电影镜头 · 抖音 4 件套一键草稿</div>
      </div>
    </div>
    <div class="row">
      <div class="status-pill" id="chromeStatus">⚪ 正在检测 Chrome 直连状态…</div>
      <button class="btn btn-blue btn-sm" onclick="connectChrome()">🔗 连接我当前 Chrome</button>
    </div>
  </div>

  <!-- 0. 历史主讲人 IP 与通用动作库 -->
  <div class="card">
    <div class="card-title">
      <span>🎭 历史主讲人 IP（自动路由：历史阳谋 → 方案 A 执棋谋士 · 冷知识/秘闻 → 方案 C 锦衣密档官 · 也可点击手动切换）</span>
      <span style="font-size:11.5px;color:var(--muted);font-weight:500;">每个人物只需 Flow 生成一次 4 个通用动作，以后每集 0 积分无限复用 + 锁死人物脸型！</span>
    </div>
    <div class="hosts-grid" id="hostsGrid"></div>
    <div id="hostPipeBox" style="display:none;margin-top:10px;">
      <div id="hostPipeStatus" style="font-size:13px;font-weight:800;color:var(--gold);">⏳ 准备生成主讲人通用动作…</div>
      <div class="progress-bar"><div class="progress-fill" id="hostPipeFill"></div></div>
      <div class="log-box" id="hostPipeLog"></div>
    </div>
  </div>

  <!-- 1. 爆款选题库 + 一键控制台 -->
  <div class="card">
    <div class="card-title">
      <span>📜 第一步：挑选 16 个高完播爆款选题（或输入你自己的历史阳谋/冷知识）</span>
      <span style="font-size:11.5px;color:var(--muted);font-weight:500;">建议新号前 10 条统一暗黑古风 + 40 秒内，快速锁死高价值历史悬疑标签</span>
    </div>

    <div class="tabs" id="catTabs">
      <div class="tab active" onclick="filterTopics('all', this)">🔥 全部 (16)</div>
      <div class="tab" onclick="filterTopics('yangmou', this)">♟️ 历史顶级阳谋</div>
      <div class="tab" onclick="filterTopics('eerie_trivia', this)">🕯️ 细思极恐冷知识</div>
      <div class="tab" onclick="filterTopics('idiom_truth', this)">📜 成语暗黑原意</div>
      <div class="tab" onclick="filterTopics('ancient_weird', this)">🗡️ 古代偏门人性局</div>
    </div>
    <div class="topics-grid" id="topicsGrid"></div>

    <div class="row" style="margin-top:12px;">
      <input type="text" id="topicInput" style="flex:1;min-width:260px;" placeholder="输入选题，例如：汉武帝推恩令：30字圣旨没死一兵一卒，让诸侯抢着自拆…" />
      <select id="categorySel">
        <option value="yangmou">♟️ 历史顶级阳谋</option>
        <option value="eerie_trivia">🕯️ 细思极恐冷知识</option>
        <option value="idiom_truth">📜 成语暗黑原意</option>
        <option value="ancient_weird">🗡️ 古代偏门人性局</option>
      </select>
      <select id="styleSel">
        <option value="dark_ink_cinema">🎬 暗黑水墨电影风（默认主力）</option>
        <option value="candlelight_court">🕯️ 烛火宫廷权谋风（长安质感）</option>
        <option value="misty_folklore">🌫️ 冷雾志怪悬疑风（冷知识）</option>
        <option value="crimson_archive">📜 鎏金暗红档案风（成语揭秘）</option>
      </select>
      <select id="voiceSel">
        <option value="deep_storyteller">🎙️ 低沉权谋说书人（推荐）</option>
        <option value="cold_investigator">🎙️ 冷静悬疑档案官</option>
        <option value="eerie_midnight">🎙️ 深夜冷雾讲古人</option>
      </select>
      <select id="videoModeSel">
        <option value="google_flow">🎬 Google Flow 暗黑电影动态镜头（推荐 · 自动锁主讲人）</option>
        <option value="instant_cinema">⚡ 0 积分极速出片（复用主讲人通用动作库 / 9:16 高清定妆运镜）</option>
      </select>
    </div>

    <div style="margin-top:8px;">
      <textarea id="notesInput" rows="2" style="width:100%;resize:vertical;" placeholder="📖 可选史料/真相要点（点击上方爆款选题卡片会自动填入核实史实，防止 AI 瞎编历史）…"></textarea>
    </div>

    <div class="row" style="margin-top:10px;justify-content:space-between;">
      <div class="row">
        <button class="btn" id="btnWrite" onclick="generateScriptOnly()">✍️ 生成 40 秒悬疑脚本 &amp; 试听配音</button>
        <button class="btn btn-gold" id="btnRunAll" onclick="runFullPipeline()">🚀 一键全自动出片（生成抖音 4 件套）</button>
      </div>
      <label style="font-size:12px;color:var(--muted);display:flex;align-items:center;gap:6px;cursor:pointer;">
        <input type="checkbox" id="forceRefreshChk" /> 强制 AI 重写新剧本（忽略缓存）
      </label>
    </div>

    <div id="pipeBox" style="display:none;margin-top:12px;">
      <div class="row" style="justify-content:space-between;">
        <div id="pipeStatus" style="font-size:13px;font-weight:800;color:var(--gold);">⏳ 准备执行流水线…</div>
        <button class="btn btn-sm btn-crimson" id="btnJumpBundles" style="display:none;" onclick="scrollToBundles()">📦 跳转下方发布包</button>
      </div>
      <div class="progress-bar"><div class="progress-fill" id="pipeFill"></div></div>
      <div class="log-box" id="pipeLog"></div>
    </div>
  </div>

  <!-- 2. 9:16 电影舞台预览 + 6 幕悬疑分镜控制 -->
  <div class="main-grid">
    <div class="card" style="text-align:center;">
      <div class="card-title">
        <span>📱 9:16 暗黑电影实时预览</span>
        <button class="btn btn-sm btn-gold" onclick="playStageAudition()">▶ 试演配音</button>
      </div>
      <div class="phone-frame">
        <iframe id="stageFrame" src="/stage.html"></iframe>
      </div>
      <div id="auditionHint" style="font-size:11.5px;color:var(--muted);margin-top:8px;">点击「▶ 试演配音」可边听低沉说书人配音边看暗金大字节奏</div>
    </div>

    <div class="card">
      <div class="card-title">
        <div>
          <span id="epHeaderTitle">当前剧本：等待生成</span>
          <span id="epDurationBadge" class="badge" style="margin-left:8px;">—</span>
        </div>
        <div class="row">
          <button class="btn btn-sm" onclick="copyCurrentDouyinCopy()">📋 复制抖音文案 + 置顶评论</button>
        </div>
      </div>

      <div id="pinnedCommentBar" style="display:none;background:#1a1316;border:1px solid rgba(225,29,72,0.35);border-radius:10px;padding:8px 12px;margin-bottom:10px;font-size:12px;color:#fecdd3;"></div>
      <div class="scene-list" id="sceneList">
        <div style="color:var(--muted);font-size:13px;padding:20px;text-align:center;">点击上方任意爆款选题卡片，再点「✍️ 生成 40 秒悬疑脚本」即可预览 6 幕悬疑分镜。</div>
      </div>
    </div>
  </div>

  <!-- 3. 抖音 4 件套发布包列表 -->
  <div class="card" id="bundlesSection">
    <div class="card-title">
      <span>📦 已产出暗黑历史 4 件套抖音发布包（MP4 + 暗金封面 + 爆款文案 + 置顶评论 + 字幕 + QA）</span>
      <button class="btn btn-sm" onclick="loadBundles()">🔄 刷新列表</button>
    </div>
    <div id="bundlesList">
      <div style="color:var(--muted);font-size:12.5px;">暂无发布包，点击上方「🚀 一键全自动出片」生成第一条 40 秒悬疑爆款吧！</div>
    </div>
  </div>
</div>

<!-- 文案预览弹窗 -->
<div class="modal-mask" id="copyModal" onclick="if(event.target===this) closeModal()">
  <div class="modal-box">
    <div class="card-title">
      <span>📄 抖音完整发布文案 &amp; 置顶引战评论</span>
      <button class="btn btn-sm" onclick="closeModal()">关闭</button>
    </div>
    <pre id="modalCopyText" style="white-space:pre-wrap;font-size:13px;line-height:1.65;color:#f3f0e8;background:#09090e;padding:14px;border-radius:10px;border:1px solid var(--border);"></pre>
    <div class="row" style="margin-top:12px;justify-content:flex-end;">
      <button class="btn btn-gold btn-sm" onclick="copyModalText()">📋 一键复制全部文案</button>
    </div>
  </div>
</div>

<script>
let allTopics = [];
let allPersonas = [];
let selectedPersonaId = 'host_a_strategist';
let currentEpisode = null;
let auditionAudio = null;
let auditionTimer = null;

async function boot() {
  const res = await fetch('/api/bootstrap');
  const data = await res.json();
  allTopics = data.topics || [];
  allPersonas = data.personas || [];
  if (data.sample_episode && data.sample_episode.host_persona) {
    selectedPersonaId = data.sample_episode.host_persona;
  }
  renderPersonas();
  renderTopics('all');
  if (data.sample_episode) {
    setEpisode(data.sample_episode);
  }
  await checkChromePassive();
  await loadBundles();
}

function renderPersonas() {
  const el = document.getElementById('hostsGrid');
  if (!el) return;
  el.innerHTML = allPersonas.map(p => {
    const active = p.id === selectedPersonaId ? 'active' : '';
    const ok = p.ready_slots >= p.total_slots;
    return `
      <div class="host-card ${active}" onclick="selectPersona('${esc(p.id)}')">
        <img class="host-thumb" src="${esc(p.portrait_url)}" alt="${esc(p.name)}" />
        <div style="flex:1;min-width:0;">
          <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
            <span class="badge">${esc(p.code)}</span>
            <span style="font-weight:900;font-size:14px;color:#fff;">${esc(p.name)}</span>
          </div>
          <div style="font-size:11.5px;color:var(--muted);margin-top:4px;line-height:1.35;">${esc(p.tagline)}</div>
          <div style="margin-top:8px;display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap;">
            <span class="badge ${ok ? 'badge-ok' : ''}">通用动作库 ${p.ready_slots}/${p.total_slots}</span>
            <button class="btn btn-sm btn-gold" onclick="event.stopPropagation(); generateHostFlowClips('${esc(p.id)}', this)">
              🎬 Flow 生成 4 动作
            </button>
          </div>
        </div>
      </div>
    `;
  }).join('');
}

function selectPersona(pid) {
  selectedPersonaId = pid;
  const p = allPersonas.find(x => x.id === pid);
  if (p) {
    if (p.recommended_style) document.getElementById('styleSel').value = p.recommended_style;
    if (p.recommended_voice) document.getElementById('voiceSel').value = p.recommended_voice;
  }
  renderPersonas();
}

async function generateHostFlowClips(pid, btnEl) {
  const old = btnEl.textContent;
  btnEl.disabled = true;
  btnEl.textContent = '⏳ 生成中…';
  const pipeBox = document.getElementById('hostPipeBox');
  const pipeStatus = document.getElementById('hostPipeStatus');
  const pipeFill = document.getElementById('hostPipeFill');
  const pipeLog = document.getElementById('hostPipeLog');
  pipeBox.style.display = 'block';
  pipeFill.style.width = '12%';
  pipeStatus.textContent = '🎬 正在启动 Chrome Google Flow 为主讲人锁脸生成 4 个通用动作（请保持 Chrome 里 Flow 页面打开）…';
  pipeLog.textContent = '[host_flow] 已提交任务，正在连接 Chrome Flow 标签页…';

  try {
    const res = await fetch('/api/hosts/generate_clips', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ persona_id: pid, overwrite: false }),
    });
    const { task_id } = await res.json();
    const poll = setInterval(async () => {
      try {
        const sr = await fetch(`/api/pipeline/status/${task_id}`);
        const st = await sr.json();
        pipeFill.style.width = `${st.progress || 20}%`;
        pipeStatus.textContent = st.status_text || '生成中…';
        pipeLog.textContent = (st.logs || []).join('\n');
        pipeLog.scrollTop = pipeLog.scrollHeight;
        if (st.state === 'done' || st.state === 'error') {
          clearInterval(poll);
          btnEl.disabled = false;
          btnEl.textContent = old;
          const bRes = await fetch('/api/bootstrap');
          const bData = await bRes.json();
          allPersonas = bData.personas || allPersonas;
          renderPersonas();
        }
      } catch (e) {}
    }, 1500);
  } catch (e) {
    btnEl.disabled = false;
    btnEl.textContent = old;
    pipeStatus.textContent = '❌ 启动失败：' + e.message;
  }
}

function renderTopics(cat) {
  const grid = document.getElementById('topicsGrid');
  const items = cat === 'all' ? allTopics : allTopics.filter(t => t.category === cat);
  grid.innerHTML = items.map(t => `
    <div class="topic-chip" onclick='pickTopic(${JSON.stringify(t.id)})'>
      <div class="t-title">${esc(t.topic)}</div>
      <div class="t-hook">🔥 ${esc(t.hook_preview)}</div>
    </div>
  `).join('');
}

function filterTopics(cat, el) {
  document.querySelectorAll('#catTabs .tab').forEach(x => x.classList.remove('active'));
  if (el) el.classList.add('active');
  renderTopics(cat);
}

function pickTopic(id) {
  const t = allTopics.find(x => x.id === id);
  if (!t) return;
  document.getElementById('topicInput').value = t.topic;
  document.getElementById('categorySel').value = t.category;
  document.getElementById('styleSel').value = t.recommended_style || 'dark_ink_cinema';
  document.getElementById('voiceSel').value = t.recommended_voice || 'deep_storyteller';
  document.getElementById('notesInput').value = t.fact_notes || '';
  selectedPersonaId = (t.category === 'yangmou') ? 'host_a_strategist' : 'host_c_archivist';
  renderPersonas();
}

function esc(s) {
  return String(s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

async function checkChromePassive() {
  try {
    const res = await fetch('/api/chrome/status');
    const st = await res.json();
    updateChromePill(st);
  } catch (e) {}
}

async function connectChrome() {
  const pill = document.getElementById('chromeStatus');
  pill.textContent = '⏳ 正在连接你当前 Chrome（如弹窗请点允许）…';
  try {
    const res = await fetch('/api/chrome/connect', { method: 'POST' });
    const st = await res.json();
    updateChromePill(st);
  } catch (e) {
    pill.textContent = '🔴 连接失败：' + e.message;
  }
}

function updateChromePill(st) {
  const pill = document.getElementById('chromeStatus');
  if (st && st.ready) {
    if (st.verified_tabs === false) {
      pill.textContent = '🟡 已检测到你本机 Chrome（点右侧按钮授权连接一次）';
      pill.style.color = '#fde047';
      return;
    }
    const tabs = st.open_tabs ?? st.tabs_count ?? 0;
    const flow = (st.flow_ready || st.has_flow_tab) ? 'Flow ✅' : 'Flow 未开';
    const dy = (st.douyin_ready || st.has_douyin_tab) ? '抖音 ✅' : '抖音 未开';
    pill.textContent = `🟢 已直连 Chrome（${tabs} 标签）| ${flow} | ${dy}`;
    pill.style.color = '#86efac';
  } else {
    pill.textContent = '🟡 尚未直连 Chrome（点右侧按钮直连 Flow 与抖音）';
    pill.style.color = '#fde047';
  }
}

function setEpisode(ep) {
  currentEpisode = ep;
  const totalSec = ((ep.scenes || []).reduce((a, b) => a + (b.duration_ms || 5500), 0) / 1000).toFixed(1);
  document.getElementById('epHeaderTitle').textContent = ep.title || ep.topic;
  document.getElementById('epDurationBadge').textContent = `${(ep.scenes || []).length} 幕 · ${totalSec} 秒`;

  const pinBar = document.getElementById('pinnedCommentBar');
  const pinTxt = ep.douyin_copy && ep.douyin_copy.pinned_comment;
  if (pinTxt) {
    pinBar.style.display = 'block';
    pinBar.innerHTML = `<b>💬 建议发完立刻置顶的评论区引战考题：</b>${esc(pinTxt)}`;
  } else {
    pinBar.style.display = 'none';
  }

  const phaseLabels = { hook: '🔥 0-3s暴击', deadlock: '⛓️ 抛死局', twist: '♟️ 反转扒皮', verdict: '⚡ 降维金句', bait: '💬 评论诱饵' };
  const visualLabels = {
    scene_flow: ['🎬 单幕 Flow 电影镜头', 'badge-ok'],
    host_flow: ['♻️ 主讲人通用 Flow 动作', 'badge-ok'],
    host_portrait: ['🖼️ 9:16 高清主讲人定妆运镜', ''],
    dark_canvas: ['🌫️ 暗黑水墨画布', ''],
  };
  const listEl = document.getElementById('sceneList');
  listEl.innerHTML = (ep.scenes || []).map((sc, idx) => {
    const [vLabel, vCls] = visualLabels[sc.visual_source] || (sc.clip_url ? visualLabels.scene_flow : visualLabels.dark_canvas);
    return `
      <div class="scene-card">
        <div class="scene-head">
          <div class="row" style="gap:6px;">
            <span class="badge">#${sc.seq_no} ${phaseLabels[sc.phase] || sc.phase}</span>
            <span class="badge badge-red">🔊 ${esc(sc.sfx)}</span>
            <span class="badge ${vCls}">${vLabel}</span>
          </div>
          <div class="row" style="gap:6px;">
            <button class="btn btn-sm" onclick="jumpPreviewToScene(${idx})">👁 预览此幕</button>
            <button class="btn btn-sm btn-gold" onclick="generateSingleFlowClip('${esc(sc.scene_id)}')">🎬 Flow ${sc.visual_source === 'scene_flow' ? '重绘' : '生成'}本幕</button>
            <label class="btn btn-sm" style="cursor:pointer;">
              📁 换 MP4
              <input type="file" accept="video/mp4" style="display:none;" onchange="uploadSceneMp4('${esc(sc.scene_id)}', this)" />
            </label>
          </div>
        </div>
        <div class="scene-narr">${esc(sc.narration)}</div>
        <div class="scene-prompt"><b>高亮炸词：</b>${esc((sc.highlight_words || []).join(' / '))} &nbsp;|&nbsp; <b>Flow 电影提示词：</b>${esc(sc.visual_prompt_en)}</div>
      </div>
    `;
  }).join('');

  const frame = document.getElementById('stageFrame');
  const sendToStage = () => {
    try {
      if (frame.contentWindow && frame.contentWindow.__MYSTERY_STAGE__) {
        frame.contentWindow.__MYSTERY_STAGE__.loadEpisode(ep);
      }
    } catch (e) {}
  };
  sendToStage();
  setTimeout(sendToStage, 350);
}

function jumpPreviewToScene(idx) {
  if (!currentEpisode) return;
  let offset = 0;
  for (let i = 0; i < idx; i++) offset += (currentEpisode.scenes[i].duration_ms || 5500);
  const frame = document.getElementById('stageFrame');
  if (frame.contentWindow && frame.contentWindow.__MYSTERY_STAGE__) {
    frame.contentWindow.__MYSTERY_STAGE__.renderAt(offset + 200, { livePreview: true });
  }
}

function stopAudition() {
  if (auditionAudio) { auditionAudio.pause(); auditionAudio = null; }
  if (auditionTimer) { clearInterval(auditionTimer); auditionTimer = null; }
}

async function playStageAudition() {
  if (!currentEpisode || !currentEpisode.scenes || !currentEpisode.scenes.length) return;
  stopAudition();
  const frame = document.getElementById('stageFrame');
  const hint = document.getElementById('auditionHint');
  let offsetMs = 0;
  for (let i = 0; i < currentEpisode.scenes.length; i++) {
    const sc = currentEpisode.scenes[i];
    const startMs = offsetMs;
    const durMs = sc.duration_ms || 5000;
    hint.textContent = `▶ 正在试演第 ${i + 1}/${currentEpisode.scenes.length} 幕：${sc.narration.slice(0, 22)}…`;
    if (frame.contentWindow && frame.contentWindow.__MYSTERY_STAGE__) {
      frame.contentWindow.__MYSTERY_STAGE__.renderAt(startMs + 50, { livePreview: true });
    }
    if (sc.audio_url) {
      await new Promise((resolve) => {
        const audio = new Audio(sc.audio_url);
        auditionAudio = audio;
        const t0 = Date.now();
        auditionTimer = setInterval(() => {
          const elap = Date.now() - t0;
          if (frame.contentWindow && frame.contentWindow.__MYSTERY_STAGE__) {
            frame.contentWindow.__MYSTERY_STAGE__.renderAt(startMs + Math.min(elap, durMs - 10), { livePreview: true });
          }
        }, 120);
        audio.onended = () => { clearInterval(auditionTimer); resolve(); };
        audio.onerror = () => { clearInterval(auditionTimer); resolve(); };
        audio.play().catch(() => { clearInterval(auditionTimer); resolve(); });
      });
    } else {
      await new Promise(r => setTimeout(r, Math.min(2500, durMs)));
    }
    offsetMs += durMs;
  }
  hint.textContent = '✅ 全片 40 秒悬疑试演完成！满意可直接点「🚀 一键全自动出片」';
}

async function generateScriptOnly() {
  const topic = document.getElementById('topicInput').value.trim();
  if (!topic) return alert('请先点击上方爆款选题或输入一个主题');
  const btn = document.getElementById('btnWrite');
  btn.disabled = true;
  btn.textContent = '⏳ 正在写 40 秒悬疑剧本 + 配音…';
  try {
    const res = await fetch('/api/write', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        topic,
        category: document.getElementById('categorySel').value,
        host_persona: selectedPersonaId,
        director_style: document.getElementById('styleSel').value,
        voice_preset: document.getElementById('voiceSel').value,
        source_notes: document.getElementById('notesInput').value.trim(),
        use_tts: true,
        force_refresh: document.getElementById('forceRefreshChk').checked,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || '生成失败');
    setEpisode(data.episode);
  } catch (e) {
    alert('脚本生成失败：' + e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = '✍️ 生成 40 秒悬疑脚本 & 试听配音';
  }
}

async function generateSingleFlowClip(sceneId) {
  if (!currentEpisode) return;
  const pipeBox = document.getElementById('pipeBox');
  const pipeStatus = document.getElementById('pipeStatus');
  const pipeLog = document.getElementById('pipeLog');
  pipeBox.style.display = 'block';
  pipeStatus.textContent = `🎬 正在通过你本机 Chrome Google Flow 生成分镜 ${sceneId}…`;
  pipeLog.textContent = `启动单幕 Flow 生成：${currentEpisode.episode_id} / ${sceneId}（请勿关闭 Chrome 里的 Flow 标签页）…`;
  document.getElementById('pipeFill').style.width = '40%';
  try {
    const res = await fetch('/api/clips/generate_single', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ episode_id: currentEpisode.episode_id, scene_id: sceneId, overwrite: true }),
    });
    const data = await res.json();
    if (!res.ok || !data.ok) throw new Error(data.error || JSON.stringify(data.report || {}));
    document.getElementById('pipeFill').style.width = '100%';
    pipeStatus.textContent = `✅ 分镜 ${sceneId} 暗黑电影镜头已就绪！`;
    pipeLog.textContent += `\n✅ 生成成功，已自动绑定到实时舞台预览！`;
    if (data.episode) setEpisode(data.episode);
  } catch (e) {
    pipeStatus.textContent = `❌ 分镜 ${sceneId} 生成失败`;
    pipeLog.textContent += `\n❌ ${e.message}`;
  }
}

async function uploadSceneMp4(sceneId, inputEl) {
  if (!currentEpisode || !inputEl.files || !inputEl.files[0]) return;
  const fd = new FormData();
  fd.append('episode_id', currentEpisode.episode_id);
  fd.append('scene_id', sceneId);
  fd.append('file', inputEl.files[0]);
  const res = await fetch('/api/clips/upload', { method: 'POST', body: fd });
  const data = await res.json();
  if (!res.ok || !data.ok) {
    alert('导入 MP4 失败：' + (data.error || '未知错误'));
    return;
  }
  if (data.episode) setEpisode(data.episode);
}

async function runFullPipeline() {
  const topic = document.getElementById('topicInput').value.trim();
  if (!topic) return alert('请先选择或输入一个历史阳谋/细思极恐选题');
  const btn = document.getElementById('btnRunAll');
  const pipeBox = document.getElementById('pipeBox');
  const pipeStatus = document.getElementById('pipeStatus');
  const pipeFill = document.getElementById('pipeFill');
  const pipeLog = document.getElementById('pipeLog');
  const btnJump = document.getElementById('btnJumpBundles');

  btn.disabled = true;
  pipeBox.style.display = 'block';
  btnJump.style.display = 'none';
  pipeStatus.textContent = '🚀 正在启动 4 阶段暗黑悬疑出片流水线…';
  pipeFill.style.width = '8%';
  pipeLog.textContent = '';

  try {
    const res = await fetch('/api/pipeline/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        topic,
        category: document.getElementById('categorySel').value,
        host_persona: selectedPersonaId,
        director_style: document.getElementById('styleSel').value,
        voice_preset: document.getElementById('voiceSel').value,
        source_notes: document.getElementById('notesInput').value.trim(),
        video_mode: document.getElementById('videoModeSel').value,
        use_tts: true,
        force_refresh_script: document.getElementById('forceRefreshChk').checked,
      }),
    });
    const { task_id } = await res.json();

    const poll = setInterval(async () => {
      try {
        const sRes = await fetch(`/api/pipeline/status/${task_id}`);
        const st = await sRes.json();
        pipeFill.style.width = `${st.progress || 10}%`;
        pipeStatus.textContent = st.status_text || '执行中…';
        pipeLog.textContent = (st.logs || []).join('\n');
        pipeLog.scrollTop = pipeLog.scrollHeight;

        if (st.state === 'done' || st.state === 'error') {
          clearInterval(poll);
          btn.disabled = false;
          if (st.episode) setEpisode(st.episode);
          if (st.state === 'done') {
            pipeFill.style.width = '100%';
            btnJump.style.display = 'inline-block';
            await loadBundles();
          }
        }
      } catch (e) {}
    }, 1200);
  } catch (e) {
    btn.disabled = false;
    pipeStatus.textContent = '❌ 启动失败：' + e.message;
  }
}

function scrollToBundles() {
  document.getElementById('bundlesSection').scrollIntoView({ behavior: 'smooth' });
}

let cachedBundles = [];
async function loadBundles() {
  const res = await fetch('/api/bundles');
  const data = await res.json();
  cachedBundles = data.bundles || [];
  const el = document.getElementById('bundlesList');
  if (!cachedBundles.length) {
    el.innerHTML = '<div style="color:var(--muted);font-size:12.5px;">暂无发布包，点击上方「🚀 一键全自动出片」即可产出暗黑悬疑抖音 4 件套！</div>';
    return;
  }
  el.innerHTML = cachedBundles.map((b, idx) => `
    <div class="bundle-row">
      <div style="display:flex;align-items:center;gap:12px;">
        <img src="${esc(b.cover_url)}" style="width:44px;height:78px;object-fit:cover;border-radius:6px;border:1px solid var(--border);" onerror="this.style.display='none'" />
        <div>
          <div style="font-weight:800;font-size:13.5px;color:#f6f3ec;">
            ${esc(b.title)}
            <span class="badge ${b.qa_passed ? 'badge-ok' : 'badge-red'}" style="margin-left:6px;">${b.qa_passed ? '● QA 通过' : '▲ QA 警告'}</span>
          </div>
          <div style="font-size:11.5px;color:var(--muted);margin-top:4px;">${esc(b.bundle_dir)} · ${b.size_mb} MB · ${esc(b.updated_at)}</div>
        </div>
      </div>
      <div class="row">
        <a class="btn btn-sm" href="${esc(b.video_url)}" target="_blank" style="text-decoration:none;">🎬 看成片</a>
        <button class="btn btn-sm" onclick="openCopyModal(${idx})">👁 预览文案+置顶评论</button>
        <button class="btn btn-sm btn-gold" onclick="prefillDouyin('${esc(b.bundle_dir)}', this)">📱 填好抖音草稿</button>
      </div>
    </div>
  `).join('');
}

function openCopyModal(idx) {
  const b = cachedBundles[idx];
  if (!b) return;
  document.getElementById('modalCopyText').textContent = b.post_text || '暂无文案';
  document.getElementById('copyModal').style.display = 'flex';
}
function closeModal() { document.getElementById('copyModal').style.display = 'none'; }
function copyModalText() {
  navigator.clipboard.writeText(document.getElementById('modalCopyText').textContent || '');
  alert('✅ 已复制完整抖音文案与置顶评论！');
}
function copyCurrentDouyinCopy() {
  if (!currentEpisode || !currentEpisode.douyin_copy) return alert('请先生成剧本');
  const c = currentEpisode.douyin_copy;
  const txt = `【标题】\n${c.title}\n\n【简介】\n${c.description}\n\n【标签】\n${(c.hashtags||[]).join(' ')}\n\n【发完立刻自己置顶的评论】\n${c.pinned_comment || ''}`;
  navigator.clipboard.writeText(txt);
  alert('✅ 已复制抖音文案 + 置顶引战评论！');
}

async function prefillDouyin(bundleDir, btnEl) {
  const old = btnEl.textContent;
  btnEl.disabled = true;
  btnEl.textContent = '⏳ 正在上传视频并填表…';
  try {
    const res = await fetch('/api/douyin/prefill', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ bundle_dir: bundleDir, dry_run: false }),
    });
    const data = await res.json();
    if (!data.ok) {
      alert('抖音草稿填表失败：' + (data.error || data.message || '请确认已连接 Chrome 并打开抖音创作者上传页'));
    } else {
      alert('✅ ' + (data.message || '视频与文案已自动填好，请切到 Chrome 核对封面后手动点发布！'));
    }
  } catch (e) {
    alert('请求异常：' + e.message);
  } finally {
    btnEl.disabled = false;
    btnEl.textContent = old;
  }
}

boot();
</script>
</body>
</html>
"""


def create_mystery_studio_app(
    *,
    assets_dir: Path | str = DEFAULT_MYSTERY_ASSETS_DIR,
    cdp_url: str = DEFAULT_CHROME_CDP_URL,
) -> Starlette:
    root_dir = Path(assets_dir)
    episodes_dir = root_dir / "episodes"
    hosts_dir = root_dir / "hosts"
    host_clips_dir = root_dir / "host_clips"
    clips_dir = root_dir / "clips"
    publish_dir = root_dir / "publish"
    for d in (root_dir, episodes_dir, hosts_dir, host_clips_dir, clips_dir, publish_dir, DEFAULT_AUDIO_CACHE_DIR):
        d.mkdir(parents=True, exist_ok=True)

    writer = MysteryWriter(episodes_dir=episodes_dir, use_llm=True)
    host_lib = MysteryHostLibrary(hosts_dir=hosts_dir, host_clips_dir=host_clips_dir)
    clip_mgr = MysteryClipManager(clips_dir=clips_dir, host_library=host_lib)
    tts_svc = build_default_tts(use_env_tts=True)
    pool = ThreadPoolExecutor(max_workers=2)
    tasks: dict[str, dict[str, Any]] = {}
    tasks_lock = threading.Lock()

    async def index(_request: Request) -> HTMLResponse:
        return HTMLResponse(INDEX_HTML)

    async def stage_html(_request: Request) -> FileResponse:
        return FileResponse(STAGE_HTML_PATH)

    async def api_bootstrap(_request: Request) -> JSONResponse:
        # 默认加载第一篇缓存剧本（如无则离线加载《汉武帝推恩令》样板，0 费用）
        cached = writer.list_cached_episodes(limit=1)
        sample_ep: MysteryEpisode | None = None
        if cached:
            sample_ep = writer.load_episode(cached[0]["episode_id"])
        if sample_ep is None:
            first = VIRAL_MYSTERY_TOPICS[0]
            offline_wr = MysteryWriter(episodes_dir=episodes_dir, use_llm=False)
            sample_ep = offline_wr.write(
                first["topic"],
                category=first["category"],
                director_style=first["recommended_style"],
                voice_preset=first["recommended_voice"],
                source_notes=first["fact_notes"],
            )
        sample_ep = clip_mgr.bind_existing_clips(sample_ep)
        return JSONResponse(
            {
                "topics": VIRAL_MYSTERY_TOPICS,
                "personas": host_lib.list_personas_summary(),
                "categories": CATEGORY_LABELS,
                "styles": DIRECTOR_STYLE_SPECS,
                "voices": MYSTERY_VOICE_SPECS,
                "sample_episode": sample_ep.model_dump(mode="json"),
            }
        )

    async def api_chrome_status(_request: Request) -> JSONResponse:
        st = await asyncio.to_thread(check_chrome_cdp_ready, cdp_url, probe_tabs=False, timeout_sec=1.5)
        return JSONResponse(st)

    async def api_chrome_connect(_request: Request) -> JSONResponse:
        st = await asyncio.to_thread(check_chrome_cdp_ready, cdp_url, probe_tabs=True, timeout_sec=30.0)
        return JSONResponse(st)

    async def api_write(request: Request) -> JSONResponse:
        try:
            req = WriteScriptReq.model_validate(await request.json())
            ep = await asyncio.to_thread(
                writer.write,
                req.topic,
                category=req.category,
                host_persona=req.host_persona,
                director_style=req.director_style,
                voice_preset=req.voice_preset,
                source_notes=req.source_notes,
                force_refresh=req.force_refresh,
            )
            ep = clip_mgr.bind_existing_clips(ep)
            if req.use_tts:
                ep = await asyncio.to_thread(bind_mystery_tts, ep, tts=tts_svc, use_tts=True)
                writer.save_episode(ep)
            return JSONResponse({"ok": True, "episode": ep.model_dump(mode="json")})
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def api_generate_single_clip(request: Request) -> JSONResponse:
        try:
            req = SingleSceneFlowReq.model_validate(await request.json())
            ep = writer.load_episode(req.episode_id)
            if ep is None:
                return JSONResponse({"ok": False, "error": f"未找到剧本：{req.episode_id}"}, status_code=404)
            rep = await asyncio.to_thread(
                clip_mgr.generate_clips_via_flow,
                ep,
                scene_ids=[req.scene_id],
                overwrite=req.overwrite,
                cdp_url=cdp_url,
            )
            ep = clip_mgr.bind_existing_clips(ep)
            writer.save_episode(ep)
            return JSONResponse({"ok": bool(rep.get("ok")), "report": rep, "episode": ep.model_dump(mode="json")})
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=500)

    async def api_upload_clip(request: Request) -> JSONResponse:
        try:
            form = await request.form()
            ep_id = str(form.get("episode_id") or "").strip()
            sc_id = str(form.get("scene_id") or "").strip()
            upload = form.get("file")
            if not ep_id or not sc_id or upload is None:
                return JSONResponse({"ok": False, "error": "缺少必要参数"}, status_code=400)
            ep = writer.load_episode(ep_id)
            if ep is None:
                return JSONResponse({"ok": False, "error": f"未找到剧本：{ep_id}"}, status_code=404)
            raw_bytes = await upload.read()  # type: ignore[union-attr]
            with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as tf:
                tf.write(raw_bytes)
                tmp_p = Path(tf.name)
            try:
                clip_mgr.import_scene_clip(ep_id, sc_id, tmp_p)
            finally:
                tmp_p.unlink(missing_ok=True)
            ep = clip_mgr.bind_existing_clips(ep)
            writer.save_episode(ep)
            return JSONResponse({"ok": True, "episode": ep.model_dump(mode="json")})
        except Exception as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=400)

    async def api_generate_host_clips(request: Request) -> JSONResponse:
        req = GenerateHostClipsReq.model_validate(await request.json())
        task_id = uuid.uuid4().hex[:12]
        with tasks_lock:
            tasks[task_id] = {
                "task_id": task_id,
                "state": "running",
                "progress": 10,
                "status_text": f"🎬 正在带主讲人定妆参考图生成 4 个通用动作（{req.persona_id}）…",
                "logs": [],
            }

        def _worker() -> None:
            try:
                def _cb(idx: int, total: int, msg: str) -> None:
                    with tasks_lock:
                        t = tasks.get(task_id)
                        if t:
                            t["logs"].append(msg)
                            t["status_text"] = msg
                            t["progress"] = min(95, int(round(idx / max(1, total) * 90)))

                rep = host_lib.generate_missing_slots_via_flow(
                    req.persona_id,
                    overwrite=req.overwrite,
                    cdp_url=cdp_url,
                    progress_cb=_cb,
                )
                with tasks_lock:
                    t = tasks[task_id]
                    t["state"] = "done" if rep.get("ok") else "error"
                    t["progress"] = 100
                    t["status_text"] = (
                        f"✅ 主讲人通用动作库已就绪（新生成 {len(rep.get('generated', []))} 个，缓存复用 {len(rep.get('cached', []))} 个）！"
                        if rep.get("ok")
                        else f"⚠️ 部分动作生成失败：{len(rep.get('failed', []))} 项"
                    )
            except Exception as exc:
                with tasks_lock:
                    t = tasks[task_id]
                    t["state"] = "error"
                    t["status_text"] = f"❌ 主讲人动作库生成异常：{exc}"
                    t["logs"].append(str(exc))

        pool.submit(_worker)
        return JSONResponse({"ok": True, "task_id": task_id})

    async def api_pipeline_start(request: Request) -> JSONResponse:
        req = RunPipelineReq.model_validate(await request.json())
        task_id = uuid.uuid4().hex[:12]
        with tasks_lock:
            tasks[task_id] = {
                "task_id": task_id,
                "state": "running",
                "progress": 5,
                "status_text": "🚀 正在启动暗黑悬疑出片流水线…",
                "logs": [],
                "episode": None,
                "export_result": None,
                "started_at": time.time(),
            }

        stage_progress = {
            "write_script": 18,
            "generate_clips": 52,
            "synthesize_audio": 68,
            "export_and_mix": 88,
        }

        def _cb(stage: str, msg: str) -> None:
            with tasks_lock:
                t = tasks.get(task_id)
                if not t:
                    return
                t["logs"].append(f"[{stage}] {msg}")
                t["status_text"] = msg
                base = stage_progress.get(stage, 50)
                if base > t["progress"]:
                    t["progress"] = base

        def _worker() -> None:
            try:
                out = run_mystery_pipeline(
                    req.topic,
                    category=req.category,
                    host_persona=req.host_persona,
                    director_style=req.director_style,
                    voice_preset=req.voice_preset,
                    source_notes=req.source_notes,
                    video_mode=req.video_mode,
                    use_tts=req.use_tts,
                    force_refresh_script=req.force_refresh_script,
                    cdp_url=cdp_url,
                    log_cb=_cb,
                )
                with tasks_lock:
                    t = tasks[task_id]
                    t["state"] = "done"
                    t["progress"] = 100
                    t["status_text"] = "✅ 暗黑历史 4 件套抖音发布包已产出！请滑到下方一键填好抖音草稿"
                    t["episode"] = out.get("episode")
                    t["export_result"] = out.get("export_result")
            except Exception as exc:
                with tasks_lock:
                    t = tasks[task_id]
                    t["state"] = "error"
                    t["status_text"] = f"❌ 流水线异常：{exc}"
                    t["logs"].append(f"[error] {exc}")

        pool.submit(_worker)
        return JSONResponse({"ok": True, "task_id": task_id})

    async def api_pipeline_status(request: Request) -> JSONResponse:
        tid = request.path_params["task_id"]
        with tasks_lock:
            st = tasks.get(tid)
        if not st:
            return JSONResponse({"error": "任务不存在"}, status_code=404)
        return JSONResponse(st)

    async def api_bundles(_request: Request) -> JSONResponse:
        rows = await asyncio.to_thread(list_mystery_publish_bundles, publish_dir)
        return JSONResponse({"bundles": rows})

    async def api_douyin_prefill(request: Request) -> JSONResponse:
        req = DouyinPrefillReq.model_validate(await request.json())
        res = await asyncio.to_thread(
            prefill_douyin_creator_draft,
            req.bundle_dir,
            cdp_url=cdp_url,
            dry_run=req.dry_run,
        )
        return JSONResponse(res.model_dump(mode="json"))

    routes = [
        Route("/", index, methods=["GET"]),
        Route("/stage.html", stage_html, methods=["GET"]),
        Route("/api/bootstrap", api_bootstrap, methods=["GET"]),
        Route("/api/chrome/status", api_chrome_status, methods=["GET"]),
        Route("/api/chrome/connect", api_chrome_connect, methods=["POST"]),
        Route("/api/write", api_write, methods=["POST"]),
        Route("/api/clips/generate_single", api_generate_single_clip, methods=["POST"]),
        Route("/api/clips/upload", api_upload_clip, methods=["POST"]),
        Route("/api/hosts/generate_clips", api_generate_host_clips, methods=["POST"]),
        Route("/api/pipeline/start", api_pipeline_start, methods=["POST"]),
        Route("/api/pipeline/status/{task_id}", api_pipeline_status, methods=["GET"]),
        Route("/api/bundles", api_bundles, methods=["GET"]),
        Route("/api/douyin/prefill", api_douyin_prefill, methods=["POST"]),
        Mount("/mystery_assets", app=StaticFiles(directory=str(root_dir)), name="mystery_assets"),
        Mount("/k12_audio", app=StaticFiles(directory=str(DEFAULT_AUDIO_CACHE_DIR)), name="k12_audio"),
    ]
    return Starlette(routes=routes)


def main() -> None:
    parser = argparse.ArgumentParser(description="暗黑历史阳谋 & 细思极恐冷知识 专属短视频工作台")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址（默认 127.0.0.1）")
    parser.add_argument("--port", type=int, default=8096, help="监听端口（默认 8096）")
    parser.add_argument("--assets-dir", default=str(DEFAULT_MYSTERY_ASSETS_DIR), help="独立素材产物目录")
    parser.add_argument("--cdp-url", default=DEFAULT_CHROME_CDP_URL, help="本机 Chrome 远程调试连接目标")
    args = parser.parse_args()

    import uvicorn

    app = create_mystery_studio_app(assets_dir=args.assets_dir, cdp_url=args.cdp_url)
    print(f"♟️ 暗黑历史阳谋 & 细思极恐专属工作台已启动：http://{args.host}:{args.port}/")
    print(f"📁 独立素材与发布包目录：{Path(args.assets_dir).resolve()}")
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
