"""
把阿爾克納完整故事輸出成 Word 檔
"""
from docx import Document
from docx.shared import Pt, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH

doc = Document()

# 標題
title = doc.add_heading('帷幕後的玩牌之人', level=0)
title.alignment = WD_ALIGN_PARAGRAPH.CENTER

subtitle = doc.add_paragraph('—— 阿爾克納王國完整故事 ——')
subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
subtitle.runs[0].italic = True

doc.add_paragraph()

# === 一、王國的盛世與暗流 ===
doc.add_heading('一、王國的盛世與暗流（西元 1035 年前後）', level=1)
doc.add_paragraph(
    '阿爾克納王國迎來了難得的盛世。國王「餘暉・柯林」勵精圖治，王國風調雨順、國庫充盈。'
    '眼見國庫多出一筆可觀的財富，餘暉決定將它賜予人民——然而這道旨意一出，'
    '檯面下的三股勢力立刻蠢蠢欲動：'
)
for item in [
    '農會（梅花）：農民組成，認為財富應回歸土地。',
    '商幫（方塊）：商賈組成，主張金幣流通才能創造價值。',
    '教會（紅心）：教士組成，堅信信仰與秩序才能長治久安。',
]:
    p = doc.add_paragraph(item, style='List Bullet')

doc.add_paragraph(
    '至於高高在上的貴族，則始終對這筆錢不發一語——看起來是漠不關心，'
    '實則在等一個時機。經過一番思索，餘暉決定舉辦一場賞金競賽，'
    '讓三大勢力自行角逐這份財富，藉此消耗她們彼此的實力，鞏固王權。'
)

# === 二、皇室的血脈悲劇 ===
doc.add_heading('二、皇室的血脈悲劇', level=1)
doc.add_paragraph(
    '然而這位年輕國王並不知道，她自己的家庭早已千瘡百孔。'
    '許多年前的《皇家報紙》第 423 期記載：王后費安誕下了小王子「伊帆」。'
    '當時國王曾公開表示希望將王位傳給這個男孩，卻引發朝野熱議——'
    '因為王室還有長公主「餘暉」（也就是後來的國王本人），王位繼承問題從此埋下伏筆。'
)
doc.add_paragraph(
    '西元 1035 年（柯林 52 年），一連串悲劇接連降臨：'
)
for item in [
    '第 498 期：國王突發重病，醫師評估僅剩五週。',
    '第 499 期：年僅七歲的伊帆被發現倒臥書房，血液中殘留高濃度酒精。'
    '御醫推斷是飲酒過量引發急性酒精中毒、心肺衰竭。',
    '第 500 期：國王駕崩，王室兩個月內連失兩位至親。',
]:
    doc.add_paragraph(item, style='List Bullet')

doc.add_paragraph(
    '然而一張從「瑟克利歐商會」流出的收據，撕開了官方說法的破綻——'
    '在伊帆死亡的前一天，「餘暉・柯林」親自向商會購買了三瓶'
    '「酒精濃度催到底」的生命泉水。誰把酒灌進一個七歲孩子的嘴裡？答案呼之欲出。'
)

doc.add_paragraph(
    '最後長公主餘暉繼位為女王，開啟「餘暉 01 年」。'
    '她在即位誓詞中表示要延續父親的治國理念，帶領王國走向新時代——'
    '但民間的疑問從未平息。'
)

# === 三、隱藏的第四勢力 ===
doc.add_heading('三、隱藏的第四勢力：貴族', level=1)
doc.add_paragraph(
    '這場競賽表面上是農會、商幫、教會三方角逐，但從未現身的貴族其實是第四個陣營。'
    '貴族之首 Max・Chen 城府極深，對三方的爭鬥不屑一顧。'
    '他暗中聯繫了其他貴族世家，預備了六名臥底，分別潛入農會、商幫與教會之中。'
)
doc.add_paragraph(
    '臥底認同袍的方式是「右手戳著臉頰」或「左手敲一下頭」。'
    '他們偽裝成同伴，暗中觀察、誤導、擾亂局勢——'
    '等三方彼此消耗得三敗俱傷之際，貴族便正式現身，一舉奪下最終的賞金與勝利。'
)
doc.add_paragraph(
    '在賞金競賽期間，Max・Chen 本人則化身「小丑」，混入教會陣營，以教士身分低調行動。'
    '他等待時機，要親手揭開國王隱藏的秘密——'
    '那可能是伊帆之死的真相，可能牽扯出整場王室悲劇的幕後黑手。'
)

