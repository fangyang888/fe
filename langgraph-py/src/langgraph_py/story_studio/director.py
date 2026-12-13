"""`story_studio.director` — AI 编剧导演 Agent（Gemini 优先 → 百炼 Qwen 兜底 + 本地分镜缓存）。

核心能力（P0）：
1. 输入任意中文故事名（如《狐假虎威》《曹冲称象》《卖火柴的小女孩》），一键通过统一 LLM 路由
   （默认 Gemini 3.5 Flash 优先，失败自动兜底阿里云百炼 Qwen）生成完整 6 幕结构化分镜 `StoryStoryboard`；
2. 自动输出：
   - 锁定的 3D 角色设定表（含中英文外貌锚点 + 多角色分音色分配：`teacher_bilingual` / `kid_boy` / `kid_girl` / `narrator_uk`）
   - 6 幕起承转合剧情（每幕含口播台词、古今双行字幕、田字格生字卡/成语卡/古风卷轴/互动问答）
   - 每幕量身定制的英文 Google Flow (Veo / Omni 1.2 Flash) 镜头提示词（强制锁定同一角色服装与 3D 光影风格，NO spoken dialogue）
   - 抖音/视频号一键发布文案包（爆款标题、简介、话题标签、封面主副标题、推荐 BGM 氛围）
3. 内置本地磁盘剧本缓存（`data/story_studio_assets/scripts/`），同一故事二次加载 0 Token 秒开；
   离线或未配置 LLM 时自动退化为高质量确定性模板，所有单测 0 费用稳定可跑。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any

from pydantic import BaseModel, Field

from ..k12_tutor.llm import BaseK12LLM, FallbackK12LLM, ModelTier, OpenAIK12LLM, build_default_llm
from .assets import DEFAULT_STORY_ASSETS_DIR
from .schemas import (
    BackgroundProfile,
    CameraMotion,
    CharacterEmotion,
    CharacterProfile,
    DouyinPublishCopy,
    HanziCardItem,
    StoryAspectRatio,
    StoryCharacterCue,
    StoryCheckpoint,
    StoryOverlayAction,
    StoryScene,
    StoryStoryboard,
    StoryStyle,
)
from .styles import StyleRecipe, apply_recipe_to_flow_prompt, get_style_recipe

DEFAULT_STORY_SCRIPTS_DIR = DEFAULT_STORY_ASSETS_DIR / "scripts"

_VALID_VOICES = {"teacher_bilingual", "kid_boy", "kid_girl", "narrator_us", "narrator_uk"}
_VALID_EMOTIONS = {e.value for e in CharacterEmotion}
_VALID_CAMERAS = {c.value for c in CameraMotion}
_VALID_MOODS = {"guofeng_warm", "fairy_magical", "playful_cheerful", "none"}


class _DraftCharacter(BaseModel):
    character_id: str = "protagonist"
    display_name: str = "故事主角"
    role_desc: str = ""
    voice: str = "kid_boy"
    english_appearance: str = ""
    anchor_prompt: str = ""


class _DraftHanzi(BaseModel):
    char: str = Field(min_length=1, max_length=2)
    pinyin: str = ""
    radical: str = ""
    words: list[str] = Field(default_factory=list)
    tip: str = ""


class _DraftCheckpoint(BaseModel):
    question_prompt: str = ""
    options: list[str] = Field(default_factory=list)
    expected_answer: str = "A"
    explanation: str = ""


class _DraftScene(BaseModel):
    seq_no: int = 1
    title: str = ""
    speaker: str = "绘本姐姐"
    voice: str = "teacher_bilingual"
    narration: str = ""
    subtitle_primary: str = ""
    subtitle_secondary: str = ""
    camera: str = "zoom_in"
    emotion: str = "happy"
    particles: str = "none"
    flow_prompt: str = ""
    dialogue_bubble: str = ""
    hanzi: _DraftHanzi | None = None
    idiom_title: str = ""
    idiom_pinyin: str = ""
    idiom_meaning: str = ""
    idiom_example: str = ""
    checkpoint: _DraftCheckpoint | None = None


class _DraftStoryScript(BaseModel):
    title: str = ""
    category: str = "成语寓言"
    style: str = "animated_3d"
    bgm_mood: str = "guofeng_warm"
    moral_summary: str = ""
    source_excerpt: str = ""
    characters: list[_DraftCharacter] = Field(default_factory=list)
    hanzi_cards: list[_DraftHanzi] = Field(default_factory=list)
    scenes: list[_DraftScene] = Field(default_factory=list)
    douyin_copy: DouyinPublishCopy = Field(default_factory=DouyinPublishCopy)


def _slug_for_story(title: str, *, style: str, aspect: str) -> str:
    clean = re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]+", "_", title.strip().strip("《》")).strip("_") or "story"
    digest = hashlib.sha256(f"{clean}|{style}|{aspect}".encode("utf-8")).hexdigest()[:10]
    safe_prefix = re.sub(r"[^0-9a-zA-Z_]+", "", clean).lower()[:16] or "story"
    return f"{safe_prefix}_{digest}"


def build_default_douyin_copy(storyboard: StoryStoryboard) -> DouyinPublishCopy:
    """为任意分镜（含内置预设《守株待兔》《灰姑娘》）生成开箱即用的抖音/视频号发布文案包。"""
    if storyboard.douyin_copy and storyboard.douyin_copy.title.strip():
        return storyboard.douyin_copy

    clean_name = storyboard.title
    m = re.search(r"《([^》]+)》", storyboard.title)
    short_name = m.group(1) if m else clean_name
    hanzi_hint = "、".join(h.char for h in storyboard.hanzi_cards[:4])
    hanzi_line = f" 顺便带娃认识生字「{hanzi_hint}」！" if hanzi_hint else ""
    moral = storyboard.moral_summary or f"听完《{short_name}》，和孩子一起聊聊成长的小道理！"

    if storyboard.category in ("经典童话",):
        tags = ["#经典童话", f"#{short_name}", "#3D绘本动画", "#睡前故事", "#儿童启蒙", "#语文早教"]
    else:
        tags = ["#成语故事", f"#{short_name}", "#3D动画", "#小学语文", "#国学启蒙", "#亲子共读"]

    return DouyinPublishCopy(
        title=f"3D动画讲《{short_name}》！{moral[:22]}",
        description=f"用孩子一眼爱上的 3D 绘本动画讲透经典故事《{short_name}》！{hanzi_line}\n💡 核心道理：{moral}\n评论区留言：下一期想带宝贝看哪个语文故事？",
        hashtags=tags,
        cover_headline=short_name,
        cover_subheadline=f"3D 语文绘本 · {storyboard.category}",
    )


def format_douyin_post_text(storyboard: StoryStoryboard) -> str:
    """格式化可直接复制粘贴到抖音/视频号后台的 `douyin_post.txt` 文本。"""
    copy = build_default_douyin_copy(storyboard)
    tags = " ".join(t if t.startswith("#") else f"#{t}" for t in copy.hashtags)
    lines = [
        f"【视频标题】\n{copy.title}",
        f"\n【正文简介】\n{copy.description}",
        f"\n【话题标签】\n{tags}",
        f"\n【封面主副标题】\n主标题：{copy.cover_headline}\n副标题：{copy.cover_subheadline}",
        f"\n【合规提醒】\n{copy.ai_disclosure}",
    ]
    return "\n".join(lines).strip() + "\n"


def infer_bgm_mood(storyboard: StoryStoryboard) -> str:
    """根据分镜设定或题材风格自动推荐最合适的免费 BGM 氛围。"""
    if storyboard.bgm_mood in _VALID_MOODS:
        return storyboard.bgm_mood
    if storyboard.style == StoryStyle.FAIRY_WATERCOLOR or "童话" in storyboard.category:
        return "fairy_magical"
    if storyboard.style == StoryStyle.MODERN_PICTUREBOOK:
        return "playful_cheerful"
    return "guofeng_warm"


def _normalize_voice(voice: str, *, fallback: str = "teacher_bilingual") -> str:
    v = (voice or "").strip()
    return v if v in _VALID_VOICES else fallback


def _normalize_emotion(emotion: str) -> CharacterEmotion:
    e = (emotion or "happy").strip().lower()
    return CharacterEmotion(e) if e in _VALID_EMOTIONS else CharacterEmotion.HAPPY


def _normalize_camera(camera: str) -> CameraMotion:
    c = (camera or "zoom_in").strip().lower()
    return CameraMotion(c) if c in _VALID_CAMERAS else CameraMotion.ZOOM_IN


class StoryDirector:
    """AI 故事编剧导演（默认 Gemini 优先 → 百炼 Qwen 兜底，生成完整 6 幕分镜 + Flow 镜头词 + 抖音文案包）。"""

    def __init__(
        self,
        *,
        llm: BaseK12LLM | None = None,
        use_env_llm: bool = True,
        scripts_dir: str | Path = DEFAULT_STORY_SCRIPTS_DIR,
    ) -> None:
        self.llm = llm if llm is not None else (build_default_llm(allow_none=True) if use_env_llm else None)
        self.scripts_dir = Path(scripts_dir)
        self.scripts_dir.mkdir(parents=True, exist_ok=True)

    def describe_llm(self) -> str:
        if self.llm is None:
            return "离线模板模式（未配置 LLM Key）"
        if isinstance(self.llm, FallbackK12LLM):
            return self.llm.describe()
        if isinstance(self.llm, OpenAIK12LLM):
            return self.llm.describe()
        return type(self.llm).__name__

    def _cache_path(
        self,
        title: str,
        *,
        style: StoryStyle,
        aspect_ratio: StoryAspectRatio,
        recipe_id: str = "pixar_3d_warm",
    ) -> Path:
        slug = _slug_for_story(title, style=f"{style.value}_{recipe_id}", aspect=aspect_ratio.value)
        return self.scripts_dir / f"{slug}.json"

    def _build_director_messages(
        self,
        title: str,
        *,
        category: str,
        style: StoryStyle,
        recipe: StyleRecipe,
        aspect_ratio: StoryAspectRatio,
        target_grade: str,
    ) -> list[dict[str, str]]:
        ratio_hint = "vertical 9:16 portrait composition" if aspect_ratio == StoryAspectRatio.PORTRAIT_9_16 else "widescreen 16:9 cinematic composition"
        system_prompt = (
            "你是顶级的中国小学语文动画绘本导演兼 3D 电影分镜师，擅长为 Google Flow (Veo / Omni 1.2 Flash) "
            "和定格动画引擎编写角色高度一致的 6 幕动画剧本，并融入小学语文生字/成语教学与抖音短视频爆款文案。\n"
            "请严格只返回一个合法的纯 JSON 对象（不要输出任何 Markdown 解释文字），完全符合要求字段。\n"
            "配音角色 voice 字段只能从这 5 个值里选：teacher_bilingual（温柔绘本姐姐旁白）、kid_boy（活泼小男孩/主角男声）、"
            "kid_girl（清甜小女孩/小动物声）、narrator_uk（沉稳古文/长辈男声）、narrator_us（柔和叙述声）。"
            "要求 6 幕中至少使用 2~3 种不同 voice（例如旁白用 teacher_bilingual，第 3 幕主角台词用 kid_boy 或 kid_girl，第 6 幕总结/古文用 narrator_uk 或 teacher_bilingual），让听感生动有层次！\n"
            f"账号锁定视觉风格配方（Style Recipe = {recipe.recipe_id} / {recipe.name}）：\n"
            f"- Visual Lock: {recipe.prompt_prefix_en}\n"
            f"- Lighting/Camera: {recipe.lighting_and_camera_en}\n"
            "每幕的 flow_prompt 必须用生动地道的英文写，包含：\n"
            f"1) 严格遵循上述风格配方与 {ratio_hint}\n"
            "2) 明确重复主角锁定外貌（发型/衣服颜色/材质），保证 6 幕人物长得完全一致\n"
            "3) 具体镜头运动（slow dolly-in / tracking shot / gentle pan）与角色生动动作表情（blinking, smiling, gesturing）\n"
            f"4) 结尾固定加上：'{recipe.negative_constraints_en}'"
        )
        user_prompt = (
            f"请为故事《{title}》创作一部完整 6 幕语文 3D 动画绘本分镜剧本。\n"
            f"- 题材分类：{category}\n"
            f"- 视觉画风：{style.value}\n"
            f"- 画幅比例：{aspect_ratio.value}\n"
            f"- 目标学段：{target_grade}\n\n"
            "JSON 结构要求：\n"
            "{\n"
            '  "title": "成语寓言动画 · 《故事名》",\n'
            '  "category": "成语寓言 或 经典童话 或 古诗绘本",\n'
            '  "style": "animated_3d",\n'
            '  "bgm_mood": "guofeng_warm 或 fairy_magical 或 playful_cheerful",\n'
            '  "moral_summary": "一句温暖有力的核心道理（20~35字）",\n'
            '  "source_excerpt": "典籍原文或故事经典原句（30~60字）",\n'
            '  "characters": [\n'
            '    {"character_id": "hero", "display_name": "主角中文名", "role_desc": "外貌与性格", "voice": "kid_boy", "english_appearance": "locked 3D appearance description", "anchor_prompt": "中文纯白底3D全身定妆照提示词"}\n'
            "  ],\n"
            '  "hanzi_cards": [\n'
            '    {"char": "单字", "pinyin": "pīnyīn", "radical": "部首", "words": ["组词1", "组词2"], "tip": "孩子秒懂的记忆小口诀"}\n'
            "  ],\n"
            '  "scenes": [\n'
            "    // 必须严格 6 幕（seq_no 为 1 到 6）：\n"
            "    // 第 1 幕：故事开篇 + 认识第 1 个核心生字(hanzi)\n"
            "    // 第 2 幕：冲突/关键事件发生\n"
            "    // 第 3 幕：主角高光反应/台词（用主角 voice + dialogue_bubble）\n"
            "    // 第 4 幕：故事转折/后果 + 认识第 2 个核心生字(hanzi)\n"
            "    // 第 5 幕：互动思考小课堂（含 idiom_title/idiom_pinyin/idiom_meaning/idiom_example + checkpoint 选择题）\n"
            "    // 第 6 幕：温暖收尾与核心寓意\n"
            '    {"seq_no": 1, "title": "6字内幕标题", "speaker": "说话角色", "voice": "teacher_bilingual", "narration": "40~70字生动口播台词", "subtitle_primary": "主字幕(18字内)", "subtitle_secondary": "白话解释或注释(24字内)", "camera": "zoom_in|zoom_out|pan_left|pan_right", "emotion": "happy|surprised|sad|thinking|magical|neutral", "particles": "leaves|sparkles|snow|none", "flow_prompt": "English 3D Veo/Omni prompt...", "dialogue_bubble": "可选角色气泡短句", "hanzi": null, "idiom_title": "", "idiom_pinyin": "", "idiom_meaning": "", "idiom_example": "", "checkpoint": null}\n'
            "  ],\n"
            '  "douyin_copy": {\n'
            '    "title": "吸引家长和孩子的抖音爆款标题(20~32字)",\n'
            '    "description": "2~3句简介+评论区互动提问",\n'
            '    "hashtags": ["#成语故事", "#3D动画", "#小学语文", "#亲子共读", "#国学启蒙"],\n'
            '    "cover_headline": "4~8字封面大字",\n'
            '    "cover_subheadline": "8~14字封面副标题"\n'
            "  }\n"
            "}"
        )
        return [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]

    def _compile_draft(
        self,
        draft: _DraftStoryScript,
        *,
        raw_title: str,
        aspect_ratio: StoryAspectRatio,
        fps: int,
        style: StoryStyle,
        recipe: StyleRecipe,
        provider_label: str,
    ) -> StoryStoryboard:
        clean_title = raw_title.strip().strip("《》") or "语文故事绘本"
        slug = _slug_for_story(clean_title, style=style.value, aspect=aspect_ratio.value)
        story_id = f"story_ai_{slug}"

        # 角色列表
        chars: list[CharacterProfile] = []
        for idx, c in enumerate(draft.characters[:4]):
            cid = re.sub(r"[^0-9a-zA-Z_]+", "_", (c.character_id or f"char_{idx + 1}").lower()).strip("_") or f"char_{idx + 1}"
            chars.append(
                CharacterProfile(
                    character_id=cid,
                    display_name=c.display_name or clean_title,
                    role_desc=c.role_desc or c.english_appearance,
                    voice=_normalize_voice(c.voice, fallback="kid_boy" if idx == 0 else "kid_girl"),
                    anchor_prompt=c.anchor_prompt
                    or f"3D 动画电影风，{c.display_name or clean_title}全身站姿，大眼睛表情生动，纯白无阴影背景 #FFFFFF，{c.english_appearance}",
                    sprite_assets={"happy": f"{story_id}/{cid}_happy", "surprised": f"{story_id}/{cid}_surprised"},
                )
            )
        if not chars:
            chars.append(
                CharacterProfile(
                    character_id="protagonist",
                    display_name=f"《{clean_title}》主角",
                    role_desc=f"故事《{clean_title}》的核心 3D 主角",
                    voice="kid_boy",
                    anchor_prompt=f"3D 动画电影风，《{clean_title}》主角全身立绘，大眼睛生动表情，纯白无阴影背景 #FFFFFF",
                    sprite_assets={"happy": f"{story_id}/hero_happy"},
                )
            )

        lead = chars[0]
        is_fairy = (draft.bgm_mood == "fairy_magical") or ("童话" in (draft.category or ""))
        fallback_theme = "fairy_castle" if is_fairy else "ink_field"
        bgs = [
            BackgroundProfile(
                background_id=f"{story_id}_bg_main",
                title=f"《{clean_title}》主场景",
                prompt=f"3D animated movie background for Chinese story {clean_title}, warm cinematic lighting, no characters",
                asset_key=f"{story_id}/bg_main",
                fallback_theme=fallback_theme,
                particles="sparkles" if is_fairy else "leaves",
            )
        ]

        # 生字卡汇总
        hanzi_cards: list[HanziCardItem] = []
        seen_chars: set[str] = set()
        for h in draft.hanzi_cards:
            if h.char and h.char not in seen_chars:
                seen_chars.add(h.char)
                hanzi_cards.append(
                    HanziCardItem(
                        char=h.char[:2],
                        pinyin=h.pinyin or "",
                        radical=h.radical or "",
                        words=list(h.words[:4]),
                        tip=h.tip or "",
                    )
                )

        # 编译 6 幕场景
        raw_scenes = draft.scenes[:6]
        scenes: list[StoryScene] = []
        for idx, ds in enumerate(raw_scenes, start=1):
            overlays: list[StoryOverlayAction] = []
            if idx == 1:
                overlays.append(
                    StoryOverlayAction(
                        action_type="title_banner",
                        start_f=0.0,
                        end_f=0.45,
                        params={
                            "title": clean_title,
                            "subtitle": f"{draft.category or '语文绘本'} · 3D 动画微课",
                            "badge": "Story Studio AI",
                        },
                    )
                )
            if ds.hanzi and ds.hanzi.char:
                if ds.hanzi.char not in seen_chars:
                    seen_chars.add(ds.hanzi.char)
                    hanzi_cards.append(
                        HanziCardItem(
                            char=ds.hanzi.char[:2],
                            pinyin=ds.hanzi.pinyin or "",
                            radical=ds.hanzi.radical or "",
                            words=list(ds.hanzi.words[:3]),
                            tip=ds.hanzi.tip or "",
                        )
                    )
                overlays.append(
                    StoryOverlayAction(
                        action_type="hanzi_card",
                        start_f=0.48 if idx == 1 else 0.15,
                        end_f=1.0,
                        params={
                            "char": ds.hanzi.char[:2],
                            "pinyin": ds.hanzi.pinyin or "",
                            "radical": ds.hanzi.radical or "",
                            "words": list(ds.hanzi.words[:3]),
                            "tip": ds.hanzi.tip or "",
                        },
                    )
                )
            if ds.dialogue_bubble:
                overlays.append(
                    StoryOverlayAction(
                        action_type="story_dialogue",
                        start_f=0.1,
                        end_f=0.92,
                        params={"speaker": ds.speaker or lead.display_name, "side": "left", "text": ds.dialogue_bubble},
                    )
                )
            if ds.idiom_title:
                overlays.append(
                    StoryOverlayAction(
                        action_type="idiom_card",
                        start_f=0.08,
                        end_f=0.95,
                        params={
                            "idiom": ds.idiom_title,
                            "pinyin": ds.idiom_pinyin,
                            "meaning": ds.idiom_meaning,
                            "example": ds.idiom_example,
                        },
                    )
                )
            if idx == len(raw_scenes):
                overlays.append(
                    StoryOverlayAction(
                        action_type="moral_scroll",
                        start_f=0.05,
                        end_f=1.0,
                        params={
                            "title": f"《{clean_title}》成长启示",
                            "excerpt": draft.source_excerpt or draft.moral_summary,
                            "moral": draft.moral_summary or f"读完《{clean_title}》，学会用心思考与脚踏实地！",
                        },
                    )
                )

            cp: StoryCheckpoint | None = None
            if ds.checkpoint and ds.checkpoint.question_prompt and ds.checkpoint.options:
                cp = StoryCheckpoint(
                    question_prompt=ds.checkpoint.question_prompt,
                    options=list(ds.checkpoint.options[:4]),
                    expected_answer=(ds.checkpoint.expected_answer or "A").strip()[:1].upper(),
                    explanation=ds.checkpoint.explanation or draft.moral_summary,
                )

            raw_flow = (ds.flow_prompt or "").strip()
            if not raw_flow:
                raw_flow = (
                    f"Slow gentle camera motion depicting scene {idx} ({ds.title}) of Chinese story {clean_title}. "
                    "Expressive character acting and clear storytelling silhouette."
                )
            flow_p = apply_recipe_to_flow_prompt(raw_flow, recipe, aspect_ratio=aspect_ratio)

            voice = _normalize_voice(ds.voice, fallback="teacher_bilingual")
            scenes.append(
                StoryScene(
                    scene_id=f"{story_id}_s{idx}",
                    seq_no=idx,
                    title=ds.title or f"第 {idx} 幕",
                    speaker=ds.speaker or "绘本姐姐",
                    voice=voice,
                    narration=ds.narration or f"在《{clean_title}》的第{idx}幕里，精彩的故事正在展开！",
                    subtitle_primary=ds.subtitle_primary or (ds.narration[:20] if ds.narration else f"《{clean_title}》第{idx}幕"),
                    subtitle_secondary=ds.subtitle_secondary or "",
                    background_id=bgs[0].background_id,
                    scene_image_asset_key=f"{story_id}/scene_s{idx}",
                    clip_asset_key=f"{story_id}/clip_s{idx}",
                    flow_prompt=flow_p,
                    fallback_theme="ink_scroll" if (idx == len(raw_scenes) and not is_fairy) else fallback_theme,
                    particles=ds.particles if ds.particles in ("none", "leaves", "sparkles", "snow", "petals") else bgs[0].particles,
                    camera=_normalize_camera(ds.camera),
                    characters=[
                        StoryCharacterCue(
                            character_id=lead.character_id,
                            display_name=lead.display_name,
                            emotion=_normalize_emotion(ds.emotion),
                            position="left",
                            active_speaker=True,
                            motion="hop" if idx in (2, 3) else "breathe",
                        )
                    ],
                    overlay_actions=overlays,
                    checkpoint=cp,
                )
            )

        mood = draft.bgm_mood if draft.bgm_mood in _VALID_MOODS else recipe.bgm_mood
        sb = StoryStoryboard(
            story_id=story_id,
            title=draft.title or f"{draft.category or '语文绘本'} · 《{clean_title}》",
            category=draft.category or "语文绘本",
            style=style,
            style_recipe=recipe.recipe_id,
            aspect_ratio=aspect_ratio,
            fps=fps,
            moral_summary=draft.moral_summary or f"读完《{clean_title}》，学会用心观察与真诚待人！",
            source_excerpt=draft.source_excerpt or "",
            bgm_mood=mood,
            douyin_copy=draft.douyin_copy if draft.douyin_copy.title else None,
            generated_by=provider_label,
            hanzi_cards=hanzi_cards,
            characters=chars,
            backgrounds=bgs,
            scenes=scenes,
        )
        sb.douyin_copy = build_default_douyin_copy(sb)
        return sb

    def direct_story(
        self,
        title: str,
        *,
        category: str = "成语寓言",
        style: StoryStyle = StoryStyle.ANIMATED_3D,
        style_recipe: str | StyleRecipe | None = None,
        aspect_ratio: StoryAspectRatio = StoryAspectRatio.LANDSCAPE_16_9,
        fps: int = 30,
        target_grade: str = "小学1-4年级",
        use_cache: bool = True,
        force_regenerate: bool = False,
    ) -> StoryStoryboard | None:
        """调用主备 LLM（Gemini 优先 → Qwen 兜底）一键生成完整 6 幕结构化剧本；无 LLM 或失败时返回 None 由调用方降级。"""
        clean_title = title.strip().strip("《》")
        if not clean_title:
            return None

        recipe = (
            style_recipe
            if isinstance(style_recipe, StyleRecipe)
            else get_style_recipe(style_recipe or style)
        )
        cache_file = self._cache_path(
            clean_title,
            style=style,
            aspect_ratio=aspect_ratio,
            recipe_id=recipe.recipe_id,
        )
        if use_cache and not force_regenerate and cache_file.exists():
            try:
                data = json.loads(cache_file.read_text(encoding="utf-8"))
                cached_sb = StoryStoryboard.model_validate(data)
                return cached_sb.model_copy(
                    update={"aspect_ratio": aspect_ratio, "fps": fps, "style_recipe": recipe.recipe_id}
                )
            except Exception:
                pass

        if self.llm is None:
            return None

        messages = self._build_director_messages(
            clean_title,
            category=category,
            style=style,
            recipe=recipe,
            aspect_ratio=aspect_ratio,
            target_grade=target_grade,
        )
        res = self.llm.complete_structured(
            messages,
            _DraftStoryScript,
            tier=ModelTier.STRONG,
            max_retries=2,
            temperature=0.4,
            max_tokens=4096,
        )
        if not res.ok or res.parsed is None or len(res.parsed.scenes) < 3:
            return None

        provider_label = "llm"
        if isinstance(self.llm, FallbackK12LLM):
            provider_label = self.llm.last_used_provider or "fallback_llm"
        elif isinstance(self.llm, OpenAIK12LLM):
            provider_label = self.llm.provider_name
        else:
            provider_label = type(self.llm).__name__

        sb = self._compile_draft(
            res.parsed,
            raw_title=clean_title,
            aspect_ratio=aspect_ratio,
            fps=fps,
            style=style,
            recipe=recipe,
            provider_label=provider_label,
        )
        if use_cache:
            try:
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                cache_file.write_text(sb.model_dump_json(indent=2), encoding="utf-8")
            except Exception:
                pass
        return sb


def build_story_director(
    *,
    llm: BaseK12LLM | None = None,
    use_env_llm: bool = True,
    scripts_dir: str | Path = DEFAULT_STORY_SCRIPTS_DIR,
) -> StoryDirector:
    """快捷构造默认 StoryDirector（自动启用 Gemini 优先 → Qwen 兜底）。"""
    return StoryDirector(llm=llm, use_env_llm=use_env_llm, scripts_dir=scripts_dir)
