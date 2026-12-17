"""多模态视频拉片分析器（支持 Gemini Vision / OpenAI 兼容 VLM 如 Qwen-VL & GPT-4o / 本地离线兜底）。

聚焦把参考视频拆解成**导演可直接复用的视听资产**：
运镜轨迹、光效质感（「一抹光」等）、3D/真实建筑材质细节、转场机制、边介绍边展示的文字排版动效、代入感来源与可复用 Prompt 骨架。
"""

from __future__ import annotations

import base64
import json
import os
import re
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

from .schemas import ShotAnalysis, ShotSegment, VideoBreakdown, VideoMetadata


DIRECTOR_ANALYSIS_PROMPT = """你是一位世界顶级的商业建筑宣传片与动态视觉（Motion Design）导演（熟悉 Apple Keynote、Anthropic、Architectural Digest 视觉标准）。
现在请你对一段参考视频的逐镜头三联关键帧（每张图从左到右分别是该镜头的 15%起始帧 / 50%中段帧 / 85%结束帧）进行**深度专业拉片拆解**，用于存入团队的「视频学习库」。

视频基础信息：
- 文件名：{file_name}
- 分辨率：{width}x{height} @ {fps}fps，总时长：{duration_sec}s
- 主色调参考：{colors}
- 用户重点关注/批注：{user_notes}

镜头列表与客观参数：
{shots_brief}

请严格按以下 JSON Schema 输出（只输出纯 JSON，不要加 Markdown 代码块外的多余解释）：
{{
  "overall_style": "全片整体美术风格、色彩体系、材质质感与商业级别评价（2-3句）",
  "pacing_summary": "全片剪辑节奏、起承转合与情绪递进规律",
  "audio_style": "结合响度分布与画面气质，推断/总结配乐与声效卡点思路",
  "key_takeaways": [
    "最值得复刻的核心视觉/导演技法 1（具体到操作层面，而非空泛形容词）",
    "最值得复刻的核心视觉/导演技法 2",
    "最值得复刻的核心视觉/导演技法 3"
  ],
  "tags": ["风格标签1", "风格标签2", "风格标签3", "风格标签4"],
  "shots": [
    {{
      "shot_index": 1,
      "title": "该镜头核心画面与功能简短标题（8-16字）",
      "shot_scale": "景别（如 第一人称POV / 微距特写 / 航拍全景 / 低角度仰拍）",
      "camera_motion": "具体运镜轨迹与速度感（通过对比左中右三帧判断推/拉/摇/移/环绕/俯冲）",
      "lighting_and_vfx": "光影、体积光、光斑、扫描线、景深虚化等视觉亮点",
      "architecture_and_material": "建筑与材质为何显得真实/精装/高级（幕墙反射、水波、植被、灯影、肌理等）",
      "transition_in": "入场转场手法",
      "transition_out": "出场转场手法",
      "hud_and_typography": "画面中边介绍边展示的字幕/空间标注/卡片/排版特征（无则写无）",
      "audio_and_rhythm": "声音氛围与节奏卡点建议",
      "immersion_secret": "为什么这一镜让人有代入感或震撼感（一句话点透本质）",
      "reusable_prompt": "反向提炼的一段高质量英文 Veo / 视频生成 Prompt 骨架（可直接替换地标词复用）",
      "style_tags": ["镜头标签1", "镜头标签2", "镜头标签3"]
    }}
  ]
}}
"""


def _extract_json_object(raw_text: str) -> dict[str, Any]:
    text = raw_text.strip()
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, flags=re.DOTALL)
    if m:
        text = m.group(1).strip()
    else:
        i0, i1 = text.find("{"), text.rfind("}")
        if i0 != -1 and i1 > i0:
            text = text[i0 : i1 + 1]
    return json.loads(text)


def _format_shots_brief(shots: list[ShotSegment]) -> str:
    lines = []
    for s in shots:
        lines.append(
            f"- Shot {s.shot_index:02d} ({s.timecode}, 时长 {s.duration_sec:.2f}s) "
            f"| 画面动态度={s.motion_score}/10 | 音轨响度={s.audio_rms_db}dB | 主色={','.join(s.dominant_colors[:3])}"
        )
    return "\n".join(lines)