# === 四、血鑽石事件 ===
doc.add_heading('四、被埋葬的真相：血鑽石事件', level=1)
doc.add_paragraph(
    '在這場權力遊戲之外，商幫內部還埋藏著另一條血腥的暗線。'
    '商幫首富「Jimmy・Chou」是阿爾克納最有權勢的商人，'
    '卻從不出席金融會議，總是缺席那個為他保留的最華麗座位。'
    '直到某一天，警衛隊包圍了他的宅邸，將他拖上警車——'
    '毒品、器官、槍枝，各種重大罪行接連爆發。'
)
doc.add_paragraph(
    '更駭人的是，被抓到的幫兇竟是一個 16 歲的農人少年，'
    '他甚至不知道自己搬運的箱子裡藏著毒品。'
    '最終 Jimmy 被判死刑，三個月後執行——'
)
p = doc.add_paragraph()
p.add_run('然而行刑前一晚，法院緊急收回判決，將 Jimmy・Chou 無罪釋放。').bold = True

doc.add_paragraph(
    '憤怒的民眾衝進宅邸，卻只見皇家騎士團正在翻箱倒櫃，'
    '一個穿西裝的身影在昏暗中指揮——聖騎士軍團只收貴族與皇族，這個「大人」不簡單。'
)
doc.add_paragraph(
    '事後龍月卿帶回了 Jimmy 私藏的鉅款。國王盤問時，龍月起先不肯交出，'
    '最後在警衛隊介入後才「雙手奉上」。'
    '帳目顯示有 30% 的金錢憑空消失——大月大人曾看到龍月凌晨在辦公室趴睡，'
    '桌上的文件最後寫著「商幫」二字。'
)
p = doc.add_paragraph()
p.add_run('真正的答案：').bold = True
p.add_run('Jimmy 與小月大臣私下交易——只要交出所有財產，便能換取自由。'
          '這是一場皇宮高層親手策劃的放人行動。')

# === 五、終章 ===
doc.add_heading('五、終章：四種結局', level=1)
doc.add_paragraph(
    '小丑 Max・Chen 終於在混亂中發現了國王的秘密——'
    '伊帆的死、酒精、那份可疑的收據。'
    '趁著貴族風波平息、眾人放下戒心之際，他站出來發表演說，試圖煽動群眾、發動「終章」。'
)

doc.add_heading('結局 A — Mutare（更替）', level=2)
doc.add_paragraph(
    '演說成功，民怨沸騰，國王被推翻，王國改朝換代。'
    '但 Max・Chen 拿到皇冠的瞬間，野心與貪婪徹底暴露——'
    '眾人驚覺他將帶來更可怕的暴政，於是與他展開最後的對抗。'
    '若眾人勝：擊敗 Max・Chen，王國恢復和平。'
    '若小丑勝：Max・Chen 登基為王。'
)

doc.add_heading('結局 B — Pax（和平）', level=2)
doc.add_paragraph(
    '演說未獲多數支持，Max・Chen 與小月大臣遭到處決，殘存陣營展開最後的角逐。'
)

doc.add_heading('結局 C — Chaos（混亂）', level=2)
doc.add_paragraph(
    '小丑與奸臣龍月聯手製造混亂，所有勢力被迫聯手對抗，'
    '勝者平分賞金，敗者由小丑獨攬。'
)

doc.add_heading('結局 D — Ordinarius（平凡）', level=2)
doc.add_paragraph(
    '小丑決定旁觀，與原陣營共承擔勝負，最終四大陣營展開最後的角逐。'
)

# === 六、殘陽葬歌 ===
doc.add_heading('六、殘陽葬歌', level=1)
doc.add_paragraph(
    '在所有政治鬥爭的背後，是一個家族的血淚。'
    '1035 年，柯林・羅亞留下遺囑。'
    '他說王國政務繁雜，他自認有諸多不足；有時太過倚重直覺，有時又過於猶豫。'
    '他希望王位傳給天資聰穎、性情溫和的伊帆，'
    '讓他平安成長，而非過早被權力所壓。'
)
doc.add_paragraph(
    '他還提到書房右側第三格抽屜裡的舊地圖、皇宮花園裡的老橡樹——'
    '一個國王臨終前惦記的，都是這些平凡而溫柔的小事。'
    '然而這份遺囑從未被公開。'
)
p = doc.add_paragraph()
p.add_run(
    '七歲的伊帆死於「急性酒精中毒」。購買酒精的人是他的親姊姊、後來的女王餘暉・柯林。'
).bold = True
doc.add_paragraph(
    '動機或許是王位，或許是恐懼，或許是更深的黑暗——'
    '真相被埋葬在皇家報紙的官方說法之下，直到小丑 Max・Chen 把它挖了出來。'
)

doc.add_paragraph()
p = doc.add_paragraph()
p.alignment = WD_ALIGN_PARAGRAPH.CENTER
p.add_run('這就是《Arcana 阿爾克納王國》的完整故事——').italic = True

p2 = doc.add_paragraph()
p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
p2.add_run(
    '一個以撲克牌為外殼、實則探討權力、貪婪、背叛與王位繼承的黑暗政治劇。\n'
    '三大陣營爭奪的賞金只是表象，真正的寶藏是王座背後那個被刻意遺忘的秘密。'
).italic = True

out_path = r"C:\Users\Claw\Documents\帷幕後的玩牌之人_阿爾克納王國完整故事.docx"
doc.save(out_path)
print(f"✅ 已輸出：{out_path}")
