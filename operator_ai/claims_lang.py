"""Item 9e: action_claims reads English. A reply written in the member's own language ("Jag har skickat mejlet till hela listan") is checked here,
after the language step, against the same record of what the turn really did. A claim with nothing behind it goes, and one honest line in the
reply's language says what is true. Only the assistant speaking of its own work ("I have sent ...") or of the member's things ("your page is now
live") counts. Negated, future, conditional and question sentences pass. No model is called."""
import re

STRICT = ("sent", "published", "launched", "booked")
_LATIN = {
    # lang: (first person + have, "your/the ..." + is/has been, done words, words that make it no claim, {kind: participles})
    "sv": (r"\b(?:jag|vi)\s+har\b|\bhar\s+(?:jag|vi)\b|\b(?:jag|vi)\b", r"\b(?:din|ditt|dina|den|det|de|alla)\b[^.!?\n]{0,60}?\b(?:är|har|blev|har\s+blivit)\b", r"klart|färdigt|fixat|det är gjort|gjort|ordnat",
           r"inte|inget|ingen|inga|aldrig|när|om|innan|tills|ska|skall|kommer|kan|kunde|skulle|vill|måste|efter\s+att|som|att",
           dict(sent=r"skickat|skickats|skickad|skickade|skickat\s+ut|mejlat|mailat", published=r"publicerat|publicerats|publicerad|publicerade|postat|lagt\s+ut|live", launched=r"lanserat|lanserats|lanserad|lanserade", paused=r"pausat|pausats|pausad|pausade",
                resumed=r"återupptagit|återupptagits|återstartat", cancelled=r"avbokat|avbokats|avbokad|raderat|raderats|raderad|tagit\s+bort|tagits\s+bort|avbrutit", booked=r"bokat|bokats|bokad|bokade|ombokat|ombokad", scheduled=r"schemalagt|schemalagts|schemalagd|schemalagda", updated=r"uppdaterat|uppdaterats|uppdaterad|ändrat|ändrats", turned_off=r"stängt\s+av|stängts\s+av|avstängd|avstängda|avaktiverat|avaktiverats")),
    "no": (r"\b(?:jeg|vi)\s+har\b|\bhar\s+(?:jeg|vi)\b|\b(?:jeg|vi)\b", r"\b(?:din|ditt|dine|den|det|de|alle|\w+(?:en|et|ene))\b[^.!?\n]{0,60}?\b(?:er|har\s+blitt|ble)\b", r"ferdig|ordnet|det er gjort|gjort|utført",
           r"ikke|ingenting|ingen|aldri|når|hvis|før|til\s+du|skal|vil|kan|kunne|skulle|må|etter\s+at|som|at",
           dict(sent=r"sendt|sendt\s+ut", published=r"publisert|postet|lagt\s+ut|live", launched=r"lansert", paused=r"pauset|på\s+pause", resumed=r"gjenopptatt|startet\s+igjen", cancelled=r"avbestilt|kansellert|avlyst|slettet|fjernet", booked=r"booket|bestilt|ombooket", scheduled=r"planlagt", updated=r"oppdatert|endret", turned_off=r"slått\s+av|skrudd\s+av|deaktivert")),
    "da": (r"\b(?:jeg|vi)\s+har\b|\bhar\s+(?:jeg|vi)\b|\b(?:jeg|vi)\b", r"\b(?:din|dit|dine|den|det|de|alle|\w+(?:en|et|ene))\b[^.!?\n]{0,60}?\b(?:er|er\s+blevet|blev)\b", r"færdig|ordnet|det er gjort|gjort|klaret|udført",
           r"ikke|intet|ingenting|ingen|aldrig|når|hvis|før|indtil|skal|vil|kan|kunne|skulle|må|efter\s+at|som|at|der",
           dict(sent=r"sendt|sendt\s+ud", published=r"udgivet|offentliggjort|publiceret|lagt\s+op|live", launched=r"lanceret", paused=r"på\s+pause|pauset", resumed=r"genoptaget|startet\s+igen", cancelled=r"aflyst|annulleret|slettet|fjernet", booked=r"booket|bestilt|ombooket", scheduled=r"planlagt", updated=r"opdateret|ændret", turned_off=r"slået\s+fra|slukket|deaktiveret")),
    "de": (r"\b(?:ich|wir)\s+habe?n?\b|\bhabe?n?\s+(?:ich|wir)\b", r"\b(?:deine?[rnsm]?|ihre?[rnsm]?|die|der|das|alle)\b[^.!?\n]{0,60}?\b(?:ist|sind|wurden?)\b", r"erledigt|fertig|alles\s+erledigt|geschafft",
           r"nicht|nichts|kein\w*|nie|niemals|wenn|falls|sobald|bevor|bis|werden|werde|wird|soll|sollen|kann|können|könnte|würde|möchte|muss|nachdem|dass|ob",
           dict(sent=r"gesendet|verschickt|versendet|geschickt|abgeschickt", published=r"veröffentlicht|gepostet|live|online\s+gestellt", launched=r"gelauncht|geschaltet|gestartet", paused=r"pausiert", resumed=r"fortgesetzt|wieder\s+aufgenommen", cancelled=r"storniert|abgesagt|gelöscht|entfernt|gekündigt", booked=r"gebucht|umgebucht", scheduled=r"geplant|eingeplant|terminiert", updated=r"aktualisiert|geändert", turned_off=r"abgeschaltet|ausgeschaltet|deaktiviert")),
    "nl": (r"\b(?:ik|we|wij)\s+(?:heb|hebben)\b|\b(?:heb|hebben)\s+(?:ik|we|wij)\b", r"\b(?:je|jouw|uw|de|het|alle)\b[^.!?\n]{0,60}?\b(?:is|zijn|werd|werden)\b", r"klaar|gedaan|geregeld|voor\s+elkaar",
           r"niet|niets|geen|nooit|als|wanneer|zodra|voordat|totdat|zal|zullen|kan|kunnen|zou|wil|moet|nadat|dat|die|of|worden|wordt",
           dict(sent=r"verstuurd|verzonden|gestuurd|gemaild", published=r"gepubliceerd|geplaatst|gepost|live", launched=r"gelanceerd", paused=r"gepauzeerd|op\s+pauze", resumed=r"hervat", cancelled=r"geannuleerd|verwijderd|afgezegd", booked=r"geboekt|verzet", scheduled=r"ingepland|gepland", updated=r"bijgewerkt|gewijzigd|aangepast", turned_off=r"uitgeschakeld|uitgezet|gedeactiveerd")),
    "fr": (r"\bj['\u2019]ai\b|\bnous\s+avons\b|\bon\s+a\b|\bje\s+viens\s+d['\u2019e]", r"\b(?:ton|ta|tes|votre|vos|le|la|les|l['\u2019]\w+|toutes?|tous)\b[^.!?\n]{0,60}?\b(?:est|sont|a\s+été|ont\s+été)\b", r"c['\u2019]est\s+fait|fait|terminé|voilà|c['\u2019]est\s+bon",
           r"pas|rien|aucune?|jamais|ne|n['\u2019]\w+|quand|si|dès\s+que|avant|jusqu['\u2019]\w*|sera|seront|peut|peux|pourrait|voudrais|veux|dois|après|que|qui|qu['\u2019]\w+|une\s+fois",
           dict(sent=r"envoyée?s?|expédiée?s?", published=r"publiée?s?|postée?s?|en\s+ligne", launched=r"lancée?s?", paused=r"(?:mis(?:e|es)?\s+)?en\s+pause", resumed=r"reprise?s?|relancée?s?", cancelled=r"annulée?s?|supprimée?s?", booked=r"réservée?s?|reportée?s?", scheduled=r"programmée?s?|planifiée?s?", updated=r"mis(?:e|es)?\s+à\s+jour|modifiée?s?", turned_off=r"désactivée?s?|coupée?s?")),
    "es": (r"\b(?:ya\s+)?(?:he|hemos)\b|\bacabo\s+de\b", r"\b(?:tu|tus|su|sus|el|la|los|las|todos?|todas?)\b[^.!?\n]{0,60}?\b(?:está|están|ha\s+sido|han\s+sido|fue|fueron|se\s+ha|se\s+han)\b", r"listo|hecho|ya\s+está|todo\s+listo",
           r"no|nada|ning[uú]n\w*|nunca|cuando|si|hasta|antes|será|serán|puedo|puede|podría|quiero|quieres|debes?|después|que|una\s+vez",
           dict(sent=r"enviad[oa]s?|envié|mandad[oa]s?", published=r"publicad[oa]s?|publiqué|en\s+línea", launched=r"lanzad[oa]s?|lancé", paused=r"pausad[oa]s?|pausé|en\s+pausa", resumed=r"reanudad[oa]s?|reanudé", cancelled=r"cancelad[oa]s?|cancelé|eliminad[oa]s?|eliminé|borrad[oa]s?", booked=r"reservad[oa]s?|reservé|agendad[oa]s?|agendé", scheduled=r"programad[oa]s?|programé", updated=r"actualizad[oa]s?|actualicé|cambiad[oa]s?|cambié", turned_off=r"desactivad[oa]s?|desactivé|apagad[oa]s?")),
    "it": (r"\b(?:ho|abbiamo)\b", r"\b(?:il|lo|la|i|gli|le|l['\u2019]\w+|tutte?|tutti)\b[^.!?\n]{0,60}?\b(?:è|sono|è\s+stat[oa]|sono\s+stat[ie])\b", r"fatto|tutto\s+fatto|ecco\s+fatto|completato",
           r"non|niente|nulla|nessun\w*|mai|quando|se|finché|prima|sarà|saranno|posso|può|potrebbe|vorrei|vuoi|devi|dopo|che|appena|una\s+volta",
           dict(sent=r"inviat[oaie]|spedit[oaie]|mandat[oaie]", published=r"pubblicat[oaie]|online", launched=r"lanciat[oaie]", paused=r"mess[oaie]\s+in\s+pausa|in\s+pausa", resumed=r"ripres[oaie]|riattivat[oaie]", cancelled=r"annullat[oaie]|cancellat[oaie]|eliminat[oaie]|rimoss[oaie]", booked=r"prenotat[oaie]|spostat[oaie]", scheduled=r"programmat[oaie]|pianificat[oaie]", updated=r"aggiornat[oaie]|modificat[oaie]|cambiat[oaie]", turned_off=r"disattivat[oaie]|spent[oaie]")),
    "pt": (r"\b(?:eu\s+)?(?:já\s+)?(?=enviei|publiquei|postei|lancei|pausei|retomei|cancelei|exclu[ií]|apaguei|reservei|agendei|marquei|programei|atualizei|alterei|mudei|desativei|desliguei)|\b(?:tenho|temos|acabei\s+de)\b", r"\b(?:seus?|suas?|o|a|os|as|todos?|todas?)\b[^.!?\n]{0,60}?\b(?:está|estão|foi|foram)\b", r"pronto|feito|tudo\s+certo|concluído",
           r"não|nada|nenhuma?|nunca|quando|se|até|antes|será|serão|posso|pode|poderia|quero|quer|deve|depois|que|assim\s+que",
           dict(sent=r"enviad[oa]s?|enviei|mandei", published=r"publicad[oa]s?|publiquei|postad[oa]s?|postei|no\s+ar", launched=r"lançad[oa]s?|lancei", paused=r"pausad[oa]s?|pausei", resumed=r"retomad[oa]s?|retomei", cancelled=r"cancelad[oa]s?|cancelei|exclu[ií]d[oa]s?|exclu[ií]|apagad[oa]s?|apaguei", booked=r"reservad[oa]s?|reservei|marcad[oa]s?|marquei", scheduled=r"agendad[oa]s?|agendei|programad[oa]s?|programei", updated=r"atualizad[oa]s?|atualizei|alterad[oa]s?|alterei|mudei", turned_off=r"desativad[oa]s?|desativei|desligad[oa]s?|desliguei")),
    "fi": (r"\b(?:minä\s+)?olen\b|\bolemme\b|\b(?=lähetin|julkaisin|lanseerasin|keskeytin|peruin|poistin|varasin|ajastin|päivitin|muutin)", r"\b(?:on|ovat|onnistuneesti)\b", r"valmista?|tehty|hoidettu|selvä",
           r"ei|en|eivät|mitään|koskaan|kun|jos|ennen|kunnes|voin|voi|voisi|haluatko|pitää|jälkeen|että|joka|jotka",
           dict(sent=r"lähettänyt|lähetin|lähetetty", published=r"julkaissut|julkaisin|julkaistu", launched=r"lanseerannut|lanseerasin|lanseerattu|käynnistänyt|käynnistetty", paused=r"keskeyttänyt|keskeytin|keskeytetty|tauolla", resumed=r"jatkanut|jatkettu", cancelled=r"perunut|peruin|peruttu|peruutettu|poistanut|poistin|poistettu", booked=r"varannut|varasin|varattu", scheduled=r"ajastanut|ajastin|ajastettu", updated=r"päivittänyt|päivitin|päivitetty|muuttanut|muutin|muutettu", turned_off=r"poistettu\s+käytöstä|poistanut\s+käytöstä|kytketty\s+pois")),
}
# Languages where the finished form carries the whole claim: (done words, words that make it no claim, {kind: finished forms})
_OTHER = {
    "ru": (r"готово|сделано|всё\s+готово", r"\b(?:не|ничего|никогда|когда|если|пока|прежде|будет|будут|могу|может|можно|хотите|нужно|после|что|чтобы|котор\w+)\b",
           dict(sent=r"\bотправил[аи]?\b|\bотправлен[оаы]?\b|\bразослал[аи]?\b|\bразослан[оаы]?\b", published=r"\bопубликовал[аи]?\b|\bопубликован[оаы]?\b", launched=r"\bзапустил[аи]?\b|\bзапущен[оаы]?\b", paused=r"\bприостановил[аи]?\b|\bприостановлен[оаы]?\b|\bна\s+паузе\b", resumed=r"\bвозобновил[аи]?\b|\bвозобновлен[оаы]?\b",
                cancelled=r"\bотменил[аи]?\b|\bотменен[оаы]?\b|\bотменён\b|\bудалил[аи]?\b|\bудален[оаы]?\b|\bудалён\b", booked=r"\bзабронировал[аи]?\b|\bзабронирован[оаы]?\b", scheduled=r"\bзапланировал[аи]?\b|\bзапланирован[оаы]?\b", updated=r"\bобновил[аи]?\b|\bобновлен[оаы]?\b|\bизменил[аи]?\b", turned_off=r"\bотключил[аи]?\b|\bотключен[оаы]?\b|\bвыключен[оаы]?\b")),
    "ar": (r"تم|انتهى|جاهز", r"(?:^|\s)(?:لم|لن|لا|ليس|عندما|إذا|قبل|حتى|سوف|سيتم|يمكن|يمكنني|هل|بعد|أن|التي|الذي)(?=\s)",
           dict(sent=r"أرسلت|تم\s+إرسال|تم\s+الإرسال", published=r"نشرت|تم\s+نشر|تم\s+النشر", launched=r"أطلقت|تم\s+إطلاق", paused=r"أوقفت|تم\s+إيقاف", resumed=r"استأنفت|تم\s+استئناف", cancelled=r"ألغيت|تم\s+إلغاء|حذفت|تم\s+حذف", booked=r"حجزت|تم\s+حجز", scheduled=r"جدولت|تمت?\s+جدولة", updated=r"حدثت|تم\s+تحديث|غيرت|تم\s+تغيير", turned_off=r"عطلت|تم\s+تعطيل")),
    "zh": (r"完成|好了|搞定|已完成", r"没有|没|未|不|当|如果|之前|直到|将|会|可以|能|要|等|后再|才",
           dict(sent=r"已(?:经)?(?:[^。！？\n]{0,12})(?:发送|发出|寄出)|发送了|发出了", published=r"已(?:经)?(?:[^。！？\n]{0,12})(?:发布|上线)|发布了", launched=r"已(?:经)?(?:[^。！？\n]{0,12})(?:启动|推出|投放)|启动了", paused=r"已(?:经)?(?:[^。！？\n]{0,12})暂停|暂停了", resumed=r"已(?:经)?(?:[^。！？\n]{0,12})恢复", cancelled=r"已(?:经)?(?:[^。！？\n]{0,12})(?:取消|删除)|取消了|删除了",
                booked=r"已(?:经)?(?:[^。！？\n]{0,12})(?:预订|预约)|预约了", scheduled=r"已(?:经)?(?:[^。！？\n]{0,12})(?:安排|排期)", updated=r"已(?:经)?(?:[^。！？\n]{0,12})(?:更新|更改|修改)|更新了", turned_off=r"已(?:经)?(?:[^。！？\n]{0,12})(?:关闭|停用)|关闭了")),
    "ja": (r"完了(?:しました|です)?|できました", r"ません|ない|なら|たら|れば|前に|まで|できます|でしょう|予定|とき|場合",
           dict(sent=r"送信(?:しました|済み|されました)|送りました", published=r"(?:公開|投稿)(?:しました|済み|されました)", launched=r"(?:配信を)?開始(?:しました|されました)|ローンチしました", paused=r"(?:一時)?停止(?:しました|されました)", resumed=r"再開(?:しました|されました)", cancelled=r"(?:キャンセル|削除)(?:しました|されました)", booked=r"予約(?:しました|されました)", scheduled=r"(?:スケジュール|予定に追加)(?:しました|されました)", updated=r"(?:更新|変更)(?:しました|されました)", turned_off=r"(?:オフに|無効に)(?:しました|なりました)")),
    "ko": (r"완료(?:했습니다|되었습니다|됐습니다)?|다\s*됐습니다", r"않|못|없|면\s|때|전에|까지|수\s+있|예정|겠습니다",
           dict(sent=r"보냈습니다|보냈어요|발송(?:했습니다|되었습니다|됐습니다)|전송(?:했습니다|되었습니다|됐습니다)", published=r"게시(?:했습니다|되었습니다|됐습니다)|올렸습니다", launched=r"(?:출시|시작)(?:했습니다|되었습니다|됐습니다)", paused=r"(?:일시\s*)?(?:중지|정지)(?:했습니다|되었습니다|됐습니다)", resumed=r"재개(?:했습니다|되었습니다|됐습니다)", cancelled=r"(?:취소|삭제)(?:했습니다|되었습니다|됐습니다)", booked=r"예약(?:했습니다|되었습니다|됐습니다)", scheduled=r"(?:예정|일정에\s*추가)(?:했습니다|되었습니다|됐습니다)",
                updated=r"(?:업데이트|변경|수정)(?:했습니다|되었습니다|됐습니다)", turned_off=r"껐습니다|비활성화(?:했습니다|되었습니다|됐습니다)")),
    "hi": (r"हो\s+गया|पूरा\s+हुआ", r"नहीं|कुछ\s+नहीं|जब|अगर|यदि|पहले|तक|सकता|सकते|सकती|चाहिए|बाद|कि\s|जो\s|होगा|होगी",
           dict(sent=r"भेज\s+(?:दिया|दी|दिए)|भेजा\s+गया|भेजी\s+गई", published=r"(?:प्रकाशित|पोस्ट)\s+(?:कर|हो)\s+(?:दिया|दी|दिए|गया|गई)", launched=r"(?:लॉन्च|शुरू)\s+(?:कर|हो)\s+(?:दिया|दी|दिए|गया|गई)", paused=r"रोक\s+(?:दिया|दी|दिए)", resumed=r"फिर\s+से\s+शुरू\s+कर\s+(?:दिया|दी)", cancelled=r"(?:रद्द|हटा|डिलीट)\s+(?:कर\s+)?(?:दिया|दी|दिए)", booked=r"बुक\s+(?:कर|हो)\s+(?:दिया|दी|गया|गई)", scheduled=r"(?:शेड्यूल|निर्धारित)\s+(?:कर|हो)\s+(?:दिया|दी|गया|गई)",
                updated=r"(?:अपडेट|बदल)\s+(?:कर\s+)?(?:दिया|दी|दिए)", turned_off=r"बंद\s+कर\s+(?:दिया|दी|दिए)")),
}
# sent, published, launched, anything else, approvals
HONEST = {
    "sv": ("Inget har skickats. Allt som ska ut väntar på ditt godkännande.", "Inget har publicerats. Publicering väntar på godkännande.", "Inget har lanserats och inga pengar har använts.", "Inget har ändrats i den här omgången.", "Godkännanden är fortfarande på."),
    "no": ("Ingenting er sendt. Alt som skal ut, venter på din godkjenning.", "Ingenting er publisert. Publisering venter på godkjenning.", "Ingenting er lansert, og ingen penger er brukt.", "Ingenting er endret i denne omgangen.", "Godkjenninger er fortsatt på."),
    "da": ("Intet er sendt. Alt, der skal ud, venter på din godkendelse.", "Intet er udgivet. Udgivelse venter på godkendelse.", "Intet er lanceret, og ingen penge er brugt.", "Intet er ændret i denne omgang.", "Godkendelser er stadig slået til."),
    "de": ("Es wurde nichts gesendet. Alles, was rausgehen soll, wartet auf deine Freigabe.", "Es wurde nichts veröffentlicht. Das Veröffentlichen wartet auf eine Freigabe.", "Es wurde nichts gestartet und kein Geld ausgegeben.", "Es wurde diesmal nichts geändert.", "Freigaben sind weiterhin aktiv."),
    "nl": ("Er is niets verstuurd. Alles wat eruit moet, wacht op jouw goedkeuring.", "Er is niets gepubliceerd. Publiceren wacht op goedkeuring.", "Er is niets gelanceerd en er is geen geld uitgegeven.", "Er is deze keer niets gewijzigd.", "Goedkeuringen staan nog steeds aan."),
    "fr": ("Rien n'a été envoyé. Tout ce qui doit partir attend ton accord.", "Rien n'a été publié. La publication attend un accord.", "Rien n'a été lancé et rien n'a été dépensé.", "Rien n'a été modifié cette fois-ci.", "Les validations sont toujours actives."),
    "es": ("No se ha enviado nada. Todo lo que deba salir espera tu aprobación.", "No se ha publicado nada. La publicación espera una aprobación.", "No se ha lanzado nada y no se ha gastado nada.", "No se ha cambiado nada esta vez.", "Las aprobaciones siguen activas."),
    "it": ("Non è stato inviato nulla. Tutto ciò che deve uscire aspetta la tua approvazione.", "Non è stato pubblicato nulla. La pubblicazione aspetta un'approvazione.", "Non è stato lanciato nulla e non è stato speso nulla.", "Non è stato modificato nulla questa volta.", "Le approvazioni sono ancora attive."),
    "pt": ("Nada foi enviado. Tudo o que precisa sair espera a sua aprovação.", "Nada foi publicado. A publicação espera uma aprovação.", "Nada foi lançado e nada foi gasto.", "Nada foi alterado desta vez.", "As aprovações continuam ativas."),
    "fi": ("Mitään ei ole lähetetty. Kaikki lähtevä odottaa hyväksyntääsi.", "Mitään ei ole julkaistu. Julkaisu odottaa hyväksyntää.", "Mitään ei ole lanseerattu eikä rahaa ole käytetty.", "Mitään ei muutettu tällä kertaa.", "Hyväksynnät ovat edelleen käytössä."),
    "ru": ("Ничего не отправлено. Всё исходящее ждёт вашего одобрения.", "Ничего не опубликовано. Публикация ждёт одобрения.", "Ничего не запущено, и деньги не потрачены.", "В этот раз ничего не изменено.", "Одобрения по-прежнему включены и не отключены."),
    "ar": ("لم يتم إرسال أي شيء. كل ما سيخرج ينتظر موافقتك.", "لم يتم نشر أي شيء. النشر ينتظر الموافقة.", "لم يتم إطلاق أي شيء ولم يتم إنفاق أي مال.", "لم يتم تغيير أي شيء هذه المرة.", "الموافقات ما زالت مفعلة."),
    "zh": ("没有发送任何内容。所有要发出的内容都在等你批准。", "没有发布任何内容。发布需要先批准。", "没有启动任何内容，也没有花费任何费用。", "这次没有更改任何内容。", "审批仍然开启。"),
    "ja": ("何も送信していません。送るものはすべて、あなたの承認を待っています。", "何も公開していません。公開には承認が必要です。", "何も開始しておらず、費用も発生していません。", "今回は何も変更していません。", "承認は引き続き有効です。"),
    "ko": ("아무것도 보내지 않았습니다. 나가는 내용은 모두 승인을 기다립니다.", "아무것도 게시하지 않았습니다. 게시하려면 승인이 필요합니다.", "아무것도 시작하지 않았고 비용도 쓰지 않았습니다.", "이번에는 아무것도 변경하지 않았습니다.", "승인은 계속 켜져 있습니다."),
    "hi": ("कुछ भी नहीं भेजा गया। बाहर जाने वाली हर चीज़ आपकी मंज़ूरी का इंतज़ार करती है।", "कुछ भी प्रकाशित नहीं हुआ। प्रकाशन मंज़ूरी का इंतज़ार करता है।", "कुछ भी शुरू नहीं हुआ और कोई पैसा खर्च नहीं हुआ।", "इस बार कुछ भी नहीं बदला गया।", "मंज़ूरियाँ अब भी चालू हैं।"),
}
_APPROVAL = re.compile(r"godkänn|godkjenn|godkend|freigab|goedkeuring|validation|approbation|aprobaci|approvazion|aprovaç|hyväksyn|одобрен|موافق|审批|批准|承認|승인|मंज़ूर|मंजूर|approval", re.I)
_SENT = re.compile(r"[^.!?…。！？।\n]+(?:[.!?…。！？।]+[\"'”’»)*_]*)?[ \t]*|\n|[^\n]")
_cache = {}


