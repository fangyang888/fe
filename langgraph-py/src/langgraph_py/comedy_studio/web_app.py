"""`comedy_studio.web_app` — 脱口秀与社会讽刺双人一捧一逗导演工作台（默认端口 8094）。

启动命令：
  uv run python -m langgraph_py.comedy_studio.web_app --port 8094
"""

from __future__ import annotations

import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import time
from typing import Any
import uuid

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from pydantic import BaseModel

from ..k12_tutor.llm import build_default_llm
from ..k12_tutor.tts import DEFAULT_AUDIO_CACHE_DIR, build_default_tts
from ..story_studio.douyin_helper import list_publish_bundles, prefill_douyin_creator_draft
from ..story_studio.video_providers import DEFAULT_CHROME_CDP_URL, check_chrome_cdp_ready
from .audience_library import DEFAULT_AUDIENCE_CLIPS_DIR, AudienceReactionLibrary
from .exporter import (
    DEFAULT_COMEDY_PUBLISH_DIR,
    STAGE_3D_HTML_PATH,
    STAGE_HTML_PATH,
    VENDOR_DIR,
    ComedyVideoExporter,
    bind_comedy_tts,
    format_comedy_douyin_post_txt,
)
from .host_library import DEFAULT_HOST_CLIPS_DIR, HostMotionLibrary
from .knowledge_base import (
    CLASSIC_HOTSPOT_SEEDS,
    COMEDY_ANGLES,
    DEFAULT_COMEDY_KB_DIR,
    SATIRE_LEVELS,
    ComedyKnowledgeBase,
    fetch_live_hot_topics,
)
from .pipeline import ComedyPipelineRunner
from .schemas import (
    DEFAULT_COMEDY_ASSETS_DIR,
    DEFAULT_COMEDY_HOSTS_DIR,
    HOST_DUO_PRESETS,
    TRACK_LABELS,
    VOICE_STYLE_PRESETS,
    ComedyEpisode,
    DuoPresetId,
    MotionClipSlot,
)
from .writer import CURATED_TOPIC_IDEAS, ComedyWriter


class WriteRequest(BaseModel):
    topic: str
    track: str | None = None
    duo_preset_id: str | None = None
    voice_style: str = "deadpan_host"
    comedy_angle: str = "reverse_thinking"
    satire_level: str = "spicy"
    background_material: str = ""
    use_ai: bool = True
    use_tts: bool = True
    force_regenerate: bool = False


class RunPipelineRequest(BaseModel):
    topic: str
    track: str | None = None
    duo_preset_id: str | None = None
    voice_style: str = "deadpan_host"
    comedy_angle: str = "reverse_thinking"
    satire_level: str = "spicy"
    background_material: str = ""
    quality: str = "1080p"
    render_mode: str = "3d_talkinghead"
    use_ai: bool = True
    use_tts: bool = True
    enable_sfx: bool = True
    generate_host_clips: bool = False


class SaveGoldenReq(BaseModel):
    episode: dict[str, Any]
    angle: str = "reverse_thinking"
    is_viral: bool = False
    rating_note: str = ""


class DouyinDraftReq(BaseModel):
    bundle_dir: str
    dry_run: bool = False


class HostFlowGenReq(BaseModel):
    preset_id: str
    overwrite: bool = False


class AudienceFlowGenReq(BaseModel):
    overwrite: bool = False


