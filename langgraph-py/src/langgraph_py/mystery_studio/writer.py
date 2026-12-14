"""`mystery_studio.writer` — 暗黑历史阳谋 & 细思极恐冷知识 40 秒强钩子 AI 编剧。

核心设计：
- 强制 **35~48 秒黄金完播区**（6 幕快节奏，每 5~7 秒一次反转与镜头切换）；
- 第 1 幕 0~3 秒直接抛出反常识暴击结果（严禁“今天给大家讲一个…”等废话开场）；
- 第 6 幕必留“评论区军师破局问题”骗高评论率；
- 每幕输出 100% 纯英文暗黑电影镜头 Prompt（严禁任何汉字与文字元素，直接适配 Google Flow 9:16 竖屏）；
- 优先调用 `k12_tutor.llm.build_default_llm()`（Gemini 免费优先 → 百炼 Qwen 兜底），并提供高质量离线兜底剧本。
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from ..k12_tutor.llm import BaseK12LLM, ModelTier, build_default_llm
from .schemas import (
    DEFAULT_MYSTERY_EPISODES_DIR,
    DirectorStyle,
    HostActionSlot,
    HostPersonaId,
    MysteryCategory,
    MysteryDouyinCopy,
    MysteryEpisode,
    MysteryScene,
    MysterySfxTag,
    MysteryVoicePreset,
    auto_select_host_persona,
    get_director_style_spec,
    make_episode_id,
)
from .topics_bank import VIRAL_MYSTERY_TOPICS

_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]+")


def sanitize_flow_prompt_en(scene_prompt: str, style: DirectorStyle | str) -> str:
    """将单幕视觉描述清洗为 100% 纯英文暗黑电影提示词，严禁中文字导致 Flow 渲染乱码。"""
    spec = get_director_style_spec(style)
    cleaned = _CJK_RE.sub(" ", str(scene_prompt or "")).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if len(cleaned) < 18:
        cleaned = (
            "A shadowed ancient Chinese imperial hall illuminated by flickering amber candles, "
            "a weathered wooden Go board with black and white stones, rising incense smoke, slow ominous camera push-in"
        )
    return (
        f"Visual Style: {spec['visual_prompt_prefix_en']}. "
        f"Scene Action: {cleaned}. "
        "Vertical 9:16 dramatic cinematic composition, smooth subtle motion. "
        "Pure clean film frame ONLY. Strictly NO text, NO Chinese characters, NO calligraphy words, NO subtitles, NO watermark, NO logos."
    )


def _extract_json_object(text: str) -> dict[str, Any]:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    start = raw.find("{")
    end = raw.rfind("}")
    if start >= 0 and end > start:
        return json.loads(raw[start : end + 1])
    return json.loads(raw)


def _safe_enum(enum_cls: type, val: Any, default: Any) -> Any:
    try:
        return enum_cls(str(val or "").strip())
    except Exception:
        return default


def _estimate_scene_ms(narration: str) -> int:
    chars = len(re.sub(r"\s+", "", narration or ""))
    # 悬疑说书人 1.12x 约 4.6 字/秒 + 停顿呼吸感
    return max(3200, min(11000, int(round(chars * 225 + 650))))


def _build_offline_fallback_episode(
    topic: str,
    category: MysteryCategory,
    director_style: DirectorStyle,
    voice_preset: MysteryVoicePreset,
    host_persona: HostPersonaId,
    source_notes: str = "",
) -> MysteryEpisode:
    """离线 0 费用高质量样板剧本（保证断网或测试环境下立即可导出大片）。"""
    ep_id = make_episode_id(topic, category.value)
    spec = get_director_style_spec(director_style)

    if "推恩令" in topic or category == MysteryCategory.YANGMOU:
        raw_scenes = [
            (
                "hook",
                "汉武帝没派一兵一卒，只发了一道三十字的圣旨，手握重兵的诸侯王竟然抢着把自己拆死！",
                ["没派一兵一卒", "抢着把自己拆死"],
                "死局破冰",
                MysterySfxTag.SUB_BOOM,
                "impact_zoom",
                "Close-up of a shadowy ancient Chinese emperor in dark crimson and gold robes holding an unrolled bamboo imperial edict over flickering candle flames, intense dramatic chiaroscuro",
            ),
            (
                "deadlock",
                "当时诸侯国比朝廷还富，强行削藩立刻就会引爆七国之乱，不削藩，大汉江山迟早易主。",
                ["强行削藩", "江山易主"],
                "进退两难",
                MysterySfxTag.HEARTBEAT_PULSE,
                "slow_push_in",
                "Wide dark shot of an ancient wooden war map table covered with crimson silk banners and bronze chess pieces surrounded by looming dark silhouettes of armored generals",
            ),
            (
                "twist",
                "主父偃献出一招顶级阳谋：圣旨不削藩，反而假装发善心，允许诸侯把封地分给所有儿子！",
                ["顶级阳谋", "分给所有儿子"],
                "阳谋落子",
                MysterySfxTag.GO_STONE,
                "ominous_pan_left",
                "Extreme close-up of a sharp hand dropping a black obsidian Go stone heavily onto an antique wooden board, dust and ember sparks floating in cold side light",
            ),
            (
                "twist",
                "诸侯王瞬间掉进死局：如果不分地，亲儿子们先反目成仇；如果照着分，两代之后大国碎成芝麻小县。",
                ["亲儿子们先反目", "碎成芝麻小县"],
                "人性绞杀",
                MysterySfxTag.BLADE_UNSHEATHE,
                "dramatic_pull_back",
                "An antique carved jade seal cracking cleanly into dozens of smaller pieces across a dark slate table as cold moonlight slices across the shadows",
            ),
            (
                "verdict",
                "阴谋最怕曝光，而真正的阳谋，是让你明知道杯里是毒药，还得跪着谢主隆恩自己喝下去。",
                ["阴谋最怕曝光", "明知是毒药还得喝"],
                "降维打击",
                MysterySfxTag.THUNDER_CRACK,
                "slow_push_in",
                "Dark monumental palace throne silhouetted against distant cold lightning outside tall lattice windows, swirling incense smoke in golden rim light",
            ),
            (
                "bait",
                "如果穿越回去，你就是当时手握十万大军的诸侯王，这道推恩令，你到底怎么破？评论区见真章！",
                ["你到底怎么破", "评论区见真章"],
                "军师破局",
                MysterySfxTag.EERIE_CHIME,
                "ominous_pan_right",
                "Low-angle mysterious shot of a lone ancient scholar in dark robes standing beside a glowing red lantern in rolling midnight courtyard mist",
            ),
        ]
        title = f"《暗黑权谋 · {topic[:16]}》"
        copy = MysteryDouyinCopy(
            title="汉武帝30字阳谋有多狠？没死一兵一卒让诸侯自废武功♟️",
            description="阴谋怕曝光，阳谋让你看着毒药也得抢着喝！换你是当时手握重兵的诸侯王，这道《推恩令》你有办法破局吗？评论区交出你的解法👇",
            hashtags=["#历史阳谋", "#汉武帝推恩令", "#历史冷知识", "#细思极恐", "#权谋智慧"],
            cover_headline="30字绝杀阳谋",
            cover_subheadline="明知是坑，为何诸侯抢着跳？",
            pinned_comment="【军师考题】如果你是当时的诸侯王，接到《推恩令》圣旨，除了乖乖分地，你还能怎么反杀？",
        )
    else:
        raw_scenes = [
            (
                "hook",
                f"关于“{topic[:18]}”，你从小听到的版本，其实藏着一个让人后背发凉的真相！",
                ["后背发凉", "真相"],
                "反常识揭秘",
                MysterySfxTag.SUB_BOOM,
                "impact_zoom",
                "Mysterious ancient Chinese archive room illuminated by a single trembling oil lamp, drifting dust particles in deep obsidian darkness",
            ),
            (
                "deadlock",
                "表面上看这只是一条普通的古人规矩，可一旦翻开史料细节，你会发现每一步都算到了人性骨子里。",
                ["翻开史料", "算到人性骨子里"],
                "暗藏玄机",
                MysterySfxTag.SCROLL_BURN,
                "slow_push_in",
                "Macro shot of ancient weathered bamboo scrolls slowly unrolling on dark lacquer wood under warm golden rim light and faint smoke",
            ),
            (
                "twist",
                "第一层真相，是为了把震慑成本压到最低，让所有旁观者不战而屈。",
                ["震慑成本", "不战而屈"],
                "第一层",
                MysterySfxTag.GO_STONE,
                "ominous_pan_left",
                "Silhouette of an ancient watchtower in dense cold silver fog under a pale moon, lonely red lantern swaying slowly in the wind",
            ),
            (
                "twist",
                "第二层更细思极恐：看似留了活路和体面，实则每条路都被规则提前锁死，谁也逃不出去。",
                ["细思极恐", "规则提前锁死"],
                "规则锁死",
                MysterySfxTag.HEARTBEAT_PULSE,
                "dramatic_pull_back",
                "Shadowy corridor of massive dark red palace pillars receding into pitch darkness, flickering amber reflections on wet dark stone floor",
            ),
            (
                "verdict",
                "读懂了古人藏在规矩背后的冰冷算计，你再看今天的职场和人心，瞬间就清醒了。",
                ["冰冷算计", "瞬间清醒"],
                "古今映射",
                MysterySfxTag.THUNDER_CRACK,
                "slow_push_in",
                "Close-up of a bronze ancient mirror reflecting trembling candle firelight against deep midnight shadows, cinematic film grain",
            ),
            (
                "bait",
                "听完这个真相，你还知道哪些表面普通、细想让人头皮发麻的历史冷知识？评论区聊聊！",
                ["头皮发麻", "评论区聊聊"],
                "评论接龙",
                MysterySfxTag.EERIE_CHIME,
                "ominous_pan_right",
                "Atmospheric ancient stone courtyard at midnight with rolling mist and a single warm golden doorway glowing in the distance",
            ),
        ]
        title = f"《细思极恐 · {topic[:16]}》"
        copy = MysteryDouyinCopy(
            title=f"{topic[:24]}🕯️",
            description="表面看只是古人随口定下的规矩，细品背后全是顶级人性算计。你还知道哪些细思极恐的历史真相？评论区补充👇",
            hashtags=["#细思极恐", "#历史冷知识", "#历史真相", "#人性博弈", "#长知识"],
            cover_headline="细思极恐真相",
            cover_subheadline="古人的规矩，远比你想的更狠",
            pinned_comment="你第一次知道这个真相时是什么反应？你还听过哪些更离谱的古代冷知识？",
        )

    scenes: list[MysteryScene] = []
    slot_map = {
        "hook": (True, HostActionSlot.HOOK_INTRO),
        "deadlock": (False, HostActionSlot.CALM_ANALYSIS),
        "twist": (False, HostActionSlot.SHARP_TWIST),
        "verdict": (True, HostActionSlot.SHARP_TWIST),
        "bait": (True, HostActionSlot.OUTRO_BAIT),
    }
    for idx, (phase, narr, hw, stamp, sfx, cam, v_en) in enumerate(raw_scenes, start=1):
        use_host, h_slot = slot_map.get(phase, (False, HostActionSlot.CALM_ANALYSIS))
        scenes.append(
            MysteryScene(
                scene_id=f"s{idx}",
                seq_no=idx,
                phase=phase,
                narration=narr,
                highlight_words=list(hw),
                headline_stamp=stamp,
                sfx=sfx,
                camera_motion=cam,
                use_host_camera=use_host,
                host_slot=h_slot,
                visual_prompt_en=sanitize_flow_prompt_en(v_en, director_style),
                duration_ms=_estimate_scene_ms(narr),
            )
        )

    return MysteryEpisode(
        episode_id=ep_id,
        topic=topic,
        category=category,
        host_persona=host_persona,
        director_style=director_style,
        voice_preset=voice_preset,
        title=title,
        hook_summary=scenes[0].narration if scenes else "",
        bgm_style=spec["bgm_style"],
        scenes=scenes,
        douyin_copy=copy,
        source_notes=source_notes,
    )


class MysteryWriter:
    """暗黑历史阳谋 & 细思极恐 AI 编剧（带本地磁盘缓存，避免重复耗费模型调用）。"""

    def __init__(
        self,
        *,
        episodes_dir: Path | str = DEFAULT_MYSTERY_EPISODES_DIR,
        llm: BaseK12LLM | None = None,
        use_llm: bool = True,
    ) -> None:
        self.episodes_dir = Path(episodes_dir)
        self.episodes_dir.mkdir(parents=True, exist_ok=True)
        self._llm = llm
        self.use_llm = use_llm

    def _resolve_llm(self) -> BaseK12LLM | None:
        if not self.use_llm:
            return None
        if self._llm is None:
            self._llm = build_default_llm(use_env_llm=True)
        return self._llm

    def episode_cache_path(self, episode_id: str) -> Path:
        return self.episodes_dir / f"{episode_id}.json"

    def save_episode(self, ep: MysteryEpisode) -> Path:
        p = self.episode_cache_path(ep.episode_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(ep.model_dump_json(indent=2), encoding="utf-8")
        return p

    def load_episode(self, episode_id: str) -> MysteryEpisode | None:
        p = self.episode_cache_path(episode_id)
        if not p.exists():
            return None
        try:
            return MysteryEpisode.model_validate_json(p.read_text(encoding="utf-8"))
        except Exception:
            return None

    def list_cached_episodes(self, limit: int = 20) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for p in sorted(self.episodes_dir.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:limit]:
            try:
                ep = MysteryEpisode.model_validate_json(p.read_text(encoding="utf-8"))
                rows.append(
                    {
                        "episode_id": ep.episode_id,
                        "title": ep.title,
                        "topic": ep.topic,
                        "category": ep.category.value,
                        "director_style": ep.director_style.value,
                        "voice_preset": ep.voice_preset.value,
                        "scenes_count": len(ep.scenes),
                        "total_duration_sec": ep.total_duration_sec,
                        "created_at": ep.created_at,
                    }
                )
            except Exception:
                continue
        return rows

    def _match_topic_notes(self, topic: str) -> str:
        t = (topic or "").strip()
        for item in VIRAL_MYSTERY_TOPICS:
            if item["topic"] == t or (len(t) >= 4 and t in item["topic"]):
                return str(item.get("fact_notes") or "")
        return ""

    def write(
        self,
        topic: str,
        *,
        category: MysteryCategory | str = MysteryCategory.YANGMOU,
        host_persona: HostPersonaId | str | None = None,
        director_style: DirectorStyle | str = DirectorStyle.DARK_INK_CINEMA,
        voice_preset: MysteryVoicePreset | str = MysteryVoicePreset.DEEP_STORYTELLER,
        source_notes: str = "",
        force_refresh: bool = False,
    ) -> MysteryEpisode:
        clean_topic = (topic or "").strip()
        if not clean_topic:
            raise ValueError("请输入历史阳谋或细思极恐选题")

        cat_enum = _safe_enum(MysteryCategory, category, MysteryCategory.YANGMOU)
        persona_enum = (
            _safe_enum(HostPersonaId, host_persona, auto_select_host_persona(cat_enum))
            if host_persona
            else auto_select_host_persona(cat_enum)
        )
        style_enum = _safe_enum(DirectorStyle, director_style, DirectorStyle.DARK_INK_CINEMA)
        voice_enum = _safe_enum(MysteryVoicePreset, voice_preset, MysteryVoicePreset.DEEP_STORYTELLER)

        ep_id = make_episode_id(clean_topic, cat_enum.value)
        if not force_refresh:
            cached = self.load_episode(ep_id)
            if cached is not None:
                # 同步用户最新选择的主讲人/画风/音色
                cached.host_persona = persona_enum
                cached.director_style = style_enum
                cached.voice_preset = voice_enum
                cached.bgm_style = get_director_style_spec(style_enum)["bgm_style"]
                return cached

        notes = (source_notes or "").strip() or self._match_topic_notes(clean_topic)
        llm = self._resolve_llm()
        if llm is None:
            ep = _build_offline_fallback_episode(clean_topic, cat_enum, style_enum, voice_enum, persona_enum, notes)
            self.save_episode(ep)
            return ep

        style_spec = get_director_style_spec(style_enum)
        sys_prompt = (
            "你是抖音百万粉『暗黑历史阳谋 / 细思极恐冷知识』爆款短视频总编剧。\n"
            "你的目标是写出 **完播率超 45%、评论率超高、收藏转发拉满** 的 **36~46 秒、严格 6 幕** 竖屏暗黑历史电影解说剧本。\n\n"
            "【爆款铁律（违反任何一条即为废稿）】：\n"
            "1. **总字数严格控制在 165~215 个汉字**（共 6 幕，每幕 24~36 字），节奏凌厉如悬疑大片预告片，绝不拖泥带水！\n"
            "2. **第 1 幕（0~3秒 hook）严禁寒暄**：禁止出现『大家好』『今天聊聊』『你知道吗』！必须上来第一句就抛出震撼结果或反常识暴击！\n"
            "3. **第 2 幕（deadlock）抛死局/反常**：交代令人窒息的困境或常规误区，让人心里暗问『换我怎么办？』。\n"
            "4. **第 3、4 幕（twist）层层扒皮**：用极其锐利的大白话拆解阳谋步骤或细思极恐的底层真相，绝不照搬枯燥维基百科！\n"
            "5. **第 5 幕（verdict）降维打击金句**：一针见血点破人性/权谋/规则本质，让人想截图收藏转发。\n"
            "6. **第 6 幕（bait）评论区军师诱饵**：抛一个让人忍不住留言当『赛博诸葛亮』或补充冷知识的短提问。\n"
            "7. **visual_prompt_en 必须 100% 纯英文**（严禁出现任何汉字！），描述极具电影张力的古风暗黑镜头、道具、光影和运镜（例如暗黑朝堂、落子围棋、燃火竹简、冷雾古道、碎裂玉玺、摇曳孤灯），并且绝不含任何文字/字母/招牌。\n"
            "8. 严格尊重史实与逻辑，禁止杜撰虚假朝代或人名；不涉及当代政治敏感。\n"
            "9. 必须只输出一个纯 JSON 对象，格式如下：\n"
            "{\n"
            '  "title": "《暗黑历史 · xxx》",\n'
            '  "douyin_copy": {\n'
            '    "title": "25字以内高悬念抖音标题（带1个合适emoji如♟️🕯️📜）",\n'
            '    "description": "45~80字正文，含钩子与评论引导",\n'
            '    "hashtags": ["#历史阳谋", "#细思极恐", "...共5个精准垂类标签"],\n'
            '    "cover_headline": "6~9字震撼暗金封面大字",\n'
            '    "cover_subheadline": "8~14字副标题制造悬念",\n'
            '    "pinned_comment": "一条适合作者自己置顶的评论区军师破局考题"\n'
            "  },\n"
            '  "scenes": [\n'
            "    {\n"
            '      "phase": "hook|deadlock|twist|verdict|bait",\n'
            '      "narration": "24~36字悬疑口播旁白",\n'
            '      "highlight_words": ["2~3个本幕最炸的连续子串关键词，必须精确出现在narration中"],\n'
            '      "headline_stamp": "4字以内印章关键词",\n'
            '      "sfx": "none|sub_boom|go_stone|blade_unsheathe|heartbeat_pulse|scroll_burn|eerie_chime|thunder_crack",\n'
            '      "camera_motion": "slow_push_in|dramatic_pull_back|ominous_pan_left|ominous_pan_right|impact_zoom",\n'
            '      "visual_prompt_en": "Pure English cinematic dark historical shot description with lighting, subject, and slow camera motion, NO text"\n'
            "    }\n"
            "  ]\n"
            "}"
        )

        notes_block = f"\n【参考史实/真相要点（请提炼升华，不要照抄教科书语气）】：\n{notes}\n" if notes else ""
        user_prompt = (
            f"选题：{clean_topic}\n"
            f"细分垂类：{cat_enum.value}\n"
            f"全局视觉画风基调：{style_spec['label']}\n"
            f"{notes_block}\n"
            "请输出严格 6 幕完整 JSON（hook → deadlock → twist → twist → verdict → bait），保证 40 秒内听完后背发凉、意犹未尽！"
        )

        try:
            resp = llm.complete(
                [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                tier=ModelTier.STRONG,
                temperature=0.72,
                max_tokens=2600,
                json_mode=True,
            )
            data = _extract_json_object(resp.content)
            raw_scenes = data.get("scenes") or []
            if not isinstance(raw_scenes, list) or len(raw_scenes) < 4:
                raise ValueError("LLM 返回的分镜幕数不足")

            scenes: list[MysteryScene] = []
            default_phases = ["hook", "deadlock", "twist", "twist", "verdict", "bait"]
            default_sfx = [
                MysterySfxTag.SUB_BOOM,
                MysterySfxTag.HEARTBEAT_PULSE,
                MysterySfxTag.GO_STONE,
                MysterySfxTag.BLADE_UNSHEATHE,
                MysterySfxTag.THUNDER_CRACK,
                MysterySfxTag.EERIE_CHIME,
            ]
            for idx, item in enumerate(raw_scenes[:7], start=1):
                narr = str(item.get("narration") or "").strip()
                if not narr:
                    continue
                phase = str(item.get("phase") or default_phases[min(idx - 1, len(default_phases) - 1)])
                sfx = _safe_enum(
                    MysterySfxTag,
                    item.get("sfx"),
                    default_sfx[min(idx - 1, len(default_sfx) - 1)],
                )
                cam = str(item.get("camera_motion") or "slow_push_in")
                if cam not in (
                    "slow_push_in",
                    "dramatic_pull_back",
                    "ominous_pan_left",
                    "ominous_pan_right",
                    "impact_zoom",
                ):
                    cam = "slow_push_in"
                hw = [str(w).strip() for w in (item.get("highlight_words") or []) if str(w).strip()][:4]
                v_en = sanitize_flow_prompt_en(str(item.get("visual_prompt_en") or ""), style_enum)
                slot_map = {
                    "hook": (True, HostActionSlot.HOOK_INTRO),
                    "deadlock": (False, HostActionSlot.CALM_ANALYSIS),
                    "twist": (False, HostActionSlot.SHARP_TWIST),
                    "verdict": (True, HostActionSlot.SHARP_TWIST),
                    "bait": (True, HostActionSlot.OUTRO_BAIT),
                }
                use_host, h_slot = slot_map.get(phase, (False, HostActionSlot.CALM_ANALYSIS))
                scenes.append(
                    MysteryScene(
                        scene_id=f"s{idx}",
                        seq_no=idx,
                        phase=phase,
                        narration=narr,
                        highlight_words=hw,
                        headline_stamp=str(item.get("headline_stamp") or "")[:8],
                        sfx=sfx,
                        camera_motion=cam,
                        use_host_camera=use_host,
                        host_slot=h_slot,
                        visual_prompt_en=v_en,
                        duration_ms=_estimate_scene_ms(narr),
                    )
                )

            if len(scenes) < 4:
                raise ValueError("有效分镜数量不足")

            raw_copy = data.get("douyin_copy") or {}
            tags = [str(t).strip() for t in (raw_copy.get("hashtags") or []) if str(t).strip()]
            if not tags:
                tags = ["#历史阳谋", "#细思极恐", "#历史冷知识", "#人性博弈", "#涨知识"]
            copy = MysteryDouyinCopy(
                title=str(raw_copy.get("title") or f"{clean_topic[:24]}♟️").strip(),
                description=str(raw_copy.get("description") or scenes[-1].narration).strip(),
                hashtags=tags[:6],
                cover_headline=str(raw_copy.get("cover_headline") or clean_topic[:9]).strip(),
                cover_subheadline=str(raw_copy.get("cover_subheadline") or "细思极恐的历史真相").strip(),
                pinned_comment=str(raw_copy.get("pinned_comment") or scenes[-1].narration).strip(),
            )
            ep = MysteryEpisode(
                episode_id=ep_id,
                topic=clean_topic,
                category=cat_enum,
                host_persona=persona_enum,
                director_style=style_enum,
                voice_preset=voice_enum,
                title=str(data.get("title") or f"《暗黑历史 · {clean_topic[:14]}》").strip(),
                hook_summary=scenes[0].narration,
                bgm_style=style_spec["bgm_style"],
                scenes=scenes,
                douyin_copy=copy,
                source_notes=notes,
            )
        except Exception:
            ep = _build_offline_fallback_episode(clean_topic, cat_enum, style_enum, voice_enum, persona_enum, notes)

        self.save_episode(ep)
        return ep
