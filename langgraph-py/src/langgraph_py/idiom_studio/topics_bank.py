"""`idiom_studio.topics_bank` — 16 篇家喻户晓「历史名人 × 经典成语由来」爆款选题库。

每篇选题自带：
- `idiom` / `pinyin` / `celebrity` / `dynasty` / `source`：权威成语档案元数据
- `category` / `recommended_style` / `recommended_voice`：最佳国风画风与说书人音色
- `hook_preview`：前 3 秒名人反常识暴击开场
- `literal_breakdown`：成语逐字白话拆解（用于 decode 幕毛笔砸屏动画）
- `fact_notes`：经核实的史料细节，防止 AI 编造野史
"""

from __future__ import annotations

from typing import Any

from .schemas import IdiomCategory, IdiomDirectorStyle, IdiomVoicePreset

VIRAL_IDIOM_TOPICS: list[dict[str, Any]] = [
    # ── 一、名将燃战与绝境翻盘（4 篇） ────────────────────────────────────
    {
        "id": "po_fu_chen_zhou",
        "idiom": "破釜沉舟",
        "pinyin": "pò fǔ chén zhōu",
        "celebrity": "项羽",
        "dynasty": "秦末楚汉",
        "source": "《史记·项羽本纪》",
        "topic": "项羽·破釜沉舟：25岁刚过河就砸锅沉船，凭什么一战打垮大秦主力？",
        "category": IdiomCategory.BATTLE_GLORY.value,
        "recommended_style": IdiomDirectorStyle.EPIC_CRIMSON_GOLD.value,
        "recommended_voice": IdiomVoicePreset.EPIC_STORYTELLER.value,
        "hook_preview": "刚渡过河去打硬仗，25岁的项羽却下令把自己的船全凿沉、饭锅全砸烂！",
        "original_meaning": "砸碎饭锅、凿沉渡船，断绝退路以示必死决战。",
        "modern_meaning": "比喻下定最大决心，不留后路、拼尽全力一搏。",
        "literal_breakdown": [
            {"term": "破釜", "meaning": "砸烂做饭的铁锅"},
            {"term": "沉舟", "meaning": "凿沉渡河的木船"},
        ],
        "fact_notes": (
            "时间与战役：公元前207年（秦二世三年）巨鹿之战。秦将王离、章邯重兵围困赵国巨鹿，十余路诸侯援军畏惧秦军威名，全部作壁上观不敢出战。\n"
            "关键决定：年仅25岁的项羽率楚军渡过漳水后，下令“皆沉船，破釜甑，烧庐舍，持三日粮”，向全军明示必死无还心。\n"
            "震撼结局：楚军无一退路、以一当十，九战九捷大破秦军主力；战后诸侯将领入辕门见项羽，“无不膝行而前，莫敢仰视”，项羽一战封神成为诸侯上将军。"
        ),
    },
    {
        "id": "bei_shui_yi_zhan",
        "idiom": "背水一战",
        "pinyin": "bèi shuǐ yī zhàn",
        "celebrity": "韩信",
        "dynasty": "秦末楚汉",
        "source": "《史记·淮阴侯列传》",
        "topic": "韩信·背水一战：兵书明令禁止的死阵，兵仙怎么用3万人吃掉20万赵军？",
        "category": IdiomCategory.BATTLE_GLORY.value,
        "recommended_style": IdiomDirectorStyle.EPIC_CRIMSON_GOLD.value,
        "recommended_voice": IdiomVoicePreset.EPIC_STORYTELLER.value,
        "hook_preview": "兵书明写着绝对不能背靠大河列阵，兵仙韩信却故意把士兵逼到水边绝境！",
        "original_meaning": "背靠大河摆阵无路可退，激发死战并配合奇兵奇袭。",
        "modern_meaning": "比喻处于绝境中拼死决战，也常指破釜沉舟的最后拼搏。",
        "literal_breakdown": [
            {"term": "背水", "meaning": "背靠大河断绝退路"},
            {"term": "一战", "meaning": "拼死决出胜负"},
        ],
        "fact_notes": (
            "时间与战役：公元前204年井陉之战。韩信仅带数万新兵攻打号称二十万的赵军主力（陈余统帅）。\n"
            "神级布局：韩信一边派一万人背靠绵蔓水列“背水阵”，引诱赵军嘲笑并倾巢出动；另一边早已暗派两千轻骑藏在山后，每人拿一面汉军红旗。\n"
            "经典反转：背水汉军无路可退死战到底，赵军久攻不下想退回大营，回头却发现满营插满汉军红旗，以为赵王已被俘，瞬间全军溃散。韩信笑道：“陷之死地而后生，置之亡地而后存。”"
        ),
    },
    {
        "id": "wo_xin_chang_dan",
        "idiom": "卧薪尝胆",
        "pinyin": "wò xīn cháng dǎn",
        "celebrity": "勾践",
        "dynasty": "春秋时期",
        "source": "《史记·越王勾践世家》",
        "topic": "勾践·卧薪尝胆：堂堂国君每天睡前先舔一口苦胆，忍了10年怎么绝杀吴国？",
        "category": IdiomCategory.BATTLE_GLORY.value,
        "recommended_style": IdiomDirectorStyle.EPIC_CRIMSON_GOLD.value,
        "recommended_voice": IdiomVoicePreset.EPIC_STORYTELLER.value,
        "hook_preview": "堂堂一国之君，每天吃饭睡觉前都要先舔一口生苦胆，他是自虐还是憋大招？",
        "original_meaning": "睡在柴草上、餐前尝苦胆，时刻提醒自己不忘亡国之耻。",
        "modern_meaning": "形容刻苦自励、隐忍发愤，以图东山再起。",
        "literal_breakdown": [
            {"term": "卧薪", "meaning": "睡在粗糙柴草之上"},
            {"term": "尝胆", "meaning": "饭前舔尝悬垂苦胆"},
        ],
        "fact_notes": (
            "背景：春秋末年吴越争霸，越王勾践战败被围会稽山，被迫入吴国为奴三年，喂马扫地受尽屈辱才换来放归。\n"
            "自励细节：回国后勾践拒绝享受，在房梁悬一颗苦胆，坐卧必仰视、饮食必先尝，自问“汝忘会稽之耻邪？”（注：尝胆见于《史记》，卧薪由宋代苏轼等文人合称流传）。\n"
            "终局逆转：勾践与百姓同耕同织，十年生聚、十年教训，趁吴王夫差北上争霸国力空虚之际一举灭吴称霸。"
        ),
    },
    {
        "id": "tui_bi_san_she",
        "idiom": "退避三舍",
        "pinyin": "tuì bì sān shè",
        "celebrity": "晋文公重耳",
        "dynasty": "春秋时期",
        "source": "《左传·僖公二十三年》",
        "topic": "晋文公·退避三舍：战场主动后撤九十里，不是认怂而是兑现19年前的饭局承诺！",
        "category": IdiomCategory.BATTLE_GLORY.value,
        "recommended_style": IdiomDirectorStyle.WARM_COURT_DRAMA.value,
        "recommended_voice": IdiomVoicePreset.WARM_HISTORIAN.value,
        "hook_preview": "两军阵前还没开打，晋文公突然下令全军后撤九十里，你以为他怕了？大错特错！",
        "original_meaning": "晋文公兑现流亡时的诺言，与楚军交战前主动后撤九十里。",
        "modern_meaning": "比喻主动退让回避冲突，有时也含以退为进之智。",
        "literal_breakdown": [
            {"term": "退避", "meaning": "主动后撤避让锋芒"},
            {"term": "三舍", "meaning": "古行军一舍三十里，三舍即九十里"},
        ],
        "fact_notes": (
            "前情承诺：晋公子重耳流亡十九年受尽冷眼，唯独楚成王设宴款待。席间楚王试探将来如何报答，重耳立誓：若他日晋楚兵戎相见，晋军必退避三舍（九十里）。\n"
            "城濮实战：公元前632年晋楚城濮之战，已是晋国国君的晋文公果真下令后撤九十里。\n"
            "双赢阳谋：一退既占尽“守信报恩”的道义制高点，又成功诱使轻敌傲慢的楚军主帅子玉孤军冒进，最终晋军大破楚军，重耳确立春秋霸主地位。"
        ),
    },
    # ── 二、智者奇谋与顶级情商（4 篇） ────────────────────────────────────
    {
        "id": "wang_mei_zhi_ke",
        "idiom": "望梅止渴",
        "pinyin": "wàng méi zhǐ kě",
        "celebrity": "曹操",
        "dynasty": "东汉末年三国",
        "source": "《世说新语·假谲》",
        "topic": "曹操·望梅止渴：大军快渴死在荒野，曹操没找一滴水，靠一句话救活全军！",
        "category": IdiomCategory.WIT_STRATEGY.value,
        "recommended_style": IdiomDirectorStyle.WARM_COURT_DRAMA.value,
        "recommended_voice": IdiomVoicePreset.WITTY_SCHOLAR.value,
        "hook_preview": "烈日下几万大军渴得走不动道，曹操手里一滴水没有，却只靠一张嘴就救了全军！",
        "original_meaning": "曹操虚指前方有大梅林，士兵想象酸梅口中生津得以解渴前行。",
        "modern_meaning": "原指巧妙心理激励，今常比喻用空想安慰自己（画饼充饥）。",
        "literal_breakdown": [
            {"term": "望梅", "meaning": "遥望想象酸甜梅林"},
            {"term": "止渴", "meaning": "口中生津暂解干渴"},
        ],
        "fact_notes": (
            "历史场景：曹操率军长途行军迷失水源，烈日当空，士兵干渴难耐、士气崩溃，眼看走不出荒野。\n"
            "心理奇谋：曹操骑马挥鞭指向前方高喊：“前有大梅林，饶子，甘酸可以解渴！”\n"
            "生理奇效：士兵一听“甘酸”二字，条件反射满嘴流口水（口皆出水），瞬间恢复力气加快脚步，终于撑到真正的水源地。"
        ),
    },
    {
        "id": "san_gu_mao_lu",
        "idiom": "三顾茅庐",
        "pinyin": "sān gù máo lú",
        "celebrity": "刘备 / 诸葛亮",
        "dynasty": "东汉末年三国",
        "source": "诸葛亮《出师表》/《三国志·诸葛亮传》",
        "topic": "诸葛亮·三顾茅庐：46岁刘备顶风冒雪跑三趟，27岁诸葛亮凭啥这么大面子？",
        "category": IdiomCategory.WIT_STRATEGY.value,
        "recommended_style": IdiomDirectorStyle.WARM_COURT_DRAMA.value,
        "recommended_voice": IdiomVoicePreset.WARM_HISTORIAN.value,
        "hook_preview": "46岁的老板亲自跑三趟求一个27岁年轻人上班，诸葛亮到底凭什么这么大架子？",
        "original_meaning": "刘备三次亲赴卧龙岗茅屋拜访，诚邀诸葛亮出山辅佐。",
        "modern_meaning": "形容真心实意、反复诚恳地礼聘贤才。",
        "literal_breakdown": [
            {"term": "三顾", "meaning": "三次亲自登门拜访"},
            {"term": "茅庐", "meaning": "诸葛亮隐居的简陋草屋"},
        ],
        "fact_notes": (
            "史实出处：《三国志》载“先帝不以臣卑鄙，猥自枉屈，三顾臣于草庐之中”。刘备屡败寄人篱下，听闻“卧龙”诸葛亮奇才，不顾年长近二十岁，三次亲往隆中请教。\n"
            "一席定乾坤：第三次相见，27岁的诸葛亮一开口便拿出千古名篇《隆中对》，精准规划“先取荆州、再取益州、联吴抗曹、三分天下”的战略蓝图。\n"
            "历史意义：不仅成就“如鱼得水”的君臣佳话，更定下后来三国鼎立的基本盘。"
        ),
    },
    {
        "id": "bei_jiu_shi_bing_quan",
        "idiom": "杯酒释兵权",
        "pinyin": "bēi jiǔ shì bīng quán",
        "celebrity": "赵匡胤",
        "dynasty": "北宋初年",
        "source": "《宋史·石守信传》",
        "topic": "赵匡胤·杯酒释兵权：一顿酒局没流一滴血，开国大将为何笑着交出兵权？",
        "category": IdiomCategory.WIT_STRATEGY.value,
        "recommended_style": IdiomDirectorStyle.WARM_COURT_DRAMA.value,
        "recommended_voice": IdiomVoicePreset.WARM_HISTORIAN.value,
        "hook_preview": "别人收回兵权杀得血流成河，宋太祖赵匡胤只请喝了顿酒，大将们竟抢着辞职！",
        "original_meaning": "宋太祖在酒宴上温和劝退禁军将领，和平收回军权。",
        "modern_meaning": "比喻用温和、给足利益与体面的方式化解权力矛盾。",
        "literal_breakdown": [
            {"term": "杯酒", "meaning": "一桌推心置腹的酒宴"},
            {"term": "释兵权", "meaning": "自愿交出手中军权"},
        ],
        "fact_notes": (
            "背景：建隆二年（961年），靠陈桥兵变“黄袍加身”上位的赵匡胤，深知手下石守信等禁军大将随时可能被部下拥立兵变。\n"
            "顶级话术：酒酣屏退侍从，赵匡胤叹息当皇帝夜不能寐，点破“就算你们忠心，万一你们手下贪图富贵，把黄袍披在你们身上怎么办？”\n"
            "体面交换：紧接着给出丰厚退路——交出兵权，回地方享良田美宅、歌姬美酒，再结儿女亲家世代富贵。次日大将们纷纷称病交权，零流血结束五代十国武人乱政。"
        ),
    },
    {
        "id": "mao_sui_zi_jian",
        "idiom": "毛遂自荐",
        "pinyin": "máo suì zì jiàn",
        "celebrity": "毛遂",
        "dynasty": "战国时期",
        "source": "《史记·平原君虞卿列传》",
        "topic": "毛遂·毛遂自荐：坐了3年冷板凳的小透明，怎么靠一句话抢到顶流项目？",
        "category": IdiomCategory.WIT_STRATEGY.value,
        "recommended_style": IdiomDirectorStyle.WARM_COURT_DRAMA.value,
        "recommended_voice": IdiomVoicePreset.WITTY_SCHOLAR.value,
        "hook_preview": "坐了整整三年冷板凳没人认识，他却主动站出来说“带上我”，还当场把老板怼服了！",
        "original_meaning": "战国门客毛遂在危急关头主动自我推荐，出使楚国大获全胜。",
        "modern_meaning": "比喻勇敢自我推荐、主动争取展示才能的机会（褒义）。",
        "literal_breakdown": [
            {"term": "毛遂", "meaning": "赵国平原君门下隐忍三年的门客"},
            {"term": "自荐", "meaning": "主动站出来推荐自己"},
        ],
        "fact_notes": (
            "危机背景：公元前257年秦军围攻赵都邯郸，平原君挑选20名文武门客去楚国求救，挑来挑去差一人。\n"
            "高能金句：坐了三年冷板凳的毛遂主动请缨。平原君质疑：“贤士如锥处囊中，早该脱颖而出，你来三年我怎么没听过你？”毛遂金句反杀：“我今天就请求进你的口袋！早让我进去，早就整根透出来了（脱颖而出）！”\n"
            "一战封神：到了楚国，谈判从早僵到中午，毛遂按剑登堂力陈利害，当场说服楚王歃血为盟出兵救赵，同时诞生了“毛遂自荐”和“脱颖而出”两大成语。"
        ),
    },
    # ── 三、文豪名士与风流逸事（4 篇） ────────────────────────────────────
    {
        "id": "dong_chuang_kuai_xu",
        "idiom": "东床快婿",
        "pinyin": "dōng chuáng kuài xù",
        "celebrity": "王羲之",
        "dynasty": "东晋时期",
        "source": "《世说新语·雅量》",
        "topic": "王羲之·东床快婿：相亲时别人都在装斯文，只有他敞着肚子吃烧饼反倒中头彩！",
        "category": IdiomCategory.LITERARY_TALENT.value,
        "recommended_style": IdiomDirectorStyle.INK_JADE_SCROLL.value,
        "recommended_voice": IdiomVoicePreset.WITTY_SCHOLAR.value,
        "hook_preview": "豪门相亲现场，别人全在拼命装斯文，只有一位小伙敞着肚子躺床上啃烧饼，结果被一眼相中！",
        "original_meaning": "太尉郗鉴挑女婿，看中在东床坦腹吃饼、毫不做作的王羲之。",
        "modern_meaning": "用作称赞别人家优秀、称心如意的女婿的敬辞。",
        "literal_breakdown": [
            {"term": "东床", "meaning": "王羲之坦腹独卧的东边榻床"},
            {"term": "快婿", "meaning": "令人称心满意的好女婿"},
        ],
        "fact_notes": (
            "趣闻场景：东晋权臣太尉郗鉴想给女儿选夫婿，派门生到名门王导府上挑选王家子弟。\n"
            "反差名场面：王家子弟听说豪门来挑女婿，个个正襟危坐、极力表现端庄；唯独年轻的王羲之毫不在意，解开衣襟露着肚子躺在东边床上大口吃胡饼，跟没事人一样。\n"
            "神级慧眼：门生回去汇报说“东床那个年轻人最没规矩”，郗鉴一拍大腿笑道：“这正是我要找的真性情好女婿！”于是把女儿嫁给了后来名垂千古的“书圣”王羲之。"
        ),
    },
    {
        "id": "ru_mu_san_fen",
        "idiom": "入木三分",
        "pinyin": "rù mù sān fēn",
        "celebrity": "王羲之",
        "dynasty": "东晋时期",
        "source": "张怀瓘《书断》",
        "topic": "王羲之·入木三分：毛笔字透进木板三层，书圣的笔力到底有多惊人？",
        "category": IdiomCategory.LITERARY_TALENT.value,
        "recommended_style": IdiomDirectorStyle.INK_JADE_SCROLL.value,
        "recommended_voice": IdiomVoicePreset.WARM_HISTORIAN.value,
        "hook_preview": "用软毛笔在木板上写字，工匠拿刀刮了三层居然还有墨迹，这到底是怎么做到的？",
        "original_meaning": "王羲之在祭祀木板上题字，墨汁竟渗入木头三分深。",
        "modern_meaning": "原形容书法笔力雄健，今多比喻议论或刻画非常深刻透彻。",
        "literal_breakdown": [
            {"term": "入木", "meaning": "墨迹深深渗入木板肌理"},
            {"term": "三分", "meaning": "古寸之三，形容笔力极深"},
        ],
        "fact_notes": (
            "典故细节：东晋皇帝要举行北郊祭祀，请“书圣”王羲之把祝辞写在木板上，再交给工匠雕刻。\n"
            "惊人一幕：工匠拿起刻刀一层一层削木头，惊呆了——王羲之的墨汁竟然笔力雄浑、深深渗入木头纹理达三分深！\n"
            "语义演变：最初专赞书法刚劲有力，后来引申为看问题、写文章、刻画人物“一针见血、深刻透彻”。"
        ),
    },
    {
        "id": "qi_bu_cheng_shi",
        "idiom": "七步成诗",
        "pinyin": "qī bù chéng shī",
        "celebrity": "曹植",
        "dynasty": "三国曹魏",
        "source": "《世说新语·文学》",
        "topic": "曹植·七步成诗：走七步写不出诗就要掉脑袋，史上最窒息的兄弟考题！",
        "category": IdiomCategory.LITERARY_TALENT.value,
        "recommended_style": IdiomDirectorStyle.WARM_COURT_DRAMA.value,
        "recommended_voice": IdiomVoicePreset.WARM_HISTORIAN.value,
        "hook_preview": "亲哥哥当了皇帝，逼你在走完七步前写出一首诗，写不出当场砍头——换你慌不慌？",
        "original_meaning": "曹丕借机刁难曹植限七步作诗，曹植当场吟出《七步诗》自救。",
        "modern_meaning": "形容才思极其敏捷，出口成章、文采过人。",
        "literal_breakdown": [
            {"term": "七步", "meaning": "仅仅迈出七步的极短时间"},
            {"term": "成诗", "meaning": "即兴吟成千古名篇"},
        ],
        "fact_notes": (
            "窒息现场：魏文帝曹丕继位后猜忌才华横溢的弟弟曹植，命他在走完七步之内作出一首诗，不成即行大法。\n"
            "绝境佳作：曹植边走边吟：“煮豆持作羹，漉菽以为汁。萁在釜下燃，豆在釜中泣。本自同根生，相煎何太急！”（后世亦流传四句简本）。\n"
            "动人结局：借豆箕煮豆暗喻兄弟相残，字字诛心，连曹丕听完都满面惭愧，最终放了曹植一马。"
        ),
    },
    {
        "id": "luo_yang_zhi_gui",
        "idiom": "洛阳纸贵",
        "pinyin": "luò yáng zhǐ guì",
        "celebrity": "左思",
        "dynasty": "西晋时期",
        "source": "《晋书·左思传》",
        "topic": "左思·洛阳纸贵：熬了10年被名流群嘲，一篇文章怎么把首都纸价炒上天？",
        "category": IdiomCategory.LITERARY_TALENT.value,
        "recommended_style": IdiomDirectorStyle.INK_JADE_SCROLL.value,
        "recommended_voice": IdiomVoicePreset.WITTY_SCHOLAR.value,
        "hook_preview": "一篇文章刚发出来，居然让整个首都的纸张断货涨价，这才是古代第一顶流爆款！",
        "original_meaning": "左思耗时十年写成《三都赋》，洛阳豪门争相传抄导致纸价飞涨。",
        "modern_meaning": "比喻著作风行一时、广为流传、供不应求。",
        "literal_breakdown": [
            {"term": "洛阳", "meaning": "西晋繁华都城洛阳"},
            {"term": "纸贵", "meaning": "人人抄书导致纸张脱销涨价"},
        ],
        "fact_notes": (
            "十年磨剑：西晋寒门文人左思相貌平平、不善言辞，立志写《三都赋》。名流陆机听说后笑称“写出来也只配拿去盖酱缸”。\n"
            "极度较真：左思闭门十年，家里门庭、篱笆甚至茅厕都挂满纸笔，想到好词立刻记下，反复考证地理物产。\n"
            "口碑逆袭：《三都赋》问世后经大学者皇甫谧作序推荐，连曾嘲笑他的陆机读完都彻底折服不敢动笔；全洛阳豪贵纷纷花重金买纸传抄，直接把首都纸价推上天。"
        ),
    },
    # ── 四、逆袭成长与格局胸怀（4 篇） ────────────────────────────────────
    {
        "id": "fu_jing_qing_zui",
        "idiom": "负荆请罪",
        "pinyin": "fù jīng qǐng zuì",
        "celebrity": "廉颇 / 蔺相如",
        "dynasty": "战国时期",
        "source": "《史记·廉颇蔺相如列传》",
        "topic": "廉颇蔺相如·负荆请罪：百战老将光着膀子背荆条登门认错，这才是顶级大格局！",
        "category": IdiomCategory.GROWTH_VIRTUE.value,
        "recommended_style": IdiomDirectorStyle.DAWN_HERO_CINEMA.value,
        "recommended_voice": IdiomVoicePreset.WARM_HISTORIAN.value,
        "hook_preview": "战功赫赫的老将军，为什么光着膀子、背着带刺的荆条跪在文官门口求打？",
        "original_meaning": "廉颇得知蔺相如忍让是为国家大局，脱衣背荆条登门谢罪。",
        "modern_meaning": "形容真心诚意主动承认错误，请求对方责罚原谅。",
        "literal_breakdown": [
            {"term": "负荆", "meaning": "光背扛着带刺的荆条"},
            {"term": "请罪", "meaning": "诚恳登门认错求责罚"},
        ],
        "fact_notes": (
            "矛盾升级：蔺相如因完璧归赵、渑池之会官位高于老将廉颇，廉颇不服放话见一次羞辱一次。蔺相如却处处避让，连马车在街上相遇都主动拐进小巷。\n"
            "破局名言：门客以为蔺相如胆小，他正色道：“我连秦王都不怕，怎会怕廉将军？强秦不敢打赵国，就因我二人同在。两虎相斗，必有一伤，我是先国家之急而后私仇！”\n"
            "千古佳话：廉颇听闻羞愧难当，肉袒负荆登门请罪，二人结成“刎颈之交”，护住赵国多年安宁。"
        ),
    },
    {
        "id": "gua_mu_xiang_dai",
        "idiom": "刮目相待",
        "pinyin": "guā mù xiāng dài",
        "celebrity": "吕蒙",
        "dynasty": "三国东吴",
        "source": "《三国志·吴书·吕蒙传》注引《江表传》",
        "topic": "吕蒙·刮目相待：被吐槽只有蛮力的武将，偷偷读书几年惊呆顶级谋士鲁肃！",
        "category": IdiomCategory.GROWTH_VIRTUE.value,
        "recommended_style": IdiomDirectorStyle.DAWN_HERO_CINEMA.value,
        "recommended_voice": IdiomVoicePreset.WITTY_SCHOLAR.value,
        "hook_preview": "被老板嫌弃没文化的大老粗，默默苦读几年，一张嘴竟把顶级谋士聊得目瞪口呆！",
        "original_meaning": "吴将吕蒙听孙权劝学后学识大进，让鲁肃擦亮眼睛重新看待。",
        "modern_meaning": "指别人进步巨大，要用全新的眼光看待，不能停留在老印象里。",
        "literal_breakdown": [
            {"term": "刮目", "meaning": "揉擦眼睛、换全新眼光"},
            {"term": "相待", "meaning": "重新审视与敬重看待"},
        ],
        "fact_notes": (
            "起点逆袭：东吴大将吕蒙早年行伍出身不爱读书，孙权劝他“当涂掌事，不可不学”，并非要考博士，而是“涉猎见往事耳”。\n"
            "惊艳重逢：吕蒙从此发愤苦读，学识突飞猛进。数年后名士鲁肃路过，原以为他还只是“吴下阿蒙”，一席谈论国家大计却被吕蒙的谋略彻底折服。\n"
            "励志金句：鲁肃拍着他背赞叹“非复吴下阿蒙”，吕蒙豪气回应：“士别三日，即更刮目相待！”"
        ),
    },
    {
        "id": "wen_ji_qi_wu",
        "idiom": "闻鸡起舞",
        "pinyin": "wén jī qǐ wǔ",
        "celebrity": "祖逖",
        "dynasty": "东晋时期",
        "source": "《晋书·祖逖传》",
        "topic": "祖逖·闻鸡起舞：半夜听见荒鸡叫立刻踢醒室友练剑，古代最狠自律天花板！",
        "category": IdiomCategory.GROWTH_VIRTUE.value,
        "recommended_style": IdiomDirectorStyle.DAWN_HERO_CINEMA.value,
        "recommended_voice": IdiomVoicePreset.EPIC_STORYTELLER.value,
        "hook_preview": "半夜三更听见公鸡打鸣，别人都嫌晦气，他却一脚踢醒室友冲到院里练剑！",
        "original_meaning": "祖逖与刘琨半夜听见鸡鸣便起身舞剑，立志报效国家。",
        "modern_meaning": "形容有志之士抓紧时间、刻苦自励、坚持不懈。",
        "literal_breakdown": [
            {"term": "闻鸡", "meaning": "听见半夜公鸡鸣叫"},
            {"term": "起舞", "meaning": "立刻起身拔剑苦练"},
        ],
        "fact_notes": (
            "时代背景：西晋末年天下大乱，年轻的祖逖和好友刘琨同床而眠，常彻夜畅谈报国之志。\n"
            "自律名场面：一夜半夜荒鸡啼鸣（古人认为半夜鸡叫不吉利），祖逖却一脚踢醒刘琨笑道：“此非恶声也！”两人立刻起身披衣到庭院中拔剑对练。\n"
            "梦想照进现实：常年苦练成就过人胆识，后来祖逖果然率军“中流击楫”北伐收复大片失地，成为千古名将。"
        ),
    },
    {
        "id": "tie_chu_mo_zhen",
        "idiom": "铁杵磨针",
        "pinyin": "tiě chǔ mó zhēn",
        "celebrity": "李白",
        "dynasty": "唐代",
        "source": "宋·祝穆《方舆胜览》",
        "topic": "李白·铁杵磨针：诗仙小时候居然也逃学？河边一位老奶奶一句话点醒千古天才！",
        "category": IdiomCategory.GROWTH_VIRTUE.value,
        "recommended_style": IdiomDirectorStyle.INK_JADE_SCROLL.value,
        "recommended_voice": IdiomVoicePreset.WARM_HISTORIAN.value,
        "hook_preview": "你知道吗？连大名鼎鼎的诗仙李白，小时候居然也嫌读书枯燥偷偷溜出去玩！",
        "original_meaning": "少年李白遇老妇磨铁棒成绣花针，深受触动折返苦读成才。",
        "modern_meaning": "比喻只要有恒心、肯下苦功夫，再难的事也能做成功。",
        "literal_breakdown": [
            {"term": "铁杵", "meaning": "粗重的铁棒"},
            {"term": "磨针", "meaning": "一点点磨成细小绣花针"},
        ],
        "fact_notes": (
            "传说场景：相传少年李白在四川象耳山读书，觉得枯燥想中途放弃，偷偷下山溜达。\n"
            "河边点化：路过一条小溪，见一位白发老奶奶正拿一根粗铁棒在石头上一下下磨。李白好奇问在干嘛，老奶奶淡定答道：“磨成绣花针。”\n"
            "幡然醒悟：李白惊叹铁棒这么粗怎么磨得成，老奶奶回一句“只要功夫深，铁杵磨成针”。少年李白瞬间被点醒，立刻掉头回山发愤苦读，终成一代诗仙。"
        ),
    },
]


def list_viral_idiom_topics(category: str | None = None) -> list[dict[str, Any]]:
    if not category or category == "all":
        return list(VIRAL_IDIOM_TOPICS)
    return [item for item in VIRAL_IDIOM_TOPICS if item["category"] == category]


def find_idiom_topic_meta(topic_or_idiom: str) -> dict[str, Any] | None:
    q = (topic_or_idiom or "").strip()
    if not q:
        return None
    for item in VIRAL_IDIOM_TOPICS:
        if item["topic"] == q or item["idiom"] == q or item["id"] == q:
            return item
    for item in VIRAL_IDIOM_TOPICS:
        if item["idiom"] in q or (len(q) >= 3 and q in item["topic"]):
            return item
    return None