_CONSOLE_HTML = r"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>🎙️ Comedy Studio · 双人脱口秀与社会讽刺工坊 (8094)</title>
  <style>
    * { box-sizing: border-box; }
    body {
      margin: 0; padding: 20px; background: #0b1020; color: #f1f5f9;
      font-family: "PingFang SC", "Microsoft YaHei", -apple-system, sans-serif;
    }
    .wrap { max-width: 1400px; margin: 0 auto; display: flex; flex-direction: column; gap: 16px; }
    .card {
      background: #131b2e; border: 1px solid #24324d; border-radius: 16px;
      padding: 16px 18px; box-shadow: 0 8px 24px rgba(0,0,0,0.3);
    }
    .header { display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 12px; }
    h1 { margin: 0; font-size: 20px; color: #fef08a; }
    .sub { font-size: 12px; color: #94a3b8; margin-top: 4px; }
    .row { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
    .btn {
      padding: 8px 14px; border-radius: 10px; border: 1px solid #334155;
      background: #1e293b; color: #f8fafc; font-weight: 700; font-size: 13px; cursor: pointer;
    }
    .btn:hover { background: #29384f; }
    .btn-primary { background: linear-gradient(135deg, #f59e0b, #ea580c); border: none; color: #fff; }
    .btn-primary:hover { filter: brightness(1.08); }
    .btn-cyan { background: linear-gradient(135deg, #0ea5e9, #2563eb); border: none; color: #fff; }
    .btn-sm { padding: 6px 10px; font-size: 12px; }
    .btn:disabled { opacity: 0.55; cursor: not-allowed; }
    input, select {
      background: #0f172a; color: #f8fafc; border: 1px solid #334155;
      border-radius: 10px; padding: 9px 12px; font-size: 13px;
    }
    .chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
    .chip {
      padding: 5px 11px; border-radius: 999px; background: #1e293b; border: 1px solid #334155;
      color: #cbd5e1; font-size: 12px; cursor: pointer;
    }
    .chip:hover { border-color: #facc15; color: #fef08a; }
    .duo-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 12px; margin-top: 12px; }
    .duo-card {
      display: flex; gap: 12px; align-items: center; padding: 10px; border-radius: 12px;
      background: #0f172a; border: 1px solid #26344d;
    }
    .duo-card img { width: 78px; height: 78px; border-radius: 10px; object-fit: cover; border: 2px solid #38bdf8; }
    .main-grid { display: grid; grid-template-columns: 360px 1fr; gap: 16px; align-items: start; }
    @media (max-width: 960px) { .main-grid { grid-template-columns: 1fr; } }
    .phone-frame {
      width: 340px; height: 604px; border-radius: 22px; overflow: hidden;
      border: 4px solid #334155; background: #000; margin: 0 auto;
    }
    .phone-frame iframe { width: 100%; height: 100%; border: 0; }
    .beat-item {
      padding: 10px 12px; border-radius: 12px; background: #0f172a;
      border: 1px solid #24324d; margin-bottom: 8px;
    }
    .pill {
      display: inline-block; padding: 2px 8px; border-radius: 999px;
      background: #1e293b; color: #fde047; font-size: 11px; font-weight: 700; margin-right: 6px;
    }
    .progress-bar { height: 10px; border-radius: 999px; background: #1e293b; overflow: hidden; margin: 8px 0; }
    .progress-fill { height: 100%; width: 0%; background: linear-gradient(90deg, #f59e0b, #22c55e); transition: width 0.3s; }
    .log-box {
      max-height: 180px; overflow: auto; background: #090e1a; border: 1px solid #1e293b;
      border-radius: 10px; padding: 10px; font-size: 12px; font-family: ui-monospace, monospace;
      color: #cbd5e1; white-space: pre-wrap;
    }
    .err-box {
      display: none; margin-top: 8px; padding: 10px; border-radius: 10px;
      background: rgba(127, 29, 29, 0.45); border: 1px solid #ef4444; color: #fecaca; font-size: 12px;
    }
    .bundle-item {
      display: flex; justify-content: space-between; align-items: center; gap: 10px; flex-wrap: wrap;
      padding: 10px 12px; border-radius: 12px; background: #0f172a; border: 1px solid #24324d; margin-top: 8px;
    }
  </style>
</head>
<body>
<div class="wrap">
  <div class="card header">
    <div>
      <h1>🎙️ Comedy Studio · 双人一捧一逗脱口秀与社会讽刺工坊</h1>
      <div class="sub">自动 IP 路由：<b>职场 → 方案 A（小王×老张）</b> ｜ <b>其他赛道 → 方案 B（毒舌老柴×懵圈大橘）</b> ｜ 0 积分极速出片 & 抖音 4 件套</div>
    </div>
    <div class="row">
      <span id="cdpBadge" style="font-size:12px;color:#94a3b8;">⚪ 检测 Chrome...</span>
      <button class="btn btn-cyan" id="btnConnectChrome" onclick="connectMyChrome()">🔗 连接我当前 Chrome</button>
      <button class="btn" onclick="openPublishDrawer()">📦 抖音发布包</button>
    </div>
  </div>

    <!-- 一键全自动脱口秀出片 -->
  <div class="card">
    <div class="row" style="justify-content:space-between;margin-bottom:10px;">
      <div style="font-weight:800;font-size:15px;color:#7dd3fc;">🚀 一键社会热点 & 反向思维脱口秀全自动出片（默认 9:16 竖屏 · 0 积分极速日更）</div>
      <div class="row">
        <span id="kbCountBadge" class="pill" style="color:#4ade80;">🧠 金牌训练库：0 篇</span>
        <button class="btn btn-sm" id="btnFetchHot" onclick="fetchHotspots()">🔥 拉取今日实时热榜</button>
      </div>
    </div>
    <div class="row">
      <input id="topicInput" style="flex:1;min-width:260px;" placeholder="输入热点选题（如：卖2块矿泉水赚几百亿对比8块汽油喊亏 / 中国新能源汽车内卷 / 老板画大饼）" value="卖2块钱矿泉水都能赚几百亿，卖8块一升汽油怎么还总喊亏？" />
      <select id="angleSelect">
        <option value="cross_contrast">⚡ 跨界拉踩 · 横向神对比（最辛辣 · 推荐）</option>
        <option value="reverse_thinking">🔄 反向思维 · 荒诞礼赞（含跨界对比）</option>
        <option value="absurd_accounting">🧮 降维算大账（财经/消费）</option>
        <option value="translator">🗣️ 黑话剥皮翻译器（职场/套路）</option>
        <option value="rule_of_three">📈 三段式荒诞递进</option>
      </select>
      <select id="satireLevelSelect">
        <option value="spicy">🌶️🌶️ 辛辣反讽·呼兰冷面毒舌（默认）</option>
        <option value="savage">🌶️🌶️🌶️ 极致黑色幽默·刀刀见血</option>
        <option value="mild">🌶️ 轻松幽默·大众合家欢</option>
      </select>
      <select id="voiceStyleSelect">
        <option value="deadpan_host">🎙️ 冷面幽默名嘴反讽腔（默认）</option>
        <option value="news_satire">📺 庄重播音腔 · 一本正经胡说八道</option>
        <option value="dongbei_sketch">🥟 东北喜剧唠嗑 · 大爷 × 爽朗大姐</option>
        <option value="standup_duo">🎭 毒舌脱口秀 · 相声捧逗快嘴腔</option>
      </select>
      <select id="duoSelect">
        <option value="">✨ 自动路由（职场→方案A，其他→方案B）</option>
        <option value="workplace_human_duo">💼 强制方案 A：小王 × 老张（职场皮克斯）</option>
        <option value="pet_talkshow_duo">🐶 强制方案 B：老柴 × 大橘（拟人萌宠）</option>
        <option value="vinyl_cat_capybara_duo">🐱 扩展方案 C：酷黑猫 × 水豚（潮玩粘土）</option>
      </select>
      <select id="mediaModeSelect" onchange="switchStagePreviewEngine()">
        <option value="3d_talkinghead">🕺 3D 实时对口型+手舞足蹈（0 积分 · 推荐默认）</option>
        <option value="flow_reuse">🎬 Google Flow 动作库（复用已缓存视频）</option>
        <option value="flow_gen">🎬 用 Google Flow 补齐 5 个动作并出片</option>
      </select>
      <button class="btn" id="btnWrite" onclick="writePreviewScript()">✍️ AI 写段子试看</button>
      <button class="btn btn-primary" id="btnRunAll" onclick="runComedyPipeline()">🚀 一键出片</button>
    </div>
    <div style="margin-top:8px;">
      <textarea id="materialInput" rows="2" style="width:100%;background:#0f172a;color:#e2e8f0;border:1px solid #334155;border-radius:10px;padding:8px 12px;font-size:12px;resize:vertical;" placeholder="📰 可选喂料区：直接粘贴新闻原文、财报数据、网友神评论或你的反向思维观点（点下方热点卡片会自动填好背景素材）..."></textarea>
    </div>
    <div class="chips" id="topicChips"></div>

    <div id="pipeBox" style="display:none;margin-top:12px;">
      <div class="row" style="justify-content:space-between;">
        <div id="pipeStatus" style="font-size:13px;font-weight:800;color:#fde047;">⏳ 准备中...</div>
        <button class="btn btn-sm btn-primary" id="btnJumpPublish" style="display:none;" onclick="openPublishDrawer()">📦 查看抖音 4 件套发布包</button>
      </div>
      <div class="progress-bar"><div class="progress-fill" id="pipeFill"></div></div>
      <div class="err-box" id="pipeErr"></div>
      <div class="log-box" id="pipeLog"></div>
    </div>

    <div class="duo-grid" id="duoCards"></div>
    <div id="audienceBar" class="duo-card" style="margin-top:10px;justify-content:space-between;flex-wrap:wrap;">
      <div>
        <div style="font-weight:800;font-size:13px;color:#7dd3fc;">👏 台下观众互动系统（已自带 3D 前排观众剪影 + 弹幕雨 + 笑哭表情喷泉）</div>
        <div id="audienceStatusText" style="font-size:11px;color:#94a3b8;margin-top:3px;">Gemini Flow 电影级台下观众反打镜头库：<b>0/4</b>（一次生成 48 积分，以后每集爆梗瞬间自动全屏切镜 = 0 积分！）</div>
      </div>
      <button class="btn btn-sm btn-primary" onclick="generateAudienceFlowClips()">🎬 Flow 一键生成 4 个电影级台下观众镜头</button>
    </div>
  </div>

  <!-- 9:16 脱口秀实时舞台 + 逐拍笑点脚本 -->
  <div class="main-grid">
    <div class="card" style="text-align:center;">
      <div class="row" style="justify-content:space-between;margin-bottom:10px;">
        <span style="font-weight:800;font-size:14px;">📱 9:16 综艺花字实时舞台</span>
        <button class="btn btn-sm btn-primary" onclick="playStagePreview()">▶ 试演配音</button>
      </div>
      <div class="phone-frame">
        <iframe id="stageFrame" src="/stage_3d.html"></iframe>
      </div>
    </div>

    <div class="card">
      <div class="row" style="justify-content:space-between;margin-bottom:10px;">
        <div>
          <span id="epTitle" style="font-weight:800;font-size:15px;">当前剧本</span>
          <span id="complianceBadge" class="pill" style="margin-left:8px;">等待生成</span>
        </div>
        <div class="row">
          <button class="btn btn-sm" onclick="saveCurrentToGolden(false)" title="存入金牌训练库，以后写新热点自动模仿此风格">⭐ 存入金牌训练库</button>
          <button class="btn btn-sm" style="border-color:#f59e0b;color:#fde047;" onclick="saveCurrentToGolden(true)" title="标为爆款样板，最高优先级教 AI 仿写">🔥 标为爆款样板</button>
          <button class="btn btn-sm" onclick="copyDouyinText()">📋 复制抖音文案</button>
        </div>
      </div>
      <div id="beatsList" style="max-height:540px;overflow:auto;"></div>
    </div>
  </div>

  <!-- 抖音 4 件套发布包抽屉 -->
  <div class="card" id="publishDrawer">
    <div class="row" style="justify-content:space-between;">
      <div style="font-weight:800;font-size:14px;color:#7dd3fc;">📦 已产出脱口秀 4 件套抖音发布包（MP4 + 封面 + 爆款文案 + 字幕 + QA）</div>
      <button class="btn btn-sm" onclick="loadBundles()">🔄 刷新发布包</button>
    </div>
    <div id="douyinStatus" style="margin-top:8px;font-size:12px;color:#fde047;"></div>
    <div id="bundleList"></div>
  </div>
</div>

<script>
  let currentEpisode = null;
  let currentMediaMap = null;
  let hotspotPool = [];
  let activeJobId = "";
  let pollTimer = null;

  async function api(url, opts) {
    const res = await fetch(url, Object.assign({ headers: { "Content-Type": "application/json" } }, opts || {}));
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`);
    return data;
  }

  function esc(s) {
    return String(s || "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
  }

  function renderCdp(cdp) {
    const el = document.getElementById("cdpBadge");
    if (!cdp) return;
    if (cdp.ready && cdp.verified_tabs) {
      el.innerHTML = `🟢 已直连 Chrome（${cdp.open_tabs || cdp.tab_count || 0} 标签）｜ Flow ${cdp.flow_ready ? "✅" : "未开"} ｜ 抖音 ${cdp.douyin_ready ? "✅" : "未开"}`;
    } else if (cdp.chrome_detected) {
      el.textContent = "🟡 已检测到你的 Chrome（点右侧连接即可直连 Flow 与抖音）";
    } else {
      el.textContent = "⚪ 未开启 Chrome 远程调试（0 积分出片不受影响）";
    }
  }

  async function connectMyChrome() {
    const btn = document.getElementById("btnConnectChrome");
    btn.disabled = true;
    try {
      const res = await api("/api/comedy/cdp/connect", { method: "POST", body: "{}" });
      renderCdp(res);
    } catch (e) {
      alert("连接 Chrome 失败：" + e.message);
    } finally {
      btn.disabled = false;
    }
  }

  async function bootstrap() {
    const data = await api("/api/comedy/bootstrap");
    renderCdp(data.cdp);

    renderHotspotChips(data.hotspots || []);
    document.getElementById("kbCountBadge").textContent = `🧠 金牌训练库：${data.golden_count || 0} 篇`;

    // 固定 IP 卡片 + 动作库状态 + 一键 Flow 生成 5 个手舞足蹈动作按钮
    document.getElementById("duoCards").innerHTML = (data.duos || []).map(d => `
      <div class="duo-card">
        <img src="${esc(d.image_url)}" alt="${esc(d.name)}" />
        <div style="flex:1;">
          <div style="font-weight:800;font-size:13px;color:#fef08a;">${esc(d.name)}</div>
          <div style="font-size:11px;color:#94a3b8;margin:3px 0;">${esc(d.tagline)}</div>
          <div class="row" style="justify-content:space-between;margin-top:6px;">
            <span style="font-size:11px;color:#7dd3fc;">手舞足蹈动作库：<b>${d.ready_slots}/5</b></span>
            <button class="btn btn-sm btn-cyan" onclick="generateHostFlowClips('${esc(d.preset_id)}')">🎬 Flow 生成手舞足蹈</button>
          </div>
        </div>
      </div>
    `).join("");

    const audReady = Number(data.audience_ready_count || 0);
    const audEl = document.getElementById("audienceStatusText");
    if (audEl) {
      audEl.innerHTML = `Gemini Flow 电影级台下观众反打镜头库：<b>${audReady}/4</b>（爆笑/震惊/问号/鼓掌 · 一次生成永久 0 积分自动切镜！）`;
    }

    if (data.sample_episode) {
      renderEpisode(data.sample_episode, data.sample_media_map);
    }
    loadBundles();
  }

  function renderHotspotChips(list) {
    hotspotPool = list || [];
    const chips = hotspotPool.map((item, idx) => {
      const icon = item.source && item.source.includes("热榜") ? "🔥" : (item.track === "workplace" ? "💼" : "📊");
      return `<span class="chip" onclick="pickHotspot(${idx})">${icon} ${esc(item.topic)}</span>`;
    });
    document.getElementById("topicChips").innerHTML = chips.join("");
  }

  function pickHotspot(idx) {
    const it = hotspotPool[idx];
    if (!it) return;
    document.getElementById("topicInput").value = it.topic || "";
    document.getElementById("materialInput").value = it.material || "";
    if (it.angle) document.getElementById("angleSelect").value = it.angle;
  }

  async function fetchHotspots() {
    const btn = document.getElementById("btnFetchHot");
    btn.disabled = true;
    btn.textContent = "⏳ 抓取今日热榜...";
    try {
      const data = await api("/api/comedy/hotspots");
      renderHotspotChips(data.hotspots || []);
    } catch (e) {
      alert("拉取热榜失败：" + e.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "🔥 拉取今日实时热榜";
    }
  }

  async function saveCurrentToGolden(isViral) {
    if (!currentEpisode) return alert("请先生成一集剧本！");
    try {
      const res = await api("/api/comedy/kb/save-golden", {
        method: "POST",
        body: JSON.stringify({
          episode: currentEpisode,
          angle: document.getElementById("angleSelect").value || "reverse_thinking",
          is_viral: !!isViral,
        }),
      });
      document.getElementById("kbCountBadge").textContent = `🧠 金牌训练库：${res.golden_count || 0} 篇`;
      alert(isViral ? "🔥 已存入金牌训练库（爆款最高权重）！后续写新热点将自动学习这套笑点节奏。" : "⭐ 已存入金牌训练库！后续写新热点将自动参考这篇范文。");
    } catch (e) {
      alert("保存失败：" + e.message);
    }
  }

  function renderEpisode(ep, mediaMap) {
    currentEpisode = ep;
    currentMediaMap = mediaMap;
    document.getElementById("epTitle").textContent = `${ep.title}（${ep.duo_name} · 约 ${(ep.beats.reduce((a,b)=>a+(b.audio_duration_ms||3500),0)/1000).toFixed(1)} 秒）`;
    const comp = ep.compliance || {};
    const cb = document.getElementById("complianceBadge");
    cb.textContent = comp.passed
      ? (comp.risk_level === "rewritten" ? `🛡️ 已自动脱敏 ${comp.rewritten_count} 处 ✅` : "🛡️ 合规安全 ✅")
      : "🛑 触发合规拦截";
    cb.style.color = comp.passed ? "#4ade80" : "#f87171";

    document.getElementById("beatsList").innerHTML = (ep.beats || []).map(b => `
      <div class="beat-item">
        <div>
          <span class="pill">#${b.seq_no} ${esc(b.kind)}</span>
          <span class="pill" style="color:${b.speaker_id === 'roaster' ? '#38bdf8' : '#f59e0b'};">${esc(b.speaker_name)}</span>
          ${b.sfx && b.sfx !== 'none' ? `<span class="pill" style="color:#fb7185;">🔊 ${esc(b.sfx)}</span>` : ""}
          <span class="pill" style="color:#94a3b8;">🎬 ${esc(b.motion_slot)}</span>
        </div>
        <div style="margin-top:6px;font-size:14px;font-weight:700;color:#fff;">${esc(b.line)}</div>
        ${b.callout_card ? `<div style="margin-top:4px;font-size:12px;color:#facc15;">📌 梗卡：${esc(b.callout_card)}</div>` : ""}
      </div>
    `).join("");

    const frame = document.getElementById("stageFrame");
    const send = () => {
      if (frame.contentWindow) {
        frame.contentWindow.postMessage({ type: "loadComedyEpisode", episode: ep, mediaMap }, "*");
      }
    };
    send();
    frame.onload = send;
  }

  function switchStagePreviewEngine() {
    const mode = document.getElementById("mediaModeSelect").value;
    const targetSrc = mode === "3d_talkinghead" ? "/stage_3d.html" : "/stage.html";
    const frame = document.getElementById("stageFrame");
    if (!frame.src.endsWith(targetSrc)) {
      frame.src = targetSrc;
      frame.onload = () => {
        if (currentEpisode && frame.contentWindow) {
          frame.contentWindow.postMessage({ type: "loadComedyEpisode", episode: currentEpisode, mediaMap: currentMediaMap }, "*");
        }
      };
    }
  }

  function playStagePreview() {
    const frame = document.getElementById("stageFrame");
    if (frame.contentWindow) frame.contentWindow.postMessage({ type: "playPreview" }, "*");
  }

  async function generateAudienceFlowClips() {
    document.getElementById("pipeBox").style.display = "block";
    document.getElementById("pipeErr").style.display = "none";
    document.getElementById("btnJumpPublish").style.display = "none";
    document.getElementById("pipeFill").style.width = "10%";
    document.getElementById("pipeStatus").textContent = "🎬 正在调用已登录 Chrome Google Flow 生成 4 个皮克斯 3D 电影级台下观众反应镜头（爆笑/震惊/问号/鼓掌）...";
    document.getElementById("pipeLog").textContent = "";
    try {
      const res = await api("/api/comedy/audience/generate-flow", {
        method: "POST",
        body: JSON.stringify({ overwrite: false }),
      });
      activeJobId = res.job_id;
      if (pollTimer) clearInterval(pollTimer);
      pollTimer = setInterval(pollJob, 1500);
      pollJob();
    } catch (e) {
      document.getElementById("pipeStatus").textContent = "❌ 启动失败：" + e.message;
    }
  }

  async function generateHostFlowClips(presetId) {
    document.getElementById("pipeBox").style.display = "block";
    document.getElementById("pipeErr").style.display = "none";
    document.getElementById("btnJumpPublish").style.display = "none";
    document.getElementById("pipeFill").style.width = "10%";
    document.getElementById("pipeStatus").textContent = "🎬 正在调用已登录 Chrome Google Flow 补齐 5 个手舞足蹈循环动作（1次生成，永久0积分复用）...";
    document.getElementById("pipeLog").textContent = "";
    try {
      const res = await api("/api/comedy/hosts/generate-flow", {
        method: "POST",
        body: JSON.stringify({ preset_id: presetId, overwrite: false }),
      });
      activeJobId = res.job_id;
      if (pollTimer) clearInterval(pollTimer);
      pollTimer = setInterval(pollJob, 1500);
      pollJob();
    } catch (e) {
      document.getElementById("pipeStatus").textContent = "❌ 启动失败：" + e.message;
    }
  }

  async function writePreviewScript() {
    const btn = document.getElementById("btnWrite");
    btn.disabled = true;
    btn.textContent = "⏳ AI 写梗+表演配音中...";
    try {
      const res = await api("/api/comedy/write", {
        method: "POST",
        body: JSON.stringify({
          topic: document.getElementById("topicInput").value.trim(),
          duo_preset_id: document.getElementById("duoSelect").value || null,
          voice_style: document.getElementById("voiceStyleSelect").value || "deadpan_host",
          comedy_angle: document.getElementById("angleSelect").value || "reverse_thinking",
          satire_level: document.getElementById("satireLevelSelect").value || "spicy",
          background_material: document.getElementById("materialInput").value.trim(),
          use_ai: true,
          use_tts: true,
          force_regenerate: true,
        }),
      });
      renderEpisode(res.episode, res.media_map);
    } catch (e) {
      alert("写稿失败：" + e.message);
    } finally {
      btn.disabled = false;
      btn.textContent = "✍️ AI 写段子试看";
    }
  }

  async function runComedyPipeline() {
    const btn = document.getElementById("btnRunAll");
    btn.disabled = true;
    document.getElementById("pipeBox").style.display = "block";
    document.getElementById("pipeErr").style.display = "none";
    document.getElementById("btnJumpPublish").style.display = "none";
    document.getElementById("pipeFill").style.width = "10%";
    document.getElementById("pipeStatus").textContent = "⏳ 正在启动双人脱口秀全自动流水线...";
    document.getElementById("pipeLog").textContent = "";

    try {
      const mmode = document.getElementById("mediaModeSelect").value || "3d_talkinghead";
      const res = await api("/api/comedy/pipeline/run", {
        method: "POST",
        body: JSON.stringify({
          topic: document.getElementById("topicInput").value.trim(),
          duo_preset_id: document.getElementById("duoSelect").value || null,
          voice_style: document.getElementById("voiceStyleSelect").value || "deadpan_host",
          comedy_angle: document.getElementById("angleSelect").value || "reverse_thinking",
          satire_level: document.getElementById("satireLevelSelect").value || "spicy",
          background_material: document.getElementById("materialInput").value.trim(),
          quality: "1080p",
          render_mode: mmode === "3d_talkinghead" ? "3d_talkinghead" : "flow_clips",
          use_ai: true,
          use_tts: true,
          enable_sfx: true,
          generate_host_clips: mmode === "flow_gen",
        }),
      });
      activeJobId = res.job_id;
      if (pollTimer) clearInterval(pollTimer);
      pollTimer = setInterval(pollJob, 1500);
      pollJob();
    } catch (e) {
      btn.disabled = false;
      document.getElementById("pipeStatus").textContent = "❌ 启动失败：" + e.message;
    }
  }

  async function pollJob() {
    if (!activeJobId) return;
    try {
      const j = await api(`/api/comedy/pipeline/jobs/${activeJobId}`);
      document.getElementById("pipeFill").style.width = `${j.progress_pct || 15}%`;
      document.getElementById("pipeStatus").textContent = j.message || j.status;
      document.getElementById("pipeLog").textContent = (j.logs || []).join("\n");
      const lb = document.getElementById("pipeLog");
      lb.scrollTop = lb.scrollHeight;

      if (j.errors && j.errors.length) {
        const eb = document.getElementById("pipeErr");
        eb.style.display = "block";
        eb.textContent = "⚠️ " + j.errors.join(" | ");
      }
      if (j.episode && j.media_map) {
        renderEpisode(j.episode, j.media_map);
      }
      if (j.status === "completed" || j.status === "failed" || j.status === "blocked") {
        clearInterval(pollTimer);
        pollTimer = null;
        document.getElementById("btnRunAll").disabled = false;
        if (j.status === "completed") {
          document.getElementById("btnJumpPublish").style.display = "inline-block";
          loadBundles();
        }
      }
    } catch (_) {}
  }

  async function loadBundles() {
    const box = document.getElementById("bundleList");
    try {
      const data = await api("/api/comedy/publish/list");
      renderCdp(data.cdp);
      const items = data.bundles || [];
      if (!items.length) {
        box.innerHTML = `<div style="color:#94a3b8;font-size:12px;margin-top:8px;">暂无脱口秀发布包，点上方「🚀 一键出片」30 秒生成第一条！</div>`;
        return;
      }
      box.innerHTML = items.map(b => `
        <div class="bundle-item">
          <div>
            <div style="font-weight:800;font-size:13px;">${esc(b.title)} <span class="pill">${esc(b.aspect_ratio || "9:16")}</span> ${b.qa_passed ? '<span style="color:#4ade80;font-size:11px;">● QA 通过</span>' : '<span style="color:#f87171;font-size:11px;">● 需复核</span>'}</div>
            <div style="font-size:11px;color:#94a3b8;margin-top:3px;">${esc(b.bundle_dir)} · ${b.size_mb} MB · ${esc(b.updated_at)}</div>
          </div>
          <div class="row">
            <button class="btn btn-sm" onclick="prefillDouyin('${esc(b.bundle_dir)}', true)">👁️ 预览文案</button>
            <button class="btn btn-sm btn-primary" onclick="prefillDouyin('${esc(b.bundle_dir)}', false)">📱 填好抖音草稿</button>
          </div>
        </div>
      `).join("");
    } catch (e) {
      box.textContent = "加载发布包失败：" + e.message;
    }
  }

  function openPublishDrawer() {
    const d = document.getElementById("publishDrawer");
    loadBundles();
    d.scrollIntoView({ behavior: "smooth", block: "center" });
  }

  async function prefillDouyin(bundleDir, dryRun) {
    const st = document.getElementById("douyinStatus");
    st.textContent = dryRun ? "⏳ 正在解析文案..." : "📱 正在通过已登录 Chrome 打开抖音创作者后台并自动填表（停在发布按钮前）...";
    try {
      const res = await api("/api/comedy/publish/douyin-draft", {
        method: "POST",
        body: JSON.stringify({ bundle_dir: bundleDir, dry_run: dryRun }),
      });
      st.textContent = res.ok ? (res.message || "✅ 草稿已就绪") : `⚠️ ${res.error || "未完成"}`;
    } catch (e) {
      st.textContent = "❌ 异常：" + e.message;
    }
  }

  async function copyDouyinText() {
    if (!currentEpisode) return;
    try {
      const res = await api("/api/comedy/format-copy", {
        method: "POST",
        body: JSON.stringify(currentEpisode.douyin_copy || {}),
      });
      await navigator.clipboard.writeText(res.text || "");
      alert("已复制脱口秀抖音爆款文案与话题标签！");
    } catch (e) {
      alert("复制失败：" + e.message);
    }
  }

  bootstrap();
</script>
</body>
</html>
"""


def create_comedy_web_app(
    *,
    writer: ComedyWriter | None = None,
    host_library: HostMotionLibrary | None = None,
    audience_library: AudienceReactionLibrary | None = None,
    exporter: ComedyVideoExporter | None = None,
    publish_root: Path | str = DEFAULT_COMEDY_PUBLISH_DIR,
    cdp_url: str = DEFAULT_CHROME_CDP_URL,
) -> Starlette:
    lib = host_library or HostMotionLibrary(DEFAULT_HOST_CLIPS_DIR)
    aud_lib = audience_library or AudienceReactionLibrary(DEFAULT_AUDIENCE_CLIPS_DIR)
    pub_dir = Path(publish_root)
    exp = exporter or ComedyVideoExporter(host_library=lib, audience_library=aud_lib, publish_root=pub_dir)
    wr = writer or ComedyWriter()
    kb = wr.kb
    tts_svc = build_default_tts(use_env_tts=True)
    runner = ComedyPipelineRunner(writer=wr, host_library=lib, exporter=exp, tts=tts_svc, publish_root=pub_dir)
    pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="comedy_pipe")
    jobs: dict[str, dict[str, Any]] = {}

    DEFAULT_COMEDY_HOSTS_DIR.mkdir(parents=True, exist_ok=True)
    lib.clips_root.mkdir(parents=True, exist_ok=True)
    aud_lib.clips_root.mkdir(parents=True, exist_ok=True)
    DEFAULT_AUDIO_CACHE_DIR.mkdir(parents=True, exist_ok=True)

    async def index(_request: Request) -> HTMLResponse:
        return HTMLResponse(_CONSOLE_HTML)

    async def stage_html(_request: Request) -> FileResponse:
        return FileResponse(STAGE_HTML_PATH)

    async def stage_3d_html(_request: Request) -> FileResponse:
        return FileResponse(STAGE_3D_HTML_PATH)

    async def api_bootstrap(_request: Request) -> JSONResponse:
        cdp = await asyncio.to_thread(check_chrome_cdp_ready, cdp_url, probe_tabs=False)
        duos = []
        for pid in (DuoPresetId.WORKPLACE_HUMAN_DUO, DuoPresetId.PET_TALKSHOW_DUO, DuoPresetId.VINYL_CAT_CAPYBARA_DUO):
            d = HOST_DUO_PRESETS[pid]
            slots = lib.list_slot_status(pid)
            img_name = Path(d.reference_image_path).name
            duos.append(
                {
                    "preset_id": d.preset_id.value,
                    "short_code": d.short_code,
                    "name": d.name,
                    "tagline": d.tagline,
                    "image_url": f"/hosts/{img_name}",
                    "ready_slots": sum(1 for s in slots if s["ready"]),
                    "slots": slots,
                }
            )
        sample_ep = wr.write_episode("老板画大饼翻译器", use_ai=False)
        sample_mm = exp.build_media_map_for_episode(sample_ep)
        aud_rows = aud_lib.list_status()
        return JSONResponse(
            {
                "cdp": cdp,
                "tracks": {k.value: v for k, v in TRACK_LABELS.items()},
                "topic_ideas": {k.value: v for k, v in CURATED_TOPIC_IDEAS.items()},
                "hotspots": [{**it, "source": "🎯 经典高共鸣"} for it in CLASSIC_HOTSPOT_SEEDS],
                "angles": {k: v.model_dump(mode="json") for k, v in COMEDY_ANGLES.items()},
                "satire_levels": {k: v.model_dump(mode="json") for k, v in SATIRE_LEVELS.items()},
                "voice_styles": {k: v.model_dump(mode="json") for k, v in VOICE_STYLE_PRESETS.items()},
                "golden_count": len(kb.list_golden_scripts()),
                "duos": duos,
                "audience_reactions": aud_rows,
                "audience_ready_count": sum(1 for r in aud_rows if r["ready"]),
                "sample_episode": sample_ep.model_dump(mode="json"),
                "sample_media_map": sample_mm,
            }
        )

    async def api_hotspots(_request: Request) -> JSONResponse:
        items = await asyncio.to_thread(fetch_live_hot_topics, limit=8)
        return JSONResponse({"hotspots": items})

    async def api_save_golden(request: Request) -> JSONResponse:
        req = SaveGoldenReq.model_validate(await request.json())
        ep = ComedyEpisode.model_validate(req.episode)
        rec = await asyncio.to_thread(
            kb.save_golden_episode,
            ep,
            angle=req.angle,
            rating_note=req.rating_note,
            is_viral=req.is_viral,
        )
        return JSONResponse({"ok": True, "record": rec.model_dump(mode="json"), "golden_count": len(kb.list_golden_scripts())})

    async def api_list_golden(_request: Request) -> JSONResponse:
        items = [r.model_dump(mode="json") for r in kb.list_golden_scripts()]
        return JSONResponse({"golden_scripts": items, "count": len(items)})

    async def api_cdp_connect(_request: Request) -> JSONResponse:
        res = await asyncio.to_thread(check_chrome_cdp_ready, cdp_url, probe_tabs=True, timeout_sec=30.0)
        return JSONResponse(res)

    async def api_write(request: Request) -> JSONResponse:
        req = WriteRequest.model_validate(await request.json())
        ep = await asyncio.to_thread(
            wr.write_episode,
            req.topic,
            track=req.track,
            duo_preset_id=req.duo_preset_id,
            voice_style=req.voice_style,
            comedy_angle=req.comedy_angle,
            satire_level=req.satire_level,
            background_material=req.background_material,
            use_ai=req.use_ai,
            force_regenerate=req.force_regenerate,
        )
        if req.use_tts and ep.compliance.passed:
            ep = await asyncio.to_thread(bind_comedy_tts, ep, tts=tts_svc, use_tts=True)
        mm = exp.build_media_map_for_episode(ep)
        return JSONResponse({"episode": ep.model_dump(mode="json"), "media_map": mm})

    async def api_format_copy(request: Request) -> JSONResponse:
        from .schemas import ComedyDouyinCopy

        copy = ComedyDouyinCopy.model_validate(await request.json())
        return JSONResponse({"text": format_comedy_douyin_post_txt(copy)})

    async def api_pipeline_run(request: Request) -> JSONResponse:
        req = RunPipelineRequest.model_validate(await request.json())
        job_id = uuid.uuid4().hex[:12]
        job: dict[str, Any] = {
            "job_id": job_id,
            "status": "running",
            "progress_pct": 10,
            "message": f"⏳ 正在启动《{req.topic}》脱口秀流水线...",
            "logs": [f"已启动脱口秀出片：{req.topic}"],
            "errors": [],
            "episode": None,
            "media_map": None,
            "export_result": None,
            "started_at": time.time(),
        }
        jobs[job_id] = job

        node_pct = {
            "write_and_review": 25,
            "prepare_host_media": 45,
            "synthesize_audio": 65,
            "export_and_mix": 90,
        }

        def _cb(node: str, msg: str) -> None:
            job["message"] = msg
            job["progress_pct"] = max(int(job.get("progress_pct") or 10), node_pct.get(node, 50))
            job["logs"].append(f"[{node}] {msg}")

        def _worker() -> None:
            try:
                st = runner.run_episode(
                    req.topic,
                    track=req.track,
                    duo_preset_id=req.duo_preset_id,
                    voice_style=req.voice_style,
                    comedy_angle=req.comedy_angle,
                    background_material=req.background_material,
                    quality=req.quality,
                    render_mode=req.render_mode,
                    use_ai=req.use_ai,
                    use_tts=req.use_tts,
                    enable_sfx=req.enable_sfx,
                    generate_host_clips=req.generate_host_clips,
                    step_cb=_cb,
                )
                job["errors"] = list(st.get("errors") or [])
                if st.get("episode"):
                    ep = ComedyEpisode.model_validate(st["episode"])
                    job["episode"] = ep.model_dump(mode="json")
                    job["media_map"] = exp.build_media_map_for_episode(ep)
                job["export_result"] = st.get("export_result")
                if st.get("status") == "blocked":
                    job["status"] = "blocked"
                    job["message"] = "🛑 合规门禁已拦截，请调整选题角度"
                    job["progress_pct"] = 100
                else:
                    job["status"] = "completed"
                    job["progress_pct"] = 100
                    job["message"] = "✅ 脱口秀 9:16 成片与抖音 4 件套已就绪！"
            except Exception as exc:
                job["status"] = "failed"
                job["errors"].append(str(exc))
                job["message"] = f"❌ 流水线异常：{exc}"
                job["logs"].append(f"[error] {exc}")

        pool.submit(_worker)
        return JSONResponse({"ok": True, "job_id": job_id})

    async def api_pipeline_job(request: Request) -> JSONResponse:
        job_id = request.path_params["job_id"]
        job = jobs.get(job_id)
        if not job:
            return JSONResponse({"detail": "未找到该脱口秀任务"}, status_code=404)
        return JSONResponse(job)

    async def api_publish_list(_request: Request) -> JSONResponse:
        bundles = list_publish_bundles(pub_dir)
        cdp = await asyncio.to_thread(check_chrome_cdp_ready, cdp_url, probe_tabs=False)
        return JSONResponse({"bundles": bundles, "cdp": cdp})

    async def api_publish_douyin_draft(request: Request) -> JSONResponse:
        req = DouyinDraftReq.model_validate(await request.json())
        res = await asyncio.to_thread(
            prefill_douyin_creator_draft,
            req.bundle_dir,
            cdp_url=cdp_url,
            dry_run=req.dry_run,
        )
        return JSONResponse(res.model_dump(mode="json"))

    async def api_hosts_generate_flow(request: Request) -> JSONResponse:
        req = HostFlowGenReq.model_validate(await request.json())
        job_id = uuid.uuid4().hex[:12]
        job: dict[str, Any] = {
            "job_id": job_id,
            "status": "running",
            "progress_pct": 10,
            "message": f"🎬 正在通过 Google Flow 为 {req.preset_id} 生成 5 个手舞足蹈动作...",
            "logs": [f"启动手舞足蹈动作库生成：{req.preset_id}"],
            "errors": [],
            "episode": None,
            "media_map": None,
            "export_result": None,
            "started_at": time.time(),
        }
        jobs[job_id] = job

        def _prog(cur: int, tot: int, msg: str) -> None:
            job["message"] = msg
            job["progress_pct"] = max(15, min(95, int(round(cur * 100 / max(1, tot)))))
            job["logs"].append(f"[host_flow] {msg}")

        def _worker() -> None:
            try:
                rep = lib.generate_missing_slots_via_flow(
                    req.preset_id,
                    overwrite=req.overwrite,
                    cdp_url=cdp_url,
                    progress_cb=_prog,
                )
                for f in rep.get("failed") or []:
                    job["errors"].append(f"{f['slot']}: {f['error']}")
                job["status"] = "completed"
                job["progress_pct"] = 100
                job["message"] = (
                    f"✅ 动作库就绪：新生成 {len(rep.get('generated') or [])} 个，"
                    f"缓存复用 {len(rep.get('cached') or [])} 个，失败 {len(rep.get('failed') or [])} 个（刷新页面可见更新）"
                )
            except Exception as exc:
                job["status"] = "failed"
                job["errors"].append(str(exc))
                job["message"] = f"❌ Flow 动作生成异常：{exc}"
                job["logs"].append(f"[error] {exc}")

        pool.submit(_worker)
        return JSONResponse({"ok": True, "job_id": job_id})

    async def api_audience_generate_flow(request: Request) -> JSONResponse:
        req = AudienceFlowGenReq.model_validate(await request.json())
        job_id = uuid.uuid4().hex[:12]
        job: dict[str, Any] = {
            "job_id": job_id,
            "status": "running",
            "progress_pct": 10,
            "message": "🎬 正在用 Google Flow 生成 4 个皮克斯 3D 电影级台下观众反打镜头...",
            "logs": ["启动台下观众反打镜头库生成（爆笑/震惊/问号/鼓掌）"],
            "errors": [],
            "episode": None,
            "media_map": None,
            "export_result": None,
            "started_at": time.time(),
        }
        jobs[job_id] = job

        def _prog(cur: int, tot: int, msg: str) -> None:
            job["message"] = msg
            job["progress_pct"] = max(15, min(95, int(round(cur * 100 / max(1, tot)))))
            job["logs"].append(f"[audience_flow] {msg}")

        def _worker() -> None:
            try:
                rep = aud_lib.generate_missing_via_flow(
                    overwrite=req.overwrite,
                    cdp_url=cdp_url,
                    progress_cb=_prog,
                )
                for f in rep.get("failed") or []:
                    job["errors"].append(f"{f['reaction']}: {f['error']}")
                job["status"] = "completed"
                job["progress_pct"] = 100
                job["message"] = (
                    f"✅ 台下观众库就绪：新生成 {len(rep.get('generated') or [])} 个，"
                    f"缓存复用 {len(rep.get('cached') or [])} 个，失败 {len(rep.get('failed') or [])} 个（刷新页面可见更新）"
                )
            except Exception as exc:
                job["status"] = "failed"
                job["errors"].append(str(exc))
                job["message"] = f"❌ 观众镜头生成异常：{exc}"
                job["logs"].append(f"[error] {exc}")

        pool.submit(_worker)
        return JSONResponse({"ok": True, "job_id": job_id})

    routes = [
        Route("/", index, methods=["GET"]),
        Route("/stage.html", stage_html, methods=["GET"]),
        Route("/stage_3d.html", stage_3d_html, methods=["GET"]),
        Route("/api/comedy/bootstrap", api_bootstrap, methods=["GET"]),
        Route("/api/comedy/hotspots", api_hotspots, methods=["GET"]),
        Route("/api/comedy/kb/save-golden", api_save_golden, methods=["POST"]),
        Route("/api/comedy/kb/golden", api_list_golden, methods=["GET"]),
        Route("/api/comedy/hosts/generate-flow", api_hosts_generate_flow, methods=["POST"]),
        Route("/api/comedy/audience/generate-flow", api_audience_generate_flow, methods=["POST"]),
        Route("/api/comedy/cdp/connect", api_cdp_connect, methods=["POST"]),
        Route("/api/comedy/write", api_write, methods=["POST"]),
        Route("/api/comedy/format-copy", api_format_copy, methods=["POST"]),
        Route("/api/comedy/pipeline/run", api_pipeline_run, methods=["POST"]),
        Route("/api/comedy/pipeline/jobs/{job_id}", api_pipeline_job, methods=["GET"]),
        Route("/api/comedy/publish/list", api_publish_list, methods=["GET"]),
        Route("/api/comedy/publish/douyin-draft", api_publish_douyin_draft, methods=["POST"]),
        Mount("/vendor", app=StaticFiles(directory=str(VENDOR_DIR)), name="comedy_vendor"),
        Mount("/hosts", app=StaticFiles(directory=str(DEFAULT_COMEDY_HOSTS_DIR)), name="comedy_hosts"),
        Mount("/host_clips", app=StaticFiles(directory=str(lib.clips_root)), name="comedy_host_clips"),
        Mount("/audience_clips", app=StaticFiles(directory=str(aud_lib.clips_root)), name="comedy_audience_clips"),
        Mount("/k12_audio", app=StaticFiles(directory=str(DEFAULT_AUDIO_CACHE_DIR)), name="comedy_audio"),
    ]
    return Starlette(routes=routes)


def main(argv: list[str] | None = None) -> None:
    import uvicorn

    parser = argparse.ArgumentParser(description="Comedy Studio 双人脱口秀工作台 (8094)")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8094)
    args = parser.parse_args(argv)

    llm = build_default_llm(allow_none=True)
    tts = build_default_tts(use_env_tts=True)
    print(f"🎙️ Comedy Studio 启动于 http://{args.host}:{args.port}/")
    print(f"   LLM: {type(llm).__name__ if llm else 'offline'} | TTS: {tts.provider.provider_name}({tts.provider.model_name})")
    uvicorn.run(create_comedy_web_app(), host=args.host, port=args.port)


if __name__ == "__main__":
    main()
