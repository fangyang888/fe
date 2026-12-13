"""示范剧本 1：《守株待兔》（国风水墨成语寓言 · 含田字格生字 + 《韩非子》古风卷轴 + 课中思考）。"""

from __future__ import annotations

from ..schemas import (
    BackgroundProfile,
    CameraMotion,
    CharacterEmotion,
    CharacterProfile,
    HanziCardItem,
    StoryAspectRatio,
    StoryCharacterCue,
    StoryCheckpoint,
    StoryOverlayAction,
    StoryScene,
    StoryStoryboard,
    StoryStyle,
)


def build_shou_zhu_dai_tu_storyboard(
    *,
    aspect_ratio: StoryAspectRatio = StoryAspectRatio.LANDSCAPE_16_9,
    fps: int = 30,
) -> StoryStoryboard:
    """构造《守株待兔》6 幕国风水墨寓言动画分镜（零外部调用，可无缝绑定本地/飞书立绘与百炼配音）。"""
    characters = [
        CharacterProfile(
            character_id="farmer",
            display_name="宋国农夫",
            role_desc="朴实却有些爱走捷径的年轻宋国农夫，身穿粗布麻衣、背着木锄头",
            voice="kid_boy",
            anchor_prompt=(
                "国风水墨水彩儿童绘本风，年轻可爱的古代宋国农夫全身站姿，粗布短褐、草鞋、头巾，肩扛小木锄，"
                "大眼睛表情生动，纯白无阴影背景 #FFFFFF，居中完整无裁切"
            ),
            sprite_assets={
                "neutral": "shou_zhu_dai_tu/farmer_neutral",
                "happy": "shou_zhu_dai_tu/farmer_happy",
                "surprised": "shou_zhu_dai_tu/farmer_surprised",
                "thinking": "shou_zhu_dai_tu/farmer_thinking",
                "sad": "shou_zhu_dai_tu/farmer_sad",
            },
        ),
        CharacterProfile(
            character_id="rabbit",
            display_name="奔跑小野兔",
            role_desc="慌慌张张从草丛冲出来的雪白长耳野兔",
            voice="kid_girl",
            anchor_prompt=(
                "国风水彩儿童绘本风，一只圆滚滚灵动奔跑的雪白小野兔，长耳朵竖起，大眼睛惊慌可爱，"
                "纯白无阴影背景 #FFFFFF，全身居中"
            ),
            sprite_assets={
                "neutral": "shou_zhu_dai_tu/rabbit_run",
                "surprised": "shou_zhu_dai_tu/rabbit_dizzy",
            },
        ),
        CharacterProfile(
            character_id="narrator",
            display_name="绘本姐姐",
            role_desc="温柔亲切的语文故事讲述者",
            voice="teacher_bilingual",
        ),
    ]

    backgrounds = [
        BackgroundProfile(
            background_id="ink_field_sunny",
            title="宋国春日农田与树桩",
            prompt="中国传统水墨水彩儿童绘本背景，春日清晨的宋国田野，田埂旁有一截粗壮的老树桩，远处青山云雾，柔和暖光，无人物",
            asset_key="shou_zhu_dai_tu/bg_field_sunny",
            fallback_theme="ink_field",
            particles="leaves",
        ),
        BackgroundProfile(
            background_id="ink_field_dusk",
            title="荒草丛生的暮色农田",
            prompt="中国传统水墨水彩儿童绘本背景，秋日黄昏，无人打理长满杂草的农田与孤零零的老树桩，几片落叶飘过，柔和夕阳，无人物",
            asset_key="shou_zhu_dai_tu/bg_field_dusk",
            fallback_theme="ink_dusk",
            particles="leaves",
        ),
        BackgroundProfile(
            background_id="ink_scroll_hall",
            title="古风竹简宣纸书卷",
            prompt="温暖典雅的淡米色宣纸水墨背景，两侧淡雅翠竹与远山留白，适合展示古文卷轴与田字格生字，无人物",
            asset_key="shou_zhu_dai_tu/bg_scroll",
            fallback_theme="ink_scroll",
            particles="none",
        ),
    ]

    hanzi_cards = [
        HanziCardItem(char="株", pinyin="zhū", radical="木", words=["树株", "守株待兔", "一株草"], tip="木字旁表示和树木有关，这里指露出地面的树桩！"),
        HanziCardItem(char="待", pinyin="dài", radical="彳", words=["等待", "期待", "守株待兔"], tip="双人旁，表示停下脚步耐心等着。"),
        HanziCardItem(char="耕", pinyin="gēng", radical="耒", words=["耕田", "耕种", "春耕"], tip="左边的耒（lěi）是古代翻土的农具！"),
        HanziCardItem(char="释", pinyin="shì", radical="采", words=["释怀", "解释", "手不释卷"], tip="原文“因释其耒而守株”里的“释”是放下的意思。"),
    ]

    scenes = [
        StoryScene(
            scene_id="sz_s1",
            seq_no=1,
            title="宋国农夫勤耕田",
            speaker="绘本姐姐",
            voice="teacher_bilingual",
            narration="很久很久以前，宋国有一位勤劳的农夫。每天天刚亮，他就扛着锄头来到田里辛勤耕地。田边呢，长着一截光秃秃的老树桩。",
            subtitle_primary="宋人有耕者，田中有株。",
            subtitle_secondary="很久以前，宋国有个农夫，他的田地里有一截老树桩。",
            background_id="ink_field_sunny",
            scene_image_asset_key="shou_zhu_dai_tu/scene_s1_farming",
            clip_asset_key="shou_zhu_dai_tu/clip_s1_farming",
            flow_prompt=(
                "Cinematic 3D animated film shot, slow gentle dolly-in. The cute young ancient Chinese Song Dynasty "
                "farmer boy smiles warmly, blinks naturally, and swings his wooden hoe gently to till the sunny spring "
                "soil beside an old weathered tree stump. Misty green mountains in the distance, soft golden morning "
                "sunbeams, swaying grass and floating blossoms. Rich 3D fabric and lighting, NO spoken dialogue, clean "
                "gentle nature breeze ambiance only."
            ),
            fallback_theme="ink_field",
            particles="leaves",
            camera=CameraMotion.ZOOM_IN,
            characters=[
                StoryCharacterCue(
                    character_id="farmer",
                    display_name="宋国农夫",
                    emotion=CharacterEmotion.HAPPY,
                    position="left",
                    active_speaker=True,
                    motion="breathe",
                ),
            ],
            overlay_actions=[
                StoryOverlayAction(
                    action_type="title_banner",
                    start_f=0.0,
                    end_f=0.45,
                    params={"title": "守株待兔", "subtitle": "国风成语寓言绘本 · 出自《韩非子》", "badge": "语文动画故事"},
                ),
                StoryOverlayAction(
                    action_type="hanzi_card",
                    start_f=0.52,
                    end_f=1.0,
                    params={"char": "株", "pinyin": "zhū", "radical": "木", "words": ["树株", "守株待兔"], "tip": "露在地面上的树桩"},
                ),
            ],
        ),
        StoryScene(
            scene_id="sz_s2",
            seq_no=2,
            title="野兔急奔撞树桩",
            speaker="绘本姐姐",
            voice="teacher_bilingual",
            narration="突然，一只受惊的小野兔像离弦的箭一样从草丛里飞奔过来！咚的一声，它一头撞在田边的老树桩上，晕倒在地再也跑不动啦！",
            subtitle_primary="兔走触株，折颈而死。",
            subtitle_secondary="一只急奔的野兔一头撞在树桩上，摔倒不动了。",
            background_id="ink_field_sunny",
            scene_image_asset_key="shou_zhu_dai_tu/scene_s2_rabbit_stump",
            clip_asset_key="shou_zhu_dai_tu/clip_s2_rabbit_stump",
            flow_prompt=(
                "Dynamic 3D animated movie action shot, gentle tracking pan. A fluffy white wild rabbit dashes rapidly "
                "across the sunlit Chinese field and comically bumps headfirst into the thick weathered tree stump with "
                "a playful puff of dust and floating leaves, then tumbles dizzily onto the soft grass. On the left, the "
                "young Song Dynasty farmer boy widens his eyes in huge astonishment and raises both hands. High-end 3D "
                "animation smoothness, NO spoken dialogue, light comedic thud sound only."
            ),
            fallback_theme="ink_field",
            particles="leaves",
            camera=CameraMotion.PAN_RIGHT,
            characters=[
                StoryCharacterCue(
                    character_id="farmer",
                    display_name="宋国农夫",
                    emotion=CharacterEmotion.SURPRISED,
                    position="left",
                    active_speaker=False,
                    motion="hop",
                ),
                StoryCharacterCue(
                    character_id="rabbit",
                    display_name="小野兔",
                    emotion=CharacterEmotion.SURPRISED,
                    position="right",
                    flip_x=True,
                    active_speaker=True,
                    motion="dash_in",
                ),
            ],
            overlay_actions=[
                StoryOverlayAction(
                    action_type="prop_anim",
                    start_f=0.2,
                    end_f=0.85,
                    params={"prop": "stump_bump", "label": "咚！撞上树桩啦！"},
                ),
            ],
        ),
        StoryScene(
            scene_id="sz_s3",
            seq_no=3,
            title="白捡野兔乐开花",
            speaker="宋国农夫",
            voice="kid_boy",
            narration="哇哈哈！不费吹灰之力就白捡了一只肥嘟嘟的野兔！要是我每天都守在这棵树桩旁边，不就可以天天不干活，也能吃上香喷喷的野兔了吗？",
            subtitle_primary="“要是我天天守着树桩，不就每天都能白捡兔子啦？”",
            subtitle_secondary="农夫美滋滋地打起了不劳而获的如意算盘。",
            background_id="ink_field_sunny",
            scene_image_asset_key="shou_zhu_dai_tu/scene_s3_happy_rabbit",
            clip_asset_key="shou_zhu_dai_tu/clip_s3_happy_rabbit",
            flow_prompt=(
                "Warm heartwarming 3D animated movie medium shot, subtle slow zoom-in. The young Song Dynasty farmer boy "
                "beams with pure joy, laughing happily and gently hugging the plump sleepy white rabbit in his arms "
                "while glancing dreamily toward the old tree stump behind him. Sparkling golden daylight, fluttering "
                "butterflies, natural blinking and lively facial expressions. NO spoken dialogue."
            ),
            fallback_theme="ink_field",
            particles="sparkles",
            camera=CameraMotion.ZOOM_IN,
            characters=[
                StoryCharacterCue(
                    character_id="farmer",
                    display_name="宋国农夫",
                    emotion=CharacterEmotion.HAPPY,
                    position="center",
                    active_speaker=True,
                    motion="hop",
                ),
            ],
            overlay_actions=[
                StoryOverlayAction(
                    action_type="story_dialogue",
                    start_f=0.05,
                    end_f=0.95,
                    params={"speaker": "宋国农夫", "side": "left", "text": "天天守在树桩旁，不干活也能捡兔子！"},
                ),
            ],
        ),
        StoryScene(
            scene_id="sz_s4",
            seq_no=4,
            title="放下锄头苦苦守候",
            speaker="绘本姐姐",
            voice="teacher_bilingual",
            narration="于是，农夫放下手中的农具，整天坐在老树桩旁边一动不动地等呀等。一天过去了，十天过去了，田里长满了野草，却连兔子的影子也没再见到！",
            subtitle_primary="因释其耒而守株，冀复得兔。",
            subtitle_secondary="农夫放下农具天天守在树桩旁，盼望再次捡到兔子。",
            background_id="ink_field_dusk",
            scene_image_asset_key="shou_zhu_dai_tu/scene_s4_waiting_dusk",
            clip_asset_key="shou_zhu_dai_tu/clip_s4_waiting_dusk",
            flow_prompt=(
                "Poetic 3D animated film shot in warm golden-orange autumn dusk, slow camera pull-back. Tall wild weeds "
                "overgrow the neglected ancient Chinese field while orange autumn leaves drift slowly in the wind. The "
                "wooden hoe lies abandoned on the ground. The young Song Dynasty farmer boy sits glumly leaning beside "
                "the old tree stump, resting his chin on his hand, blinking slowly and letting out a disappointed sigh "
                "as he watches an empty horizon. NO spoken dialogue, gentle autumn wind only."
            ),
            fallback_theme="ink_dusk",
            particles="leaves",
            camera=CameraMotion.ZOOM_OUT,
            characters=[
                StoryCharacterCue(
                    character_id="farmer",
                    display_name="宋国农夫",
                    emotion=CharacterEmotion.SAD,
                    position="left",
                    active_speaker=True,
                    motion="droop",
                ),
            ],
            overlay_actions=[
                StoryOverlayAction(
                    action_type="hanzi_card",
                    start_f=0.1,
                    end_f=0.55,
                    params={"char": "释", "pinyin": "shì", "radical": "采", "words": ["放下", "解释"], "tip": "释其耒 = 放下手中的农具"},
                ),
                StoryOverlayAction(
                    action_type="hanzi_card",
                    start_f=0.55,
                    end_f=1.0,
                    params={"char": "待", "pinyin": "dài", "radical": "彳", "words": ["等待", "守株待兔"], "tip": "傻傻苦等却不再耕种"},
                ),
            ],
        ),
        StoryScene(
            scene_id="sz_s5",
            seq_no=5,
            title="互动思考小课堂",
            speaker="绘本姐姐",
            voice="teacher_bilingual",
            narration="小朋友，田里的庄稼全荒废了，农夫也被宋国人笑话。想一想，《守株待兔》这个成语最想提醒我们什么道理呢？",
            subtitle_primary="想一想：《守株待兔》告诉我们什么道理？",
            subtitle_secondary="兔不可复得，而身为宋国笑。",
            background_id="ink_scroll_hall",
            clip_asset_key="shou_zhu_dai_tu/clip_s5_thinking",
            flow_prompt=(
                "Warm tranquil 3D Chinese ink-inspired animation. The young Song Dynasty farmer boy looks thoughtfully "
                "toward the camera, blinking and tilting his head in reflection inside a serene sunlit parchment-toned "
                "bamboo courtyard, soft floating dust motes. NO spoken dialogue."
            ),
            fallback_theme="ink_scroll",
            particles="none",
            camera=CameraMotion.STATIC,
            characters=[
                StoryCharacterCue(
                    character_id="farmer",
                    display_name="宋国农夫",
                    emotion=CharacterEmotion.THINKING,
                    position="left",
                    active_speaker=False,
                    motion="breathe",
                ),
            ],
            overlay_actions=[
                StoryOverlayAction(
                    action_type="idiom_card",
                    start_f=0.0,
                    end_f=1.0,
                    params={
                        "idiom": "守株待兔",
                        "pinyin": "shǒu zhū dài tù",
                        "meaning": "比喻死守狭隘经验、不知变通，或妄想不劳而获、坐等侥幸成功。",
                        "example": "学习要脚踏实地，可不能像守株待兔那样指望碰运气！",
                    },
                ),
            ],
            checkpoint=StoryCheckpoint(
                question_prompt="《守株待兔》最想告诉我们什么道理？",
                options=[
                    "A. 只要耐心等在树桩旁，总能等到第二只兔子",
                    "B. 不能把偶然的好运当成必然，更不能幻想不劳而获",
                    "C. 种田的时候应该把树桩全部挖掉",
                ],
                expected_answer="B",
                explanation="野兔撞树桩只是极偶然的巧合，想要收获必须靠踏实劳动与不断努力！",
            ),
        ),
        StoryScene(
            scene_id="sz_s6",
            seq_no=6,
            title="古风卷轴总结寓意",
            speaker="绘本姐姐",
            voice="teacher_bilingual",
            narration="答得真棒！记住这句智慧箴言：偶然的幸运不会天天降临，只有勤劳踏实、肯动脑筋，才能收获真正属于自己的果实！",
            subtitle_primary="切莫心存侥幸、不劳而获；脚踏实地，方能满载而归！",
            subtitle_secondary="出自《韩非子·五蠹》｜ 语文成语绘本",
            background_id="ink_scroll_hall",
            scene_image_asset_key="shou_zhu_dai_tu/scene_s1_farming",
            clip_asset_key="shou_zhu_dai_tu/clip_s6_moral",
            flow_prompt=(
                "Uplifting 3D animated film finale, gentle crane-up shot. The young Song Dynasty farmer boy cheerfully "
                "picks up his wooden hoe again with renewed determination, waving warmly toward the viewer in a vibrant "
                "golden sunlit terraced field full of green sprouts. Sparkles in the breeze, NO spoken dialogue."
            ),
            fallback_theme="ink_scroll",
            particles="sparkles",
            camera=CameraMotion.ZOOM_IN,
            characters=[
                StoryCharacterCue(
                    character_id="farmer",
                    display_name="宋国农夫",
                    emotion=CharacterEmotion.HAPPY,
                    position="left",
                    active_speaker=True,
                    motion="hop",
                ),
            ],
            overlay_actions=[
                StoryOverlayAction(
                    action_type="moral_scroll",
                    start_f=0.0,
                    end_f=1.0,
                    params={
                        "title": "《韩非子·五蠹》原典与寓意",
                        "excerpt": "宋人有耕者，田中有株。兔走触株，折颈而死。因释其耒而守株，冀复得兔。兔不可复得，而身为宋国笑。",
                        "moral": "不要心存侥幸、不劳而获，唯有脚踏实地劳动，才有稳稳的收获！",
                    },
                ),
            ],
        ),
    ]

    return StoryStoryboard(
        story_id="story_shou_zhu_dai_tu",
        title="成语寓言动画 · 《守株待兔》",
        category="成语寓言",
        style=StoryStyle.CHINESE_INK,
        aspect_ratio=aspect_ratio,
        fps=fps,
        moral_summary="不要把偶然的侥幸当成必然，更不能幻想不劳而获；只有踏实努力才能收获硕果。",
        source_excerpt="宋人有耕者，田中有株。兔走触株，折颈而死。因释其耒而守株，冀复得兔。兔不可复得，而身为宋国笑。",
        hanzi_cards=hanzi_cards,
        characters=characters,
        backgrounds=backgrounds,
        scenes=scenes,
    )
