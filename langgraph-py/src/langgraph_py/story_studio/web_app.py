"""`story_studio.web_app` — 独立语文绘本与 3D 卡通故事动画工坊 Web（默认端口 8092，与 `k12_tutor` 完全解耦）。

核心功能：
1. 浏览器 0 秒预览《守株待兔》（已自带你的 3D 宋国小农夫透明立绘）与《灰姑娘》2.5D 绘本动画；
2. 支持输入任意新语文故事标题（如《狐假虎威》《刻舟求剑》）一键建剧；
3. 资产工坊面板：查看故事所需角色/背景清单，网页直接选图上传 → 自动 Pillow 去白底抠图 → 实时刷新舞台；
4. 支持一键与飞书云盘 L2 双向同步（本地优先，云端防丢）；
5. 支持查看本机 MP4 导出环境并按需后台导出 1080P 横屏/竖屏 MP4 与 SRT 字幕。

启动方式：
    uv run python -m langgraph_py.story_studio.web_app --port 8092
    # 开启阿里云百炼多角色配音 + 飞书云盘资产同步：
    uv run python -m langgraph_py.story_studio.web_app --port 8092 --use-tts --feishu
"""

from __future__ import annotations

import argparse
import asyncio
import base64
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
import re
import tempfile
import threading
from typing import Any

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route
import uvicorn

from ..k12_tutor.tts import (
    DEFAULT_AUDIO_CACHE_DIR,
    DashScopeCosyVoiceTTS,
    K12TTSService,
    build_default_tts,
    describe_tts_provider,
    is_live_tts_provider,
    mime_type_for_format,
)
from ..k12_tutor.video.exporter import ExportPrerequisiteError
from ..k12_tutor.web_app import detect_lan_ip
from .assets import (
    DEFAULT_STORY_ASSETS_DIR,
    StoryAssetManager,
    normalize_asset_key,
)
from .director import StoryDirector, format_douyin_post_text
from .douyin_helper import (
    list_publish_bundles,
    open_bundle_in_finder,
    prefill_douyin_creator_draft,
)
from .exporter import (
    DEFAULT_STORY_VIDEOS_DIR,
    STORY_STAGE_HTML_PATH,
    StoryVideoExporter,
    check_story_export_prerequisites,
)
from .pipeline import StoryPipelineRunner
from .schemas import StoryAspectRatio, StoryStoryboard, StoryStyle
from .storyboard import StoryStoryboardBuilder, export_asset_manifest
from .styles import list_style_recipes
from .video_providers import check_chrome_cdp_ready, launch_story_studio_chrome