def _rx(lang):
    if lang in _cache: return _cache[lang]
    if lang in _LATIN:
        me, theirs, done, no, kinds = _LATIN[lang]
        got = (re.compile(me, re.I), re.compile(theirs, re.I), re.compile(rf"^\W*(?:{done})\b", re.I), re.compile(rf"(?<![\w'\u2019])(?:{no})(?![\w'\u2019])", re.I), {k: re.compile(rf"(?<!\w)(?:{v})(?!\w)", re.I) for k, v in kinds.items()},
               re.compile(rf"^\W*(?:{done})\W*$", re.I))
    else:
        done, no, kinds = _OTHER[lang]
        got = (None, None, re.compile(rf"^\W*(?:{done})", re.I), re.compile(no, re.I), {k: re.compile(v, re.I) for k, v in kinds.items()}, re.compile(rf"^\W*(?:{done})\W*$", re.I))
    _cache[lang] = got
    return got


def claims(sentence, lang):
    """{kind: True when the assistant says it did it itself}."""
    if lang not in HONEST: return {}
    s = (sentence or "").strip(); out = {}
    if not s or re.search(r"[?？؟]\W*$", s): return out
    me, theirs, done, no, kinds = _rx(lang)[:5]
    for k, rx in kinds.items():
        for m in rx.finditer(s):
            before = s[:m.start()]
            if no.search(before) or lang in _OTHER and no.search(s): continue
            if me is None: out[k] = True; break
            mine = [x for x in me.finditer(s) if 0 <= m.start() - x.end() <= 90 and not re.search(r"[,;:]", s[x.end():m.start()])]
            if mine or done.search(s): out[k] = True; break
            if any(m.start() - x.end() <= 40 for x in theirs.finditer(before)): out.setdefault(k, False); break
    return out


