"""`story_studio.styles` — 账号级视觉风格配方库（Style Recipe Library，A1）。

借鉴 `cpp-3d-styles` 的 Look Recipe 思想：把光影、材质、镜头语言、主角定妆照规范与定格动作格提示词
固化为可复用的风格配方卡，确保同一个短视频账号产出的几十部语文故事画风高度统一、辨识度拉满。
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from .schemas import CharacterProfile, StoryAspectRatio, StoryStyle


class StyleRecipe(BaseModel):
    """一套可复用的故事动画视觉风格配方。"""

    recipe_id: str = Field(description="配方唯一键：pixar_3d_warm | clay_stopmotion | ink_papercut | fairy_watercolor")
    name: str = Field(description="面向用户的中文风格名")
    summary: str = Field(default="", description="一句话风格特点与适用题材")
    story_style: StoryStyle = StoryStyle.ANIMATED_3D
    bgm_mood: str = Field(default="guofeng_warm", description="推荐默认 BGM 氛围")
    recommended_video_provider: str = Field(default="flow", description="推荐动画引擎：flow | stopmotion")
    prompt_prefix_en: str = Field(description="英文核心视觉画风锁定前缀")
    lighting_and_camera_en: str = Field(description="英文光影、景深与镜头质感锁定词")
    character_sheet_prompt_en: str = Field(description="纯白底主角定妆照英文规范后缀")
    stopmotion_grid_hint_en: str = Field(description="供 A2 2x2 动作格定格动画切片复用的构图词")
    negative_constraints_en: str = Field(
        default="NO spoken dialogue, NO subtitles, NO text on screen, NO watermark, NO logos."
    )


DEFAULT_STYLE_RECIPE_ID = "pixar_3d_warm"

STYLE_RECIPES: dict[str, StyleRecipe] = {
    "pixar_3d_warm": StyleRecipe(
        recipe_id="pixar_3d_warm",
        name="皮克斯暖光 3D 电影风",
        summary="立体细腻布料与毛发质感、大眼生动表演、温暖电影光影，最适合 Google Flow 3D 动画大片",
        story_style=StoryStyle.ANIMATED_3D,
        bgm_mood="guofeng_warm",
        recommended_video_provider="flow",
        prompt_prefix_en=(
            "High-end 3D animated film shot in Pixar and Disney CGI style, charming stylized proportions, "
            "expressive large eyes, rich tactile fabric and foliage micro-textures"
        ),
        lighting_and_camera_en=(
            "warm golden-hour cinematic key lighting, soft volumetric sunbeams, shallow depth of field, "
            "smooth filmic camera movement"
        ),
        character_sheet_prompt_en=(
            "Full-body standing character turnaround reference portrait, centered with complete head-to-toe "
            "framing, friendly expressive face, pure solid flat white background #FFFFFF, no floor shadow, "
            "no scenery, clean crisp silhouette for matting"
        ),
        stopmotion_grid_hint_en=(
            "Clean 2x2 four-panel sequential animation sprite sheet grid with thin neutral borders, same 3D "
            "character and locked camera background across all 4 frames showing smooth progressive action"
        ),
    ),
    "clay_stopmotion": StyleRecipe(
        recipe_id="clay_stopmotion",
        name="国风手作粘土定格风",
        summary="温润手作超轻粘土肌理 + 棚拍微距移轴光效，抖音儿童故事辨识度拉满（0 积分定格绝配）",
        story_style=StoryStyle.ANIMATED_3D,
        bgm_mood="playful_cheerful",
        recommended_video_provider="stopmotion",
        prompt_prefix_en=(
            "Handcrafted miniature stop-motion claymation diorama style (Aardman meets Chinese folk craft), "
            "tactile matte polymer clay characters with subtle handmade thumbprint texture, felt and wooden props"
        ),
        lighting_and_camera_en=(
            "cozy tabletop studio miniature lighting, subtle tilt-shift macro depth of field, warm storybook palette, "
            "charming handcrafted stop-motion cadence"
        ),
        character_sheet_prompt_en=(
            "Full-body standing handcrafted clay figurine character reference, centered head-to-toe, cute round "
            "clay face and miniature fabric outfit, pure solid flat white background #FFFFFF, no cast shadow"
        ),
        stopmotion_grid_hint_en=(
            "Clean 2x2 four-panel stop-motion claymation frame sequence showing 4 consecutive miniature poses of "
            "the exact same clay character on a locked miniature diorama stage"
        ),
    ),
    "ink_papercut": StyleRecipe(
        recipe_id="ink_papercut",
        name="宋代水墨剪纸皮影风",
        summary="多层宣纸镂空立体剪纸 + 青绿水墨远山，国学成语与古诗绘本高级质感",
        story_style=StoryStyle.CHINESE_INK,
        bgm_mood="guofeng_warm",
        recommended_video_provider="stopmotion",
        prompt_prefix_en=(
            "Exquisite layered Chinese Song Dynasty ink-wash and 3D paper-cut diorama illustration style, "
            "delicate rice-paper grain, mineral blue-green and warm ochre palette, shadow-box depth layers"
        ),
        lighting_and_camera_en=(
            "soft warm lantern rim light casting gentle paper-layer depth, drifting ink clouds, poetic classical "
            "Chinese picture-book composition"
        ),
        character_sheet_prompt_en=(
            "Full-body Chinese ink-and-papercut storybook character illustration, crisp clean contour lines, "
            "centered head-to-toe, pure solid flat white background #FFFFFF, no background ink wash"
        ),
        stopmotion_grid_hint_en=(
            "Clean 2x2 four-panel Chinese paper-cut shadow-puppet animation sequence showing 4 progressive motion "
            "frames on a locked rice-paper ink landscape"
        ),
    ),
    "fairy_watercolor": StyleRecipe(
        recipe_id="fairy_watercolor",
        name="柔和手绘童话水彩风",
        summary="细腻水彩笔触 + 梦幻星尘逆光，最适合《灰姑娘》等欧美经典童话绘本",
        story_style=StoryStyle.FAIRY_WATERCOLOR,
        bgm_mood="fairy_magical",
        recommended_video_provider="flow",
        prompt_prefix_en=(
            "Luminous European classic fairy-tale hand-painted watercolor and gouache storybook animation style, "
            "delicate expressive brushwork, enchanting pastel and twilight gold palette"
        ),
        lighting_and_camera_en=(
            "dreamy magical rim lighting, floating golden stardust sparkles, gentle lyrical camera glide"
        ),
        character_sheet_prompt_en=(
            "Full-body hand-painted watercolor fairy-tale character portrait, centered head-to-toe, delicate "
            "warm expression, pure solid flat white background #FFFFFF, no background wash or shadow"
        ),
        stopmotion_grid_hint_en=(
            "Clean 2x2 four-panel hand-painted watercolor storybook animation sequence showing 4 smooth progressive "
            "motion frames on a consistent enchanted backdrop"
        ),
    ),
}

_STORY_STYLE_TO_RECIPE: dict[StoryStyle, str] = {
    StoryStyle.ANIMATED_3D: "pixar_3d_warm",
    StoryStyle.CHINESE_INK: "ink_papercut",
    StoryStyle.FAIRY_WATERCOLOR: "fairy_watercolor",
    StoryStyle.MODERN_PICTUREBOOK: "clay_stopmotion",
}


def get_style_recipe(recipe_id_or_style: str | StoryStyle | None = None) -> StyleRecipe:
    """按配方 ID 或兼容旧 `StoryStyle` 枚举解析风格配方，未知值自动回落默认 `pixar_3d_warm`。"""
    if isinstance(recipe_id_or_style, StoryStyle):
        mapped = _STORY_STYLE_TO_RECIPE.get(recipe_id_or_style, DEFAULT_STYLE_RECIPE_ID)
        return STYLE_RECIPES[mapped]

    key = (recipe_id_or_style or "").strip().lower()
    if key in STYLE_RECIPES:
        return STYLE_RECIPES[key]
    for st, rid in _STORY_STYLE_TO_RECIPE.items():
        if key == st.value:
            return STYLE_RECIPES[rid]
    return STYLE_RECIPES[DEFAULT_STYLE_RECIPE_ID]


def list_style_recipes() -> list[dict[str, str]]:
    """返回供 Web 界面下拉框和 CLI 帮助展示的风格配方清单。"""
    return [
        {
            "recipe_id": r.recipe_id,
            "name": r.name,
            "summary": r.summary,
            "story_style": r.story_style.value,
            "bgm_mood": r.bgm_mood,
            "recommended_video_provider": r.recommended_video_provider,
        }
        for r in STYLE_RECIPES.values()
    ]


def format_character_ref_prompt(
    character: CharacterProfile,
    recipe: StyleRecipe | str | None = None,
) -> str:
    """将角色设定与视觉风格配方合成为高一致性纯白底定妆照生图 Prompt。"""
    rec = recipe if isinstance(recipe, StyleRecipe) else get_style_recipe(recipe)
    base_desc = (character.anchor_prompt or character.role_desc or character.display_name).strip()
    return (
        f"{rec.prompt_prefix_en}. "
        f"Character subject: {character.display_name} ({base_desc}). "
        f"{rec.character_sheet_prompt_en}. "
        f"{rec.negative_constraints_en}"
    )


def apply_recipe_to_flow_prompt(
    flow_prompt: str,
    recipe: StyleRecipe | str | None = None,
    *,
    aspect_ratio: StoryAspectRatio = StoryAspectRatio.PORTRAIT_9_16,
) -> str:
    """确保每幕视频镜头提示词携带统一的画风锚点、画幅构图与无字幕无口播约束。"""
    rec = recipe if isinstance(recipe, StyleRecipe) else get_style_recipe(recipe)
    base = (flow_prompt or "").strip()
    ratio_tag = (
        "vertical 9:16 portrait composition"
        if aspect_ratio == StoryAspectRatio.PORTRAIT_9_16
        else "widescreen 16:9 cinematic composition"
    )

    parts: list[str] = []
    if rec.recipe_id not in base.lower() and rec.prompt_prefix_en[:24].lower() not in base.lower():
        parts.append(f"{rec.prompt_prefix_en}, {ratio_tag}.")
    if base:
        parts.append(base)
    if "no spoken dialogue" not in base.lower():
        parts.append(rec.negative_constraints_en)
    return " ".join(p.strip() for p in parts if p.strip())
