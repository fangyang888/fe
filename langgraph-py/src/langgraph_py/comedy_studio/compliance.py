"""`comedy_studio.compliance` — 社会讽刺内容安全审稿与自动脱敏门禁。

定位：
- 保护抖音 / 视频号账号**高互动、不违规、不限流**；
- 聚焦大众共鸣的职场/消费/科技/育儿/社交痛点，采用**抽象化 + 自嘲 + 夸张荒诞**表达；
- 自动把容易引发商誉投诉的真实公司/品牌实名脱敏为「某大厂 / 某连锁品牌 / 某外卖平台」；
- 自动拦截并温和改写低俗脏话、群体恶意攻击与高敏红线词，完整记录在 `ComplianceReport` 中。
"""

from __future__ import annotations

import re
from typing import Iterable

from .schemas import ComedyEpisode, ComplianceReport

# 1) 真实品牌/大厂实名脱敏映射（防止商誉侵权投诉，同时保留笑点！）
BRAND_ANONYMIZE_MAP: dict[str, str] = {
    "瑞幸": "某蓝色连锁咖啡",
    "星巴克": "某绿色连锁咖啡",
    "蜜雪冰城": "某平价雪王奶茶",
    "霸王茶姬": "某国风奶茶店",
    "农夫山泉": "某红瓶矿泉水巨头",
    "怡宝": "某绿瓶矿泉水巨头",
    "美团": "某黄色外卖平台",
    "饿了么": "某蓝色外卖平台",
    "淘宝": "某橙色购物软件",
    "拼多多": "某砍一刀购物软件",
    "京东": "某次日达电商平台",
    "阿里巴巴": "某知名互联网大厂",
    "阿里": "某互联网大厂",
    "腾讯": "某鹅系大厂",
    "字节跳动": "某宇宙大厂",
    "华为": "某科技巨头",
    "苹果": "某水果手机厂",
    "小米": "某性价比科技厂",
    "特斯拉": "某新能源大厂",
    "比亚迪": "某国产新能源大厂",
    "爱奇艺": "某长视频平台",
    "优酷": "某视频网站",
    "腾讯视频": "某视频平台",
    "中国移动": "某运营商",
    "中国联通": "某运营商",
    "中国电信": "某运营商",
    "中国石化": "某石油巨头",
    "中石化": "某石油巨头",
    "中国石油": "某两桶油巨头",
    "中石油": "某两桶油巨头",
    "中海油": "某海上油企",
    "央企": "超级巨头",
    "国企": "大巨头",
    "蔚来": "某换电新势力",
    "理想汽车": "某彩电大沙发车企",
    "小鹏": "某智驾新势力",
    "问界": "某科技系车企",
    "极氪": "某国产纯电车企",
}

# 2) 低俗粗口温和替换（脱口秀保留笑点但不触发平台低俗判定）
PROFANITY_SOFTEN_MAP: dict[str, str] = {
    "操你": "真服了",
    "他妈的": "好家伙",
    "妈的": "好家伙",
    "傻逼": "大冤种",
    "脑残": "离谱",
    "去死": "原地退场",
    "垃圾玩意": "离谱设计",
    "狗屁": "扯淡",
    "屁话": "空话",
}

# 3) 高敏红线主题词（严格禁止触碰政治敏感、暴力极端、地域/性别极端对立）
HARD_BLOCK_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(颠覆|推翻|煽动|恐怖袭击|自杀教学|制毒|赌博网站|色情直播)"),
    re.compile(r"(地域黑|滚出中国|全员恶人|仇男|仇女|女拳狗|蝈蝻)"),
)


