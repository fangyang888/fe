"""`story_studio.storyboard` — 语文绘本故事分镜编译器、配音绑定与 SRT 字幕导出（S1）。

直接复用：
- `k12_tutor.tts`（百炼 `qwen3-tts-flash` 多音色配音 + L1 本地 / L2 飞书云盘缓存）
- `k12_tutor.video.storyboard`（纯标准库 WAV 30fps RMS 唇形包络提取）
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from ..k12_tutor.tts import K12TTSService, estimate_duration_ms
from ..k12_tutor.video.storyboard import (
    extract_wav_lip_envelope,
    synthesize_fallback_lip_envelope,
)
from .director import StoryDirector, build_default_douyin_copy, infer_bgm_mood
from .presets import STORY_PRESET_BUILDERS
from .styles import StyleRecipe, get_style_recipe
from .schemas import (
    BackgroundProfile,
    CameraMotion,
    CharacterEmotion,
    CharacterProfile,
    StoryAspectRatio,
    StoryCharacterCue,
    StoryCheckpoint,
    StoryOverlayAction,
    StoryScene,
    StoryStoryboard,
    StoryStyle,
)


def _fmt_srt_ts(ms: int) -> str:
    ms = max(0, int(ms))
    hours = ms // 3_600_000
    rem = ms % 3_600_000
    minutes = rem // 60_000
    rem %= 60_000
    seconds = rem // 1_000
    millis = rem % 1_000
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def render_story_srt(storyboard: StoryStoryboard) -> str:
    """将语文故事分镜导出为标准双行 SRT 字幕文本。"""
    timings = storyboard.scene_timings()
    blocks: list[str] = []
    for idx, (sc, tm) in enumerate(zip(storyboard.scenes, timings), start=1):
        start_s = _fmt_srt_ts(int(tm["start_ms"]))
        end_s = _fmt_srt_ts(int(tm["end_ms"]))
        lines = [sc.subtitle_primary or sc.narration]
        if sc.subtitle_secondary and sc.subtitle_secondary != lines[0]:
            lines.append(sc.subtitle_secondary)
        blocks.append(f"{idx}\n{start_s} --> {end_s}\n" + "\n".join(lines))
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def export_asset_manifest(storyboard: StoryStoryboard) -> dict[str, Any]:
    """导出本故事所需的角色立绘与绘本背景清单（方便对话内生成后直接导入本地或飞书云盘）。"""
    chars = [
        {
            "character_id": c.character_id,
            "display_name": c.display_name,
            "voice": c.voice,
            "anchor_prompt": c.anchor_prompt,
            "sprite_assets": dict(c.sprite_assets),
        }
        for c in storyboard.characters
        if c.sprite_assets or c.anchor_prompt
    ]
    bgs = [
        {
            "background_id": b.background_id,
            "title": b.title,
            "asset_key": b.asset_key,
            "prompt": b.prompt,
        }
        for b in storyboard.backgrounds
    ]
    scenes_manifest = [
        {
            "scene_id": sc.scene_id,
            "seq_no": sc.seq_no,
            "title": sc.title,
            "scene_image_asset_key": sc.scene_image_asset_key,
            "clip_asset_key": sc.clip_asset_key,
            "flow_prompt": sc.flow_prompt,
            "background_url": sc.background_url,
            "video_clip_url": sc.video_clip_url,
            "has_full_scene_art": sc.has_full_scene_art,
        }
        for sc in storyboard.scenes
    ]
    return {
        "story_id": storyboard.story_id,
        "title": storyboard.title,
        "style": storyboard.style.value,
        "characters": chars,
        "backgrounds": bgs,
        "scenes": scenes_manifest,
    }


class StoryStoryboardBuilder:
    """语文绘本故事分镜构建器（内置示范剧本 + Gemini优先/Qwen兜底 AI 编剧导演 + 离线模板兜底 + 可选百炼多角色 TTS 绑音）。"""

    def __init__(
        self,
        *,
        tts: K12TTSService | None = None,
        director: StoryDirector | None = None,
    ) -> None:
        self.tts = tts
        self.director = director

    @staticmethod
    def list_presets() -> list[dict[str, str]]:
        return [
            {
                "key": "shou_zhu_dai_tu",
                "title": "成语寓言动画 · 《守株待兔》",
                "category": "成语寓言",
                "style": StoryStyle.CHINESE_INK.value,
                "summary": "国风水墨寓言 · 农夫与野兔 + 田字格生字（株/待/耕/释）+《韩非子》原文卷轴",
            },
            {
                "key": "cinderella",
                "title": "经典童话绘本 · 《灰姑娘》",
                "category": "经典童话",
                "style": StoryStyle.FAIRY_WATERCOLOR.value,
                "summary": "童话水彩绘本 · 灰姑娘魔法换装 + 仙女教母与王子 + 午夜时钟 + 语文好词积累",
            },
        ]

    def _hydrate_timings_and_lips(self, sb: StoryStoryboard) -> StoryStoryboard:
        hydrated: list[StoryScene] = []
        for sc in sb.scenes:
            dur = estimate_duration_ms(sc.narration, rate=sc.rate)
            env = sc.lip_envelope or synthesize_fallback_lip_envelope(sc.narration, dur, fps=sb.fps)
            hydrated.append(
                sc.model_copy(
                    update={
                        "duration_ms": max(300, int(dur)),
                        "lip_envelope": env,
                    }
                )
            )
        out = sb.model_copy(update={"scenes": hydrated})
        out.recompute_total_duration_ms()
        out.srt_subtitles = render_story_srt(out)
        return out

    def _build_custom_story(
        self,
        title: str,
        *,
        category: str = "语文绘本",
        style: StoryStyle = StoryStyle.CHINESE_INK,
        aspect_ratio: StoryAspectRatio = StoryAspectRatio.LANDSCAPE_16_9,
        fps: int = 30,
        moral: str = "",
    ) -> StoryStoryboard:
        clean_title = title.strip().strip("《》") or "语文故事绘本"
        slug = hashlib.md5(clean_title.encode("utf-8")).hexdigest()[:8]
        story_id = f"story_custom_{slug}"
        moral_text = moral.strip() or f"读完《{clean_title}》，学会用心观察、独立思考与真诚待人！"

        chars = [
            CharacterProfile(
                character_id="protagonist",
                display_name=f"《{clean_title}》主角",
                role_desc=f"故事《{clean_title}》的核心卡通主角",
                voice="kid_boy",
                anchor_prompt=f"儿童绘本插画风，《{clean_title}》故事主角全身立绘，大眼睛表情生动，纯白无阴影背景 #FFFFFF",
                sprite_assets={"happy": f"{story_id}/hero_happy", "surprised": f"{story_id}/hero_surprised"},
            )
        ]
        bgs = [
            BackgroundProfile(
                background_id="custom_scene_main",
                title=f"《{clean_title}》主场景",
                prompt=f"温暖儿童绘本插画背景，表现《{clean_title}》的经典故事氛围，光影柔和，无人物",
                asset_key=f"{story_id}/bg_main",
                fallback_theme="ink_field" if style == StoryStyle.CHINESE_INK else "fairy_castle",
                particles="leaves" if style == StoryStyle.CHINESE_INK else "sparkles",
            )
        ]

        scenes = [
            StoryScene(
                scene_id="cs_s1",
                seq_no=1,
                title="故事开篇",
                speaker="故事姐姐",
                voice="teacher_bilingual",
                narration=f"小朋友们好！今天我们一起翻开绘本，走进经典语文故事《{clean_title}》的奇妙世界！",
                subtitle_primary=f"经典语文绘本 · 《{clean_title}》",
                subtitle_secondary="仔细听故事，注意积累好词好句哦！",
                background_id="custom_scene_main",
                fallback_theme=bgs[0].fallback_theme,
                particles=bgs[0].particles,
                camera=CameraMotion.ZOOM_IN,
                characters=[
                    StoryCharacterCue(
                        character_id="protagonist",
                        display_name=chars[0].display_name,
                        emotion=CharacterEmotion.HAPPY,
                        position="left",
                        active_speaker=True,
                    )
                ],
                overlay_actions=[
                    StoryOverlayAction(
                        action_type="title_banner",
                        start_f=0.0,
                        end_f=1.0,
                        params={"title": clean_title, "subtitle": f"{category} · 绘本动画微课", "badge": "Story Studio"},
                    )
                ],
            ),
            StoryScene(
                scene_id="cs_s2",
                seq_no=2,
                title="情节展开与转折",
                speaker="故事姐姐",
                voice="teacher_bilingual",
                narration=f"在《{clean_title}》的故事里，主角遇到了意想不到的考验与转折，每一个选择都藏着大智慧！",
                subtitle_primary=f"《{clean_title}》精彩转折时刻",
                subtitle_secondary="观察主角的表情和选择。",
                background_id="custom_scene_main",
                fallback_theme=bgs[0].fallback_theme,
                particles=bgs[0].particles,
                camera=CameraMotion.PAN_RIGHT,
                characters=[
                    StoryCharacterCue(
                        character_id="protagonist",
                        display_name=chars[0].display_name,
                        emotion=CharacterEmotion.SURPRISED,
                        position="center",
                        active_speaker=True,
                        motion="hop",
                    )
                ],
                overlay_actions=[
                    StoryOverlayAction(
                        action_type="story_dialogue",
                        start_f=0.1,
                        end_f=0.95,
                        params={"speaker": chars[0].display_name, "side": "left", "text": f"原来《{clean_title}》里藏着这么大的学问！"},
                    )
                ],
            ),
            StoryScene(
                scene_id="cs_s3",
                seq_no=3,
                title="互动思考与寓意",
                speaker="故事姐姐",
                voice="teacher_bilingual",
                narration=f"故事讲到这里，小朋友你收获了什么道理呢？记住这句话：{moral_text}",
                subtitle_primary=moral_text,
                subtitle_secondary=f"《{clean_title}》核心寓意",
                background_id="custom_scene_main",
                fallback_theme=bgs[0].fallback_theme,
                particles="sparkles",
                camera=CameraMotion.ZOOM_OUT,
                characters=[
                    StoryCharacterCue(
                        character_id="protagonist",
                        display_name=chars[0].display_name,
                        emotion=CharacterEmotion.HAPPY,
                        position="left",
                        active_speaker=True,
                    )
                ],
                overlay_actions=[
                    StoryOverlayAction(
                        action_type="moral_scroll",
                        start_f=0.0,
                        end_f=1.0,
                        params={"title": f"《{clean_title}》成长启示", "excerpt": moral_text, "moral": moral_text},
                    )
                ],
                checkpoint=StoryCheckpoint(
                    question_prompt=f"听完《{clean_title}》，你觉得最重要的是？",
                    options=["A. 用心思考、脚踏实地且心怀善意", "B. 听完就忘不思考"],
                    expected_answer="A",
                    explanation=moral_text,
                ),
            ),
        ]

        sb = StoryStoryboard(
            story_id=story_id,
            title=f"{category} · 《{clean_title}》",
            category=category,
            style=style,
            aspect_ratio=aspect_ratio,
            fps=fps,
            moral_summary=moral_text,
            bgm_mood="fairy_magical" if style == StoryStyle.FAIRY_WATERCOLOR else "guofeng_warm",
            generated_by="template",
            characters=chars,
            backgrounds=bgs,
            scenes=scenes,
        )
        sb.douyin_copy = build_default_douyin_copy(sb)
        return sb

    def build_story(
        self,
        story_key_or_title: str = "shou_zhu_dai_tu",
        *,
        aspect_ratio: StoryAspectRatio | str = StoryAspectRatio.LANDSCAPE_16_9,
        fps: int = 30,
        style: StoryStyle | str = StoryStyle.CHINESE_INK,
        style_recipe: str | StyleRecipe | None = None,
        category: str = "语文绘本",
        moral: str = "",
        bind_tts: bool = False,
        use_ai_director: bool = True,
        force_regenerate: bool = False,
    ) -> StoryStoryboard:
        aspect = aspect_ratio if isinstance(aspect_ratio, StoryAspectRatio) else StoryAspectRatio(str(aspect_ratio))
        recipe = (
            style_recipe
            if isinstance(style_recipe, StyleRecipe)
            else (get_style_recipe(style_recipe) if style_recipe else None)
        )
        st = (
            recipe.story_style
            if recipe is not None
            else (style if isinstance(style, StoryStyle) else StoryStyle(str(style)))
        )
        key = (story_key_or_title or "shou_zhu_dai_tu").strip()

        builder = STORY_PRESET_BUILDERS.get(key) or STORY_PRESET_BUILDERS.get(key.lower())
        if builder is not None:
            sb = builder(aspect_ratio=aspect, fps=fps)
            if recipe is not None:
                sb = sb.model_copy(update={"style_recipe": recipe.recipe_id})
        else:
            ai_sb = (
                self.director.direct_story(
                    key,
                    category=category,
                    style=st,
                    style_recipe=recipe,
                    aspect_ratio=aspect,
                    fps=fps,
                    force_regenerate=force_regenerate,
                )
                if (use_ai_director and self.director is not None)
                else None
            )
            sb = (
                ai_sb
                if ai_sb is not None
                else self._build_custom_story(
                    key,
                    category=category,
                    style=st,
                    aspect_ratio=aspect,
                    fps=fps,
                    moral=moral,
                )
            )
            if recipe is not None and sb.style_recipe != recipe.recipe_id:
                sb = sb.model_copy(update={"style_recipe": recipe.recipe_id})

        sb = sb.model_copy(
            update={
                "bgm_mood": infer_bgm_mood(sb),
                "douyin_copy": build_default_douyin_copy(sb),
            }
        )
        sb = self._hydrate_timings_and_lips(sb)
        if bind_tts and self.tts is not None:
            sb = self.bind_audio(sb, self.tts)
        return sb

    def bind_audio(
        self,
        storyboard: StoryStoryboard,
        tts: K12TTSService | None = None,
    ) -> StoryStoryboard:
        """复用 `k12_tutor.tts.K12TTSService` 逐幕绑定多角色配音、真实时长与 30fps RMS 口型包络。"""
        active_tts = tts or self.tts
        if active_tts is None:
            raise ValueError("未提供 K12TTSService 实例，无法绑定音频。")

        updated_scenes: list[StoryScene] = []
        for sc in storyboard.scenes:
            asset = active_tts.synthesize(
                sc.narration,
                voice=sc.voice,
                rate=sc.rate,
                fmt="wav",
                repeat=1,
            )
            audio_path = Path(asset.file_path)
            wav_bytes = audio_path.read_bytes() if audio_path.exists() else b""
            lip_env = extract_wav_lip_envelope(
                wav_bytes,
                fps=storyboard.fps,
                fallback_text=sc.narration,
            )
            updated_scenes.append(
                sc.model_copy(
                    update={
                        "audio_cache_key": asset.cache_key,
                        "audio_url": f"/api/audio/{asset.cache_key}",
                        "audio_file_path": asset.file_path,
                        "duration_ms": max(300, int(asset.duration_ms)),
                        "lip_envelope": lip_env,
                    }
                )
            )

        bound = storyboard.model_copy(update={"scenes": updated_scenes})
        bound.recompute_total_duration_ms()
        bound.srt_subtitles = render_story_srt(bound)
        return bound
