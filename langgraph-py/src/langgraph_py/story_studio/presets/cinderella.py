"""示范剧本 2：《灰姑娘》（柔和童话水彩 · 含魔法换装特效 + 午夜时钟 + 好词好句积累 + 互动提问）。"""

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


def build_cinderella_storyboard(
    *,
    aspect_ratio: StoryAspectRatio = StoryAspectRatio.LANDSCAPE_16_9,
    fps: int = 30,
) -> StoryStoryboard:
    """构造《灰姑娘》6 幕童话水彩绘本动画分镜。"""
    characters = [
        CharacterProfile(
            character_id="cinderella",
            display_name="灰姑娘",
            role_desc="善良勤劳、乐观温柔的少女；受魔法点化后换上星光天蓝色舞会礼服与水晶鞋",
            voice="kid_girl",
            anchor_prompt=(
                "柔和儿童童话水彩绘本风，温柔善良的灰姑娘全身立绘，金色长发绑蓝丝带，身穿闪耀天蓝色星光礼服与水晶鞋，"
                "大眼睛笑颜明媚，纯白无阴影背景 #FFFFFF，居中完整"
            ),
            sprite_assets={
                "sad": "cinderella/cinderella_hearth",
                "neutral": "cinderella/cinderella_hearth",
                "surprised": "cinderella/cinderella_magical",
                "magical": "cinderella/cinderella_magical",
                "happy": "cinderella/cinderella_magical",
            },
        ),
        CharacterProfile(
            character_id="fairy",
            display_name="仙女教母",
            role_desc="和蔼慈祥、挥舞星光魔杖的魔法仙女教母",
            voice="teacher_bilingual",
            anchor_prompt=(
                "柔和儿童童话水彩绘本风，慈祥可爱的仙女教母全身立绘，身穿淡紫色星月披风，手持闪亮星星魔杖，"
                "慈爱微笑，纯白无阴影背景 #FFFFFF"
            ),
            sprite_assets={
                "happy": "cinderella/fairy_happy",
                "magical": "cinderella/fairy_cast",
            },
        ),
        CharacterProfile(
            character_id="prince",
            display_name="善良王子",
            role_desc="彬彬有礼、手捧水晶鞋寻找真心的年轻王子",
            voice="kid_boy",
            anchor_prompt=(
                "柔和儿童童话水彩绘本风，帅气温和的童话小王子全身立绘，白金礼服红披风，微笑伸手邀请，"
                "纯白无阴影背景 #FFFFFF"
            ),
            sprite_assets={
                "happy": "cinderella/prince_happy",
            },
        ),
    ]

    backgrounds = [
        BackgroundProfile(
            background_id="fairy_hearth",
            title="温暖壁炉小屋",
            prompt="欧洲童话水彩绘本背景，略显简朴却干净温暖的欧式石砌壁炉厨房，窗外柔和星光，一只小金丝雀停在窗台，无人物",
            asset_key="cinderella/bg_hearth",
            fallback_theme="fairy_cottage",
            particles="none",
        ),
        BackgroundProfile(
            background_id="fairy_garden_magic",
            title="星光南瓜魔法花园",
            prompt="梦幻儿童水彩绘本背景，深蓝星空下的童话花园，圆月与金色魔法星尘缭绕，一个圆滚滚的大金南瓜停在小径旁，无人物",
            asset_key="cinderella/bg_magic_garden",
            fallback_theme="fairy_night",
            particles="sparkles",
        ),
        BackgroundProfile(
            background_id="fairy_castle_ball",
            title="璀璨城堡舞会大厅",
            prompt="梦幻迪士尼水彩风童话城堡舞会大厅背景，水晶吊灯、大理石台阶与高大拱窗外的星夜烟火，金色暖光，无人物",
            asset_key="cinderella/bg_castle_ball",
            fallback_theme="fairy_castle",
            particles="sparkles",
        ),
    ]

    hanzi_cards = [
        HanziCardItem(char="善", pinyin="shàn", radical="羊", words=["善良", "友善", "真善美"], tip="灰姑娘即便身处困境，依然保持一颗善良的心！"),
        HanziCardItem(char="璀", pinyin="cuǐ", radical="王", words=["璀璨", "璀璨夺目"], tip="斜玉旁（王字旁），常用来形容宝石或星光闪耀！"),
        HanziCardItem(char="晶", pinyin="jīng", radical="日", words=["水晶鞋", "晶莹", "亮晶晶"], tip="三个“日”字叠在一起，表示特别明亮透明！"),
    ]

    scenes = [
        StoryScene(
            scene_id="cn_s1",
            seq_no=1,
            title="善良的炉边少女",
            speaker="故事姐姐",
            voice="teacher_bilingual",
            narration="在一个遥远的王国里，住着一位善良勤劳的姑娘。虽然每天都要打扫壁炉、沾满灰尘，大家叫她灰姑娘，但她依然温柔地对待身边的小鸟与花草。",
            subtitle_primary="善良与温柔，是灰姑娘最闪亮的宝藏。",
            subtitle_secondary="经典世界童话 · 语文绘本故事",
            background_id="fairy_hearth",
            scene_image_asset_key="cinderella/scene_s1_hearth",
            clip_asset_key="cinderella/clip_s1_hearth",
            flow_prompt=(
                "Warm fairytale 3D animated movie shot, slow dolly-in. A kind young maiden gently sweeps near a cozy "
                "glowing stone fireplace while tiny golden songbirds flutter by the sunlit arched window. Soft dust "
                "motes, warm cinematic lighting, natural blinking and gentle smile. NO spoken dialogue."
            ),
            fallback_theme="fairy_cottage",
            particles="none",
            camera=CameraMotion.ZOOM_IN,
            characters=[
                StoryCharacterCue(
                    character_id="cinderella",
                    display_name="灰姑娘",
                    emotion=CharacterEmotion.SAD,
                    position="left",
                    active_speaker=True,
                    motion="breathe",
                ),
            ],
            overlay_actions=[
                StoryOverlayAction(
                    action_type="title_banner",
                    start_f=0.0,
                    end_f=0.5,
                    params={"title": "灰姑娘", "subtitle": "善良、勇气与星光奇迹", "badge": "经典童话绘本"},
                ),
                StoryOverlayAction(
                    action_type="hanzi_card",
                    start_f=0.55,
                    end_f=1.0,
                    params={"char": "善", "pinyin": "shàn", "radical": "羊", "words": ["善良", "友善"], "tip": "心怀善意，总会被世界温柔以待"},
                ),
            ],
        ),
        StoryScene(
            scene_id="cn_s2",
            seq_no=2,
            title="仙女教母的星光魔法",
            speaker="仙女教母",
            voice="teacher_bilingual",
            narration="别伤心，善良的孩子！看我的星光魔杖轻轻一挥——大南瓜变成金色马车，旧衣裙变成璀璨的天蓝色星光礼服，还有一双亮晶晶的水晶鞋！",
            subtitle_primary="“别伤心，善良的孩子！星光魔法为你绽放！”",
            subtitle_secondary="好词积累：璀璨夺目 · 晶莹剔透",
            background_id="fairy_garden_magic",
            scene_image_asset_key="cinderella/scene_s2_magic",
            clip_asset_key="cinderella/clip_s2_magic",
            flow_prompt=(
                "Magical 3D animated feature-film transformation shot under a starry moonlit garden. Swirling ribbons "
                "of golden stardust spiral gracefully around a glowing pumpkin and a gentle fairy wand, illuminating "
                "shimmering sky-blue magical fabric and sparkling crystal shoes. Rich cinematic glow, NO spoken dialogue."
            ),
            fallback_theme="fairy_night",
            particles="sparkles",
            camera=CameraMotion.ZOOM_IN,
            characters=[
                StoryCharacterCue(
                    character_id="fairy",
                    display_name="仙女教母",
                    emotion=CharacterEmotion.MAGICAL,
                    position="left",
                    active_speaker=True,
                    motion="hop",
                ),
                StoryCharacterCue(
                    character_id="cinderella",
                    display_name="灰姑娘",
                    emotion=CharacterEmotion.MAGICAL,
                    position="right",
                    flip_x=True,
                    active_speaker=False,
                    motion="magic_transform",
                ),
            ],
            overlay_actions=[
                StoryOverlayAction(
                    action_type="prop_anim",
                    start_f=0.15,
                    end_f=0.9,
                    params={"prop": "magic_sparkle", "label": "✨ 魔法换装！水晶鞋闪耀！"},
                ),
            ],
        ),
        StoryScene(
            scene_id="cn_s3",
            seq_no=3,
            title="午夜十二点的约定",
            speaker="仙女教母",
            voice="teacher_bilingual",
            narration="不过千万要记住哦：当午夜十二点的钟声敲响时，魔法就会悄然消失。你一定要在钟声结束前赶回家！",
            subtitle_primary="“千万记住：午夜十二点钟声敲响时，魔法就会消失！”",
            subtitle_secondary="伏笔与悬念：记住重要约定，做守信的人。",
            background_id="fairy_garden_magic",
            clip_asset_key="cinderella/clip_s3_midnight",
            flow_prompt=(
                "Enchanting 3D animated close-up in a moonlit royal garden. A towering ornate golden castle clock tower "
                "glows softly in the starry sky as its hands tick steadily toward midnight twelve, magical fireflies "
                "drifting in the breeze. NO spoken dialogue."
            ),
            fallback_theme="fairy_night",
            particles="sparkles",
            camera=CameraMotion.PAN_LEFT,
            characters=[
                StoryCharacterCue(
                    character_id="fairy",
                    display_name="仙女教母",
                    emotion=CharacterEmotion.HAPPY,
                    position="left",
                    active_speaker=True,
                    motion="breathe",
                ),
                StoryCharacterCue(
                    character_id="cinderella",
                    display_name="灰姑娘",
                    emotion=CharacterEmotion.HAPPY,
                    position="right",
                    flip_x=True,
                    active_speaker=False,
                    motion="breathe",
                ),
            ],
            overlay_actions=[
                StoryOverlayAction(
                    action_type="prop_anim",
                    start_f=0.1,
                    end_f=0.95,
                    params={"prop": "midnight_clock", "label": "🕛 午夜 12:00 的魔法约定"},
                ),
            ],
        ),
        StoryScene(
            scene_id="cn_s4",
            seq_no=4,
            title="璀璨舞会与遗落的水晶鞋",
            speaker="善良王子",
            voice="kid_boy",
            narration="在金碧辉煌的城堡舞会上，灰姑娘的优雅与真诚打动了王子！当当当——十二点钟声敲响，灰姑娘急忙跑下台阶，不小心留下了一只晶莹剔透的水晶鞋！",
            subtitle_primary="“请留步！你的水晶鞋掉在台阶上啦！”",
            subtitle_secondary="好词积累：金碧辉煌 · 优雅真诚 · 晶莹剔透",
            background_id="fairy_castle_ball",
            scene_image_asset_key="cinderella/scene_s4_ballroom",
            clip_asset_key="cinderella/clip_s4_ballroom",
            flow_prompt=(
                "Grand 3D animated film ballroom shot. Sparkling crystal chandeliers light up a sweeping marble palace "
                "staircase; a single translucent crystal slipper shimmers magically on the golden step as fireworks bloom "
                "outside the tall arched windows. NO spoken dialogue."
            ),
            fallback_theme="fairy_castle",
            particles="sparkles",
            camera=CameraMotion.PAN_RIGHT,
            characters=[
                StoryCharacterCue(
                    character_id="prince",
                    display_name="善良王子",
                    emotion=CharacterEmotion.HAPPY,
                    position="left",
                    active_speaker=True,
                    motion="breathe",
                ),
                StoryCharacterCue(
                    character_id="cinderella",
                    display_name="灰姑娘",
                    emotion=CharacterEmotion.SURPRISED,
                    position="right",
                    flip_x=True,
                    active_speaker=False,
                    motion="hop",
                ),
            ],
            overlay_actions=[
                StoryOverlayAction(
                    action_type="hanzi_card",
                    start_f=0.45,
                    end_f=1.0,
                    params={"char": "晶", "pinyin": "jīng", "radical": "日", "words": ["水晶鞋", "晶莹剔透"], "tip": "三个日字叠在一起，亮晶晶！"},
                ),
            ],
        ),
        StoryScene(
            scene_id="cn_s5",
            seq_no=5,
            title="童话互动思考",
            speaker="故事姐姐",
            voice="teacher_bilingual",
            narration="第二天，王子捧着水晶鞋走遍全城，终于找到了合脚的主人。小朋友，你觉得灰姑娘最终迎来幸福，最关键的原因是什么呢？",
            subtitle_primary="想一想：灰姑娘为什么能收获大家的喜爱与幸福？",
            subtitle_secondary="好词积累：坚持初心 · 温暖善良",
            background_id="fairy_castle_ball",
            fallback_theme="fairy_castle",
            particles="sparkles",
            camera=CameraMotion.STATIC,
            characters=[
                StoryCharacterCue(
                    character_id="cinderella",
                    display_name="灰姑娘",
                    emotion=CharacterEmotion.HAPPY,
                    position="center",
                    active_speaker=True,
                    motion="breathe",
                ),
            ],
            overlay_actions=[
                StoryOverlayAction(
                    action_type="idiom_card",
                    start_f=0.0,
                    end_f=1.0,
                    params={
                        "idiom": "金碧辉煌 · 晶莹剔透",
                        "pinyin": "jīn bì huī huáng · jīng yíng tī tòu",
                        "meaning": "形容宫殿华美灿烂、水晶鞋清澈闪亮，非常适合写进童话作文里！",
                        "example": "水晶吊灯把金碧辉煌的大厅照得如同白昼，台阶上的水晶鞋晶莹剔透。",
                    },
                ),
            ],
            checkpoint=StoryCheckpoint(
                question_prompt="灰姑娘即使在困难中依然能收获幸福，最可贵的品质是？",
                options=[
                    "A. 一直保持善良、勤劳与乐观的真心",
                    "B. 只靠等待别人送华丽的衣服",
                    "C. 忘记了午夜十二点的约定",
                ],
                expected_answer="A",
                explanation="魔法礼服会在十二点消失，但善良、真诚与勇敢的光芒永远不会褪色！",
            ),
        ),
        StoryScene(
            scene_id="cn_s6",
            seq_no=6,
            title="童话金句收尾",
            speaker="故事姐姐",
            voice="teacher_bilingual",
            narration="说得太好啦！魔法礼服会在午夜褪去，但一颗善良、勤劳又勇敢的心，永远都会闪闪发光！我们的童话绘本故事就讲到这里，下个故事再见！",
            subtitle_primary="魔法终会褪去，唯有善良与勇敢的光芒永不熄灭！",
            subtitle_secondary="世界经典童话 · 语文好词绘本",
            background_id="fairy_castle_ball",
            fallback_theme="fairy_castle",
            particles="sparkles",
            camera=CameraMotion.ZOOM_OUT,
            characters=[
                StoryCharacterCue(
                    character_id="cinderella",
                    display_name="灰姑娘",
                    emotion=CharacterEmotion.HAPPY,
                    position="left",
                    active_speaker=True,
                    motion="hop",
                ),
                StoryCharacterCue(
                    character_id="prince",
                    display_name="善良王子",
                    emotion=CharacterEmotion.HAPPY,
                    position="right",
                    flip_x=True,
                    active_speaker=False,
                    motion="breathe",
                ),
            ],
            overlay_actions=[
                StoryOverlayAction(
                    action_type="moral_scroll",
                    start_f=0.0,
                    end_f=1.0,
                    params={
                        "title": "童话读后感与写作金句",
                        "excerpt": "真正的魔法不是水晶鞋，而是在逆境中依然保有的温柔、勤劳与善良。",
                        "moral": "做个心里有光的小朋友，温暖他人，也终会照亮自己！",
                    },
                ),
            ],
        ),
    ]

    return StoryStoryboard(
        story_id="story_cinderella",
        title="经典童话绘本 · 《灰姑娘》",
        category="经典童话",
        style=StoryStyle.FAIRY_WATERCOLOR,
        aspect_ratio=aspect_ratio,
        fps=fps,
        moral_summary="魔法终会在午夜褪去，唯有善良、勤劳与勇敢的真心永不褪色。",
        source_excerpt="经典世界童话《灰姑娘》（Cinderella）改编",
        hanzi_cards=hanzi_cards,
        characters=characters,
        backgrounds=backgrounds,
        scenes=scenes,
    )