_WORKBENCH_HTML = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Story Studio · 语文绘本与 3D 卡通故事动画工坊</title>
  <style>
    :root {
      --bg: #0f172a; --panel: #1e293b; --card: #0f172a;
      --border: rgba(255,255,255,0.12); --text: #f8fafc; --sub: #94a3b8;
      --gold: #f59e0b; --teal: #14b8a6; --sky: #38bdf8;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; }
    body {
      background: var(--bg); color: var(--text);
      font-family: "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", -apple-system, sans-serif;
      padding: 16px 20px 32px;
    }
    .container { max-width: 1360px; margin: 0 auto; display: flex; flex-direction: column; gap: 14px; }
    .header {
      background: var(--panel); border: 1px solid var(--border); border-radius: 16px;
      padding: 14px 18px; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px;
    }
    .header h1 { font-size: 18px; font-weight: 800; display: flex; align-items: center; gap: 8px; }
    .pill {
      font-size: 11.5px; padding: 3px 10px; border-radius: 999px; font-weight: 700;
      background: rgba(245,158,11,0.18); color: #fde68a; border: 1px solid rgba(245,158,11,0.4);
    }
    .grid { display: grid; grid-template-columns: 1.55fr 1fr; gap: 16px; align-items: start; }
    @media (max-width: 1080px) { .grid { grid-template-columns: 1fr; } }
    .panel {
      background: var(--panel); border: 1px solid var(--border); border-radius: 16px; padding: 14px 16px;
    }
    .panel-head {
      display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 8px; margin-bottom: 12px;
    }
    .panel-title { font-size: 15px; font-weight: 800; }
    .row { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-bottom: 10px; }
    .input, .select {
      background: #0f172a; color: #f8fafc; border: 1px solid var(--border);
      border-radius: 9px; padding: 7px 10px; font-size: 13px; outline: none;
    }
    .btn {
      border: 1px solid var(--border); background: rgba(255,255,255,0.08); color: #fff;
      padding: 7px 13px; border-radius: 9px; font-size: 12.5px; font-weight: 700; cursor: pointer;
      display: inline-flex; align-items: center; gap: 5px;
    }
    .btn:hover { background: rgba(255,255,255,0.16); }
    .btn:disabled { opacity: 0.55; cursor: not-allowed; }
    .btn-primary { background: linear-gradient(135deg, #f59e0b, #ea580c); border-color: transparent; }
    .btn-teal { background: linear-gradient(135deg, #0d9488, #0284c7); border-color: transparent; }
    .btn-sm { padding: 5px 10px; font-size: 12px; }
    iframe.stage-frame {
      width: 100%; height: 590px; border: 0; border-radius: 14px; background: #000; display: block;
    }
    .asset-list { display: flex; flex-direction: column; gap: 10px; max-height: 620px; overflow-y: auto; }
    .asset-card {
      background: var(--card); border: 1px solid var(--border); border-radius: 12px;
      padding: 10px 12px; display: flex; gap: 12px; align-items: center;
    }
    .asset-thumb {
      width: 64px; height: 64px; border-radius: 10px; background: repeating-conic-gradient(#1e293b 0% 25%, #334155 0% 50%) 50% / 14px 14px;
      border: 1px solid var(--border); display: grid; place-items: center; overflow: hidden; flex-shrink: 0; font-size: 22px;
    }
    .asset-thumb img { width: 100%; height: 100%; object-fit: contain; }
    .asset-info { flex: 1; min-width: 0; }
    .asset-name { font-size: 13.5px; font-weight: 700; margin-bottom: 3px; }
    .asset-key { font-size: 11.5px; color: var(--sub); font-family: ui-monospace, monospace; word-break: break-all; }
    .status-bar {
      font-size: 12.5px; color: #fde68a; background: rgba(245,158,11,0.1);
      border: 1px solid rgba(245,158,11,0.28); border-radius: 10px; padding: 8px 12px; margin-bottom: 10px;
      line-height: 1.5;
    }
    .status-bar code { background: rgba(0,0,0,0.35); padding: 2px 6px; border-radius: 5px; color: #7dd3fc; }
    .pipe-steps { display: flex; flex-wrap: wrap; gap: 6px; margin: 6px 0 8px; }
    .pipe-step {
      font-size: 11.5px; padding: 3px 9px; border-radius: 999px; font-weight: 700;
      background: rgba(148,163,184,0.14); color: #94a3b8; border: 1px solid rgba(148,163,184,0.25);
    }
    .pipe-step.done { background: rgba(34,197,94,0.18); color: #4ade80; border-color: rgba(34,197,94,0.45); }
    .pipe-step.active { background: rgba(245,158,11,0.24); color: #fde68a; border-color: rgba(245,158,11,0.65); }
    .pipe-step.err { background: rgba(239,68,68,0.22); color: #fca5a5; border-color: rgba(239,68,68,0.55); }
    .pipe-bar-track {
      width: 100%; height: 8px; border-radius: 999px; background: rgba(255,255,255,0.1); overflow: hidden; margin: 6px 0;
    }
    .pipe-bar-fill {
      height: 100%; border-radius: 999px; background: linear-gradient(90deg, #f59e0b, #22c55e); transition: width 0.35s ease;
    }
    .pipe-log-box {
      max-height: 135px; overflow-y: auto; background: rgba(2,6,23,0.72); border: 1px solid rgba(255,255,255,0.1);
      border-radius: 8px; padding: 7px 10px; font-family: ui-monospace, monospace; font-size: 11.5px;
      color: #cbd5e1; line-height: 1.55; margin-top: 6px; white-space: pre-wrap;
    }
  </style>
</head>
<body>
  <div class="container">
    <header class="header">
      <div>
        <h1>🏮 Story Studio · 语文绘本与 3D 卡通故事工坊 <span class="pill" id="modePill">初始化中...</span></h1>
        <div style="font-size:12.5px;color:#94a3b8;margin-top:3px;">0 元本地/对话生图导入 + Pillow 自动透明抠图 + 飞书免费云盘防丢 + 2.5D 动态舞台 & 1080P MP4 导出</div>
      </div>
      <div style="display:flex;gap:8px;flex-wrap:wrap;">
        <button class="btn" onclick="window.open('/story/stage', '_blank')">↗️ 全屏独立舞台</button>
        <button class="btn" onclick="copyDouyinPost()">📋 复制抖音文案</button>
        <button class="btn" onclick="togglePublishDrawer()">📦 抖音发布包</button>
        <button class="btn btn-teal" onclick="syncFeishu()">☁️ 同步飞书云盘</button>
        <button class="btn btn-primary" id="btnExport" onclick="exportMp4()">⬇️ 导出 1080P MP4</button>
      </div>
    </header>

    <!-- A4: 一键全自动生产 & 批量队列导演台 -->
    <section class="panel" style="padding:12px 16px;">
      <div class="panel-head" style="margin-bottom:8px;">
        <div class="panel-title">🚀 一键全自动生产流水线（LangGraph 断点续传 · 默认 9:16 抖音竖屏）</div>
        <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
          <span style="font-size:12px;color:#94a3b8;" id="cdpStatusText">检测当前 Chrome 中...</span>
          <button class="btn btn-sm btn-teal" id="btnConnectChrome" onclick="connectMyChrome()">🔗 连接我当前 Chrome</button>
        </div>
      </div>
      <div class="row" style="margin-bottom:6px;">
        <input id="inpBatchStories" class="input" style="flex:1;min-width:240px;" placeholder="输入 1 个或多个故事名（逗号分隔，如：狐假虎威, 曹冲称象）" />
        <select id="selAutoAspect" class="select">
          <option value="9:16" selected>📱 9:16 抖音竖屏（默认）</option>
          <option value="16:9">🖥️ 16:9 横屏</option>
        </select>
        <select id="selAutoProvider" class="select">
          <option value="flow" selected>🎬 Google Flow 3D（Pro积分）</option>
          <option value="stopmotion">🧸 0积分定格切片（粘土/剪纸）</option>
          <option value="mock">🧪 离线快速演练</option>
        </select>
        <button class="btn btn-primary" id="btnAutoPipeline" onclick="runAutoPipeline()">🚀 一键全自动出片</button>
      </div>
      <div class="status-bar" id="pipelineStatusBar" style="margin-bottom:0;display:none;"></div>
      <div id="publishDrawer" style="display:none;margin-top:10px;border-top:1px solid var(--border);padding-top:10px;">
        <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;">
          <div style="font-size:13px;font-weight:800;color:#7dd3fc;">📦 已产出 4 件套抖音发布包（MP4 + 封面 + 文案 + 字幕 + QA）</div>
          <button class="btn btn-sm" onclick="loadPublishBundles()">🔄 刷新发布包</button>
        </div>
        <div id="publishBundleList" style="display:flex;flex-direction:column;gap:8px;font-size:12.5px;color:#94a3b8;">加载中...</div>
      </div>
    </section>

    <div class="grid">
      <!-- 左侧：2.5D 绘本舞台 -->
      <section class="panel">
        <div class="panel-head">
          <div class="panel-title">🎬 2.5D 绘本动画舞台</div>
          <div style="font-size:12px;color:#94a3b8;" id="storySummary"></div>
        </div>
        <div class="row">
          <select id="selPreset" class="select">
            <option value="shou_zhu_dai_tu">🌾 成语寓言 · 《守株待兔》</option>
            <option value="cinderella">✨ 经典童话 · 《灰姑娘》</option>
          </select>
          <input id="inpCustom" class="input" style="width:185px;" placeholder="或输入新故事名（如 狐假虎威）" />
          <select id="selRecipe" class="select" title="账号统一视觉风格配方（Style Recipe）">
            <option value="pixar_3d_warm" selected>🎨 皮克斯暖光 3D</option>
            <option value="clay_stopmotion">🎨 国风粘土定格</option>
            <option value="ink_papercut">🎨 宋代水墨剪纸</option>
            <option value="fairy_watercolor">🎨 柔和童话水彩</option>
          </select>
          <select id="selAspect" class="select">
            <option value="16:9" selected>16:9 横屏</option>
            <option value="9:16">9:16 竖屏（抖音）</option>
          </select>
          <select id="selBgm" class="select" title="导出 MP4 时自动混音的背景音乐氛围">
            <option value="auto" selected>🎵 BGM: 自动匹配</option>
            <option value="guofeng_warm">🎵 古风暖韵</option>
            <option value="fairy_magical">🎵 童话星光</option>
            <option value="playful_cheerful">🎵 轻快童趣</option>
            <option value="none">🔇 关闭 BGM</option>
          </select>
          <label style="display:inline-flex;align-items:center;gap:4px;font-size:12.5px;cursor:pointer;">
            <input type="checkbox" id="chkTts" /> 启用百炼配音
          </label>
          <button class="btn btn-primary" onclick="loadCurrentStory()">✨ AI 编剧 / 加载</button>
        </div>
        <div class="status-bar" id="exportStatusBar">正在检测本机 MP4 导出环境...</div>
        <iframe id="stageFrame" class="stage-frame" src="/story/stage?embed=1" allow="autoplay"></iframe>
      </section>

      <!-- 右侧：角色立绘 & 背景资产工坊 -->
      <aside class="panel">
        <div class="panel-head">
          <div class="panel-title">🎨 分幕 Flow 真动画 / 3D 首帧 & 角色资产</div>
          <button class="btn btn-sm" onclick="loadCurrentStory()">🔄 刷新</button>
        </div>
        <div style="font-size:12px;color:#94a3b8;margin-bottom:10px;line-height:1.5;">
          支持给每一幕导入 <b>Google Flow (Veo) 导出的 3D 动画 .mp4</b>（或 3D 首帧图）与透明角色立绘；点 <b>「📋 复制 Flow 提示词」</b> 可直接粘贴进 Flow 生成大片！
        </div>
        <div class="asset-list" id="assetList">
          <div style="color:#94a3b8;font-size:13px;padding:16px;text-align:center;">加载资产清单中...</div>
        </div>
      </aside>
    </div>
  </div>

  <input type="file" id="hiddenFileInput" accept="image/*" style="display:none;" />
  <input type="file" id="hiddenVideoInput" accept="video/mp4,video/webm,video/quicktime" style="display:none;" />

  <script>
    const S = { sb: null, manifest: null, douyinPostText: "", uploadTarget: null, ttsLive: false };

    function esc(s) {
      return String(s == null ? "" : s).replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
    }

    async function api(url, opts = {}) {
      const r = await fetch(url, { headers: { "Content-Type": "application/json" }, ...opts });
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || `HTTP ${r.status}`);
      return d;
    }

    function sendToStage(sb) {
      const f = document.getElementById("stageFrame");
      const post = () => { try { f.contentWindow.postMessage({ type: "LOAD_STORYBOARD", storyboard: sb }, "*"); } catch(_){} };
      if (f.contentWindow && f.contentDocument && f.contentDocument.readyState === "complete") post();
      else f.onload = post;
    }

    async function loadMeta() {
      const info = await api("/api/story/presets");
      S.ttsLive = Boolean(info.tts_live);
      if (S.ttsLive) document.getElementById("chkTts").checked = true;
      document.getElementById("modePill").textContent = `AI编剧: ${info.llm_label || "模板"} ｜ ${info.tts_label} ｜ 飞书 L2: ${info.feishu_enabled ? "已开启" : "纯本地"}`;
      const p = info.prerequisites;
      const bar = document.getElementById("exportStatusBar");
      if (p.ready) {
        bar.innerHTML = `✅ 本机 1080P MP4 导出环境已就绪，可随时一键导出！`;
      } else {
        bar.innerHTML = `💡 网页动画可直接 0 秒观看；需要导出 MP4 时先安装开源工具：<code>${esc(p.install_hint)}</code>`;
      }
    }

    function renderAssetPanel(manifest, sb) {
      const list = document.getElementById("assetList");
      const urlMap = {};
      (sb.scenes || []).forEach(sc => {
        if (sc.background_id && sc.background_url) urlMap["bg:" + sc.background_id] = sc.background_url;
        (sc.characters || []).forEach(c => {
          if (c.sprite_url) urlMap["char:" + c.character_id + ":" + c.emotion] = c.sprite_url;
        });
      });

      let html = "";
      // 1) 分幕 Google Flow 真动画 MP4 & 3D 首帧管理区（最直观！）
      const scList = manifest.scenes || [];
      if (scList.length) {
        html += `<div style="font-size:12px;font-weight:800;color:#fde68a;margin:2px 0 4px;">🎬 分幕 3D 首帧与 Google Flow 真动画（导入 MP4 立即替换当前幕）</div>`;
        scList.forEach((sc, sIdx) => {
          const hasClip = Boolean(sc.video_clip_url);
          const hasImg = Boolean(sc.background_url);
          const statusTag = hasClip
            ? '<span style="color:#4ade80;font-size:11px;">● 已导入 Flow 真动画 MP4</span>'
            : (hasImg ? '<span style="color:#38bdf8;font-size:11px;">● 已就绪 3D 情景首帧</span>' : '<span style="color:#94a3b8;font-size:11px;">○ 内置兜底</span>');
          const thumbHtml = hasImg
            ? `<img src="${esc(sc.background_url)}?t=${Date.now()}" style="object-fit:cover;" />`
            : (hasClip ? "🎞️" : `S${sc.seq_no}`);
          const imgKey = sc.scene_image_asset_key || `${manifest.story_id}/scene_s${sc.seq_no}`;
          const clipKey = sc.clip_asset_key || `${manifest.story_id}/clip_s${sc.seq_no}`;
          html += `
            <div class="asset-card" style="flex-direction:column;align-items:stretch;gap:8px;">
              <div style="display:flex;gap:10px;align-items:center;">
                <div class="asset-thumb">${thumbHtml}</div>
                <div class="asset-info">
                  <div class="asset-name">第 ${sc.seq_no} 幕 · ${esc(sc.title)} ${statusTag}</div>
                  <div class="asset-key">${esc(clipKey)}</div>
                </div>
              </div>
              <div style="display:flex;flex-wrap:wrap;gap:6px;">
                ${sc.flow_prompt ? `<button class="btn btn-sm" onclick="copyFlowPrompt(${sIdx})">📋 复制 Flow 提示词</button>` : ""}
                ${hasImg ? `<a class="btn btn-sm" style="text-decoration:none;" href="${esc(sc.background_url)}" download="scene_s${sc.seq_no}.png">⬇️ 下载首帧</a>` : ""}
                <button class="btn btn-sm" onclick="triggerUpload('background', '${esc(imgKey)}')">🖼️ 导入 3D 首帧</button>
                <button class="btn btn-sm btn-primary" onclick="triggerVideoUpload('${esc(clipKey)}')">🎬 导入 Flow MP4</button>
              </div>
              <div style="display:flex;gap:6px;align-items:center;margin-top:2px;">
                <input id="note_s${sc.seq_no}" class="input" style="flex:1;padding:4px 8px;font-size:11.5px;" placeholder="审片批注（如：表情更夸张、节奏慢一点）..." />
                <button class="btn btn-sm" onclick="hotfixScene(${sc.seq_no})">🔁 重绘本幕</button>
              </div>
            </div>`;
        });
      }

      html += `<div style="font-size:12px;font-weight:800;color:#93c5fd;margin:8px 0 4px;">🧍 透明角色立绘参考（可传进 Flow Ingredients 锁定角色一致性）</div>`;
      (manifest.characters || []).forEach(ch => {
        const entries = Object.entries(ch.sprite_assets || {});
        const firstKey = entries.length ? entries[0][1] : `${manifest.story_id}/${ch.character_id}_happy`;
        const primaryKey = (ch.sprite_assets && (ch.sprite_assets.happy || ch.sprite_assets.magical || ch.sprite_assets.neutral)) || firstKey;
        const resolvedUrl = Object.keys(urlMap).find(k => k.startsWith("char:" + ch.character_id + ":"));
        const imgSrc = resolvedUrl ? `${urlMap[resolvedUrl]}?t=${Date.now()}` : "";
        html += `
          <div class="asset-card">
            <div class="asset-thumb">${imgSrc ? `<img src="${esc(imgSrc)}" />` : "🧍"}</div>
            <div class="asset-info">
              <div class="asset-name">🎭 角色：${esc(ch.display_name)} ${imgSrc ? '<span style="color:#4ade80;font-size:11px;">● 已就绪</span>' : '<span style="color:#fbbf24;font-size:11px;">○ 待导入</span>'}</div>
              <div class="asset-key">${esc(primaryKey)}</div>
            </div>
            <div style="display:flex;gap:5px;flex-wrap:wrap;">
              ${imgSrc ? `<a class="btn btn-sm" style="text-decoration:none;" href="${esc(urlMap[resolvedUrl])}" download="${esc(ch.character_id)}.png">⬇️</a>` : ""}
              <button class="btn btn-sm" onclick="triggerUpload('character', '${esc(primaryKey)}')">📤 导入/抠图</button>
            </div>
          </div>`;
      });

      (manifest.backgrounds || []).forEach(bg => {
        const imgSrc = urlMap["bg:" + bg.background_id] ? `${urlMap["bg:" + bg.background_id]}?t=${Date.now()}` : "";
        html += `
          <div class="asset-card">
            <div class="asset-thumb">${imgSrc ? `<img src="${esc(imgSrc)}" style="object-fit:cover;" />` : "🏞️"}</div>
            <div class="asset-info">
              <div class="asset-name">🖼️ 背景：${esc(bg.title || bg.background_id)} ${imgSrc ? '<span style="color:#4ade80;font-size:11px;">● 已就绪</span>' : '<span style="color:#94a3b8;font-size:11px;">○ 内置兜底</span>'}</div>
              <div class="asset-key">${esc(bg.asset_key)}</div>
            </div>
            <button class="btn btn-sm" onclick="triggerUpload('background', '${esc(bg.asset_key)}')">📤 导入背景</button>
          </div>`;
      });

      list.innerHTML = html || `<div style="color:#94a3b8;font-size:13px;">当前剧本无额外美术资产。</div>`;
    }

    async function loadCurrentStory() {
      const custom = (document.getElementById("inpCustom").value || "").trim();
      const story = custom || document.getElementById("selPreset").value;
      const aspect = document.getElementById("selAspect").value;
      const styleRecipe = document.getElementById("selRecipe").value || "pixar_3d_warm";
      const bindTts = Boolean(document.getElementById("chkTts").checked);
      document.getElementById("storySummary").textContent = "⏳ 加载中...";
      try {
        const data = await api("/api/story/storyboard", {
          method: "POST",
          body: JSON.stringify({ story, aspect_ratio: aspect, style_recipe: styleRecipe, bind_tts: bindTts }),
        });
        S.sb = data.storyboard;
        S.manifest = data.manifest;
        S.douyinPostText = data.douyin_post_text || "";
        sendToStage(S.sb);
        renderAssetPanel(S.manifest, S.sb);
        const srcTag = S.sb.generated_by && S.sb.generated_by !== "preset" ? ` · AI(${S.sb.generated_by})` : "";
        document.getElementById("storySummary").textContent = `${S.sb.scenes.length} 幕 · 约 ${(S.sb.total_duration_ms / 1000).toFixed(1)} 秒${srcTag}`;
      } catch (e) {
        document.getElementById("storySummary").textContent = `加载失败：${e.message}`;
      }
    }

    function triggerUpload(kind, assetKey) {
      S.uploadTarget = { kind, assetKey };
      const inp = document.getElementById("hiddenFileInput");
      inp.value = "";
      inp.click();
    }

    function triggerVideoUpload(assetKey) {
      S.uploadVideoKey = assetKey;
      const inp = document.getElementById("hiddenVideoInput");
      inp.value = "";
      inp.click();
    }

    async function copyFlowPrompt(sceneIdx) {
      const sc = S.manifest && S.manifest.scenes && S.manifest.scenes[sceneIdx];
      if (!sc || !sc.flow_prompt) return;
      const bar = document.getElementById("exportStatusBar");
      try {
        await navigator.clipboard.writeText(sc.flow_prompt);
        bar.textContent = `📋 已复制第 ${sc.seq_no} 幕 Google Flow (Veo) 提示词！直接粘贴进 Flow 即可生成真 3D 动画。`;
      } catch (_) {
        window.prompt(`复制第 ${sc.seq_no} 幕 Flow 提示词：`, sc.flow_prompt);
      }
    }

    document.getElementById("hiddenVideoInput").onchange = async (ev) => {
      const file = ev.target.files && ev.target.files[0];
      if (!file || !S.uploadVideoKey) return;
      const bar = document.getElementById("exportStatusBar");
      bar.textContent = `⏳ 正在导入真动画片段 ${file.name}（自动保存本地并同步飞书）...`;
      try {
        const resp = await fetch(`/api/story/clips/upload?asset_key=${encodeURIComponent(S.uploadVideoKey)}&upload_remote=true`, {
          method: "POST",
          headers: { "Content-Type": file.type || "video/mp4" },
          body: file,
        });
        const data = await resp.json();
        if (!resp.ok) throw new Error(data.error || `HTTP ${resp.status}`);
        bar.textContent = `✅ ${data.note || "真 3D 动画 MP4 已绑定到当前幕，马上点击播放看效果！"}`;
        await loadCurrentStory();
      } catch (e) {
        bar.textContent = `❌ 导入视频片段失败：${e.message}`;
      }
    };

    document.getElementById("hiddenFileInput").onchange = async (ev) => {
      const file = ev.target.files && ev.target.files[0];
      if (!file || !S.uploadTarget) return;
      const bar = document.getElementById("exportStatusBar");
      bar.textContent = `⏳ 正在导入 ${file.name} 并执行自动透明抠图...`;
      const reader = new FileReader();
      reader.onload = async () => {
        try {
          const b64 = String(reader.result || "").split(",").pop();
          const res = await api("/api/story/assets/upload", {
            method: "POST",
            body: JSON.stringify({
              kind: S.uploadTarget.kind,
              asset_key: S.uploadTarget.assetKey,
              data_base64: b64,
              cutout: S.uploadTarget.kind === "character",
              upload_remote: true,
            }),
          });
          bar.textContent = `✅ ${res.note || "图片已导入并更新至舞台！"}`;
          await loadCurrentStory();
        } catch (e) {
          bar.textContent = `❌ 导入失败：${e.message}`;
        }
      };
      reader.readAsDataURL(file);
    };

    async function syncFeishu() {
      const bar = document.getElementById("exportStatusBar");
      bar.textContent = "☁️ 正在与飞书云盘双向同步故事资产...";
      try {
        const rep = await api("/api/story/assets/sync", { method: "POST", body: "{}" });
        if (!rep.remote_enabled) {
          bar.innerHTML = `💡 未启用飞书云盘同步（请在 <code>.env</code> 配置 <code>FEISHU_STORY_FOLDER_TOKEN</code> 并启动时加 <code>--feishu</code>）。`;
          return;
        }
        bar.textContent = `☁️ 同步完成：上传 ${rep.uploaded}，拉取 ${rep.downloaded}，跳过 ${rep.skipped}${rep.failed.length ? "，异常：" + rep.failed.join("；") : ""}`;
        await loadCurrentStory();
      } catch (e) {
        bar.textContent = `❌ 飞书同步失败：${e.message}`;
      }
    }

    async function copyDouyinPost() {
      if (!S.douyinPostText) return;
      const bar = document.getElementById("exportStatusBar");
      try {
        await navigator.clipboard.writeText(S.douyinPostText);
        bar.textContent = "📋 已复制抖音发布文案（含标题、简介、话题标签与 AI 声明提醒）！";
      } catch (_) {
        window.prompt("复制抖音发布文案：", S.douyinPostText);
      }
    }

    async function exportMp4() {
      if (!S.sb) return;
      const bar = document.getElementById("exportStatusBar");
      const btn = document.getElementById("btnExport");
      const bgmMood = document.getElementById("selBgm").value || "auto";
      btn.disabled = true;
      bar.textContent = "⏳ 正在提交 1080P MP4 渲染任务（含多角色配音 + BGM 自动闪避 + 抖音发布包）...";
      const renderLinks = (r) => {
        let html = `✅ 导出完成！<a href="${r.download_mp4_url}" class="btn btn-primary btn-sm" style="margin-left:6px;text-decoration:none;">⬇️ 下载 MP4</a> <a href="${r.download_srt_url}" class="btn btn-sm" style="text-decoration:none;">📄 SRT</a>`;
        if (r.download_txt_url) html += ` <a href="${r.download_txt_url}" class="btn btn-sm" style="text-decoration:none;">📝 抖音文案</a>`;
        if (r.download_cover_url) html += ` <a href="${r.download_cover_url}" class="btn btn-sm" style="text-decoration:none;">🖼️ 封面图</a>`;
        return html;
      };
      try {
        const resp = await fetch("/api/story/render", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ storyboard: S.sb, quality: "1080p", bgm_mood: bgmMood }),
        });
        const data = await resp.json();
        if (!resp.ok) {
          bar.innerHTML = `⚠️ ${esc(data.error || "导出环境未就绪")}`;
          btn.disabled = false;
          return;
        }
        if (data.status === "done" && data.result) {
          bar.innerHTML = renderLinks(data);
          btn.disabled = false;
          return;
        }
        const jobId = data.job_id;
        const poll = async () => {
          const st = await api(`/api/story/jobs/${encodeURIComponent(jobId)}`);
          if (st.status === "running") {
            const pct = st.total_frames ? Math.round((st.current_frame * 100) / st.total_frames) : 0;
            bar.textContent = `🎬 正在逐帧渲染绘本：${st.message || ""}（${pct}%）`;
            setTimeout(poll, 800);
          } else if (st.status === "done" && st.result) {
            bar.innerHTML = renderLinks(st.result);
            btn.disabled = false;
          } else {
            bar.textContent = `❌ 导出失败：${st.error || st.message}`;
            btn.disabled = false;
          }
        };
        setTimeout(poll, 600);
      } catch (e) {
        bar.textContent = `❌ 请求异常：${e.message}`;
        btn.disabled = false;
      }
    }

    function renderChromeStatusBadge(cdp) {
      const cdpEl = document.getElementById("cdpStatusText");
      if (!cdpEl || !cdp) return;
      if (cdp.ready && cdp.verified_tabs) {
        const flowTag = cdp.flow_ready ? '<span style="color:#4ade80;font-weight:700;">Google Flow 已连接 ✅</span>' : '<span style="color:#fbbf24;">Flow 未打开</span>';
        const dyTag = cdp.douyin_ready ? '<span style="color:#4ade80;font-weight:700;">抖音创作者中心 已连接 ✅</span>' : '<span style="color:#fbbf24;">抖音未打开</span>';
        cdpEl.innerHTML = `🟢 已直连你当前 Chrome（${cdp.open_tabs || 0} 个标签）｜ ${flowTag} ｜ ${dyTag}`;
      } else if (cdp.chrome_detected) {
        cdpEl.innerHTML = `🟡 已检测到你当前 Chrome（点右侧按钮授权一次，即可直连你的 Flow 与抖音，无需再开第二个浏览器）`;
      } else {
        cdpEl.textContent = `⚪ 未检测到远程调试 Chrome（请在 Chrome 打开 chrome://inspect/#remote-debugging 勾选允许）`;
      }
    }

    async function connectMyChrome() {
      const bar = document.getElementById("pipelineStatusBar");
      const btn = document.getElementById("btnConnectChrome");
      bar.style.display = "block";
      btn.disabled = true;
      bar.textContent = "🔗 正在直连你当前登录的 Chrome（如果 Chrome 顶部弹出「允许远程调试」提示，点一下「允许」即可）...";
      try {
        const res = await api("/api/story/cdp/connect", { method: "POST", body: "{}" });
        renderChromeStatusBadge(res);
        if (res.ready && res.verified_tabs) {
          bar.innerHTML = `✅ 已成功直连你自己的 Chrome！<b>Google Flow：${res.flow_ready ? "已就绪 ✅" : "未打开"}</b> ｜ <b>抖音创作者中心：${res.douyin_ready ? "已就绪 ✅" : "未打开"}</b>（不用开第二个浏览器，直接出片即可！）`;
        } else {
          bar.textContent = `⚠️ ${res.error || "连接未完成，请确认在 Chrome 弹窗里点了「允许」"}`;
        }
      } catch (e) {
        bar.textContent = `❌ 连接异常：${e.message}`;
      } finally {
        btn.disabled = false;
      }
    }

    async function loadPublishBundles() {
      const box = document.getElementById("publishBundleList");
      try {
        const data = await api("/api/story/publish/list");
        renderChromeStatusBadge(data.cdp);
        const items = data.bundles || [];
        if (!items.length) {
          box.innerHTML = `<div style="color:#94a3b8;">暂无 4 件套发布包，点上方「🚀 一键全自动出片」即可生成。</div>`;
          return;
        }
        box.innerHTML = items.map(b => `
          <div class="asset-card" style="justify-content:space-between;flex-wrap:wrap;">
            <div>
              <div class="asset-name">${esc(b.title)} <span class="pill">${esc(b.aspect_ratio || "9:16")}</span> ${b.qa_passed ? '<span style="color:#4ade80;font-size:11px;">● QA 通过</span>' : '<span style="color:#f87171;font-size:11px;">● QA 需复核</span>'}</div>
              <div class="asset-key">${esc(b.bundle_dir)} · ${b.size_mb} MB · ${esc(b.updated_at)}</div>
            </div>
            <div style="display:flex;gap:6px;flex-wrap:wrap;">
              <button class="btn btn-sm" onclick="prefillDouyin('${esc(b.bundle_dir)}', true)">👁️ 预览草稿</button>
              <button class="btn btn-sm btn-primary" onclick="prefillDouyin('${esc(b.bundle_dir)}', false)">📱 填好抖音草稿</button>
            </div>
          </div>`).join("");
      } catch (e) {
        box.textContent = `加载发布包失败：${e.message}`;
      }
    }

    function togglePublishDrawer(forceOpen) {
      const d = document.getElementById("publishDrawer");
      const rect = d.getBoundingClientRect();
      const inView = rect.top >= 0 && rect.top < window.innerHeight - 60;
      const show = forceOpen === true ? true : (d.style.display === "none" || !inView);
      d.style.display = show ? "block" : "none";
      if (show) {
        loadPublishBundles();
        setTimeout(() => d.scrollIntoView({ behavior: "smooth", block: "center" }), 60);
      }
    }

    async function prefillDouyin(bundleDir, dryRun) {
      const bar = document.getElementById("pipelineStatusBar");
      bar.style.display = "block";
      bar.textContent = dryRun ? "⏳ 正在解析抖音发布包..." : "📱 正在通过 Chrome CDP 打开抖音创作者后台并自动填好草稿（将停在发布按钮前）...";
      try {
        const res = await api("/api/story/publish/douyin-draft", {
          method: "POST",
          body: JSON.stringify({ bundle_dir: bundleDir, dry_run: dryRun }),
        });
        bar.textContent = res.ok ? (res.message || "✅ 草稿已就绪") : `⚠️ ${res.error || "填表未完成"}`;
      } catch (e) {
        bar.textContent = `❌ 抖音草稿助手异常：${e.message}`;
      }
    }

    const PIPE_NODES = [
      { id: "direct_script", label: "1.AI编剧" },
      { id: "prepare_char_refs", label: "2.定妆照" },
      { id: "generate_video_clips", label: "3.动画队列" },
      { id: "synthesize_audio", label: "4.免费配音" },
      { id: "export_and_mix", label: "5.渲染混音" },
      { id: "qa_verify", label: "6.QA质检" },
      { id: "archive_and_publish", label: "7.发布包" },
    ];

    function renderPipelineProgress(bar, st, startedAtMs) {
      const curIdx = PIPE_NODES.findIndex(n => n.id === st.current_node);
      const isDone = st.status === "done";
      const isErr = st.status === "error";
      const pct = isDone ? 100 : Math.max(5, Math.min(99, Number(st.percent || (curIdx >= 0 ? Math.round(((curIdx + 0.5) / PIPE_NODES.length) * 100) : 8))));
      const elapsedSec = Math.max(0, Math.floor((Date.now() - startedAtMs) / 1000));
      const mm = String(Math.floor(elapsedSec / 60)).padStart(2, "0");
      const ss = String(elapsedSec % 60).padStart(2, "0");

      const pillsHtml = PIPE_NODES.map((n, i) => {
        let cls = "pipe-step";
        let icon = "";
        if (isDone || (curIdx > i)) { cls += " done"; icon = "✓ "; }
        else if (curIdx === i) { cls += isErr ? " err" : " active"; icon = isErr ? "✗ " : "⏳ "; }
        return `<span class="${cls}">${icon}${n.label}</span>`;
      }).join("");

      const errs = [];
      if (st.error) errs.push(st.error);
      (st.results || []).forEach(r => {
        (r.errors || []).forEach(e => errs.push(`${r.story_title || ""}: ${e}`));
      });
      const errHtml = errs.length
        ? `<div style="margin-top:6px;padding:6px 10px;border-radius:8px;background:rgba(239,68,68,0.16);border:1px solid rgba(239,68,68,0.45);color:#fecaca;font-size:12px;">⚠️ 发现异常/失败项（共 ${errs.length} 条）：<br/>${errs.slice(0, 6).map(e => "• " + esc(e)).join("<br/>")}</div>`
        : "";

      const logs = st.step_logs || [];
      const headline = isDone
        ? (errs.length ? `⚠️ 流水线已结束（部分幕有失败，请看下方红色提示）` : `✅ 全自动流水线完成！`)
        : (isErr ? `❌ 流水线执行失败` : `⏳ 正在执行：${esc(st.current_message || (logs.length ? logs[logs.length - 1] : "准备中..."))}`);

      const doneAction = isDone
        ? `<button class="btn btn-sm btn-primary" style="margin-left:8px;" onclick="togglePublishDrawer()">📦 查看抖音 4 件套发布包</button>`
        : "";

      bar.innerHTML = `
        <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap;">
          <div><b>${headline}</b>${doneAction}</div>
          <div style="font-size:12px;color:#cbd5e1;font-family:ui-monospace,monospace;">进度 ${pct}% · 已用时 ${mm}:${ss}</div>
        </div>
        <div class="pipe-bar-track"><div class="pipe-bar-fill" style="width:${pct}%;${isErr ? "background:#ef4444;" : ""}"></div></div>
        <div class="pipe-steps">${pillsHtml}</div>
        ${errHtml}
        <div class="pipe-log-box" id="pipeLogBox">${logs.slice(-18).map(l => esc(l)).join("\\n")}</div>
      `;
      const lb = document.getElementById("pipeLogBox");
      if (lb) lb.scrollTop = lb.scrollHeight;
    }

    async function runAutoPipeline() {
      const raw = (document.getElementById("inpBatchStories").value || "").trim() || (document.getElementById("inpCustom").value || "").trim() || document.getElementById("selPreset").value;
      const stories = raw.split(/[,，\\n]+/).map(s => s.trim()).filter(Boolean);
      const aspect = document.getElementById("selAutoAspect").value || "9:16";
      const provider = document.getElementById("selAutoProvider").value || "flow";
      const styleRecipe = document.getElementById("selRecipe").value || "pixar_3d_warm";
      const bgmMood = document.getElementById("selBgm").value || "auto";
      const bindTts = Boolean(document.getElementById("chkTts").checked);
      const bar = document.getElementById("pipelineStatusBar");
      const btn = document.getElementById("btnAutoPipeline");
      const startedAt = Date.now();
      bar.style.display = "block";
      btn.disabled = true;
      renderPipelineProgress(bar, {
        status: "running",
        current_node: "direct_script",
        percent: 5,
        current_message: `正在提交 ${stories.length} 部故事：${stories.join("、")}（${aspect} · ${provider}）...`,
        step_logs: [`已提交任务：${stories.join("、")}（${aspect} / ${styleRecipe} / ${provider}）`],
      }, startedAt);
      try {
        const data = await api("/api/story/pipeline/run", {
          method: "POST",
          body: JSON.stringify({ stories, aspect_ratio: aspect, style_recipe: styleRecipe, video_provider: provider, bgm_mood: bgmMood, bind_tts: bindTts }),
        });
        const jobId = data.job_id;
        const poll = async () => {
          const st = await api(`/api/story/pipeline/jobs/${encodeURIComponent(jobId)}`);
          renderPipelineProgress(bar, st, startedAt);
          if (st.status === "running") {
            setTimeout(poll, 1000);
          } else if (st.status === "done") {
            btn.disabled = false;
            await loadPublishBundles();
            await loadCurrentStory();
          } else {
            btn.disabled = false;
          }
        };
        setTimeout(poll, 700);
      } catch (e) {
        renderPipelineProgress(bar, { status: "error", error: e.message, step_logs: [`请求失败：${e.message}`] }, startedAt);
        btn.disabled = false;
      }
    }

    async function hotfixScene(seqNo) {
      if (!S.sb) return;
      const inp = document.getElementById(`note_s${seqNo}`);
      const note = inp ? inp.value.trim() : "";
      const provider = document.getElementById("selAutoProvider").value || "flow";
      const bar = document.getElementById("pipelineStatusBar");
      const startedAt = Date.now();
      bar.style.display = "block";
      renderPipelineProgress(bar, {
        status: "running",
        current_node: "generate_video_clips",
        percent: 25,
        current_message: `正在局部热修第 ${seqNo} 幕${note ? "（批注：" + note + "）" : ""}...`,
        step_logs: [`提交第 ${seqNo} 幕局部热修任务...`],
      }, startedAt);
      try {
        const data = await api("/api/story/pipeline/hotfix", {
          method: "POST",
          body: JSON.stringify({
            story: S.sb.title,
            aspect_ratio: S.sb.aspect_ratio || "9:16",
            style_recipe: S.sb.style_recipe || "pixar_3d_warm",
            video_provider: provider,
            scene_seq: seqNo,
            review_note: note,
            bind_tts: Boolean(document.getElementById("chkTts").checked),
          }),
        });
        const jobId = data.job_id;
        const poll = async () => {
          const st = await api(`/api/story/pipeline/jobs/${encodeURIComponent(jobId)}`);
          renderPipelineProgress(bar, st, startedAt);
          if (st.status === "running") {
            setTimeout(poll, 1000);
          } else if (st.status === "done") {
            await loadPublishBundles();
            await loadCurrentStory();
          }
        };
        setTimeout(poll, 700);
      } catch (e) {
        renderPipelineProgress(bar, { status: "error", error: e.message, step_logs: [`热修提交失败：${e.message}`] }, startedAt);
      }
    }

    (async function boot() {
      await loadMeta();
      await loadCurrentStory();
      loadPublishBundles();
    })();
  </script>
</body>
</html>
"""


def create_story_studio_app(
    *,
    assets_dir: str | Path = DEFAULT_STORY_ASSETS_DIR,
    videos_dir: str | Path | None = None,
    asset_manager: StoryAssetManager | None = None,
    video_exporter: StoryVideoExporter | None = None,
    director: StoryDirector | None = None,
    pipeline_runner: StoryPipelineRunner | None = None,
    use_env_llm: bool = False,
    tts: K12TTSService | None = None,
    use_env_tts: bool = False,
    enable_env_feishu: bool = True,
    auto_sync_on_startup: bool = True,
    audio_cache_dir: str | Path = DEFAULT_AUDIO_CACHE_DIR,
) -> Starlette:
    """构建独立 Story Studio 语文绘本工坊 Starlette ASGI 应用。"""
    owns_tts = tts is None
    active_tts = (
        tts
        if tts is not None
        else build_default_tts(use_env_tts=use_env_tts, cache_dir=audio_cache_dir)
    )
    owns_mgr = asset_manager is None
    active_mgr = asset_manager or StoryAssetManager(
        assets_dir=assets_dir,
        enable_env_feishu=enable_env_feishu,
    )
    resolved_videos_dir = Path(videos_dir) if videos_dir is not None else (Path(assets_dir) / "videos")
    active_exporter = video_exporter or StoryVideoExporter(
        cache_dir=resolved_videos_dir,
        asset_manager=active_mgr,
    )
    active_director = director or StoryDirector(
        use_env_llm=use_env_llm,
        scripts_dir=Path(assets_dir) / "scripts",
    )
    resolved_publish_root = Path(assets_dir) / "publish"
    active_pipeline = pipeline_runner or StoryPipelineRunner(
        asset_manager=active_mgr,
        director=active_director,
        tts=active_tts,
        video_exporter=active_exporter,
        checkpoint_db_path=Path(assets_dir) / "pipeline.db",
        publish_root=resolved_publish_root,
    )
    builder = StoryStoryboardBuilder(tts=active_tts, director=active_director)
    llm_label = active_director.describe_llm()
    pipeline_jobs: dict[str, dict[str, Any]] = {}
    pipeline_jobs_lock = threading.Lock()

    tts_live = is_live_tts_provider(active_tts.provider)
    tts_label = describe_tts_provider(active_tts.provider)
    stage_html = STORY_STAGE_HTML_PATH.read_text(encoding="utf-8")
    op_lock = threading.RLock()
    jobs: dict[str, dict[str, Any]] = {}
    jobs_lock = threading.Lock()
    last_sync_state: dict[str, Any] = {"status": "idle", "report": None}
    last_cdp_state: dict[str, Any] = {}

    def _run_background_feishu_sync() -> None:
        if active_mgr.remote_cache is None:
            return
        last_sync_state["status"] = "syncing"
        try:
            with op_lock:
                rep = active_mgr.sync_remote()
            last_sync_state["status"] = "done"
            last_sync_state["report"] = rep.model_dump(mode="json")
        except Exception as exc:
            last_sync_state["status"] = "error"
            last_sync_state["report"] = {"failed": [str(exc)]}

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        if auto_sync_on_startup and active_mgr.remote_cache is not None:
            threading.Thread(target=_run_background_feishu_sync, daemon=True, name="story_feishu_autosync").start()
        try:
            yield
        finally:
            if owns_mgr:
                active_mgr.close()
            if owns_tts:
                active_tts.close()

    async def index(_request: Request) -> HTMLResponse:
        return HTMLResponse(content=_WORKBENCH_HTML)

    async def story_stage(_request: Request) -> HTMLResponse:
        return HTMLResponse(content=stage_html)

    async def api_presets(_request: Request) -> JSONResponse:
        return JSONResponse(
            {
                "presets": builder.list_presets(),
                "style_recipes": list_style_recipes(),
                "local_assets": active_mgr.list_local_assets(),
                "llm_enabled": active_director.llm is not None,
                "llm_label": llm_label,
                "tts_live": tts_live,
                "tts_label": tts_label,
                "feishu_enabled": active_mgr.remote_cache is not None,
                "feishu_auto_sync": last_sync_state,
                "prerequisites": check_story_export_prerequisites().model_dump(mode="json"),
            }
        )

    async def api_storyboard(request: Request) -> JSONResponse:
        body = await request.json()
        story_key = str(body.get("story") or "shou_zhu_dai_tu").strip()
        aspect_raw = str(body.get("aspect_ratio") or "16:9").strip()
        aspect = StoryAspectRatio.PORTRAIT_9_16 if aspect_raw == "9:16" else StoryAspectRatio.LANDSCAPE_16_9
        style_raw = str(body.get("style") or StoryStyle.ANIMATED_3D.value).strip()
        try:
            style = StoryStyle(style_raw)
        except ValueError:
            style = StoryStyle.ANIMATED_3D
        style_recipe = str(body.get("style_recipe") or "").strip() or None
        bind_tts = bool(body.get("bind_tts", False))
        fps = int(body.get("fps") or 30)

        with op_lock:
            sb = builder.build_story(
                story_key,
                aspect_ratio=aspect,
                fps=fps,
                style=style,
                style_recipe=style_recipe,
                bind_tts=bind_tts,
            )
            sb = active_mgr.bind_assets_to_storyboard(sb, pull_remote=True)

        return JSONResponse(
            {
                "storyboard": sb.model_dump(mode="json"),
                "manifest": export_asset_manifest(sb),
                "timings": sb.scene_timings(),
                "douyin_post_text": format_douyin_post_text(sb),
            }
        )

    async def api_serve_asset(request: Request) -> Response:
        kind = request.path_params["kind"].strip().lower()
        asset_key = request.path_params["asset_key"].strip()
        if kind not in ("character", "background", "clip"):
            return JSONResponse({"error": f"不支持的资产类型: {kind}"}, status_code=400)
        resolved = active_mgr.resolve_asset(asset_key, kind=kind, pull_remote=True)
        if resolved is None or not resolved.exists():
            return JSONResponse({"error": f"未找到美术资产: {kind}/{asset_key}"}, status_code=404)
        media = "video/mp4" if kind == "clip" else "image/png"
        return Response(
            content=resolved.read_bytes(),
            media_type=media,
            headers={"Cache-Control": "no-cache", "Accept-Ranges": "bytes"},
        )

    async def api_upload_clip(request: Request) -> JSONResponse:
        asset_key = normalize_asset_key(str(request.query_params.get("asset_key") or ""))
        upload_remote = (request.query_params.get("upload_remote") or "true").lower() != "false"
        raw_bytes = await request.body()
        if not raw_bytes:
            return JSONResponse({"error": "上传的视频内容不能为空"}, status_code=400)
        with tempfile.TemporaryDirectory(prefix="story_clip_up_") as td:
            tmp_mp4 = Path(td) / "clip.mp4"
            tmp_mp4.write_bytes(raw_bytes)
            with op_lock:
                rec = active_mgr.import_video_clip(tmp_mp4, asset_key, upload_remote=upload_remote)
        return JSONResponse(
            {
                **rec.model_dump(mode="json"),
                "asset_url": f"/api/story/assets/clip/{rec.asset_key}",
            }
        )

    async def api_upload_asset(request: Request) -> JSONResponse:
        body = await request.json()
        kind = str(body.get("kind") or "character").strip().lower()
        asset_key = normalize_asset_key(str(body.get("asset_key") or ""))
        b64 = str(body.get("data_base64") or "").strip()
        if not b64:
            return JSONResponse({"error": "data_base64 不能为空"}, status_code=400)
        if kind not in ("character", "background"):
            return JSONResponse({"error": f"不支持的资产类型: {kind}"}, status_code=400)
        try:
            raw_bytes = base64.b64decode(b64)
        except Exception as exc:
            return JSONResponse({"error": f"Base64 解码失败: {exc}"}, status_code=400)

        cutout = bool(body.get("cutout", kind == "character"))
        upload_remote = bool(body.get("upload_remote", True))

        with tempfile.TemporaryDirectory(prefix="story_upload_") as td:
            tmp_img = Path(td) / "upload.img"
            tmp_img.write_bytes(raw_bytes)
            with op_lock:
                if kind == "character":
                    rec = active_mgr.import_character_sprite(
                        tmp_img, asset_key, cutout=cutout, upload_remote=upload_remote
                    )
                else:
                    rec = active_mgr.import_background(
                        tmp_img, asset_key, upload_remote=upload_remote
                    )
        return JSONResponse(
            {
                **rec.model_dump(mode="json"),
                "asset_url": f"/api/story/assets/{kind}/{rec.asset_key}",
            }
        )

    async def api_sync_assets(_request: Request) -> JSONResponse:
        with op_lock:
            rep = active_mgr.sync_remote()
        return JSONResponse(rep.model_dump(mode="json"))

    async def api_audio_serve(request: Request) -> Response:
        cache_key = request.path_params["cache_key"].strip()
        with op_lock:
            found = active_tts.get_cached_audio_path(cache_key)
        if found is None:
            return JSONResponse({"error": f"未找到音频缓存: {cache_key}"}, status_code=404)
        fp, ext = found
        return Response(
            content=fp.read_bytes(),
            media_type=mime_type_for_format(ext),
            headers={"Cache-Control": "public, max-age=86400"},
        )

    async def api_prerequisites(_request: Request) -> JSONResponse:
        return JSONResponse(check_story_export_prerequisites().model_dump(mode="json"))

    async def api_render(request: Request) -> JSONResponse:
        body = await request.json()
        quality = str(body.get("quality") or "1080p")
        overwrite = bool(body.get("overwrite", False))
        sync_mode = bool(body.get("sync", False))
        bgm_mood = str(body.get("bgm_mood") or "auto").strip().lower()

        if isinstance(body.get("storyboard"), dict):
            sb = StoryStoryboard.model_validate(body["storyboard"])
        else:
            story_key = str(body.get("story") or "shou_zhu_dai_tu").strip()
            aspect_raw = str(body.get("aspect_ratio") or "16:9").strip()
            aspect = StoryAspectRatio.PORTRAIT_9_16 if aspect_raw == "9:16" else StoryAspectRatio.LANDSCAPE_16_9
            with op_lock:
                sb = builder.build_story(
                    story_key,
                    aspect_ratio=aspect,
                    fps=int(body.get("fps") or 30),
                    bind_tts=bool(body.get("bind_tts", False)),
                )

        def _bundle_urls(vid: str) -> dict[str, str]:
            urls = {
                "download_mp4_url": f"/api/story/download/{vid}",
                "download_srt_url": f"/api/story/download/{vid}?fmt=srt",
                "download_txt_url": f"/api/story/download/{vid}?fmt=txt",
            }
            if (active_exporter.cache_dir / f"{vid}.jpg").exists():
                urls["download_cover_url"] = f"/api/story/download/{vid}?fmt=jpg"
            return urls

        if sync_mode:
            try:
                res = active_exporter.export_mp4(sb, quality=quality, overwrite=overwrite, bgm_mood=bgm_mood)
            except ExportPrerequisiteError as exc:
                return JSONResponse(
                    {
                        "error": str(exc),
                        "prerequisites": check_story_export_prerequisites().model_dump(mode="json"),
                    },
                    status_code=412,
                )
            return JSONResponse(
                {
                    "status": "done",
                    "result": res.model_dump(mode="json"),
                    **_bundle_urls(res.video_id),
                }
            )

        if active_exporter._frame_generator is None or active_exporter._ffmpeg_runner is None:
            prereq = check_story_export_prerequisites()
            if not prereq.ready:
                return JSONResponse(
                    {
                        "error": f"缺少 MP4 导出依赖：{', '.join(prereq.missing)}。请先执行：{prereq.install_hint}",
                        "prerequisites": prereq.model_dump(mode="json"),
                    },
                    status_code=412,
                )

        job_id = f"sjob_{sb.story_id}_{len(jobs) + 1}"
        with jobs_lock:
            jobs[job_id] = {
                "job_id": job_id,
                "status": "running",
                "current_frame": 0,
                "total_frames": 0,
                "message": "正在准备渲染...",
                "result": None,
                "error": "",
            }

        def _worker() -> None:
            def _prog(cur: int, tot: int, msg: str) -> None:
                with jobs_lock:
                    if job_id in jobs:
                        jobs[job_id]["current_frame"] = cur
                        jobs[job_id]["total_frames"] = tot
                        jobs[job_id]["message"] = msg

            try:
                res = active_exporter.export_mp4(
                    sb,
                    quality=quality,
                    overwrite=overwrite,
                    bgm_mood=bgm_mood,
                    progress_cb=_prog,
                )
                with jobs_lock:
                    jobs[job_id]["status"] = "done"
                    jobs[job_id]["message"] = "✅ 导出完成"
                    jobs[job_id]["result"] = {
                        **res.model_dump(mode="json"),
                        **_bundle_urls(res.video_id),
                    }
            except Exception as exc:
                with jobs_lock:
                    jobs[job_id]["status"] = "error"
                    jobs[job_id]["error"] = str(exc)
                    jobs[job_id]["message"] = f"❌ 导出失败：{exc}"

        threading.Thread(target=_worker, daemon=True, name=f"story_{job_id}").start()
        return JSONResponse({"job_id": job_id, "status": "running"}, status_code=202)

    async def api_job_status(request: Request) -> JSONResponse:
        job_id = request.path_params["job_id"].strip()
        with jobs_lock:
            job = jobs.get(job_id)
        if job is None:
            return JSONResponse({"error": f"未找到任务: {job_id}"}, status_code=404)
        return JSONResponse(dict(job))

    async def api_download(request: Request) -> Response:
        video_id = request.path_params["video_id"].strip()
        if not re.match(r"^[a-zA-Z0-9_-]{4,64}$", video_id):
            return JSONResponse({"error": "非法的 video_id"}, status_code=400)
        fmt = (request.query_params.get("fmt") or "mp4").strip().lower()
        fmt_map = {
            "mp4": ("mp4", "video/mp4"),
            "srt": ("srt", "text/plain; charset=utf-8"),
            "txt": ("txt", "text/plain; charset=utf-8"),
            "jpg": ("jpg", "image/jpeg"),
        }
        ext, media = fmt_map.get(fmt, ("mp4", "video/mp4"))
        fp = active_exporter.cache_dir / f"{video_id}.{ext}"
        if not fp.exists() or not fp.is_file():
            return JSONResponse({"error": f"未找到缓存文件: {video_id}.{ext}"}, status_code=404)
        return Response(
            content=fp.read_bytes(),
            media_type=media,
            headers={"Content-Disposition": f'attachment; filename="{video_id}.{ext}"'},
        )

    async def api_pipeline_run(request: Request) -> JSONResponse:
        body = await request.json()
        raw_stories = body.get("stories")
        if isinstance(raw_stories, list):
            stories = [str(s).strip() for s in raw_stories if str(s).strip()]
        else:
            single = str(body.get("story") or raw_stories or "守株待兔").strip()
            stories = [s.strip() for s in re.split(r"[,，\n]+", single) if s.strip()] or ["守株待兔"]

        aspect_ratio = "16:9" if str(body.get("aspect_ratio") or "9:16").strip() == "16:9" else "9:16"
        style_recipe = str(body.get("style_recipe") or "pixar_3d_warm").strip()
        video_provider = str(body.get("video_provider") or "flow").strip()
        bgm_mood = str(body.get("bgm_mood") or "auto").strip()
        quality = str(body.get("quality") or "1080p").strip()
        bind_tts = bool(body.get("bind_tts", True))
        sync_mode = bool(body.get("sync", False))

        if sync_mode:
            results = active_pipeline.run_batch(
                stories,
                aspect_ratio=aspect_ratio,
                style_recipe=style_recipe,
                bgm_mood=bgm_mood,
                video_provider=video_provider,
                quality=quality,
                bind_tts=bind_tts,
                upload_remote=active_mgr.remote_cache is not None,
            )
            return JSONResponse({"status": "done", "stories": stories, "results": results})

        _node_pct = {
            "direct_script": 10,
            "prepare_char_refs": 20,
            "generate_video_clips": 45,
            "synthesize_audio": 68,
            "export_and_mix": 82,
            "qa_verify": 92,
            "archive_and_publish": 98,
        }
        job_id = f"pjob_{len(pipeline_jobs) + 1}"
        with pipeline_jobs_lock:
            pipeline_jobs[job_id] = {
                "job_id": job_id,
                "status": "running",
                "stories": stories,
                "current_node": "direct_script",
                "current_message": f"已启动流水线（共 {len(stories)} 部）",
                "percent": 5,
                "step_logs": [f"已启动批量流水线（{len(stories)} 部：{', '.join(stories)}）"],
                "results": [],
                "error": "",
            }

        def _worker() -> None:
            def _step(node: str, msg: str) -> None:
                with pipeline_jobs_lock:
                    if job_id in pipeline_jobs:
                        pipeline_jobs[job_id]["current_node"] = node
                        pipeline_jobs[job_id]["current_message"] = msg
                        pct = _node_pct.get(node, pipeline_jobs[job_id].get("percent", 10))
                        # 细化动画幕进度和渲染帧进度百分比
                        m_clip = re.search(r"\[(\d+)/(\d+)\]", msg)
                        if node == "generate_video_clips" and m_clip:
                            c_i, c_t = int(m_clip.group(1)), max(1, int(m_clip.group(2)))
                            pct = 24 + int(round((c_i / c_t) * 40))
                        m_exp = re.search(r"渲染进度\s*(\d+)%", msg)
                        if node == "export_and_mix" and m_exp:
                            pct = 72 + int(round(int(m_exp.group(1)) * 0.18))
                        pipeline_jobs[job_id]["percent"] = min(99, max(int(pipeline_jobs[job_id].get("percent", 5)), pct))
                        pipeline_jobs[job_id]["step_logs"].append(f"[{node}] {msg}")

            try:
                res = active_pipeline.run_batch(
                    stories,
                    aspect_ratio=aspect_ratio,
                    style_recipe=style_recipe,
                    bgm_mood=bgm_mood,
                    video_provider=video_provider,
                    quality=quality,
                    bind_tts=bind_tts,
                    upload_remote=active_mgr.remote_cache is not None,
                    step_cb=_step,
                )
                with pipeline_jobs_lock:
                    pipeline_jobs[job_id]["status"] = "done"
                    pipeline_jobs[job_id]["percent"] = 100
                    pipeline_jobs[job_id]["current_node"] = "archive_and_publish"
                    pipeline_jobs[job_id]["current_message"] = "✅ 全部步骤执行完毕"
                    pipeline_jobs[job_id]["results"] = res
            except Exception as exc:
                with pipeline_jobs_lock:
                    pipeline_jobs[job_id]["status"] = "error"
                    pipeline_jobs[job_id]["error"] = str(exc)
                    pipeline_jobs[job_id]["current_message"] = f"❌ 失败：{exc}"
                    pipeline_jobs[job_id]["step_logs"].append(f"[error] {exc}")

        threading.Thread(target=_worker, daemon=True, name=f"story_{job_id}").start()
        return JSONResponse({"job_id": job_id, "status": "running", "stories": stories}, status_code=202)

    async def api_pipeline_hotfix(request: Request) -> JSONResponse:
        body = await request.json()
        story = str(body.get("story") or "守株待兔").strip()
        thread_id = str(body.get("thread_id") or "").strip()
        scene_seq = int(body.get("scene_seq") or 1)
        review_note = str(body.get("review_note") or "").strip()
        aspect_ratio = "16:9" if str(body.get("aspect_ratio") or "9:16").strip() == "16:9" else "9:16"
        style_recipe = str(body.get("style_recipe") or "pixar_3d_warm").strip()
        video_provider = str(body.get("video_provider") or "flow").strip()
        bind_tts = bool(body.get("bind_tts", True))
        sync_mode = bool(body.get("sync", False))

        def _exec(step_cb: Any = None) -> dict[str, Any]:
            if thread_id:
                try:
                    return dict(
                        active_pipeline.resume_story(
                            thread_id,
                            regenerate_scenes=[scene_seq],
                            review_notes={scene_seq: review_note} if review_note else {},
                            video_provider=video_provider,
                            step_cb=step_cb,
                        )
                    )
                except KeyError:
                    pass
            return dict(
                active_pipeline.run_story(
                    story,
                    aspect_ratio=aspect_ratio,
                    style_recipe=style_recipe,
                    video_provider=video_provider,
                    bind_tts=bind_tts,
                    regenerate_scenes=[scene_seq],
                    review_notes={scene_seq: review_note} if review_note else {},
                    upload_remote=active_mgr.remote_cache is not None,
                    step_cb=step_cb,
                )
            )

        if sync_mode:
            out = _exec()
            return JSONResponse({"status": "done", "result": out})

        job_id = f"hjob_{scene_seq}_{len(pipeline_jobs) + 1}"
        with pipeline_jobs_lock:
            pipeline_jobs[job_id] = {
                "job_id": job_id,
                "status": "running",
                "current_node": "generate_video_clips",
                "current_message": f"开始局部热修第 {scene_seq} 幕...",
                "percent": 20,
                "step_logs": [f"开始局部热修第 {scene_seq} 幕"],
                "results": [],
                "error": "",
            }

        def _worker() -> None:
            def _step(node: str, msg: str) -> None:
                with pipeline_jobs_lock:
                    if job_id in pipeline_jobs:
                        pipeline_jobs[job_id]["current_node"] = node
                        pipeline_jobs[job_id]["current_message"] = msg
                        pipeline_jobs[job_id]["step_logs"].append(f"[{node}] {msg}")

            try:
                out = _exec(step_cb=_step)
                with pipeline_jobs_lock:
                    pipeline_jobs[job_id]["status"] = "done"
                    pipeline_jobs[job_id]["percent"] = 100
                    pipeline_jobs[job_id]["current_node"] = "archive_and_publish"
                    pipeline_jobs[job_id]["current_message"] = f"✅ 第 {scene_seq} 幕热修完成"
                    pipeline_jobs[job_id]["results"] = [out]
            except Exception as exc:
                with pipeline_jobs_lock:
                    pipeline_jobs[job_id]["status"] = "error"
                    pipeline_jobs[job_id]["error"] = str(exc)
                    pipeline_jobs[job_id]["current_message"] = f"❌ 热修失败：{exc}"
                    pipeline_jobs[job_id]["step_logs"].append(f"[error] {exc}")

        threading.Thread(target=_worker, daemon=True, name=f"story_{job_id}").start()
        return JSONResponse({"job_id": job_id, "status": "running"}, status_code=202)

    async def api_pipeline_job_status(request: Request) -> JSONResponse:
        job_id = request.path_params["job_id"].strip()
        with pipeline_jobs_lock:
            job = pipeline_jobs.get(job_id)
        if job is None:
            return JSONResponse({"error": f"未找到流水线任务: {job_id}"}, status_code=404)
        return JSONResponse(dict(job))

    async def api_cdp_connect(_request: Request) -> JSONResponse:
        res = await asyncio.to_thread(check_chrome_cdp_ready, "chrome", probe_tabs=True, timeout_sec=25.0)
        if res.get("ready") and res.get("verified_tabs"):
            last_cdp_state.clear()
            last_cdp_state.update(res)
        return JSONResponse(res)

    async def api_cdp_launch(_request: Request) -> JSONResponse:
        res = await asyncio.to_thread(launch_story_studio_chrome)
        return JSONResponse(res)

    async def api_publish_list(_request: Request) -> JSONResponse:
        bundles = list_publish_bundles(active_pipeline.publish_root)
        cdp = dict(last_cdp_state) if last_cdp_state.get("verified_tabs") else check_chrome_cdp_ready("chrome", probe_tabs=False)
        return JSONResponse({"bundles": bundles, "cdp": cdp})

    async def api_publish_douyin_draft(request: Request) -> JSONResponse:
        body = await request.json()
        bundle_dir = str(body.get("bundle_dir") or "").strip()
        dry_run = bool(body.get("dry_run", False))
        open_finder = bool(body.get("open_finder", False))
        if not bundle_dir:
            return JSONResponse({"error": "bundle_dir 不能为空"}, status_code=400)
        if open_finder:
            ok = open_bundle_in_finder(bundle_dir)
            return JSONResponse({"ok": ok, "bundle_dir": bundle_dir})
        try:
            res = await asyncio.to_thread(prefill_douyin_creator_draft, bundle_dir, dry_run=dry_run)
            return JSONResponse(res.model_dump(mode="json"))
        except FileNotFoundError as exc:
            return JSONResponse({"ok": False, "error": str(exc)}, status_code=404)

    routes = [
        Route("/", index, methods=["GET"]),
        Route("/story/stage", story_stage, methods=["GET"]),
        Route("/api/story/presets", api_presets, methods=["GET"]),
        Route("/api/story/storyboard", api_storyboard, methods=["POST"]),
        Route("/api/story/assets/upload", api_upload_asset, methods=["POST"]),
        Route("/api/story/clips/upload", api_upload_clip, methods=["POST"]),
        Route("/api/story/assets/sync", api_sync_assets, methods=["POST"]),
        Route("/api/story/assets/{kind}/{asset_key:path}", api_serve_asset, methods=["GET"]),
        Route("/api/audio/{cache_key}", api_audio_serve, methods=["GET"]),
        Route("/api/story/prerequisites", api_prerequisites, methods=["GET"]),
        Route("/api/story/render", api_render, methods=["POST"]),
        Route("/api/story/jobs/{job_id}", api_job_status, methods=["GET"]),
        Route("/api/story/download/{video_id}", api_download, methods=["GET"]),
        Route("/api/story/pipeline/run", api_pipeline_run, methods=["POST"]),
        Route("/api/story/pipeline/hotfix", api_pipeline_hotfix, methods=["POST"]),
        Route("/api/story/pipeline/jobs/{job_id}", api_pipeline_job_status, methods=["GET"]),
        Route("/api/story/cdp/connect", api_cdp_connect, methods=["POST"]),
        Route("/api/story/cdp/launch", api_cdp_launch, methods=["POST"]),
        Route("/api/story/publish/list", api_publish_list, methods=["GET"]),
        Route("/api/story/publish/douyin-draft", api_publish_douyin_draft, methods=["POST"]),
    ]

    return Starlette(debug=False, routes=routes, lifespan=lifespan)


def main() -> None:
    parser = argparse.ArgumentParser(description="启动 Story Studio 语文绘本与 3D 卡通故事工坊 Web（默认端口 8092）")
    parser.add_argument("--host", default="0.0.0.0", help="监听地址")
    parser.add_argument("--port", type=int, default=8092, help="监听端口（默认 8092）")
    parser.add_argument("--assets-dir", default=str(DEFAULT_STORY_ASSETS_DIR), help="本地美术资产根目录")
    parser.add_argument("--use-tts", action="store_true", help="启用 .env 中的百炼配音（约 3~5 分钱/部）")
    parser.add_argument("--no-llm", action="store_true", help="关闭 Gemini 优先 / Qwen 兜底 AI 编剧导演，仅用离线模板")
    parser.add_argument("--feishu", action="store_true", help="（兼容参数，现已默认自动开启飞书云盘 L2 双向同步）")
    parser.add_argument("--no-feishu", action="store_true", help="关闭默认飞书云盘自动同步，仅使用本地目录")
    args = parser.parse_args()

    use_feishu = not args.no_feishu
    use_llm = not args.no_llm
    lan_ip = detect_lan_ip() if args.host in ("0.0.0.0", "::", "") else args.host
    print("=" * 64)
    print("🏮 Story Studio 语文绘本与 3D 卡通故事工坊已启动")
    print(f"   本机访问：http://127.0.0.1:{args.port}")
    print(f"   独立舞台：http://127.0.0.1:{args.port}/story/stage")
    print(f"   局域网直连：http://{lan_ip}:{args.port}")
    print(f"   AI 编剧导演：{'Gemini 优先 → 兜底百炼 Qwen (.env)' if use_llm else '纯离线模板模式'}")
    print(f"   故事配音：{'Gemini 免费配音 → 兜底百炼 TTS (.env)' if args.use_tts else '离线缓存 / 浏览器朗读兜底'}")
    print(f"   飞书 L2 资产库：{'默认自动双向同步（启动自动拉取/上传）' if use_feishu else '纯本地模式'}")
    print("=" * 64)

    app = create_story_studio_app(
        assets_dir=args.assets_dir,
        use_env_llm=use_llm,
        use_env_tts=args.use_tts,
        enable_env_feishu=use_feishu,
    )
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
