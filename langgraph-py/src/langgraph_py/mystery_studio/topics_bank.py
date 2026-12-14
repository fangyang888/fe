"""`mystery_studio.topics_bank` — 16 个经过抖音验证的高完播「历史顶级阳谋 / 细思极恐冷知识」爆款选题库。

每个选题自带：
- `topic`：选题标题
- `category`：所属四大垂类
- `recommended_style`：最佳暗黑导演画风
- `recommended_voice`：最佳悬疑说书人音色
- `hook_preview`：前 3 秒暴击钩子预览
- `fact_notes`：经过核实的史实/逻辑要点（喂给 AI 编剧防止瞎编历史，确保信息密度与反转逻辑严丝合缝）
"""

from __future__ import annotations

from typing import Any

from .schemas import DirectorStyle, MysteryCategory, MysteryVoicePreset

VIRAL_MYSTERY_TOPICS: list[dict[str, Any]] = [
    # ── 一、历史顶级阳谋（6 篇） ────────────────────────────────────
    {
        "id": "tui_en_ling",
        "topic": "汉武帝推恩令：30字圣旨没死一兵一卒，让诸侯王抢着把自己拆死",
        "category": MysteryCategory.YANGMOU.value,
        "recommended_style": DirectorStyle.CANDLELIGHT_COURT.value,
        "recommended_voice": MysteryVoicePreset.DEEP_STORYTELLER.value,
        "hook_preview": "汉武帝没派一兵一卒，只发了一道30字的圣旨，手握重兵的诸侯王竟然抢着把自己拆到绝路！",
        "fact_notes": (
            "背景：西汉初年诸侯王国坐大，汉景帝硬削藩引发七国之乱差点丢江山。汉武帝继位后若再硬削必反，不削则皇权危矣。\n"
            "阳谋核心（主父偃献策）：过去只有嫡长子继承封地，其余庶子啥也没有。汉武帝颁布《推恩令》，表面“发善心”，允许诸侯王把封地分给所有儿子当侯爵。\n"
            "为什么无解（明知是坑必须跳）：诸侯王如果拒绝分地，自己的亲儿子们先造反、怨恨老爹；如果照做，两三代之后大王国自动碎成几十个芝麻小县，归朝廷郡县直管，彻底失去造反能力。\n"
            "金句：阴谋怕曝光，阳谋让你看着毒药也得抢着喝。"
        ),
    },
    {
        "id": "mai_lu_zhi_chu",
        "topic": "管仲买鹿制楚：用一堆不值钱的梅花鹿，不打一仗把第一强国楚国饿投降",
        "category": MysteryCategory.YANGMOU.value,
        "recommended_style": DirectorStyle.DARK_INK_CINEMA.value,
        "recommended_voice": MysteryVoicePreset.DEEP_STORYTELLER.value,
        "hook_preview": "春秋第一商战阳谋！齐国打不过楚国，管仲却只花钱买鹿，不到一年就逼得楚国自己投降！",
        "fact_notes": (
            "背景：楚国地大兵强，齐桓公想称霸硬拼必败。管仲用史上最早的金融/货币降维打击。\n"
            "阳谋步骤：齐国派大批商人去楚国高价收购活鹿，价格一路炒到平时十倍，并用真金白银结算；同时暗中把周边粮食悄悄囤光。\n"
            "无解结局：楚王以为抓住了发财风口，全国百姓丢下锄头不种地，全跑进深山抓鹿卖钱。一年后楚国粮仓见底、粮价暴涨十倍，齐国立刻封锁边境停止买鹿并断粮。楚国手握一堆铜钱却买不到一粒米，一战未打直接俯首称臣。\n"
            "现代映射：掏空对手实体产业、用泡沫诱导全民盲从，比真刀真枪更致命。"
        ),
    },
    {
        "id": "er_tao_sha_san_shi",
        "topic": "二桃杀三士：两颗桃子，如何让三个天下第一猛将当场集体自刎？",
        "category": MysteryCategory.YANGMOU.value,
        "recommended_style": DirectorStyle.CANDLELIGHT_COURT.value,
        "recommended_voice": MysteryVoicePreset.DEEP_STORYTELLER.value,
        "hook_preview": "齐景公想除掉三个连刺客都不敢惹的绝世猛将，晏婴没用一滴毒药，只端出两颗桃子，三人当场全死了！",
        "fact_notes": (
            "背景：公孙接、田开疆、古冶子三人武力通天、傲慢跋扈，连国君都忌惮，硬杀怕激起兵变。\n"
            "阳谋核心：晏婴请齐景公赐下两颗珍贵桃子，规则只有一句——“你们三人论功劳自己分，功劳大的吃”。\n"
            "人性链式崩塌：前两人急着夸功先抢走了两颗桃；第三人古冶子功劳最大却没分到，当场拔剑怒斥不公。前两人最看重名声颜面，自觉功不如人却抢桃，羞愤交加双双自刎还桃；古冶子见两位结义兄弟因自己而死，独活更不义，也跟着拔剑自刎。\n"
            "金句：当资源不够分，只要把“分配权”扔回人群，人性自己就会完成收割。"
        ),
    },
    {
        "id": "bei_jiu_shi_bing_quan",
        "topic": "杯酒释兵权：赵匡胤一顿酒局，让开国大将哭着交出兵权还要谢主隆恩",
        "category": MysteryCategory.YANGMOU.value,
        "recommended_style": DirectorStyle.CANDLELIGHT_COURT.value,
        "recommended_voice": MysteryVoicePreset.DEEP_STORYTELLER.value,
        "hook_preview": "同样是收回大将兵权，朱元璋杀了上万人，赵匡胤却只摆了一桌酒，大将们竟然哭着主动辞职！",
        "fact_notes": (
            "背景：赵匡胤自己就是黄袍加身兵变上位的，深知手下石守信等禁军将领随时也能复制这套操作。\n"
            "阳谋话术：酒过三巡屏退左右，赵匡胤叹气说“我当皇帝每天睡不着，不是不信你们，而是怕你们手下人贪图富贵，哪天把黄袍披在你们身上，你们想不当都不行”。\n"
            "利益置换：紧接着给出唯一退路——交出兵权，朝廷赏你们良田美宅、歌姬美酒，再结成儿女亲家，世世代代富贵平安。大将们瞬间听懂：不交就是死路，交了就是顶级富豪，第二天齐刷刷装病辞职。\n"
            "金句：最高级的博弈不是把人逼上绝路，而是把“你想要的结局”包装成他的唯一活路。"
        ),
    },
    {
        "id": "qi_huo_ke_ju",
        "topic": "吕不韦奇货可居：一个商人如何用三步天使投资，买下一整个大秦帝国？",
        "category": MysteryCategory.YANGMOU.value,
        "recommended_style": DirectorStyle.DARK_INK_CINEMA.value,
        "recommended_voice": MysteryVoicePreset.DEEP_STORYTELLER.value,
        "hook_preview": "卖珠宝利润十倍，炒地皮利润百倍，但两千年前有个商人算了一笔账：投资一个人，利润是整个天下！",
        "fact_notes": (
            "背景：秦国王子异人在赵国当人质，穷困潦倒毫无继承权，在所有人眼里都是废棋。\n"
            "阳谋三步：第一步抄底——吕不韦散尽家财包装异人，打通名士圈层；第二步精准攻心——花重金游说秦国太子最宠爱却无子的华阳夫人，击中她“色衰爱弛、老无所依”的致命焦虑，让她收异人为嫡子；第三步锁定回报——华阳夫人一句话立异人为继承人，异人登基后直接封吕不韦为相国、文信侯。\n"
            "金句：普通人抢热门风口，顶级玩家在所有人嫌弃的废墟里，提前买断下一轮规则。"
        ),
    },
    {
        "id": "kong_yin_an",
        "topic": "朱元璋为什么明知官员没贪污，还要借“空印案”一夜清洗全国官场？",
        "category": MysteryCategory.YANGMOU.value,
        "recommended_style": DirectorStyle.DARK_INK_CINEMA.value,
        "recommended_voice": MysteryVoicePreset.COLD_INVESTIGATOR.value,
        "hook_preview": "没贪一分钱，甚至是为了帮朝廷省时间，为什么朱元璋非要借一张空白盖章纸，血洗全国官场？",
        "fact_notes": (
            "背景：明初各地官员进京核对钱粮账目，路途遥远，一旦户部驳回重填来回要半年，于是官场形成潜规则——提前带几张盖好官印的空白文书，出错现场改。\n"
            "细思极恐的阳谋逻辑：朱元璋当然知道这是为了办事方便，但他真正恐惧的不是“方便”，而是全国官员居然能默契地绕过朝廷制度形成统一潜规则！今天敢用空印改账，明天就能用空印伪造军令。\n"
            "狠辣收割：借题发挥诛杀主印官、流放佐贰官，表面反腐，实则是给全天下官僚立规矩——规则的解释权只能攥在皇帝一个人手里。"
        ),
    },

    # ── 二、细思极恐历史冷知识（4 篇） ──────────────────────────────
    {
        "id": "wu_shi_san_ke",
        "topic": "古代“午时三刻”斩首：为什么绝不选清晨也不选半夜？真正原因让人后背发凉",
        "category": MysteryCategory.EERIE_TRIVIA.value,
        "recommended_style": DirectorStyle.MISTY_FOLKLORE.value,
        "recommended_voice": MysteryVoicePreset.EERIE_MIDNIGHT.value,
        "hook_preview": "古装剧天天喊“午时三刻开斩”，你以为只是为了图个阳气重？真正原因其实比鬼故事更狠！",
        "fact_notes": (
            "常见误解：很多人以为午时三刻（约11:45）只是阳气最旺镇压冤魂。\n"
            "三层细思极恐的现实真相：\n"
            "1. 生理击溃：中午阳光直射头顶，人影缩到最短，加上犯人一夜未眠、脱水曝晒，生理和心理防线彻底崩溃，减少临死反抗与暴动；\n"
            "2. 极致示众：菜市口中午人流最密，官府要的就是全城百姓抬头看清，把“震慑成本”压到最低、传播效果拉到最大；\n"
            "3. 最后一丝冷酷的“仁慈”与程序锁死：早上留给最后核验文书防错杀，一旦过午时三刻，刀下绝不留人——连老天爷都算进统治效率里。"
        ),
    },
    {
        "id": "liu_fang_san_qian_li",
        "topic": "古代流放三千里为什么比砍头还绝望？押解官路上说的规矩让人毛骨悚然",
        "category": MysteryCategory.EERIE_TRIVIA.value,
        "recommended_style": DirectorStyle.MISTY_FOLKLORE.value,
        "recommended_voice": MysteryVoicePreset.EERIE_MIDNIGHT.value,
        "hook_preview": "你以为古代判“流放三千里”是捡回一条命？其实进了流放队，很多人走不到一半就求着官差给个痛快！",
        "fact_notes": (
            "表面认知：流放是免死之刑，似乎比斩首幸运。\n"
            "细思极恐的真实流程：\n"
            "1. 肉体消耗：戴十几斤木枷铁链，在无公路、缺医少药的荒野日行五十里，酷暑严寒，官府发的那点口粮根本不够活命；\n"
            "2. 潜规则“杀威棒”与敲诈：路上每一站换押差都要孝敬钱，没钱的犯人半路“病死”只需官差一纸文书报销，根本没人追查；\n"
            "3. 最狠的是连坐迁徙与永世贱籍：到了宁古塔、岭南瘴气之地，子孙世代为奴为军户，连死后都回不了祖坟。流放不是放生，是用最慢的方式耗干一个家族。"
        ),
    },
    {
        "id": "gu_gong_leng_gong",
        "topic": "为什么故宫“冷宫”从来不对游客开放？背后的真相其实比传说更现实",
        "category": MysteryCategory.EERIE_TRIVIA.value,
        "recommended_style": DirectorStyle.MISTY_FOLKLORE.value,
        "recommended_voice": MysteryVoicePreset.COLD_INVESTIGATOR.value,
        "hook_preview": "去故宫逛了那么多遍，为什么你从来找不到写着“冷宫”的牌匾？其实真相压根不是闹鬼！",
        "fact_notes": (
            "反常识事实1：故宫历史上根本没有一座固定叫“冷宫”的宫殿！哪个偏僻院落关了失宠妃子，那里就是冷宫（比如明代乾西五所、清末珍妃被软禁的景祺阁北小院）。\n"
            "反常识事实2：为什么那些偏僻院落至今很少开放？第一，历代失宠之地本就常年无人修缮、采光极差、砖木潮湿腐朽，属于高危古建；第二，里面空空如也、没有任何珍宝陈列，却需要巨额安保与修缮成本。\n"
            "细思极恐的点：真正冷的从来不是房子，而是权力消失那一刻，全皇宫连修屋顶的瓦片都不再为你多花一文钱。"
        ),
    },
    {
        "id": "di_xue_ren_qin",
        "topic": "古代“滴血认亲”居然是彻头彻尾的伪科学！多少清白人就死在这一碗清水里？",
        "category": MysteryCategory.EERIE_TRIVIA.value,
        "recommended_style": DirectorStyle.CRIMSON_ARCHIVE.value,
        "recommended_voice": MysteryVoicePreset.COLD_INVESTIGATOR.value,
        "hook_preview": "古装剧最爱的“滴血认亲”，你以为真能验出亲生骨肉？现代医学一句话就能揭穿它的荒诞真相！",
        "fact_notes": (
            "科学真相：把两滴血滴进清水里，由于清水的渗透压极低，红细胞会迅速吸水胀破，不管是不是亲生父子，甚至人和鸡的血，滴进清水里大概率都会融在一起！\n"
            "更细思极恐的古代操盘：反过来，只要在碗里偷偷放一点点白矾、醋或盐改变酸碱度与渗透压，哪怕是亲生父子的血也能被人为操控“死活不融”。\n"
            "历史悲剧：古代多少豪门争产、宫廷构陷、冤假错案，就靠一碗被动过手脚的清水，堂而皇之地定了生死。"
        ),
    },

    # ── 三、成语 / 典故暗黑原意（3 篇） ────────────────────────────
    {
        "id": "san_ge_cheng_yu_truth",
        "topic": "你以为都在骂人的 3 个成语，翻开古籍原意其实让人背脊发凉",
        "category": MysteryCategory.IDIOM_TRUTH.value,
        "recommended_style": DirectorStyle.CRIMSON_ARCHIVE.value,
        "recommended_voice": MysteryVoicePreset.EERIE_MIDNIGHT.value,
        "hook_preview": "我们从小背到大的 3 个成语，其实意思全被篡改反了！看完原意你会发现古人有多毒辣！",
        "fact_notes": (
            "1. “衣冠禽兽”：明代原本是顶级夸奖！文官补服绣飞禽、武官补服绣走兽，只有穿得起官服的朝廷大员才配叫衣冠禽兽；后来官员腐败透顶，百姓反讽才变成骂人话。\n"
            "2. “无毒不丈夫”：原句其实是“量小非君子，无度不丈夫”（气度），被后人改成“毒”，硬生生把君子格局改成了黑化口号。\n"
            "3. “呆若木鸡”：出自《庄子》，原本形容顶级斗鸡高手气场内敛到极致，其他鸡看一眼就吓跑——最高级的强者，表面看起来最不动声色。"
        ),
    },
    {
        "id": "xiang_ru_yi_mo",
        "topic": "“相濡以沫”后半句才是真相：庄子当年写这句话，根本不是夸爱情有多甜！",
        "category": MysteryCategory.IDIOM_TRUTH.value,
        "recommended_style": DirectorStyle.DARK_INK_CINEMA.value,
        "recommended_voice": MysteryVoicePreset.EERIE_MIDNIGHT.value,
        "hook_preview": "婚礼上人人爱说“相濡以沫”，可如果你读过庄子紧跟着的下半句，可能会瞬间笑不出来！",
        "fact_notes": (
            "原句出自《庄子·大宗师》：“泉涸，鱼相与处于陆，相呴以湿，相濡以沫，不如相忘于江湖。”\n"
            "残酷真相：两条鱼只有在河水彻底干涸、马上要一起晒死在泥坑里的绝境下，才会用最后一点口水互相续命。\n"
            "庄子的冷酷清醒：这从来不是歌颂浪漫，而是无奈的求生悲剧；比起在泥潭里抱团熬命，各自游回广阔江湖、哪怕互不相认，才是真正的自由与生路。"
        ),
    },
    {
        "id": "san_si_er_hou_xing",
        "topic": "“三思而后行”被删掉的下半句：孔子当年其实在暗讽他算计太多！",
        "category": MysteryCategory.IDIOM_TRUTH.value,
        "recommended_style": DirectorStyle.CRIMSON_ARCHIVE.value,
        "recommended_voice": MysteryVoicePreset.COLD_INVESTIGATOR.value,
        "hook_preview": "从小长辈都教我们“三思而后行”，但你可能不知道，孔子听完这句话后直接泼了一盆冷水！",
        "fact_notes": (
            "原文出自《论语·公冶长》：“季文子三思而后行。子闻之，曰：‘再，斯可矣。’”\n"
            "职场与人性真相：季文子每次做决定都要反复盘算三次。孔子说：想两次就够了！为什么？第一遍想利弊，第二遍想风险，想到第三遍时，大多已经不是为了把事做好，而是在算计私心、找借口退缩、或者完美甩锅。\n"
            "金句：过度权衡利弊的人，最后往往既赢不了大局，也交不到真心。"
        ),
    },

    # ── 四、古代离谱偏门与人性局（3 篇） ────────────────────────────
    {
        "id": "ancient_weird_jobs",
        "topic": "古代最暴利的 3 个冷门偏门职业：干一单吃三年，但没人敢让亲儿子接班",
        "category": MysteryCategory.ANCIENT_WEIRD.value,
        "recommended_style": DirectorStyle.DARK_INK_CINEMA.value,
        "recommended_voice": MysteryVoicePreset.DEEP_STORYTELLER.value,
        "hook_preview": "古代有 3 个暴利冷门行当，干一单够普通人吃三年，但老行家临死前却严禁儿子入行！",
        "fact_notes": (
            "1. 刽子手：不只领官府俸禄，富贵犯人家属为了留个全尸少受苦，会提前塞重金买“快刀”，一单堪比小官半年俸禄，但行规讲究“杀满九十九人必须金盆洗手”，且常年受世人忌讳。\n"
            "2. 仵作（古代法医）：虽列贱籍、子孙三代不能考科举，但掌握命案生死鉴定权，豪门大户暗中打点极厚，一念之间可定冤案。\n"
            "3. 牙人（古代顶级中介）：掌握官府盐茶马匹或人口房产交易抽成，信息差暴利惊人，却最容易在朝局变动时被当替罪羊抄家。\n"
            "金句：所有来钱太快的偏门，背后早就用命运标好了暗价。"
        ),
    },
    {
        "id": "ancient_banknote_security",
        "topic": "古代一张银票凭什么值几万两白银？看懂它的暗黑防伪术，骗子直接绝望",
        "category": MysteryCategory.ANCIENT_WEIRD.value,
        "recommended_style": DirectorStyle.CRIMSON_ARCHIVE.value,
        "recommended_voice": MysteryVoicePreset.COLD_INVESTIGATOR.value,
        "hook_preview": "古代没有验钞机也没有防伪水印，一张薄薄的银票凭什么能换几万两真金白银，骗子还不敢造假？",
        "fact_notes": (
            "四大防伪狠招：\n"
            "1. 绝密专用纸与徽墨：明清大票号（如日昇昌）采用独家定制的特殊桑皮纸和保密印泥，市面上根本买不到同款原料；\n"
            "2. 动态暗号密码：票面金额和日期用“密押诗句”加密（如“谨防假票冒取，勿忘细视书章”对应月份数字），每个月甚至不同分号暗号都在变，外人抄都抄不对；\n"
            "3. 微雕骑缝印与笔迹暗记：专人毛笔手写加骑缝钢印，连墨迹轻重都故意留暗错字防伪；\n"
            "4. 终极法律威慑：大明宝钞上直接印着一行血淋淋的警告——“伪造者斩，告捕者赏银二百五十两，仍给犯人财产”！发动全民举报，谁敢造假先被邻居卖了。"
        ),
    },
    {
        "id": "mian_si_jin_pai",
        "topic": "为什么古代皇帝爱赏赐“免死金牌”，真到了砍头那天却几乎一张都不管用？",
        "category": MysteryCategory.ANCIENT_WEIRD.value,
        "recommended_style": DirectorStyle.CANDLELIGHT_COURT.value,
        "recommended_voice": MysteryVoicePreset.DEEP_STORYTELLER.value,
        "hook_preview": "你以为拿到皇帝御赐的“免死金牌”就能横着走？翻完二十四史才发现，拿到它的人反而死得最快！",
        "fact_notes": (
            "残酷真相：\n"
            "1. 金牌背面早藏着一行小字免责条款——“除谋反大逆外，恕死若干次”。只要皇帝真想杀你，随便安一个“谋反/结党”的罪名，免死金牌瞬间变废铁；\n"
            "2. 明初朱元璋赏给李善长、蓝玉等开国功臣几十块丹书铁券，结果几乎全被以谋反罪清零，真正善终的屈指可数；\n"
            "3. 细思极恐的本质：免死金牌根本不是给臣子的护身符，而是皇帝的“安抚麻醉剂”——让你以为自己安全了、放松警惕、甚至飘起来犯错，真要收网时，连反抗的准备都没有。"
        ),
    },
]


def list_viral_topics(category: str = "") -> list[dict[str, Any]]:
    if not category or category == "all":
        return list(VIRAL_MYSTERY_TOPICS)
    return [item for item in VIRAL_MYSTERY_TOPICS if item["category"] == category]


def get_viral_topic_by_id(topic_id: str) -> dict[str, Any] | None:
    for item in VIRAL_MYSTERY_TOPICS:
        if item["id"] == topic_id:
            return item
    return None