class ComplianceGuard:
    """脱口秀社会讽刺合规审稿与自动脱敏器。"""

    def __init__(
        self,
        *,
        brand_map: dict[str, str] | None = None,
        profanity_map: dict[str, str] | None = None,
    ) -> None:
        self.brand_map = dict(BRAND_ANONYMIZE_MAP if brand_map is None else brand_map)
        self.profanity_map = dict(PROFANITY_SOFTEN_MAP if profanity_map is None else profanity_map)
        # 长词优先，避免“阿里巴巴”被“阿里”先局部替换
        self._sorted_brands = sorted(self.brand_map.items(), key=lambda kv: len(kv[0]), reverse=True)
        self._sorted_profanity = sorted(self.profanity_map.items(), key=lambda kv: len(kv[0]), reverse=True)

    def _sanitize_text(self, text: str) -> tuple[str, list[str], list[str]]:
        """返回 (脱敏后文本, 命中的脱敏词, 命中的硬红线词)。"""
        out = text or ""
        rewritten_hits: list[str] = []
        hard_hits: list[str] = []

        for pat in HARD_BLOCK_PATTERNS:
            for m in pat.finditer(out):
                hard_hits.append(m.group(0))

        for src, dst in self._sorted_brands:
            if src in out:
                out = out.replace(src, dst)
                rewritten_hits.append(f"品牌脱敏:{src}→{dst}")

        for src, dst in self._sorted_profanity:
            if src in out:
                out = out.replace(src, dst)
                rewritten_hits.append(f"口语温和化:{src}→{dst}")

        return out, rewritten_hits, hard_hits

    def review_and_sanitize(self, episode: ComedyEpisode) -> ComedyEpisode:
        """审查整集脱口秀剧本（台词、梗卡、标题、简介、标签），自动脱敏并写入 `episode.compliance`。"""
        ep = episode.model_copy(deep=True)
        all_flags: list[str] = []
        hard_blocks: list[str] = []
        rewritten_count = 0

        def _apply(val: str) -> str:
            nonlocal rewritten_count
            new_val, r_hits, h_hits = self._sanitize_text(val)
            if r_hits:
                all_flags.extend(r_hits)
                rewritten_count += 1
            if h_hits:
                hard_blocks.extend(h_hits)
            return new_val

        ep.title = _apply(ep.title)
        ep.douyin_copy.title = _apply(ep.douyin_copy.title)
        ep.douyin_copy.description = _apply(ep.douyin_copy.description)
        ep.douyin_copy.cover_headline = _apply(ep.douyin_copy.cover_headline)
        ep.douyin_copy.cover_subheadline = _apply(ep.douyin_copy.cover_subheadline)
        ep.douyin_copy.comment_bait = _apply(ep.douyin_copy.comment_bait)
        ep.douyin_copy.hashtags = [_apply(tag) for tag in ep.douyin_copy.hashtags]

        for beat in ep.beats:
            beat.line = _apply(beat.line)
            beat.callout_card = _apply(beat.callout_card)
            beat.highlight_words = [_apply(w) for w in beat.highlight_words]

        dedup_flags = _dedup_keep_order(all_flags + [f"高敏红线:{h}" for h in hard_blocks])
        notes: list[str] = []
        if hard_blocks:
            notes.append("检测到高敏/对立红线内容，已拦截；请改为大众共鸣的生活/职场幽默自嘲角度。")
            report = ComplianceReport(
                passed=False,
                risk_level="blocked",
                flagged_terms=dedup_flags,
                notes=notes,
                rewritten_count=rewritten_count,
            )
        elif rewritten_count > 0:
            notes.append(f"已自动完成 {rewritten_count} 处品牌匿名化/口语温和化脱敏，保留笑点且符合平台合规规范。")
            report = ComplianceReport(
                passed=True,
                risk_level="rewritten",
                flagged_terms=dedup_flags,
                notes=notes,
                rewritten_count=rewritten_count,
            )
        else:
            notes.append("内容聚焦大众生活/职场幽默共鸣，无品牌点名及违规风险，安全通过。")
            report = ComplianceReport(
                passed=True,
                risk_level="safe",
                flagged_terms=[],
                notes=notes,
                rewritten_count=0,
            )

        ep.compliance = report
        return ep


def _dedup_keep_order(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for it in items:
        if it not in seen:
            seen.add(it)
            out.append(it)
    return out