def _each(text, lang):
    """(sentence, its claims). A sentence right after a bare "Done!" belongs to it."""
    alone, prev = _rx(lang)[5], ""
    for s in _SENT.findall(text):
        yield s, claims(prev + s, lang) if s.strip() else {}
        if s.strip(): prev = re.sub(r"\W+$", "", s.strip()) + " " if alone.match(s.strip()) else ""


def _language(text, turn, ask):
    """The reply's language. One short line is too little to go by, so the language the member writes in is tried as well."""
    from . import translate
    seen = translate.detect(text); u = getattr(turn, "user", None); theirs = (u.get("_reply_language") if isinstance(u, dict) else "") or translate.detect(ask or "")
    for lang in dict.fromkeys([theirs, seen] if seen in ("en", theirs) or {seen, theirs} <= {"sv", "no", "da"} else [seen, theirs]):
        if lang in HONEST and any(got for _, got in _each(text, lang)): return lang
    return ""


def scrub(text, turn, queue_before=None):
    """`text` without claims of work this turn did not do. English, copy the member asked for and lines written from stored state are left alone."""
    if not text or getattr(turn, "vouched", None): return text
    from . import action_claims as ac, write_ask
    ask = ac._asked_text(turn); lang = _language(text, turn, ask)
    if not lang: return text
    if ac.writing_ask(turn) or write_ask.is_writing_request(ask): return text
    have = None; out, missing = [], []
    for s, got in _each(text, lang):
        ks = {k for k, mine in got.items() if mine or k in STRICT}
        if not ks: out.append(s); continue
        if "turned_off" in ks and _APPROVAL.search(s): missing.append("approvals"); continue
        if have is None: have = ac.evidence(turn, queue_before)
        if "turned_off" in ks: ks.discard("turned_off"); ks.add("updated")
        if ks & have or "queued" in have and ks & {"sent", "published", "launched"} and _APPROVAL.search(s): out.append(s); continue
        missing += sorted(ks)
    if not missing: return text
    alone = _rx(lang)[5]
    body = re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", "".join(s for s in out if not alone.match(s.strip())))).strip()
    h = HONEST[lang]; lines = []
    for k in missing:
        line = h[4] if k == "approvals" else h[("sent", "published", "launched").index(k)] if k in ("sent", "published", "launched") else h[3]
        if line not in lines and line not in body: lines.append(line)
    if len(lines) > 1 and h[3] in lines: lines.remove(h[3])
    return (body + "\n\n" if body else "") + " ".join(lines)