class BaseVideoAnalyzer(ABC):
    """视频拉片分析器抽象基类。"""

    name: str = "base"

    @abstractmethod
    def analyze(
        self,
        meta: VideoMetadata,
        shots: list[ShotSegment],
        *,
        video_id: str,
        title: str,
        user_notes: str = "",
        extra_tags: list[str] | None = None,
    ) -> VideoBreakdown:
        ...

    def _build_breakdown_from_dict(
        self,
        data: dict[str, Any],
        meta: VideoMetadata,
        shots: list[ShotSegment],
        *,
        video_id: str,
        title: str,
        user_notes: str,
        extra_tags: list[str] | None,
    ) -> VideoBreakdown:
        raw_shots = data.get("shots") or []
        analyses: list[ShotAnalysis] = []
        by_idx = {int(item.get("shot_index", i + 1)): item for i, item in enumerate(raw_shots) if isinstance(item, dict)}

        for s in shots:
            item = by_idx.get(s.shot_index, {})
            analyses.append(
                ShotAnalysis(
                    shot_index=s.shot_index,
                    title=str(item.get("title") or f"镜头 {s.shot_index:02d} ({s.timecode})"),
                    shot_scale=str(item.get("shot_scale") or ""),
                    camera_motion=str(item.get("camera_motion") or ""),
                    lighting_and_vfx=str(item.get("lighting_and_vfx") or ""),
                    architecture_and_material=str(item.get("architecture_and_material") or ""),
                    transition_in=str(item.get("transition_in") or ""),
                    transition_out=str(item.get("transition_out") or ""),
                    hud_and_typography=str(item.get("hud_and_typography") or "无"),
                    audio_and_rhythm=str(item.get("audio_and_rhythm") or ""),
                    immersion_secret=str(item.get("immersion_secret") or ""),
                    reusable_prompt=str(item.get("reusable_prompt") or ""),
                    style_tags=[str(t) for t in (item.get("style_tags") or [])],
                )
            )

        merged_tags = list(dict.fromkeys([str(t) for t in (data.get("tags") or [])] + (extra_tags or [])))
        return VideoBreakdown(
            video_id=video_id,
            title=title,
            meta=meta,
            overall_style=str(data.get("overall_style") or ""),
            pacing_summary=str(data.get("pacing_summary") or ""),
            audio_style=str(data.get("audio_style") or ""),
            key_takeaways=[str(x) for x in (data.get("key_takeaways") or [])],
            user_notes=user_notes,
            tags=merged_tags,
            analyzer_name=self.name,
            shots=shots,
            analyses=analyses,
        )


class GeminiVisionAnalyzer(BaseVideoAnalyzer):
    """基于 google-genai (Gemini 2.5 Flash) 的多模态视频拉片分析器。"""

    name = "gemini"

    def __init__(self, api_key: str | None = None, model: str = "gemini-2.5-flash") -> None:
        load_dotenv()
        self.api_key = api_key or os.getenv("GEMINI_API_KEY") or ""
        self.model = model
        if not self.api_key:
            raise ValueError("未找到 GEMINI_API_KEY，无法初始化 GeminiVisionAnalyzer")

    def analyze(
        self,
        meta: VideoMetadata,
        shots: list[ShotSegment],
        *,
        video_id: str,
        title: str,
        user_notes: str = "",
        extra_tags: list[str] | None = None,
    ) -> VideoBreakdown:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=self.api_key)
        prompt = DIRECTOR_ANALYSIS_PROMPT.format(
            file_name=meta.file_name,
            width=meta.width,
            height=meta.height,
            fps=meta.fps,
            duration_sec=meta.duration_sec,
            colors=", ".join(meta.dominant_colors) or "未知",
            user_notes=user_notes or "无额外批注，请重点关注代入感、光影质感与建筑/画面细节",
            shots_brief=_format_shots_brief(shots),
        )

        contents: list[Any] = [prompt]
        for s in shots:
            img_path = Path(s.contact_strip or s.keyframe_mid)
            if img_path.exists():
                contents.append(f"【Shot {s.shot_index:02d} 三联关键帧 ({s.timecode})】")
                contents.append(types.Part.from_bytes(data=img_path.read_bytes(), mime_type="image/jpeg"))

        resp = client.models.generate_content(
            model=self.model,
            contents=contents,
            config=types.GenerateContentConfig(temperature=0.25, response_mime_type="application/json"),
        )
        data = _extract_json_object(resp.text or "{}")
        return self._build_breakdown_from_dict(
            data, meta, shots, video_id=video_id, title=title, user_notes=user_notes, extra_tags=extra_tags
        )


