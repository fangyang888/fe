"""`comedy_studio.writer` — 双人一捧一逗脱口秀/社会讽刺 AI 编剧 Agent。

核心能力：
1. **自动赛道与 IP 路由**：输入一句话主题（如「老板画大饼」「智能客服转不了人工」），
   自动识别赛道并路由到已拍板的主持 IP（**职场 → 方案 A 小王×老张**，**其他赛道 → 方案 B 老柴×大橘**）；
2. **复用免费优先 LLM**：调用 `k12_tutor.llm.build_default_llm()`（Gemini 3.5 Flash 免费优先 → Qwen 兜底），
   输出严格结构化的 8 拍快节奏双人一捧一逗剧本（35~55 秒、含爆梗高亮词、梗卡、综艺音效、循环动作槽位、抖音文案）；
3. **自动安全脱敏**：出稿后强制过 `ComplianceGuard`，保留笑点并规避实名攻击与违禁词；
4. **内置 2 套精选离线爆款范例 + 本地脚本磁盘缓存**，离线调试 0 费用。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any

from ..k12_tutor.llm import BaseK12LLM, ModelTier, build_default_llm
from .audience_library import default_danmaku_for_reaction, infer_audience_reaction
from .compliance import ComplianceGuard
from .knowledge_base import DEFAULT_COMEDY_KB_DIR, ComedyKnowledgeBase
from .schemas import (
    DEFAULT_COMEDY_ASSETS_DIR,
    AudienceReactionType,
    BeatKind,
    ComedyBeat,
    ComedyDouyinCopy,
    ComedyEpisode,
    ComedySfxTag,
    ComedyTrack,
    DuoPresetId,
    HostDuoPreset,
    MotionClipSlot,
    apply_voice_style_to_episode,
    auto_select_duo_for_track,
    estimate_comedy_beat_ms,
    get_host_duo_preset,
    infer_comedy_track,
)

DEFAULT_COMEDY_SCRIPTS_DIR = DEFAULT_COMEDY_ASSETS_DIR / "scripts"

CURATED_TOPIC_IDEAS: dict[ComedyTrack, list[str]] = {
    ComedyTrack.FINANCE_INDUSTRY: [
        "油价不低为什么石油巨头总喊亏钱？反向慈善经济学",
        "中国新能源汽车卷到飞起：冰箱彩电大沙发全配齐，老车主心态崩了",
        "节假日高速免费：省了过路费还是免费体验8小时露天露营",
    ],
    ComedyTrack.WORKPLACE: [
        "老板画大饼翻译器",
        "周五下午五点五十五分通知开会",
        "工作群里全员回复收到的神奇默契",
    ],
    ComedyTrack.TECH_AI: [
        "永远转不了人工的智能客服",
        "手机刚聊完天就给你推同款广告",
    ],
    ComedyTrack.CONSUMER: [
        "景区门票30块，摆渡车加索道够飞一趟周边游",
        "扫码点餐必须先关注三个公众号",
        "38块钱的冰美式里面有35块是冰",
    ],
    ComedyTrack.PARENTING: [
        "家长群里的花式夸夸接龙大赛",
    ],
    ComedyTrack.SOCIAL: [
        "相亲简历里的暗语翻译器",
    ],
    ComedyTrack.DAILY_LIFE: [
        "办了健身卡之后最大的运动就是给老板交钱",
    ],
}


def make_episode_id(
    topic: str,
    track: ComedyTrack,
    duo_id: DuoPresetId,
    *,
    angle: str = "",
    satire_level: str = "",
) -> str:
    clean = (topic or "comedy").strip()
    parts = [clean, track.value, duo_id.value]
    if angle and angle != "reverse_thinking":
        parts.append(angle)
    if satire_level and satire_level != "spicy":
        parts.append(satire_level)
    digest = hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:10]
    return f"comedy_{track.value}_{digest}"


def _build_scene_prompt_en(duo: HostDuoPreset, beat_kind: BeatKind, speaker_id: str, action_hint: str) -> str:
    speaker = duo.roaster if speaker_id == "roaster" else duo.straight_man
    partner = duo.straight_man if speaker_id == "roaster" else duo.roaster
    camera_map = {
        BeatKind.HOOK: "Dynamic snappy push-in close-up camera",
        BeatKind.SETUP: "Clean medium two-shot comedy framing",
        BeatKind.ESCALATION: "Slight energetic whip-zoom toward the speaking host",
        BeatKind.PUNCHLINE: "Dramatic tight comedy reaction shot with punchy lighting",
        BeatKind.CALLBACK: "Warm expressive two-shot ending with playful wink",
    }
    return (
        f"Visual Lock: {duo.visual_style_prefix_en}. "
        f"Setting: {duo.stage_backdrop_en}. "
        f"Speaking host ({speaker.role_label}): {speaker.visual_desc_en}, {action_hint}. "
        f"Co-host reacting beside: {partner.visual_desc_en}. "
        f"{camera_map.get(beat_kind, 'Medium two-shot')}. "
        "NO spoken dialogue, NO subtitles, NO text on screen, NO watermark, NO logos."
    )


def build_builtin_workplace_episode(topic: str = "老板画大饼翻译器") -> ComedyEpisode:
    """内置离线精品范例 1（职场赛道 · 方案 A：打工人小王 × 画饼经理老张）。"""
    duo = get_host_duo_preset(DuoPresetId.WORKPLACE_HUMAN_DUO)
    ep_id = make_episode_id(topic, ComedyTrack.WORKPLACE, duo.preset_id)
    raw_beats = [
        (
            BeatKind.HOOK,
            "roaster",
            "家人们，你有没有发现，老板说话其实自带一套加密密码？",
            ["老板说话", "加密密码"],
            "职场暗语翻译器 · 已开机",
            ComedySfxTag.DING,
            "start",
            MotionClipSlot.ROAST_ZOOM,
            "zoom_punch",
            "leaning eagerly toward microphone with cheeky raised eyebrow",
        ),
        (
            BeatKind.SETUP,
            "straight_man",
            "小王啊，年轻人别总看眼前的工资，公司现在正处于关键爬坡期！",
            ["别看工资", "关键爬坡期"],
            "",
            ComedySfxTag.NONE,
            "end",
            MotionClipSlot.IDLE_BANTER,
            "none",
            "smiling enthusiastically with big thumbs-up holding a shiny golden pie prop",
        ),
        (
            BeatKind.PUNCHLINE,
            "roaster",
            "翻译一下：这坡我爬了三年，山顶没看见，倒先把我的发际线爬没了！",
            ["爬了三年", "发际线爬没了"],
            "翻译：关键爬坡期 = 薪资原地踏步",
            ComedySfxTag.RIMSHOT,
            "end",
            MotionClipSlot.ROAST_ZOOM,
            "shake",
            "rolling eyes sarcastically and gesturing at messy hair",
        ),
        (
            BeatKind.ESCALATION,
            "straight_man",
            "格局打开！我们都是公司的一家人，周末加班就当回家团圆嘛！",
            ["一家人", "周末加班"],
            "",
            ComedySfxTag.RECORD_SCRATCH,
            "end",
            MotionClipSlot.DEADPAN_SHRUG,
            "none",
            "beaming innocently while opening arms wide",
        ),
        (
            BeatKind.PUNCHLINE,
            "roaster",
            "好家伙，活干完是一家人，发年终奖的时候我咋成远房表亲了？",
            ["发年终奖", "远房表亲"],
            "翻译：一家人 = 干活不谈钱",
            ComedySfxTag.VINE_BOOM,
            "end",
            MotionClipSlot.AWKWARD_FREEZE,
            "zoom_punch",
            "staring deadpan into camera with hilarious disbelief",
        ),
        (
            BeatKind.ESCALATION,
            "straight_man",
            "别急嘛！等明年公司上市了，我一定给你配原始期权！",
            ["明年上市", "原始期权"],
            "",
            ComedySfxTag.NONE,
            "end",
            MotionClipSlot.IDLE_BANTER,
            "slow_zoom",
            "pointing proudly at the ceiling with a radiant golden grin",
        ),
        (
            BeatKind.PUNCHLINE,
            "roaster",
            "谢谢老板，您这饼画得又圆又亮，唯一缺点就是咽下去有点噎得慌！",
            ["又圆又亮", "噎得慌"],
            "高能预警：含饼量 100%",
            ComedySfxTag.LAUGH,
            "end",
            MotionClipSlot.ROAST_ZOOM,
            "shake",
            "holding stomach pretending to be overly full while smirking",
        ),
        (
            BeatKind.CALLBACK,
            "roaster",
            "你听过老板画过最离谱的一张大饼是什么？评论区晒出来大家一起笑！",
            ["最离谱的大饼", "评论区"],
            "评论区接龙：你的职场神翻译",
            ComedySfxTag.WHOOSH,
            "start",
            MotionClipSlot.MIC_DROP_OUTRO,
            "none",
            "pointing playfully toward camera with a confident wink",
        ),
    ]
    beats = _materialize_beats(raw_beats, duo)
    ep = ComedyEpisode(
        episode_id=ep_id,
        topic=topic,
        title="《职场脱口秀 · 老板画大饼翻译器》",
        track=ComedyTrack.WORKPLACE,
        duo_preset_id=duo.preset_id,
        duo_name=duo.name,
        bgm_mood="office_quirky",
        beats=beats,
        douyin_copy=ComedyDouyinCopy(
            title="听懂老板这3句话，打工人直接少走5年弯路！太真实了😂",
            description="“我们是一家人”“公司正在爬坡期”“明年就上市”……职场画大饼翻译器已上线！小王和老张一捧一逗，哪一句精准扎中了你？",
            hashtags=["#职场脱口秀", "#打工人日常", "#搞笑动画", "#老板画大饼", "#人类迷惑行为"],
            cover_headline="老板画饼翻译器",
            cover_subheadline="句句扎心 · 打工人必看",
            comment_bait="你听过老板画过最离谱的一张大饼是什么？评论区比比谁的饼最大！",
        ),
        generated_by="builtin_preset",
    )
    return ComplianceGuard().review_and_sanitize(ep)


def build_builtin_pet_satire_episode(topic: str = "永远转不了人工的智能客服") -> ComedyEpisode:
    """内置离线精品范例 2（科技/生活赛道 · 方案 B：毒舌老柴 × 懵圈大橘）。"""
    duo = get_host_duo_preset(DuoPresetId.PET_TALKSHOW_DUO)
    ep_id = make_episode_id(topic, ComedyTrack.TECH_AI, duo.preset_id)
    raw_beats = [
        (
            BeatKind.HOOK,
            "roaster",
            "各位，现在的智能客服，唯一的智能就是绝不让你找到真人！",
            ["智能客服", "找不到真人"],
            "当代科技未解之谜 #1",
            ComedySfxTag.VINE_BOOM,
            "end",
            MotionClipSlot.ROAST_ZOOM,
            "zoom_punch",
            "leaning close to desk mic with sharp sarcastic smirk",
        ),
        (
            BeatKind.SETUP,
            "straight_man",
            "不会吧老柴，你直接打字说“转人工”不就行了吗？",
            ["转人工"],
            "",
            ComedySfxTag.NONE,
            "end",
            MotionClipSlot.DEADPAN_SHRUG,
            "none",
            "sipping iced coffee innocently with wide curious eyes",
        ),
        (
            BeatKind.PUNCHLINE,
            "roaster",
            "我发了八遍转人工，它热情回我：亲，先给我的服务打个五星好评吧！",
            ["发了八遍", "五星好评"],
            "客服：解决不了问题，但急着要好评",
            ComedySfxTag.CROW,
            "end",
            MotionClipSlot.AWKWARD_FREEZE,
            "shake",
            "adjusting glasses in speechless disbelief",
        ),
        (
            BeatKind.ESCALATION,
            "straight_man",
            "那你打电话呗！电话语音按零键总能接通人工吧？",
            ["按零键", "接通人工"],
            "",
            ComedySfxTag.NONE,
            "end",
            MotionClipSlot.IDLE_BANTER,
            "none",
            "gesturing optimistically with one paw",
        ),
        (
            BeatKind.PUNCHLINE,
            "roaster",
            "我按完 1 按 3 再按井号键，最后语音告诉我：请去手机软件里联系在线客服！",
            ["按 1 按 3", "闭环死循环"],
            "恭喜达成：人工消失无限循环",
            ComedySfxTag.RECORD_SCRATCH,
            "end",
            MotionClipSlot.ROAST_ZOOM,
            "zoom_punch",
            "throwing paws up dramatically in exasperation",
        ),
        (
            BeatKind.ESCALATION,
            "straight_man",
            "那你最后到底是怎么把真人客服召唤出来的？",
            ["怎么召唤"],
            "",
            ComedySfxTag.DING,
            "end",
            MotionClipSlot.DEADPAN_SHRUG,
            "slow_zoom",
            "leaning forward eagerly blinking big eyes",
        ),
        (
            BeatKind.PUNCHLINE,
            "roaster",
            "我发了两个字“投诉”，不到半秒钟，三位人工客服抢着给我发微笑表情！",
            ["发了投诉", "不到半秒钟"],
            "隐藏通关秘籍已解锁",
            ComedySfxTag.LAUGH,
            "end",
            MotionClipSlot.ROAST_ZOOM,
            "shake",
            "grinning triumphantly while tapping the microphone",
        ),
        (
            BeatKind.CALLBACK,
            "roaster",
            "你平时用什么神操作秒召唤人工客服？评论区教教大橘！",
            ["秒召唤人工", "评论区"],
            "评论区交流：你的转人工必杀技",
            ComedySfxTag.WHOOSH,
            "start",
            MotionClipSlot.MIC_DROP_OUTRO,
            "none",
            "winking playfully at the camera beside laughing orange cat",
        ),
    ]
    beats = _materialize_beats(raw_beats, duo)
    ep = ComedyEpisode(
        episode_id=ep_id,
        topic=topic,
        title="《萌宠脱口秀 · 永远转不了人工的智能客服》",
        track=ComedyTrack.TECH_AI,
        duo_preset_id=duo.preset_id,
        duo_name=duo.name,
        bgm_mood="comedy_jazzy",
        beats=beats,
        douyin_copy=ComedyDouyinCopy(
            title="现在的智能客服到底有多“智能”？发8遍转人工差点把我送走😂",
            description="老柴和大橘吐槽全网都经历过的噩梦：在线让打电话，电话让找在线，最后居然靠两个字一秒破防！你平时怎么秒转人工？",
            hashtags=["#搞笑脱口秀", "#智能客服", "#3D动画", "#生活吐槽", "#太真实了"],
            cover_headline="转人工有多难？",
            cover_subheadline="老柴大橘爆笑吐槽",
            comment_bait="你平时发哪几个字能最快召唤出真人客服？评论区分享秘籍！",
        ),
        generated_by="builtin_preset",
    )
    return ComplianceGuard().review_and_sanitize(ep)


def _materialize_beats(
    raw_rows: list[tuple[BeatKind, str, str, list[str], str, ComedySfxTag, str, MotionClipSlot, str, str]],
    duo: HostDuoPreset,
) -> list[ComedyBeat]:
    beats: list[ComedyBeat] = []
    for idx, row in enumerate(raw_rows, start=1):
        kind, spk, line, highlights, card, sfx, sfx_timing, motion, cam_fx, action_en = row
        role = duo.roaster if spk == "roaster" else duo.straight_man
        aud_react = infer_audience_reaction(kind, sfx)
        beats.append(
            ComedyBeat(
                beat_id=f"beat_{idx}",
                seq_no=idx,
                kind=kind,
                speaker_id=role.speaker_id,
                speaker_name=role.display_name,
                tts_voice=role.tts_voice,
                line=line,
                highlight_words=highlights,
                callout_card=card,
                sfx=sfx,
                sfx_timing="start" if sfx_timing == "start" else "end",
                motion_slot=motion,
                camera_fx=cam_fx,  # type: ignore[arg-type]
                audience_reaction=aud_react,
                audience_danmaku=default_danmaku_for_reaction(aud_react)[:2],
                scene_prompt_en=_build_scene_prompt_en(duo, kind, role.speaker_id, action_en),
                audio_duration_ms=estimate_comedy_beat_ms(line, sfx=sfx),
            )
        )
    return beats


def ensure_episode_audience_interactions(episode: ComedyEpisode) -> ComedyEpisode:
    """自动为旧缓存剧本或未填互动字段的节拍补齐台下观众反打类型与弹幕（确保 4/4 Flow 观众镜头必定触发）。"""
    ep = episode.model_copy(deep=True)
    has_any = any(b.audience_reaction != AudienceReactionType.NONE for b in ep.beats)
    if not has_any:
        for b in ep.beats:
            r = infer_audience_reaction(b.kind, b.sfx)
            # 结尾拍优先用起立鼓掌 cheer 收尾更燃
            if b.kind == BeatKind.CALLBACK:
                r = AudienceReactionType.CHEER
            b.audience_reaction = r
            if r != AudienceReactionType.NONE and not b.audience_danmaku:
                b.audience_danmaku = default_danmaku_for_reaction(r)[:2]
    else:
        for b in ep.beats:
            if b.audience_reaction != AudienceReactionType.NONE and not b.audience_danmaku:
                b.audience_danmaku = default_danmaku_for_reaction(b.audience_reaction)[:2]
    return ep


class ComedyWriter:
    """双人一捧一逗脱口秀 AI 编剧（Gemini 3.5 Flash 免费优先 → Qwen 兜底 + 本地缓存 + 安全脱敏）。"""

    def __init__(
        self,
        *,
        llm: BaseK12LLM | None = None,
        scripts_dir: Path | str = DEFAULT_COMEDY_SCRIPTS_DIR,
        compliance_guard: ComplianceGuard | None = None,
        knowledge_base: ComedyKnowledgeBase | None = None,
    ) -> None:
        self._llm = llm
        self.scripts_dir = Path(scripts_dir)
        self.compliance = compliance_guard or ComplianceGuard()
        self.kb = knowledge_base or ComedyKnowledgeBase(DEFAULT_COMEDY_KB_DIR)

    def _get_llm(self) -> BaseK12LLM:
        if self._llm is None:
            self._llm = build_default_llm()
        if self._llm is None:
            raise RuntimeError("未配置可用 LLM（GEMINI_API_KEY / DASHSCOPE_API_KEY）")
        return self._llm

    def _cache_path(self, episode_id: str) -> Path:
        return self.scripts_dir / f"{episode_id}.json"

    def write_episode(
        self,
        topic: str,
        *,
        track: ComedyTrack | str | None = None,
        duo_preset_id: DuoPresetId | str | None = None,
        voice_style: str = "deadpan_host",
        aspect_ratio: str = "9:16",
        comedy_angle: str = "reverse_thinking",
        satire_level: str = "spicy",
        background_material: str = "",
        use_ai: bool = True,
        force_regenerate: bool = False,
    ) -> ComedyEpisode:
        """输入一句话吐槽主题（+可选热点背景素材、反向思维角度与辛辣度），输出辛辣双人一捧一逗剧本并自动过合规门禁。"""
        clean_topic = (topic or "").strip() or "老板画大饼翻译器"
        resolved_track = (
            track
            if isinstance(track, ComedyTrack)
            else (
                ComedyTrack(str(track).strip().lower())
                if track
                else (
                    infer_comedy_track(clean_topic)
                    if infer_comedy_track(clean_topic) != ComedyTrack.DAILY_LIFE
                    else infer_comedy_track(clean_topic + " " + background_material)
                )
            )
        )
        # 已拍板规则：未显式指定皮肤时，职场用方案 A，其他赛道一律用方案 B
        duo = get_host_duo_preset(duo_preset_id) if duo_preset_id else auto_select_duo_for_track(resolved_track)
        angle_key = (comedy_angle or "reverse_thinking").strip().lower()
        spice_key = (satire_level or "spicy").strip().lower()
        ep_id = make_episode_id(clean_topic, resolved_track, duo.preset_id, angle=angle_key, satire_level=spice_key)

        cache_file = self._cache_path(ep_id)
        if not force_regenerate and not background_material.strip() and cache_file.exists():
            try:
                cached = ComedyEpisode.model_validate_json(cache_file.read_text(encoding="utf-8"))
                cached = ensure_episode_audience_interactions(cached)
                cached = apply_voice_style_to_episode(cached, voice_style)
                return self.compliance.review_and_sanitize(cached)
            except Exception:
                pass

        # 离线模式或内置经典选题快速兜底
        if not use_ai:
            ep = self._build_offline_fallback(clean_topic, resolved_track, duo)
            ep.episode_id = ep_id
            ep.aspect_ratio = "16:9" if aspect_ratio == "16:9" else "9:16"
            ep = apply_voice_style_to_episode(ep, voice_style)
            ep = self.compliance.review_and_sanitize(ep)
            self._save_cache(ep)
            return ep

        try:
            ep = self._generate_with_llm(
                clean_topic,
                resolved_track,
                duo,
                ep_id,
                aspect_ratio,
                comedy_angle=angle_key,
                satire_level=spice_key,
                background_material=background_material,
            )
        except Exception:
            ep = self._build_offline_fallback(clean_topic, resolved_track, duo)
            ep.episode_id = ep_id
            ep.aspect_ratio = "16:9" if aspect_ratio == "16:9" else "9:16"

        ep = apply_voice_style_to_episode(ep, voice_style)
        ep = self.compliance.review_and_sanitize(ep)
        self._save_cache(ep)
        return ep

    def _save_cache(self, ep: ComedyEpisode) -> None:
        try:
            self.scripts_dir.mkdir(parents=True, exist_ok=True)
            self._cache_path(ep.episode_id).write_text(
                ep.model_dump_json(indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    def _build_offline_fallback(self, topic: str, track: ComedyTrack, duo: HostDuoPreset) -> ComedyEpisode:
        if track == ComedyTrack.WORKPLACE or duo.preset_id == DuoPresetId.WORKPLACE_HUMAN_DUO:
            ep = build_builtin_workplace_episode(topic)
        else:
            ep = build_builtin_pet_satire_episode(topic)
        # 若用户自定义了不同皮肤，同步角色名和音色
        ep.track = track
        ep.duo_preset_id = duo.preset_id
        ep.duo_name = duo.name
        for b in ep.beats:
            role = duo.roaster if b.speaker_id == "roaster" else duo.straight_man
            b.speaker_name = role.display_name
            b.tts_voice = role.tts_voice
        return ep

    def _generate_with_llm(
        self,
        topic: str,
        track: ComedyTrack,
        duo: HostDuoPreset,
        episode_id: str,
        aspect_ratio: str,
        *,
        comedy_angle: str = "reverse_thinking",
        satire_level: str = "spicy",
        background_material: str = "",
    ) -> ComedyEpisode:
        llm = self._get_llm()
        training_block = self.kb.build_style_training_prompt_block(
            topic,
            track=track,
            duo_preset_id=duo.preset_id.value,
            angle=comedy_angle,
            satire_level=satire_level,
            background_material=background_material,
        )
        sys_prompt = (
            "你是中国顶级成人社会讽刺脱口秀总编剧（兼具呼兰式财经冷幽默、庞博式精准解构、冯巩/赵本山黄金时代小品的辛辣民间智慧、以及《实话实说》式一本正经反讽）。\n"
            "请围绕用户主题，写一段 40~55 秒、共 8 拍的『双人一捧一逗』高密度社会讽刺脱口秀剧本。\n"
            "【铁律（违反任何一条即判定为不合格弱鸡稿件）】：\n"
            "1. 刀刀见血但不踩红线：用【高级正话反说、反用成语、中式人情世故双关、菜市场算大账、商业逻辑降维剥皮】制造辛辣笑点；绝不点名攻击真实企业/个人（统一用『某石油巨头』『某新能源大厂』『某连锁咖啡』等巧妙指代），绝不涉政或骂脏话。\n"
            "2. 彻底告别白开水和温和废话：严禁出现『太离谱了』『真坑』『笑死』『家人们谁懂啊』等无营养水词！每拍都必须有具体反差、荒诞类比或辛辣金句。\n"
            "3. 捧哏绝不当复读机：捧哏(straight_man)绝不能只说『啊？为什么呀？』，而必须一本正经替荒诞现象『强行洗白/辩护/唱赞歌』，把荒诞感推向高潮，让逗哏(roaster)下一句一刀封喉！\n"
            "4. 结尾绝不说教升华：禁止『希望大家理性消费』『互相理解』等鸡汤，第 8 拍必须用【冷面神回扣金句 + 评论区高争议钓鱼提问】收尾！\n"
            "5. 每拍台词 16~38 字，极度口语化、节奏凌厉、适合抖音大字花字与喜剧腔调朗读。\n"
            "6. 必须严格输出单个纯 JSON 对象（不要输出多余解释），格式如下：\n"
            "{\n"
            '  "title": "《脱口秀 · xxx》",\n'
            '  "bgm_mood": "comedy_jazzy|office_quirky|satire_funk",\n'
            '  "douyin_copy": {\n'
            '    "title": "22字以内抖音爆款标题带1个emoji",\n'
            '    "description": "50~80字简介引发共鸣",\n'
            '    "hashtags": ["#脱口秀", "#搞笑动画", "...共5个"],\n'
            '    "cover_headline": "6~9字封面大字",\n'
            '    "cover_subheadline": "8~12字副标题",\n'
            '    "comment_bait": "一句引导评论区互动的问题"\n'
            "  },\n"
            '  "beats": [\n'
            "    {\n"
            '      "kind": "hook|setup|escalation|punchline|callback",\n'
            '      "speaker_id": "roaster|straight_man",\n'
            '      "line": "口语爆梗台词",\n'
            '      "highlight_words": ["1~2个高亮关键词"],\n'
            '      "callout_card": "可选大字梗卡/翻译条，非爆梗拍留空",\n'
            '      "sfx": "none|rimshot|vine_boom|crow|laugh|record_scratch|bleep|ding|whoosh",\n'
            '      "sfx_timing": "start|end",\n'
            '      "motion_slot": "idle_banter|roast_zoom|deadpan_shrug|awkward_freeze|mic_drop_outro",\n'
            '      "camera_fx": "none|zoom_punch|shake|slow_zoom|flash_cut",\n'
            '      "audience_reaction": "none|laugh|shock|confused|cheer",\n'
            '      "audience_danmaku": ["1~2条超真实的台下观众起哄弹幕，如：太真实了！/ 建议严查！"],\n'
            '      "action_en": "short English gesture/expression phrase for the speaking host"\n'
            "    }\n"
            "  ]\n"
            "}"
        )
        user_prompt = (
            f"选题：{topic}\n"
            f"赛道：{track.value}\n"
            f"双人搭档：\n"
            f"- 逗哏 (roaster)：{duo.roaster.display_name}（{duo.roaster.role_label}）\n"
            f"- 捧哏 (straight_man)：{duo.straight_man.display_name}（{duo.straight_man.role_label}）\n\n"
            f"{training_block}\n\n"
            "请输出 8 拍完整 JSON，第 1 拍必须是 3 秒黄金 hook，中间至少 3 个高能 punchline，第 8 拍 callback 抛出评论区互动问题。"
        )
        resp = llm.complete(
            [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": user_prompt},
            ],
            tier=ModelTier.STRONG,
            temperature=0.75,
            max_tokens=2600,
            json_mode=True,
        )
        data = _extract_json_object(resp.content)
        raw_beats = data.get("beats") or []
        if not isinstance(raw_beats, list) or len(raw_beats) < 4:
            raise ValueError("LLM 返回的脱口秀节拍数量不足")

        beats: list[ComedyBeat] = []
        for idx, item in enumerate(raw_beats[:10], start=1):
            spk = "straight_man" if str(item.get("speaker_id") or "") == "straight_man" else "roaster"
            role = duo.roaster if spk == "roaster" else duo.straight_man
            kind = _safe_enum(BeatKind, item.get("kind"), BeatKind.PUNCHLINE if idx % 2 == 1 else BeatKind.SETUP)
            sfx = _safe_enum(ComedySfxTag, item.get("sfx"), ComedySfxTag.NONE)
            motion = _safe_enum(MotionClipSlot, item.get("motion_slot"), MotionClipSlot.IDLE_BANTER)
            cam_fx = str(item.get("camera_fx") or "none")
            if cam_fx not in ("none", "zoom_punch", "shake", "slow_zoom", "flash_cut"):
                cam_fx = "none"
            line = str(item.get("line") or "").strip()
            if not line:
                continue
            action_en = str(item.get("action_en") or "gesturing expressively toward microphone").strip()
            aud_react = _safe_enum(
                AudienceReactionType,
                item.get("audience_reaction"),
                infer_audience_reaction(kind, sfx),
            )
            raw_dm = [str(d).strip() for d in (item.get("audience_danmaku") or []) if str(d).strip()][:3]
            if not raw_dm and aud_react != AudienceReactionType.NONE:
                raw_dm = default_danmaku_for_reaction(aud_react)[:2]
            beats.append(
                ComedyBeat(
                    beat_id=f"beat_{idx}",
                    seq_no=idx,
                    kind=kind,
                    speaker_id=role.speaker_id,
                    speaker_name=role.display_name,
                    tts_voice=role.tts_voice,
                    line=line,
                    highlight_words=[str(w) for w in (item.get("highlight_words") or [])[:3] if str(w).strip()],
                    callout_card=str(item.get("callout_card") or "").strip(),
                    sfx=sfx,
                    sfx_timing="start" if str(item.get("sfx_timing")) == "start" else "end",
                    motion_slot=motion,
                    camera_fx=cam_fx,  # type: ignore[arg-type]
                    audience_reaction=aud_react,
                    audience_danmaku=raw_dm,
                    scene_prompt_en=_build_scene_prompt_en(duo, kind, role.speaker_id, action_en),
                    audio_duration_ms=estimate_comedy_beat_ms(line, sfx=sfx),
                )
            )
        if len(beats) < 4:
            raise ValueError("有效台词节拍不足 4 拍")

        dc = data.get("douyin_copy") or {}
        hashtags = [str(t).strip() for t in (dc.get("hashtags") or []) if str(t).strip()]
        if not hashtags:
            hashtags = ["#脱口秀", "#搞笑动画", "#职场吐槽" if track == ComedyTrack.WORKPLACE else "#生活吐槽", "#太真实了", "#3D动画"]
        hashtags = [t if t.startswith("#") else f"#{t}" for t in hashtags[:6]]

        bgm = str(data.get("bgm_mood") or ("office_quirky" if track == ComedyTrack.WORKPLACE else "comedy_jazzy"))
        if bgm not in ("comedy_jazzy", "office_quirky", "satire_funk", "none"):
            bgm = "comedy_jazzy"

        return ComedyEpisode(
            episode_id=episode_id,
            topic=topic,
            title=str(data.get("title") or f"《脱口秀 · {topic}》"),
            track=track,
            duo_preset_id=duo.preset_id,
            duo_name=duo.name,
            aspect_ratio="16:9" if aspect_ratio == "16:9" else "9:16",
            bgm_mood=bgm,  # type: ignore[arg-type]
            beats=beats,
            douyin_copy=ComedyDouyinCopy(
                title=str(dc.get("title") or f"{topic}有多离谱？看完笑不活了😂"),
                description=str(dc.get("description") or f"{duo.roaster.display_name}和{duo.straight_man.display_name}爆笑吐槽{topic}！"),
                hashtags=hashtags,
                cover_headline=str(dc.get("cover_headline") or topic[:10]),
                cover_subheadline=str(dc.get("cover_subheadline") or "双人爆笑吐槽"),
                comment_bait=str(dc.get("comment_bait") or f"你在生活里也遇到过{topic}吗？评论区聊聊！"),
            ),
            generated_by=f"llm:{resp.model}",
        )


def _extract_json_object(text: str) -> dict[str, Any]:
    raw = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.DOTALL)
    if m:
        raw = m.group(1)
    else:
        start = raw.find("{")
        end = raw.rfind("}")
        if start != -1 and end > start:
            raw = raw[start : end + 1]
    return json.loads(raw)


def _safe_enum(enum_cls: Any, val: Any, default: Any) -> Any:
    try:
        return enum_cls(str(val or "").strip().lower())
    except Exception:
        return default
