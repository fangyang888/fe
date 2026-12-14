"""`idiom_studio.writer` — 历史名人成语由来 55~70 秒全年龄短视频 AI 编剧。

核心设计：
- 严格采用 **6 阶段黄金名人成语结构**（`hook` → `setting` → `climax` × 2 → `turning` → `decode` → `card_outro`，共 6~7 幕 ≈ 50~70 秒）；
- 第 1 幕 0~4 秒用“知名历史人物 + 反常识动作/名场面”直接抓人，严禁寒暄废话；
- 第 5 幕（`decode`）专门设计四字成语书法砸屏与逐字白话拆解（`literal_breakdown`）；
- 第 6 幕（`card_outro`）输出「名人成语档案卡」与评论区点单钩子，兼顾年轻人刷爽点与家长/学生收藏；
- 每幕生成 100% 纯英文国风电影 Prompt（严禁汉字与文字元素，直接适配 Google Flow 9:16 竖屏）；
- 优先调用 `k12_tutor.llm.build_default_llm()`（Gemini 免费优先 → 百炼 Qwen 兜底），并内置多套高质量离线样板剧本。
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any

from ..k12_tutor.llm import BaseK12LLM, ModelTier, build_default_llm
from .schemas import (
    DEFAULT_IDIOM_EPISODES_DIR,
    IdiomArchiveCard,
    IdiomCategory,
    IdiomDirectorStyle,
    IdiomDouyinCopy,
    IdiomEpisode,
    IdiomHostActionSlot,
    IdiomHostPersonaId,
    IdiomScene,
    IdiomSfxTag,
    IdiomVoicePreset,
    IdiomWordNote,
    auto_select_idiom_host_persona,
    get_idiom_director_style_spec,
    make_idiom_episode_id,
)
from .topics_bank import find_idiom_topic_meta

_CJK_RE = re.compile(r"[\u4e00-\u9fff\u3000-\u303f\uff00-\uffef]+")


def sanitize_idiom_flow_prompt_en(scene_prompt: str, style: IdiomDirectorStyle | str) -> str:
    """将单幕视觉描述清洗为 100% 纯英文国风电影提示词，严禁中文字导致 Flow 渲染乱码。"""
    spec = get_idiom_director_style_spec(style)
    cleaned = _CJK_RE.sub(" ", str(scene_prompt or "")).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if len(cleaned) < 18:
        cleaned = (
            "An atmospheric ancient Chinese classical hall bathed in warm golden sunbeams, "
            "a silk scroll and bronze seal on a carved wooden table, drifting ink-mist outside the pavilion, slow graceful cinematic push-in"
        )
    return (
        f"Visual Style: {spec['visual_prompt_prefix_en']}. "
        f"Scene Action: {cleaned}. "
        "Vertical 9:16 epic Chinese historical film composition, rich authentic lighting and smooth natural motion. "
        "Pure clean film frame ONLY. Strictly NO text, NO Chinese characters, NO calligraphy letters, NO subtitles, NO watermark, NO logos."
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
    # 国风说书人 1.08~1.12x 约 4.4 字/秒 + 停顿呼吸感
    return max(3600, min(13000, int(round(chars * 235 + 750))))


def _infer_idiom_and_celebrity(topic: str, meta: dict[str, Any] | None) -> tuple[str, str, str]:
    if meta:
        return str(meta["idiom"]), str(meta["celebrity"]), str(meta["dynasty"])
    clean = (topic or "").strip()
    # 尝试解析 "项羽·破釜沉舟" / "项羽 破釜沉舟" 等输入
    m = re.match(r"^([\u4e00-\u9fff]{2,5})[·•\s\-—:：]+([\u4e00-\u9fff]{4,6})", clean)
    if m:
        return m.group(2), m.group(1), "中国古代"
    m4 = re.search(r"[\u4e00-\u9fff]{4}", clean)
    idiom = m4.group(0) if m4 else clean[:6] or "经典成语"
    return idiom, "历史名家", "中国古代"


def _build_offline_fallback_episode(
    topic: str,
    category: IdiomCategory,
    director_style: IdiomDirectorStyle,
    voice_preset: IdiomVoicePreset,
    host_persona: IdiomHostPersonaId,
    source_notes: str = "",
) -> IdiomEpisode:
    """离线 0 费用高质量样板剧本（涵盖燃战《破釜沉舟》、奇谋《望梅止渴》、文豪《东床快婿》及通用高质量模板）。"""
    ep_id = make_idiom_episode_id(topic, category.value)
    spec = get_idiom_director_style_spec(director_style)
    meta = find_idiom_topic_meta(topic)
    idiom, celebrity, dynasty = _infer_idiom_and_celebrity(topic, meta)

    if "破釜沉舟" in topic or (meta and meta.get("id") == "po_fu_chen_zhou"):
        card = IdiomArchiveCard(
            idiom="破釜沉舟",
            pinyin="pò fǔ chén zhōu",
            celebrity="项羽",
            dynasty="秦末楚汉",
            source="《史记·项羽本纪》",
            original_meaning="砸碎饭锅、凿沉渡船，断绝退路以示必死决战。",
            modern_meaning="比喻下定最大决心，不留后路、拼尽全力一搏。",
            literal_breakdown=[
                IdiomWordNote(term="破釜", meaning="砸烂做饭的铁锅"),
                IdiomWordNote(term="沉舟", meaning="凿沉渡河的木船"),
            ],
        )
        raw_scenes = [
            (
                "hook",
                "刚渡过河去打硬仗，主帅却下令把自己的船全凿沉、饭锅全砸烂——干出这件疯狂事的，正是25岁的项羽！",
                ["船全凿沉", "25岁的项羽"],
                "楚汉 · 项羽",
                IdiomSfxTag.WAR_DRUM,
                "impact_zoom",
                True,
                IdiomHostActionSlot.HOOK_OPEN,
                "Heroic young ancient Chinese general in black and crimson bronze armor standing beside a stormy wide river at dusk, raising a heavy iron battle axe above wooden transport boats, dramatic firelight embers",
            ),
            (
                "setting",
                "公元前207年巨鹿之战，秦军主力把巨鹿城围得水泄不通，城外十几路诸侯援军全吓破了胆，躲在营里不敢动弹。",
                ["巨鹿之战", "吓破了胆"],
                "秦军围城",
                IdiomSfxTag.SCROLL_UNROLL,
                "slow_push_in",
                False,
                IdiomHostActionSlot.STORY_TELL,
                "Sweeping aerial cinematic view of an ancient walled Chinese fortress surrounded by dense black-bannered Qin imperial legions under dark storm clouds, distant cautious allied campfires along the hills",
            ),
            (
                "climax",
                "项羽率楚军跨过漳水，一眼看穿士兵还在偷偷回头找退路，直接下达死命令：砸碎所有炊锅，凿沉所有渡船，烧掉营房，每人只带三天干粮！",
                ["砸碎所有炊锅", "只带三天干粮"],
                "砸锅沉船",
                IdiomSfxTag.BLADE_RING,
                "impact_zoom",
                False,
                IdiomHostActionSlot.CLIMAX_ACCENT,
                "Intense close-up sequence of armored ancient soldiers smashing cast-iron cooking cauldrons on river stones, wooden riverboats sinking into turbulent dusk water, glowing campfires rising behind billowing red banners",
            ),
            (
                "climax",
                "项羽拔剑指着秦军大营，意思再明白不过：这一仗，赢了去吃秦军的饭，输了谁也别想活着回家！",
                ["赢了去吃秦军的饭", "别想活着回家"],
                "绝境明志",
                IdiomSfxTag.HORSE_GALLOP,
                "pan_left",
                False,
                IdiomHostActionSlot.CLIMAX_ACCENT,
                "Low-angle heroic close-up of young ancient Chinese commander drawing a gleaming bronze sword reflecting leaping firelight, fierce unwavering eyes looking forward toward enemy camp silhouettes",
            ),
            (
                "turning",
                "断了退路的楚军瞬间以一当十，九战九捷硬生生打垮秦军主力！战后观战诸侯吓得跪着进帐拜服，项羽一战封神！",
                ["以一当十", "九战九捷", "一战封神"],
                "一战封神",
                IdiomSfxTag.WAR_DRUM,
                "dramatic_pull_back",
                False,
                IdiomHostActionSlot.CLIMAX_ACCENT,
                "Epic cinematic wide battle charge of crimson-cloaked warriors surging through golden dust and swirling battle mist toward dark enemy formations as dramatic sunlight breaks through storm clouds",
            ),
            (
                "decode",
                "釜是做饭的锅，舟是渡河的船。后来人们就把这种不留退路、拼死一搏的决心，叫做“破釜沉舟”！",
                ["破釜沉舟", "不留退路"],
                "成语拆解",
                IdiomSfxTag.BRUSH_GONG,
                "slow_push_in",
                True,
                IdiomHostActionSlot.CLIMAX_ACCENT,
                "Majestic sunlit ancient Chinese mountain river vista fading into golden parchment atmosphere with floating sparks and calm noble horizon",
            ),
            (
                "card_outro",
                "人生遇到硬仗时，有时断掉退路，才是最快的出路。下期想听哪位历史名人的成语故事？评论区点单，记得收藏！",
                ["断掉退路", "评论区点单"],
                "成语档案",
                IdiomSfxTag.GUZHENG_SWEEP,
                "pan_right",
                True,
                IdiomHostActionSlot.OUTRO_INVITE,
                "Warm sunlit classical Chinese scholar study table with antique bamboo slips, bronze seal and rising delicate incense smoke in serene golden light",
            ),
        ]
        title = "《名人成语 · 项羽破釜沉舟》"
        copy = IdiomDouyinCopy(
            title="25岁刚过河就砸锅沉船！项羽一战砸出史上最燃成语⚔️",
            description="公元前207年巨鹿之战，25岁的项羽砸碎炊锅、凿沉渡船、只带三日粮，九战九捷一战封神！结尾附《破釜沉舟》成语档案卡，建议收藏。你还想听哪位名人的成语由来？评论区点单👇",
            hashtags=["#成语故事", "#破釜沉舟", "#项羽", "#历史名人", "#涨知识"],
            cover_headline="破釜沉舟",
            cover_subheadline="25岁项羽凭啥一战封神？",
            pinned_comment="【下期点单】除了项羽的破釜沉舟，你还想看哪位历史名人的成语由来？（如曹操望梅止渴、王羲之东床快婿、韩信背水一战）评论区呼声最高先安排！",
        )
    elif "望梅止渴" in topic or (meta and meta.get("id") == "wang_mei_zhi_ke"):
        card = IdiomArchiveCard(
            idiom="望梅止渴",
            pinyin="wàng méi zhǐ kě",
            celebrity="曹操",
            dynasty="东汉末年三国",
            source="《世说新语·假谲》",
            original_meaning="曹操虚指前方有酸梅林，士兵听后口中生津得以解渴前行。",
            modern_meaning="原指机智心理激励，今常比喻用空想安慰自己。",
            literal_breakdown=[
                IdiomWordNote(term="望梅", meaning="遥望想象酸甜梅林"),
                IdiomWordNote(term="止渴", meaning="口中生津暂解干渴"),
            ],
        )
        raw_scenes = [
            (
                "hook",
                "烈日下几万大军快渴死在荒野，曹操手里一滴水没有，竟然只靠一句话就救活了全军！",
                ["一滴水没有", "一句话就救活"],
                "三国 · 曹操",
                IdiomSfxTag.GAVEL_CLAP,
                "impact_zoom",
                True,
                IdiomHostActionSlot.HOOK_OPEN,
                "Charismatic ancient Chinese warlord on horseback beneath a blazing summer sun overlooking parched dusty rolling hills, dramatic golden heat haze",
            ),
            (
                "setting",
                "东汉末年，曹操率军长途行军迷了路，附近一滴水都找不到，士兵们嘴唇干裂，走得东倒西歪眼看就要散架。",
                ["一滴水都找不到", "眼看就要散架"],
                "行军断水",
                IdiomSfxTag.SCROLL_UNROLL,
                "slow_push_in",
                False,
                IdiomHostActionSlot.STORY_TELL,
                "Exhausted ancient Chinese infantry soldiers trudging across a sun-baked dry mountain trail, shimmering heat waves, dry dust rising from marching sandals",
            ),
            (
                "climax",
                "要是换别人，可能只能喊加油打气；可顶级心理大师曹操眼珠一转，策马冲上山坡，举起马鞭往前面一指！",
                ["顶级心理大师", "举起马鞭一指"],
                "妙计上心头",
                IdiomSfxTag.HORSE_GALLOP,
                "pan_left",
                False,
                IdiomHostActionSlot.CLIMAX_ACCENT,
                "Ancient Chinese commander galloping up a sunlit ridge in flowing dark silk cloak, raising a wooden riding crop boldly toward distant green hills",
            ),
            (
                "climax",
                "他高声大喊：前面不远有大片梅子林，结满了又大又酸的青梅，大家加把劲，吃上就能立刻解渴！",
                ["大片梅子林", "又大又酸的青梅"],
                "虚指梅林",
                IdiomSfxTag.GAVEL_CLAP,
                "impact_zoom",
                False,
                IdiomHostActionSlot.CLIMAX_ACCENT,
                "Lush poetic daydream transition showing dew-covered bright green plums hanging heavily on sunlit branches in a cool breezy mountain orchard",
            ),
            (
                "turning",
                "士兵们一听到又酸又甜的梅子，条件反射满嘴生出口水，顿时有了力气拼命赶路，居然真撑到了真正的水源地！",
                ["满嘴生出口水", "撑到了水源地"],
                "绝处逢生",
                IdiomSfxTag.WAR_DRUM,
                "dramatic_pull_back",
                False,
                IdiomHostActionSlot.CLIMAX_ACCENT,
                "Revitalized ancient marching army cresting a hill at golden afternoon and discovering a sparkling clear mountain river winding through green valley",
            ),
            (
                "decode",
                "这就是《世说新语》里的“望梅止渴”：本来是曹操的心理奇谋，如今也常用来形容靠想象或画饼聊以自慰。",
                ["望梅止渴", "心理奇谋"],
                "成语拆解",
                IdiomSfxTag.BRUSH_GONG,
                "slow_push_in",
                True,
                IdiomHostActionSlot.CLIMAX_ACCENT,
                "Peaceful sunlit Chinese watercolor-inspired plum blossom branch swaying gently against warm cream sky",
            ),
            (
                "card_outro",
                "看来职场“画大饼”的祖师爷，还得看曹老板！下期想看哪位历史名人的成语？评论区告诉我，记得点收藏！",
                ["画大饼的祖师爷", "评论区告诉我"],
                "成语档案",
                IdiomSfxTag.GUZHENG_SWEEP,
                "pan_right",
                True,
                IdiomHostActionSlot.OUTRO_INVITE,
                "Serene classical Chinese wooden desk with antique book scroll, celadon teacup and warm golden afternoon rays",
            ),
        ]
        title = "《名人成语 · 曹操望梅止渴》"
        copy = IdiomDouyinCopy(
            title="大军快渴死了，曹操一滴水没找却靠一句话救活全军🪶",
            description="《世说新语》经典名场面：曹操如何用“条件反射”演出古代最顶级心理激励？结尾附《望梅止渴》成语档案卡，老少皆宜建议收藏！你还想看哪位名人的成语故事？评论区点单👇",
            hashtags=["#成语故事", "#望梅止渴", "#曹操", "#三国历史", "#涨知识"],
            cover_headline="望梅止渴",
            cover_subheadline="曹操一张嘴怎么救活全军？",
            pinned_comment="你觉得曹操这招“望梅止渴”是顶级领导力，还是史上最早的画大饼？评论区聊聊，顺便点单下期成语！",
        )
    else:
        meta_breakdown = [
            IdiomWordNote(term=str(b["term"]), meaning=str(b["meaning"]))
            for b in ((meta or {}).get("literal_breakdown") or [])
            if b.get("term") and b.get("meaning")
        ]
        if not meta_breakdown:
            if len(idiom) == 4:
                meta_breakdown = [
                    IdiomWordNote(term=idiom[:2], meaning="历史典故核心动作"),
                    IdiomWordNote(term=idiom[2:], meaning="典故引申出的结果与含义"),
                ]
            else:
                meta_breakdown = [IdiomWordNote(term=idiom, meaning="源自历史名人真实典故")]
        card = IdiomArchiveCard(
            idiom=idiom,
            pinyin=str((meta or {}).get("pinyin") or ""),
            celebrity=celebrity,
            dynasty=dynasty,
            source=str((meta or {}).get("source") or "经典历史典籍"),
            original_meaning=str((meta or {}).get("original_meaning") or f"{celebrity}在{dynasty}留下的著名历史典故。"),
            modern_meaning=str((meta or {}).get("modern_meaning") or f"后世常用“{idiom}”来表达这一鲜明寓意。"),
            literal_breakdown=meta_breakdown,
        )
        hook_line = str(
            (meta or {}).get("hook_preview")
            or f"提起{celebrity}，你可能听过无数故事，但成语“{idiom}”背后藏着他最精彩的一次名场面！"
        )
        raw_scenes = [
            (
                "hook",
                hook_line,
                [celebrity, idiom] if idiom in hook_line else [celebrity],
                f"{dynasty} · {celebrity}",
                IdiomSfxTag.WAR_DRUM if category == IdiomCategory.BATTLE_GLORY else IdiomSfxTag.GAVEL_CLAP,
                "impact_zoom",
                True,
                IdiomHostActionSlot.HOOK_OPEN,
                "Dramatic cinematic portrait silhouette of a renowned ancient Chinese historical figure standing in warm golden rim light inside a grand classical hall",
            ),
            (
                "setting",
                f"故事发生在{dynasty}，当时局势紧绷、众人束手无策，所有人的目光都落在了{celebrity}身上。",
                [dynasty, celebrity],
                "历史现场",
                IdiomSfxTag.SCROLL_UNROLL,
                "slow_push_in",
                False,
                IdiomHostActionSlot.STORY_TELL,
                "Sweeping historical wide shot of ancient Chinese architecture, misty mountain ridges and bustling traditional courtyards bathed in golden cinematic light",
            ),
            (
                "climax",
                f"面对眼前的考验，{celebrity}没有按常理出牌，而是当场做出了一个让周围人全都意想不到的举动！",
                ["没有按常理出牌", "意想不到的举动"],
                "高光时刻",
                IdiomSfxTag.GAVEL_CLAP,
                "pan_left",
                False,
                IdiomHostActionSlot.CLIMAX_ACCENT,
                "Expressive cinematic medium shot of a poised ancient Chinese historical figure making a decisive gesture beside wooden pillars and fluttering silk curtains",
            ),
            (
                "turning",
                f"正是这一瞬间的胆识与智慧，不仅彻底扭转了眼前的局面，还让{celebrity}的这个名场面被史书整整传颂了上千年！",
                ["胆识与智慧", "传颂了上千年"],
                "千古传颂",
                IdiomSfxTag.BLADE_RING if category == IdiomCategory.BATTLE_GLORY else IdiomSfxTag.GUZHENG_SWEEP,
                "dramatic_pull_back",
                False,
                IdiomHostActionSlot.CLIMAX_ACCENT,
                "Majestic sunrise light breaking across ancient Chinese temple roofs and rolling clouds, warm golden rays symbolizing triumph and legacy",
            ),
            (
                "decode",
                f"这就是出自{card.source}的“{idiom}”：{card.original_meaning}如今则用来{card.modern_meaning}",
                [idiom, card.source],
                "成语拆解",
                IdiomSfxTag.BRUSH_GONG,
                "slow_push_in",
                True,
                IdiomHostActionSlot.CLIMAX_ACCENT,
                "Luminous ancient Chinese landscape scroll atmosphere with gentle drifting golden dust and misty emerald hills",
            ),
            (
                "card_outro",
                f"读懂一个成语，就读懂了一段滚烫的历史。下期还想听哪位历史名人的成语由来？评论区点单，记得收藏转发！",
                ["读懂一段历史", "评论区点单"],
                "成语档案",
                IdiomSfxTag.GUZHENG_SWEEP,
                "pan_right",
                True,
                IdiomHostActionSlot.OUTRO_INVITE,
                "Serene classical Chinese scholar desk with antique scrolls, bronze seal and soft warm morning sunlight",
            ),
        ]
        title = f"《名人成语 · {celebrity}{idiom}》"
        copy = IdiomDouyinCopy(
            title=f"{celebrity}的「{idiom}」怎么来的？60秒看懂千古名场面📜",
            description=f"原来“{idiom}”背后藏着{dynasty}{celebrity}这么精彩的历史故事！结尾附权威成语档案卡，建议收藏。下期想听哪位名人的成语？评论区点单👇",
            hashtags=["#成语故事", f"#{idiom}", f"#{celebrity}", "#历史名人", "#传统文化"],
            cover_headline=idiom[:9],
            cover_subheadline=f"{celebrity}如何留下这千古四字？",
            pinned_comment=f"听完{celebrity}的「{idiom}」，你下期最想看哪位历史名人的成语由来？评论区点单，点赞最高的先做！",
        )

    scenes: list[IdiomScene] = []
    for idx, (phase, narr, hw, tag, sfx, cam, use_host, h_slot, v_en) in enumerate(raw_scenes, start=1):
        scenes.append(
            IdiomScene(
                scene_id=f"s{idx}",
                seq_no=idx,
                phase=phase,
                narration=narr,
                highlight_words=list(hw),
                scene_tag=tag,
                sfx=sfx,
                camera_motion=cam,
                use_host_camera=use_host,
                host_slot=h_slot,
                visual_prompt_en=sanitize_idiom_flow_prompt_en(v_en, director_style),
                duration_ms=_estimate_scene_ms(narr),
            )
        )

    return IdiomEpisode(
        episode_id=ep_id,
        idiom=card.idiom,
        celebrity=card.celebrity,
        dynasty=card.dynasty,
        topic=topic,
        category=category,
        host_persona=host_persona,
        director_style=director_style,
        voice_preset=voice_preset,
        title=title,
        hook_summary=scenes[0].narration if scenes else "",
        bgm_style=spec["bgm_style"],
        idiom_card=card,
        scenes=scenes,
        douyin_copy=copy,
        source_notes=source_notes,
    )


class IdiomWriter:
    """历史名人成语由来 AI 编剧（带本地 JSON 磁盘缓存，避免重复耗费模型调用）。"""

    def __init__(
        self,
        *,
        episodes_dir: Path | str = DEFAULT_IDIOM_EPISODES_DIR,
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

    def save_episode(self, ep: IdiomEpisode) -> Path:
        p = self.episode_cache_path(ep.episode_id)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(ep.model_dump_json(indent=2), encoding="utf-8")
        return p

    def load_episode(self, episode_id: str) -> IdiomEpisode | None:
        p = self.episode_cache_path(episode_id)
        if not p.exists():
            return None
        try:
            return IdiomEpisode.model_validate_json(p.read_text(encoding="utf-8"))
        except Exception:
            return None

    def list_cached_episodes(self, limit: int = 24) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for p in sorted(self.episodes_dir.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:limit]:
            try:
                ep = IdiomEpisode.model_validate_json(p.read_text(encoding="utf-8"))
                rows.append(
                    {
                        "episode_id": ep.episode_id,
                        "title": ep.title,
                        "idiom": ep.idiom,
                        "celebrity": ep.celebrity,
                        "dynasty": ep.dynasty,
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

    def write(
        self,
        topic: str,
        *,
        category: IdiomCategory | str = IdiomCategory.BATTLE_GLORY,
        host_persona: IdiomHostPersonaId | str | None = None,
        director_style: IdiomDirectorStyle | str = IdiomDirectorStyle.EPIC_CRIMSON_GOLD,
        voice_preset: IdiomVoicePreset | str = IdiomVoicePreset.WARM_HISTORIAN,
        source_notes: str = "",
        force_refresh: bool = False,
    ) -> IdiomEpisode:
        clean_topic = (topic or "").strip()
        if not clean_topic:
            raise ValueError("请输入历史名人或成语选题（例如：项羽·破釜沉舟）")

        meta = find_idiom_topic_meta(clean_topic)
        default_cat = _safe_enum(
            IdiomCategory,
            (meta or {}).get("category"),
            IdiomCategory.BATTLE_GLORY,
        )
        cat_enum = _safe_enum(IdiomCategory, category, default_cat)
        persona_enum = (
            _safe_enum(IdiomHostPersonaId, host_persona, auto_select_idiom_host_persona(cat_enum))
            if host_persona
            else auto_select_idiom_host_persona(cat_enum)
        )
        style_enum = _safe_enum(IdiomDirectorStyle, director_style, IdiomDirectorStyle.EPIC_CRIMSON_GOLD)
        voice_enum = _safe_enum(IdiomVoicePreset, voice_preset, IdiomVoicePreset.WARM_HISTORIAN)

        ep_id = make_idiom_episode_id(clean_topic, cat_enum.value)
        if not force_refresh:
            cached = self.load_episode(ep_id)
            if cached is not None:
                cached.host_persona = persona_enum
                cached.director_style = style_enum
                cached.voice_preset = voice_enum
                cached.bgm_style = get_idiom_director_style_spec(style_enum)["bgm_style"]
                return cached

        notes = (source_notes or "").strip() or str((meta or {}).get("fact_notes") or "")
        llm = self._resolve_llm()
        if llm is None:
            ep = _build_offline_fallback_episode(clean_topic, cat_enum, style_enum, voice_enum, persona_enum, notes)
            self.save_episode(ep)
            return ep

        style_spec = get_idiom_director_style_spec(style_enum)
        sys_prompt = (
            "你是抖音/视频号百万粉『历史名人成语由来』国风爆款短视频总编剧。\n"
            "你的目标是写出 **全年龄段通吃（年轻人觉得燃/有趣、家长学生愿意收藏）、50~70 秒、严格 6~7 幕** 的竖屏国风电影级成语解说剧本。\n\n"
            "【爆款铁律】：\n"
            "1. **总字数控制在 220~290 个汉字**（共 6~7 幕，每幕 28~46 字），画面感拉满、口语好听不枯燥！\n"
            "2. **第 1 幕（0~4秒 hook）严禁寒暄**：禁止『大家好』『今天我来讲』！必须第一句就抛出『历史名人 + 反常识动作/名场面冲突』！\n"
            "3. **结构严格按 6 阶段推进**：`hook`（名人反常识开场）→ `setting`（朝代+局势困境）→ `climax`（1~2 幕电影级动作/台词高潮）→ `turning`（震撼结局/历史分量）→ `decode`（成语字面原意与引申意点破）→ `card_outro`（现代金句 + 评论区点单下期名人）。\n"
            "4. **严守权威史实**：必须写出准确朝代、人物与典籍出处（如《史记》《三国志》《世说新语》《左传》），严禁编造野史或错配朝代！\n"
            "5. **visual_prompt_en 必须 100% 纯英文**（严禁出现任何汉字！），描述极具国风电影美感的镜头、历史服饰、道具、光影和运镜，并且严禁画面出现任何文字/招牌/书法字。\n"
            "6. 必须只输出一个纯 JSON 对象，格式如下：\n"
            "{\n"
            '  "title": "《名人成语 · 项羽破釜沉舟》",\n'
            '  "idiom_card": {\n'
            '    "idiom": "四字成语",\n'
            '    "pinyin": "带声调拼音",\n'
            '    "celebrity": "历史名人",\n'
            '    "dynasty": "朝代",\n'
            '    "source": "《权威出处》",\n'
            '    "original_meaning": "24字以内历史原意",\n'
            '    "modern_meaning": "28字以内今义或易错提醒",\n'
            '    "literal_breakdown": [{"term": "前两字", "meaning": "白话释义"}, {"term": "后两字", "meaning": "白话释义"}]\n'
            "  },\n"
            '  "douyin_copy": {\n'
            '    "title": "28字以内高点击标题（含名人与成语+1个emoji）",\n'
            '    "description": "50~90字正文，含收藏引导与点单提问",\n'
            '    "hashtags": ["#成语故事", "#具体成语", "#历史名人", "#传统文化", "#涨知识"],\n'
            '    "cover_headline": "4~8字海报大字（优先成语本体）",\n'
            '    "cover_subheadline": "8~14字反常识副标题",\n'
            '    "pinned_comment": "适合置顶的评论区互动/下期点单问题"\n'
            "  },\n"
            '  "scenes": [\n'
            "    {\n"
            '      "phase": "hook|setting|climax|turning|decode|card_outro",\n'
            '      "narration": "28~46字生动口播旁白",\n'
            '      "highlight_words": ["2~3个本幕最炸的连续子串关键词，必须精确出现在narration中"],\n'
            '      "scene_tag": "6字以内极简场景印章",\n'
            '      "sfx": "none|war_drum|gavel_clap|blade_ring|scroll_unroll|brush_gong|guzheng_sweep|horse_gallop",\n'
            '      "camera_motion": "slow_push_in|dramatic_pull_back|pan_left|pan_right|impact_zoom",\n'
            '      "visual_prompt_en": "Pure English cinematic Chinese historical scene description with lighting, subject and camera motion, NO text"\n'
            "    }\n"
            "  ]\n"
            "}"
        )

        notes_block = f"\n【权威史实要点（务必遵循，并用生动电影口吻改写）】：\n{notes}\n" if notes else ""
        user_prompt = (
            f"选题：{clean_topic}\n"
            f"细分垂类：{cat_enum.value}\n"
            f"视觉画风基调：{style_spec['label']}\n"
            f"{notes_block}\n"
            "请输出 6~7 幕完整 JSON（hook → setting → climax → climax → turning → decode → card_outro），确保全年龄观众 60 秒一口气看完还想收藏！"
        )

        try:
            resp = llm.complete(
                [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                tier=ModelTier.STRONG,
                temperature=0.7,
                max_tokens=3000,
                json_mode=True,
            )
            data = _extract_json_object(resp.content)
            raw_scenes = data.get("scenes") or []
            if not isinstance(raw_scenes, list) or len(raw_scenes) < 5:
                raise ValueError("LLM 返回的分镜幕数不足")

            fallback_idiom, fallback_celeb, fallback_dyn = _infer_idiom_and_celebrity(clean_topic, meta)
            raw_card = data.get("idiom_card") or {}
            raw_bd = raw_card.get("literal_breakdown") or []
            bd_list: list[IdiomWordNote] = []
            for item in raw_bd[:4]:
                if isinstance(item, dict) and item.get("term") and item.get("meaning"):
                    bd_list.append(
                        IdiomWordNote(term=str(item["term"]).strip()[:8], meaning=str(item["meaning"]).strip()[:18])
                    )
            if not bd_list:
                meta_bd = (meta or {}).get("literal_breakdown") or []
                bd_list = [IdiomWordNote(term=b["term"], meaning=b["meaning"]) for b in meta_bd[:4]]
            idiom_name = str(raw_card.get("idiom") or fallback_idiom).strip()
            if not bd_list and len(idiom_name) >= 4:
                bd_list = [
                    IdiomWordNote(term=idiom_name[:2], meaning="典故关键动作"),
                    IdiomWordNote(term=idiom_name[2:4], meaning="典故核心意象"),
                ]

            card = IdiomArchiveCard(
                idiom=idiom_name,
                pinyin=str(raw_card.get("pinyin") or (meta or {}).get("pinyin") or "").strip(),
                celebrity=str(raw_card.get("celebrity") or fallback_celeb).strip(),
                dynasty=str(raw_card.get("dynasty") or fallback_dyn).strip(),
                source=str(raw_card.get("source") or (meta or {}).get("source") or "经典历史典籍").strip(),
                original_meaning=str(
                    raw_card.get("original_meaning")
                    or (meta or {}).get("original_meaning")
                    or f"源自{fallback_celeb}的著名历史典故。"
                ).strip(),
                modern_meaning=str(
                    raw_card.get("modern_meaning")
                    or (meta or {}).get("modern_meaning")
                    or f"现常用来比喻“{idiom_name}”所代表的精神与情境。"
                ).strip(),
                literal_breakdown=bd_list,
            )

            default_phases = ["hook", "setting", "climax", "climax", "turning", "decode", "card_outro"]
            default_sfx = [
                IdiomSfxTag.WAR_DRUM,
                IdiomSfxTag.SCROLL_UNROLL,
                IdiomSfxTag.GAVEL_CLAP,
                IdiomSfxTag.BLADE_RING,
                IdiomSfxTag.WAR_DRUM,
                IdiomSfxTag.BRUSH_GONG,
                IdiomSfxTag.GUZHENG_SWEEP,
            ]
            slot_map = {
                "hook": (True, IdiomHostActionSlot.HOOK_OPEN),
                "setting": (False, IdiomHostActionSlot.STORY_TELL),
                "climax": (False, IdiomHostActionSlot.CLIMAX_ACCENT),
                "turning": (False, IdiomHostActionSlot.CLIMAX_ACCENT),
                "decode": (True, IdiomHostActionSlot.CLIMAX_ACCENT),
                "card_outro": (True, IdiomHostActionSlot.OUTRO_INVITE),
            }

            scenes: list[IdiomScene] = []
            for idx, item in enumerate(raw_scenes[:8], start=1):
                narr = str(item.get("narration") or "").strip()
                if not narr:
                    continue
                phase = str(item.get("phase") or default_phases[min(idx - 1, len(default_phases) - 1)]).strip()
                if phase not in slot_map:
                    phase = default_phases[min(idx - 1, len(default_phases) - 1)]
                sfx = _safe_enum(
                    IdiomSfxTag,
                    item.get("sfx"),
                    default_sfx[min(idx - 1, len(default_sfx) - 1)],
                )
                cam = str(item.get("camera_motion") or "slow_push_in").strip()
                if cam not in ("slow_push_in", "dramatic_pull_back", "pan_left", "pan_right", "impact_zoom"):
                    cam = "slow_push_in"
                hw = [str(w).strip() for w in (item.get("highlight_words") or []) if str(w).strip()][:4]
                v_en = sanitize_idiom_flow_prompt_en(str(item.get("visual_prompt_en") or ""), style_enum)
                use_host, h_slot = slot_map[phase]
                scenes.append(
                    IdiomScene(
                        scene_id=f"s{idx}",
                        seq_no=idx,
                        phase=phase,
                        narration=narr,
                        highlight_words=hw,
                        scene_tag=str(item.get("scene_tag") or "")[:8],
                        sfx=sfx,
                        camera_motion=cam,
                        use_host_camera=use_host,
                        host_slot=h_slot,
                        visual_prompt_en=v_en,
                        duration_ms=_estimate_scene_ms(narr),
                    )
                )

            if len(scenes) < 5:
                raise ValueError("有效分镜数量不足")

            raw_copy = data.get("douyin_copy") or {}
            tags = [str(t).strip() for t in (raw_copy.get("hashtags") or []) if str(t).strip()]
            if not tags:
                tags = ["#成语故事", f"#{card.idiom}", f"#{card.celebrity}", "#历史名人", "#涨知识"]
            copy = IdiomDouyinCopy(
                title=str(raw_copy.get("title") or f"{card.celebrity}的「{card.idiom}」怎么来的？📜").strip(),
                description=str(raw_copy.get("description") or scenes[-1].narration).strip(),
                hashtags=tags[:6],
                cover_headline=str(raw_copy.get("cover_headline") or card.idiom)[:10].strip(),
                cover_subheadline=str(raw_copy.get("cover_subheadline") or f"{card.celebrity}的千古名场面").strip(),
                pinned_comment=str(raw_copy.get("pinned_comment") or scenes[-1].narration).strip(),
            )
            ep = IdiomEpisode(
                episode_id=ep_id,
                idiom=card.idiom,
                celebrity=card.celebrity,
                dynasty=card.dynasty,
                topic=clean_topic,
                category=cat_enum,
                host_persona=persona_enum,
                director_style=style_enum,
                voice_preset=voice_enum,
                title=str(data.get("title") or f"《名人成语 · {card.celebrity}{card.idiom}》").strip(),
                hook_summary=scenes[0].narration,
                bgm_style=style_spec["bgm_style"],
                idiom_card=card,
                scenes=scenes,
                douyin_copy=copy,
                source_notes=notes,
            )
        except Exception:
            ep = _build_offline_fallback_episode(clean_topic, cat_enum, style_enum, voice_enum, persona_enum, notes)

        self.save_episode(ep)
        return ep