class OpenAIVisionAnalyzer(BaseVideoAnalyzer):
    """基于 OpenAI 兼容视觉接口（支持 DashScope Qwen-VL / OpenAI GPT-4o / 自定义中转）。"""

    name = "openai_vision"

    def __init__(
        self,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
    ) -> None:
        load_dotenv()
        if api_key:
            self.api_key = api_key
            self.base_url = base_url
            self.model = model or "gpt-4o-mini"
        elif os.getenv("DASHSCOPE_API_KEY") and not base_url:
            self.api_key = os.getenv("DASHSCOPE_API_KEY", "")
            self.base_url = "https://dashscope.aliyuncs.com/compatible-mode/v1"
            self.model = model or "qwen-vl-max"
            self.name = "dashscope_qwen_vl"
        else:
            self.api_key = os.getenv("OPENAI_API_KEY", "")
            self.base_url = base_url or os.getenv("OPENAI_BASE_URL")
            self.model = model or os.getenv("OPENAI_DEFAULT_MODEL") or "gpt-4o-mini"

        if not self.api_key:
            raise ValueError("未找到视觉模型 API Key（DASHSCOPE_API_KEY 或 OPENAI_API_KEY）")

    def analyze(
        self,
        meta: VideoMetadata,
        shots: list[ShotSegment],
        *,
        video_id: str,
        title: str,
        user_notes: str = "",
        extra_tags: list[str] | None = None,
    ) -> VideoBreakdown:
        from openai import OpenAI

        client = OpenAI(api_key=self.api_key, base_url=self.base_url)
        prompt = DIRECTOR_ANALYSIS_PROMPT.format(
            file_name=meta.file_name,
            width=meta.width,
            height=meta.height,
            fps=meta.fps,
            duration_sec=meta.duration_sec,
            colors=", ".join(meta.dominant_colors) or "未知",
            user_notes=user_notes or "无额外批注，请重点关注代入感、光影质感与建筑/画面细节",
            shots_brief=_format_shots_brief(shots),
        )

        content_parts: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
        # 控制单次并发图数，最多传前 12 个镜头的三联图
        for s in shots[:12]:
            img_path = Path(s.contact_strip or s.keyframe_mid)
            if img_path.exists():
                b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
                content_parts.append({"type": "text", "text": f"Shot {s.shot_index:02d} ({s.timecode}):"})
                content_parts.append(
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}}
                )

        resp = client.chat.completions.create(
            model=self.model,
            messages=[{"role": "user", "content": content_parts}],
            temperature=0.25,
        )
        raw_text = resp.choices[0].message.content or "{}"
        data = _extract_json_object(raw_text)
        return self._build_breakdown_from_dict(
            data, meta, shots, video_id=video_id, title=title, user_notes=user_notes, extra_tags=extra_tags
        )


class LocalHeuristicAnalyzer(BaseVideoAnalyzer):
    """零费用本地离线兜底分析器（基于本地抽帧、运动强度、主色与音频响度生成结构化骨架，方便人工二次编辑）。"""

    name = "local_heuristic"

    def analyze(
        self,
        meta: VideoMetadata,
        shots: list[ShotSegment],
        *,
        video_id: str,
        title: str,
        user_notes: str = "",
        extra_tags: list[str] | None = None,
    ) -> VideoBreakdown:
        analyses: list[ShotAnalysis] = []
        avg_dur = round(meta.duration_sec / max(1, len(shots)), 2)

        for s in shots:
            if s.motion_score >= 4.5:
                motion_desc = f"强动态穿梭/快速运镜（动态度 {s.motion_score}/10）"
            elif s.motion_score >= 1.8:
                motion_desc = f"平滑推进/缓速环绕（动态度 {s.motion_score}/10）"
            else:
                motion_desc = f"静谧慢镜头/微幅呼吸感（动态度 {s.motion_score}/10）"

            sound_desc = (
                f"音频高能段（{s.audio_rms_db} dB）"
                if s.audio_rms_db > -20
                else (f"中低氛围音/旁白段（{s.audio_rms_db} dB）" if meta.has_audio else "无音轨")
            )

            analyses.append(
                ShotAnalysis(
                    shot_index=s.shot_index,
                    title=f"镜头 {s.shot_index:02d}（{s.timecode}）",
                    shot_scale="待 VLM/人工标注景别",
                    camera_motion=motion_desc,
                    lighting_and_vfx=f"主色调 {', '.join(s.dominant_colors[:3])}",
                    architecture_and_material="待结合关键帧补充材质/空间细节",
                    transition_in="镜头起始" if s.shot_index == 1 else "转场切入",
                    transition_out="镜头收尾" if s.shot_index == len(shots) else "转场切出",
                    hud_and_typography="待核对文字/空间标注动效",
                    audio_and_rhythm=sound_desc,
                    immersion_secret=user_notes or "已保留三联关键帧，可补充具体代入感批注",
                    reusable_prompt=f"Cinematic {meta.width}x{meta.height} shot ({s.duration_sec}s), color palette {', '.join(s.dominant_colors[:3])}.",
                    style_tags=["本地预拉片", f"时长{s.duration_sec:.1f}s"],
                )
            )

        tags = list(dict.fromkeys(["参考视频", "拉片素材"] + (extra_tags or [])))
        return VideoBreakdown(
            video_id=video_id,
            title=title,
            meta=meta,
            overall_style=f"{meta.width}x{meta.height} @ {meta.fps}fps，总长 {meta.duration_sec}s，主色 {', '.join(meta.dominant_colors[:4])}。",
            pacing_summary=f"全片自动切分为 {len(shots)} 个镜头，平均单镜时长 {avg_dur}s。",
            audio_style="含原生音轨" if meta.has_audio else "无原生音轨",
            key_takeaways=[
                f"共切出 {len(shots)} 个镜头与关键帧，可直接查看关键帧并补充你的导演批注。",
                "接入 Gemini 或 Qwen-VL（analyzer='auto'）后可自动填充光效、材质与可复用 Prompt 配方。",
            ],
            user_notes=user_notes,
            tags=tags,
            analyzer_name=self.name,
            shots=shots,
            analyses=analyses,
        )


def create_video_analyzer(provider: str = "auto", **kwargs: Any) -> BaseVideoAnalyzer:
    """按名称创建视频拉片分析器：auto | gemini | dashscope | openai | local。"""
    load_dotenv()
    p = (provider or "auto").strip().lower()
    if p == "local":
        return LocalHeuristicAnalyzer()
    if p == "gemini":
        return GeminiVisionAnalyzer(**kwargs)
    if p in ("dashscope", "qwen", "qwen_vl"):
        return OpenAIVisionAnalyzer(
            api_key=os.getenv("DASHSCOPE_API_KEY"),
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            model=kwargs.get("model", "qwen-vl-max"),
        )
    if p in ("openai", "openai_vision"):
        return OpenAIVisionAnalyzer(**kwargs)

    # auto：优先本地已配好的多模态接口（DashScope Qwen-VL / Gemini / OpenAI），均未配则优雅降级本地分析
    if os.getenv("DASHSCOPE_API_KEY"):
        return OpenAIVisionAnalyzer(
            api_key=os.getenv("DASHSCOPE_API_KEY"),
            base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
            model=kwargs.get("model", "qwen-vl-max"),
        )
    if os.getenv("GEMINI_API_KEY"):
        return GeminiVisionAnalyzer(**kwargs)
    if os.getenv("OPENAI_API_KEY"):
        return OpenAIVisionAnalyzer(**kwargs)
    return LocalHeuristicAnalyzer()
