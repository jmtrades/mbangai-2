"""v7 item 9e: action_claims reads English only, but some replies are written in the member's own language and every other one is translated
after that check. "Jag har skickat mejlet till alla" with nothing sent is the same false claim, so it is taken out here in every language in
translate.NAMES, and one honest line in that language says what is true.

Same rule as the English check: what the turn really did is allowed, and negated, conditional, future and question sentences pass, as do the
member's own past ("du har skickat 40 DM") and lines of copy they asked for. A claim the checked English draft already made and kept is
backed by that check, so its translation stays."""
import re

# language -> kind -> the finished form of the verb
_PP = {
    "sv": {"sent": r"skickat|skickats|skickade?s?|mejlat|mejlats", "published": r"publicerat|publicerats|publicerade?s?|lagt\s+(?:ut|upp)", "launched": r"lanserat|lanserats|lanserade?s?|startat\s+kampanjen", "paused": r"pausat|pausats|pausade?s?",
           "cancelled": r"avbokat|avbokats|avbokade?s?|raderat|raderats|raderade?s?|tagit\s+bort|tagits\s+bort|avbrutit", "booked": r"bokat|bokats|bokade?s?|ombokad|ombokat", "scheduled": r"schemalagt|schemalagts|schemalagd\w*", "updated": r"uppdaterat|uppdaterats|uppdaterade?s?|ändrat|ändrats|ändrade?s?"},
    "no": {"sent": r"sendt|sendte", "published": r"publisert|publiserte|lagt\s+ut|postet", "launched": r"lansert|lanserte", "paused": r"pauset|pausete|satt\s+på\s+pause", "cancelled": r"avbestilt|avlyst|kansellert|slettet|fjernet",
           "booked": r"booket|bestilt|ombooket", "scheduled": r"planlagt|satt\s+opp", "updated": r"oppdatert|endret"},
    "da": {"sent": r"sendt|sendte", "published": r"udgivet|offentliggjort|publiceret|slået\s+op", "launched": r"lanceret|lancerede", "paused": r"pauset|sat\s+på\s+pause", "cancelled": r"aflyst|annulleret|slettet|fjernet",
           "booked": r"booket|bestilt|ombooket", "scheduled": r"planlagt|sat\s+op", "updated": r"opdateret|ændret"},
    "fi": {"sent": r"lähetetty|lähettänyt|lähetin|lähetimme|lähetettiin", "published": r"julkaistu|julkaissut|julkaisin|julkaisimme|julkaistiin", "launched": r"lanseerattu|lanseerannut|lanseerasin|käynnistetty|käynnistänyt|käynnistin",
           "paused": r"keskeytetty|keskeyttänyt|keskeytin|pysäytetty|pysäyttänyt|pysäytin", "cancelled": r"peruttu|perunut|peruin|poistettu|poistanut|poistin", "booked": r"varattu|varannut|varasin", "scheduled": r"ajastettu|ajastanut|ajastin", "updated": r"päivitetty|päivittänyt|päivitin|muutettu|muuttanut|muutin"},
    "de": {"sent": r"gesendet|geschickt|verschickt|versendet|versandt|gemailt", "published": r"veröffentlicht|gepostet|publiziert", "launched": r"gestartet|gelauncht", "paused": r"pausiert|angehalten", "cancelled": r"storniert|abgesagt|gelöscht|entfernt|gekündigt",
           "booked": r"gebucht|umgebucht|verschoben", "scheduled": r"eingeplant|geplant|terminiert", "updated": r"aktualisiert|geändert"},
    "nl": {"sent": r"verstuurd|verzonden|gestuurd|gemaild", "published": r"gepubliceerd|geplaatst|gepost", "launched": r"gelanceerd|gestart", "paused": r"gepauzeerd|stopgezet", "cancelled": r"geannuleerd|afgezegd|verwijderd",
           "booked": r"geboekt|ingeboekt|verzet", "scheduled": r"ingepland|gepland", "updated": r"bijgewerkt|aangepast|gewijzigd"},
    "fr": {"sent": r"envoyée?s?|expédiée?s?", "published": r"publiée?s?|mis(?:e|es)?\s+en\s+ligne|posté(?:e|s|es)?", "launched": r"lancée?s?", "paused": r"mis(?:e|es)?\s+en\s+pause|suspendue?s?", "cancelled": r"annulée?s?|supprimée?s?",
           "booked": r"réservée?s?|reprogrammée?s?", "scheduled": r"programmée?s?|planifiée?s?", "updated": r"mis(?:e|es)?\s+à\s+jour|modifiée?s?"},
    "es": {"sent": r"enviad[oa]s?|mandad[oa]s?|envié|mandé", "published": r"publicad[oa]s?|publiqué", "launched": r"lanzad[oa]s?|lancé", "paused": r"pausad[oa]s?|en\s+pausa|pausé", "cancelled": r"cancelad[oa]s?|eliminad[oa]s?|borrad[oa]s?|cancelé|eliminé",
           "booked": r"reservad[oa]s?|agendad[oa]s?|reprogramad[oa]s?|reservé|agendé", "scheduled": r"programad[oa]s?|programé", "updated": r"actualizad[oa]s?|modificad[oa]s?|cambiad[oa]s?|actualicé|cambié"},
    "it": {"sent": r"inviat[oaie]|mandat[oaie]|spedit[oaie]", "published": r"pubblicat[oaie]|postat[oaie]", "launched": r"lanciat[oaie]|avviat[oaie]", "paused": r"mess[oaie]\s+in\s+pausa|in\s+pausa|sospes[oaie]", "cancelled": r"annullat[oaie]|cancellat[oaie]|eliminat[oaie]",
           "booked": r"prenotat[oaie]|fissat[oaie]|riprogrammat[oaie]", "scheduled": r"programmat[oaie]|pianificat[oaie]", "updated": r"aggiornat[oaie]|modificat[oaie]|cambiat[oaie]"},
    "pt": {"sent": r"enviad[oa]s?|mandad[oa]s?|enviei|mandei", "published": r"publicad[oa]s?|postad[oa]s?|publiquei|postei", "launched": r"lançad[oa]s?|lancei", "paused": r"pausad[oa]s?|em\s+pausa|pausei", "cancelled": r"cancelad[oa]s?|eliminad[oa]s?|apagad[oa]s?|removid[oa]s?|cancelei|apaguei|removi",
           "booked": r"reservad[oa]s?|marcad[oa]s?|agendad[oa]s?|remarcad[oa]s?|reservei|marquei", "scheduled": r"programad[oa]s?|programei|agendei", "updated": r"atualizad[oa]s?|alterad[oa]s?|atualizei|alterei"},
}
# language -> (I / we have, is / was / has been, "your", words that make it not a claim, a condition that follows it, the bare "done")
_FRAME = {
    "sv": (r"(?:jag|vi)\s+(?:har\s+)?|har\s+(?:jag|vi)\s+", r"är|har|blev|blivit|nu", r"din|ditt|dina|dig|er|era", r"inte|inget|inga|ingen|ingenting|aldrig|kan|kunde|ska|skulle|kommer|bör|måste|när|om|innan|tills|efter|du|ni|de|som|att|varje|bli", r"när|så\s+snart|efter\s+att|om", r"klart|färdigt|fixat|gjort|okej|absolut|självklart"),
    "no": (r"(?:jeg|vi)\s+(?:har\s+)?|har\s+(?:jeg|vi)\s+", r"er|har|ble|blitt|nå", r"din|ditt|dine|deg|dere", r"ikke|ingenting|ingen|aldri|kan|kunne|skal|skulle|vil|bør|må|når|hvis|om|før|til|etter|du|dere|de|som|at|hver|bli", r"når|så\s+snart|etter\s+at|hvis", r"ferdig|gjort|ordnet|ok|selvfølgelig"),
    "da": (r"(?:jeg|vi)\s+(?:har\s+)?|har\s+(?:jeg|vi)\s+", r"er|har|blev|blevet|nu", r"din|dit|dine|dig|jer", r"ikke|intet|ingen|ingenting|aldrig|kan|kunne|skal|skulle|vil|bør|må|når|hvis|om|før|indtil|efter|du|i|de|som|der|at|hver|blive", r"når|så\s+snart|efter\s+at|hvis", r"færdig|gjort|klaret|ok|selvfølgelig"),
    "fi": (r"(?:minä\s+|me\s+)?(?:olen|olemme)\s+", r"on|ovat|nyt|oli", r"\w+si|sinu\w*|sinä", r"ei|eivät|en|emme|mitään|koskaan|voi|voin|voidaan|pitää|täytyy|kun|jos|ennen|kunnes|jälkeen|olet|olette|joka|että|heti", r"kun|heti\s+kun|jos", r"valmis|tehty|hoidettu|selvä|ok"),
    "de": (r"(?:ich|wir)\s+(?:habe|haben)\s+|(?:habe|haben)\s+(?:ich|wir)\s+|hab\s+ich\s+|ich\s+hab\s+", r"ist|sind|wurden?|jetzt|nun", r"dein\w*|dir|dich|euer\w*|eure\w*|ihr\w*", r"nicht|nichts|kein\w*|nie|niemals|kann|können|könnte\w*|wird|werden|würde\w*|soll\w*|muss|musst|wenn|sobald|falls|bevor|bis|nachdem|du|hast|habt|der|dass|jede\w*|sein", r"wenn|sobald|falls|nachdem", r"fertig|erledigt|alles\s+klar|ok(?:ay)?|gemacht|klar"),
    "nl": (r"(?:ik|we|wij)\s+(?:heb|hebben)\s+|(?:heb|hebben)\s+(?:ik|we|wij)\s+", r"is|zijn|werd|werden|nu", r"je|jouw|jou|jullie|uw", r"niet|niets|geen|nooit|kan|kunnen|kunt|zal|zullen|wordt|worden|zou|moet\w*|als|zodra|voordat|totdat|nadat|hebt|jij|die|dat|elke|zijn\s+te", r"als|zodra|wanneer|nadat", r"klaar|gedaan|geregeld|ok(?:é)?|prima"),
    "fr": (r"j['’]ai\s+|nous\s+avons\s+|on\s+a\s+", r"est|sont|a\s+été|ont\s+été|maintenant", r"ton|ta|tes|toi|t['’]|votre|vos", r"ne|n['’]\w*|pas|rien|aucun\w*|jamais|peut|peux|peuvent|sera|seront|serait|doit|dois|quand|lorsque|dès|si|avant|après|jusqu\w*|tu|vous|qui|que|chaque|être", r"quand|dès\s+que|lorsque|après|si", r"fait|c['’]est\s+fait|terminé|ok|parfait|bien\s+sûr"),
    "es": (r"(?:ya\s+)?(?:lo\s+|la\s+|los\s+|las\s+|te\s+)*(?:he|hemos)\s+", r"está|están|ha\s+sido|han\s+sido|se\s+ha|se\s+han|fue|fueron|ahora|ya", r"tu|tus|ti|te|vuestr\w*|su|sus", r"no|nada|ningun\w*|ningún|nunca|puede|puedo|pueden|será|serán|sería|debe|debes|cuando|cuándo|si|antes|hasta|después|has|que|cada|ser", r"cuando|en\s+cuanto|después\s+de|si", r"listo|hecho|ok|perfecto|claro|vale"),
    "it": (r"(?:l['’]|li\s+|le\s+|ti\s+)?(?:ho|abbiamo)\s+", r"è|sono|è\s+stat\w|sono\s+stat\w|ora|adesso", r"tuo|tua|tuoi|tue|te|ti|vostr\w*", r"non|niente|nulla|nessun\w*|mai|può|posso|possono|sarà|saranno|sarebbe|deve|devi|quando|se|prima|finché|dopo|hai|avete|che|ogni|essere", r"quando|appena|dopo|se", r"fatto|ecco\s+fatto|finito|ok|perfetto|certo"),
    "pt": (r"(?:já\s+)?(?:tenho|temos)\s+", r"está|estão|foi|foram|agora|já", r"teu|tua|teus|tuas|ti|te|seu|sua|seus|suas|você", r"não|nada|nenhum\w*|nunca|pode|posso|podem|será|serão|seria|deve|deves|quando|se|antes|até|depois|que|cada|ser|tens|tem", r"quando|assim\s+que|depois|se", r"feito|pronto|concluído|ok|perfeito|claro"),
}
# finite past forms that carry "I" themselves
_OWN = {"fi": r"\w+(?:in|imme)", "es": r"\w+é", "pt": r"\w+ei|removi", "sv": r"$^", "no": r"$^", "da": r"$^"}
# languages without the auxiliary: the finished form is the claim
_WHOLE = {
    "ru": ({"sent": r"отправ(?:ил[аи]?|лен[аоы]?)|разослал[аи]?", "published": r"опубликова(?:л[аи]?|н[аоы]?)", "launched": r"запу(?:стил[аи]?|щен[аоы]?)", "paused": r"приостанов(?:ил[аи]?|лен[аоы]?)|постав(?:ил[аи]?|лен[аоы]?)\s+на\s+паузу",
            "cancelled": r"отмен(?:ил[аи]?|[её]н[аоы]?)|удал(?:ил[аи]?|[её]н[аоы]?)", "booked": r"заброниров(?:ал[аи]?|ан[аоы]?)|пере(?:н[её]с(?:ла|ли)?|несен[аоы]?)", "scheduled": r"запланиров(?:ал[аи]?|ан[аоы]?)", "updated": r"обнов(?:ил[аи]?|лен[аоы]?)|измен(?:ил[аи]?|[её]н[аоы]?)"},
           r"\bне\b|\bничего\b|\bникогда\b|\bесли\b|\bкогда\b|\bпосле\b|\bпока\b|\bбудет\b|\bбудут\b|\bможно\b|\bможет\b|\bты\b|\bвы\b|\bчтобы\b|\bкоторы\w+", r"^\W*(?:готово|сделано|хорошо|ок)\W*$"),
    "ar": ({"sent": r"تم\s+إرسال\S*|أرسلتُ?\b|لقد\s+أرسل\S*|أُرسل\S*", "published": r"تم\s+نشر\S*|نشرتُ?\b|لقد\s+نشر\S*", "launched": r"تم\s+إطلاق\S*|أطلقتُ?\b", "paused": r"تم\s+إيقاف\S*|أوقفتُ?\b", "cancelled": r"تم\s+(?:إلغاء|حذف)\S*|ألغيتُ?\b|حذفتُ?\b",
            "booked": r"تم\s+حجز\S*|حجزتُ?\b", "scheduled": r"تم(?:ت)?\s+جدولة\S*|جدولتُ?\b", "updated": r"تم\s+(?:تحديث|تغيير|تعديل)\S*|حدّثتُ?\b"},
           r"(?<!\S)(?:لم|لن|لا|ليس|إذا|عندما|بعد|قبل|حتى|سيتم|سوف|يمكن|أنت)(?!\S)|(?<!\S)س\S+", r"^\W*(?:تم|حسنًا|جاهز)\W*$"),
    "zh": ({"sent": r"已(?:经)?(?:全部)?(?:发送|寄出|发出)|发送了|发出了|发送完成", "published": r"已(?:经)?(?:发布|发表|上线)|发布了|發佈了|已(?:經)?發佈", "launched": r"已(?:经)?(?:启动|投放)|启动了", "paused": r"已(?:经)?暂停|暂停了", "cancelled": r"已(?:经)?(?:取消|删除)|取消了|删除了",
            "booked": r"已(?:经)?(?:预订|预约|改期)|预约了|预订了", "scheduled": r"已(?:经)?(?:安排|排期|定时)|安排了", "updated": r"已(?:经)?(?:更新|修改|更改)|更新了|修改了"},
           r"没有|没|未|不|如果|当|之后|以后|等|将|会|可以|你已|您已", r"^\W*(?:好的|完成了?|搞定了?|没问题)\W*$"),
    "ja": ({"sent": r"(?:送信|送付|配信)(?:し|が完了し|され)ました|送りました", "published": r"(?:公開|投稿|掲載)(?:し|が完了し|され)ました", "launched": r"(?:開始|配信開始|ローンチ)(?:し|され)ました", "paused": r"(?:一時停止|停止)(?:し|され)ました", "cancelled": r"(?:キャンセル|取り消|削除)(?:し|され)ました",
            "booked": r"予約(?:し|を変更し|され|が完了し)ました", "scheduled": r"(?:スケジュール|予定)(?:し|を設定し|に追加し)ました", "updated": r"(?:更新|変更)(?:し|され)ました"},
           r"ません|いません|場合|もし|したら|すると|あなたが", r"^\W*(?:完了しました|完了です|できました|了解です|わかりました)\W*$"),
    "ko": ({"sent": r"(?:보냈|발송했|전송했|발송되었|전송되었|발송됐|전송됐)(?:습니다|어요|다)", "published": r"(?:게시했|발행했|공개했|게시되었|게시됐|올렸)(?:습니다|어요|다)", "launched": r"(?:시작했|출시했|집행했)(?:습니다|어요)", "paused": r"(?:일시\s*중지|중지|일시\s*정지)(?:했|되었|됐)(?:습니다|어요)", "cancelled": r"(?:취소|삭제)(?:했|되었|됐)(?:습니다|어요)",
            "booked": r"예약(?:했|을\s*변경했|되었|됐)(?:습니다|어요)", "scheduled": r"(?:예약\s*발송을\s*설정|일정을\s*잡|예정으로\s*설정)(?:했|았)(?:습니다|어요)", "updated": r"(?:업데이트|변경|수정)(?:했|되었|됐)(?:습니다|어요)"},
           r"않|안\s|못|없|만약|하면|당신이|고객님이", r"^\W*(?:완료(?:했습니다|되었습니다)?|네|알겠습니다)\W*$"),
    "hi": ({"sent": r"भेज\s*(?:दिया|दी|दिए|चुका|चुकी)|भेजा\s+(?:गया|जा\s+चुका)|भेजी\s+गई|भेजे\s+गए", "published": r"(?:प्रकाशित|पोस्ट)\s*(?:कर\s*(?:दिया|दी|दिए)|हो\s*(?:गया|गई|गए)|किया\s+गया)", "launched": r"(?:लॉन्च|शुरू)\s*(?:कर\s*(?:दिया|दी|दिए)|हो\s*(?:गया|गई))", "paused": r"(?:रोक\s*(?:दिया|दी|दिए)|पॉज़?\s*कर\s*(?:दिया|दी|दिए))",
            "cancelled": r"(?:रद्द|डिलीट|हटा)\s*(?:कर\s*)?(?:दिया|दी|दिए)", "booked": r"बुक\s*(?:कर\s*(?:दिया|दी|दिए)|हो\s*(?:गया|गई))", "scheduled": r"शेड्यूल\s*(?:कर\s*(?:दिया|दी|दिए)|हो\s*(?:गया|गई))", "updated": r"(?:अपडेट|बदल)\s*(?:कर\s*)?(?:दिया|दी|दिए)"},
           r"नहीं|अगर|यदि|जब|जैसे ही|के बाद|आपने|मत", r"^\W*(?:हो\s+गया|ठीक\s+है|पूरा\s+हुआ)\W*$"),
}
# words in the member's message that ask for a change, whatever language it is in
_ASK_WORDS = (r"(?:skicka|publicera|lägg\s+(?:ut|upp)|lansera|pausa|avboka|avbryt|radera|ta\s+bort|boka|schemalägg|ändra|uppdatera|send|publiser|publicer|udgiv|legg\s+ut|slå\s+op|lanser|lancer|pause|sett\s+på\s+pause|avlys|aflys|slett|slet|book|planlegg|planlæg|endre|"
                  r"lähetä|julkaise|lanseeraa|keskeytä|pysäytä|peru|poista|varaa|ajasta|muuta|päivitä|sende|schick\w*|verschick\w*|veröffentlich\w*|poste|starte|pausier\w*|stopp\w*|storniere|lösch\w*|buche|plane|ändere|aktualisiere|"
                  r"stuur|verstuur|verzend|publiceer|plaats|lanceer|pauzeer|annuleer|verwijder|boek|plan|wijzig|envoie[sz]?|envoyer|publie[rz]?|publier|poste[rz]?|lance[rz]?|mets\s+en\s+pause|annule[rz]?|supprime[rz]?|réserve[rz]?|programme[rz]?|modifie[rz]?|"
                  r"envía\w*|enviar|manda\w*|publica\w*|lanza\w*|pausa\w*|cancela\w*|elimina\w*|borra\w*|reserva\w*|agenda\w*|programa\w*|cambia\w*|actualiza\w*|invia\w*|pubblica\w*|lancia\w*|metti\s+in\s+pausa|annulla\w*|prenota\w*|"
                  r"envia\w*|lança\w*|apaga\w*|marca\w*|altera\w*|отправь\w*|опубликуй\w*|запусти\w*|приостанови\w*|отмени\w*|удали\w*|забронируй\w*|измени\w*|أرسل|انشر|أطلق|أوقف|ألغِ?|احذف|احجز)(?!\w)")
_ASK = re.compile(rf"(?<!\w){_ASK_WORDS}|发送|发布|發佈|启动|暂停|取消|删除|预约|安排|送信|送って|公開|投稿|停止|キャンセル|削除|予約|보내|발송|게시|중지|취소|삭제|예약|भेज|प्रकाशित|पोस्ट कर|रोक|रद्द|बुक", re.I)
_THEN = re.compile(rf"(?<!\w)(?:und|och|og|ja|en|et|y|e|и|ثم|و)\s+(?:dann\s+|sedan\s+|så\s+)?{_ASK_WORDS}", re.I)   # "schreib es und sende es"
_THING = re.compile(r"budget|kampan|campa|кампан|kalend|calend|buchung|bokning|booking|reserva|prenotaz|réservation|boeking|varaus|crm|webb?s|website|seite|sida|side|página|pagina|sivu|страниц|бюджет|预算|页面|予算|ページ|예산|페이지|बजट|पेज|ميزاني|صفح", re.I)
STRICT = ("sent", "published", "launched", "booked")

HONEST = {
    "sv": {"sent": "Inget har skickats. Allt som ska ut väntar i din godkännandekö och går i väg först när du trycker på Godkänn där.", "published": "Inget har publicerats. Publicering väntar på ditt godkännande.", "launched": "Inget har startats och inga pengar har använts. En lansering väntar på ditt godkännande.",
           "booked": "Bokningen är inte ändrad. Säg vilken dag och tid du vill ha, så lägger jag upp ändringen för godkännande.", "other": "Inget har ändrats den här gången. Säg exakt vad du vill att jag gör, så visar jag resultatet här."},
    "no": {"sent": "Ingenting er sendt. Alt som skal ut, venter i godkjenningskøen din og sendes først når du trykker Godkjenn der.", "published": "Ingenting er publisert. Publisering venter på godkjenningen din.", "launched": "Ingenting er startet, og ingen penger er brukt. En lansering venter på godkjenningen din.",
           "booked": "Bookingen er ikke endret. Si hvilken dag og tid du vil ha, så legger jeg endringen klar til godkjenning.", "other": "Ingenting ble endret denne gangen. Si nøyaktig hva du vil at jeg skal gjøre, så viser jeg resultatet her."},
    "da": {"sent": "Intet er sendt. Alt, der skal ud, venter i din godkendelseskø og sendes først, når du trykker Godkend der.", "published": "Intet er udgivet. Udgivelse venter på din godkendelse.", "launched": "Intet er startet, og ingen penge er brugt. En lancering venter på din godkendelse.",
           "booked": "Bookingen er ikke ændret. Sig, hvilken dag og tid du vil have, så lægger jeg ændringen klar til godkendelse.", "other": "Intet blev ændret denne gang. Sig præcis, hvad du vil have mig til at gøre, så viser jeg resultatet her."},
    "fi": {"sent": "Mitään ei ole lähetetty. Kaikki lähtevä odottaa hyväksyntäjonossasi ja lähtee vasta, kun painat siellä Hyväksy.", "published": "Mitään ei ole julkaistu. Julkaisu odottaa hyväksyntääsi.", "launched": "Mitään ei ole käynnistetty eikä rahaa ole käytetty. Käynnistys odottaa hyväksyntääsi.",
           "booked": "Varausta ei ole muutettu. Kerro uusi päivä ja aika, niin laitan muutoksen hyväksyttäväksi.", "other": "Mitään ei muutettu tällä kertaa. Kerro tarkasti, mitä haluat minun tekevän, niin näytän tuloksen tässä."},
    "de": {"sent": "Es wurde nichts gesendet. Alles, was rausgeht, wartet in deiner Freigabeliste und wird erst gesendet, wenn du dort auf Freigeben tippst.", "published": "Es wurde nichts veröffentlicht. Eine Veröffentlichung wartet auf deine Freigabe.", "launched": "Es wurde nichts gestartet und kein Geld ausgegeben. Ein Start wartet auf deine Freigabe.",
           "booked": "Die Buchung wurde nicht geändert. Sag mir Tag und Uhrzeit, dann lege ich dir die Änderung zur Freigabe vor.", "other": "Diesmal wurde nichts geändert. Sag mir genau, was ich tun soll, dann zeige ich dir das Ergebnis hier."},
    "nl": {"sent": "Er is niets verstuurd. Alles wat naar buiten gaat, wacht in je goedkeuringslijst en gaat pas weg als je daar op Goedkeuren tikt.", "published": "Er is niets gepubliceerd. Publiceren wacht op jouw goedkeuring.", "launched": "Er is niets gestart en er is geen geld uitgegeven. Een lancering wacht op jouw goedkeuring.",
           "booked": "De boeking is niet gewijzigd. Geef de nieuwe dag en tijd door, dan zet ik de wijziging klaar voor goedkeuring.", "other": "Er is deze keer niets gewijzigd. Zeg precies wat ik moet doen, dan laat ik het resultaat hier zien."},
    "fr": {"sent": "Rien n'a été envoyé. Tout ce qui part attend dans ta file d'approbation et ne part que lorsque tu appuies sur Approuver.", "published": "Rien n'a été publié. Une publication attend ton approbation.", "launched": "Rien n'a été lancé et rien n'a été dépensé. Un lancement attend ton approbation.",
           "booked": "La réservation n'a pas été modifiée. Donne-moi le jour et l'heure, et je te prépare le changement à approuver.", "other": "Rien n'a été modifié cette fois. Dis-moi exactement quoi faire et je te montre le résultat ici."},
    "es": {"sent": "No se ha enviado nada. Todo lo que sale espera en tu cola de aprobación y solo se envía cuando pulsas Aprobar allí.", "published": "No se ha publicado nada. Una publicación espera tu aprobación.", "launched": "No se ha lanzado nada ni se ha gastado dinero. Un lanzamiento espera tu aprobación.",
           "booked": "La reserva no ha cambiado. Dime el día y la hora, y te preparo el cambio para que lo apruebes.", "other": "Esta vez no se ha cambiado nada. Dime exactamente qué quieres que haga y te muestro el resultado aquí."},
    "it": {"sent": "Non è stato inviato nulla. Tutto ciò che esce aspetta nella tua coda di approvazione e parte solo quando tocchi Approva.", "published": "Non è stato pubblicato nulla. Una pubblicazione aspetta la tua approvazione.", "launched": "Non è stato lanciato nulla e non è stato speso nulla. Un lancio aspetta la tua approvazione.",
           "booked": "La prenotazione non è cambiata. Dimmi giorno e ora e ti preparo la modifica da approvare.", "other": "Questa volta non è cambiato nulla. Dimmi esattamente cosa fare e ti mostro il risultato qui."},
    "pt": {"sent": "Nada foi enviado. Tudo o que sai espera na tua fila de aprovação e só segue quando tocas em Aprovar.", "published": "Nada foi publicado. Uma publicação espera a tua aprovação.", "launched": "Nada foi lançado e nada foi gasto. Um lançamento espera a tua aprovação.",
           "booked": "A marcação não foi alterada. Diz-me o dia e a hora, e preparo a alteração para aprovares.", "other": "Desta vez nada foi alterado. Diz-me exatamente o que fazer e mostro-te o resultado aqui."},
    "ru": {"sent": "Ничего не отправлено. Всё исходящее ждёт в твоей очереди на одобрение и уходит, только когда ты нажмёшь там «Одобрить».", "published": "Ничего не опубликовано. Публикация ждёт твоего одобрения.", "launched": "Ничего не запущено, и деньги не потрачены. Запуск ждёт твоего одобрения.",
           "booked": "Бронирование не изменено. Назови день и время, и я подготовлю изменение на одобрение.", "other": "В этот раз ничего не изменено. Скажи точно, что сделать, и я покажу результат здесь."},
    "ar": {"sent": "لم يتم إرسال أي شيء. كل ما يخرج ينتظر في قائمة الموافقات لديك ولا يُرسل إلا عندما تضغط على موافقة هناك.", "published": "لم يتم نشر أي شيء. النشر ينتظر موافقتك.", "launched": "لم يتم إطلاق أي شيء ولم يُنفق أي مال. الإطلاق ينتظر موافقتك.",
           "booked": "لم يتغير الحجز. أخبرني باليوم والوقت وسأجهز التغيير لموافقتك.", "other": "لم يتغير أي شيء هذه المرة. أخبرني بالضبط بما تريد وسأعرض النتيجة هنا."},
    "zh": {"sent": "没有发送任何内容。所有对外内容都在你的审批队列里等待，只有你点击批准后才会发出。", "published": "没有发布任何内容。发布需要你的批准。", "launched": "没有启动任何投放，也没有花钱。启动需要你的批准。", "booked": "预约没有改动。告诉我日期和时间，我会准备好修改供你批准。", "other": "这次没有做任何更改。告诉我具体要做什么，我会在这里展示结果。"},
    "ja": {"sent": "何も送信していません。外に出るものはすべて承認待ちの一覧に入り、あなたが承認を押すまで送信されません。", "published": "何も公開していません。公開にはあなたの承認が必要です。", "launched": "何も開始しておらず、費用も発生していません。開始にはあなたの承認が必要です。", "booked": "予約は変わっていません。日時を教えてもらえれば、承認用に変更を用意します。", "other": "今回は何も変えていません。何をすればよいか具体的に教えてください。結果をここに表示します。"},
    "ko": {"sent": "아무것도 보내지 않았습니다. 외부로 나가는 것은 모두 승인 대기열에서 기다리며, 거기서 승인을 눌러야 발송됩니다.", "published": "아무것도 게시하지 않았습니다. 게시하려면 승인이 필요합니다.", "launched": "아무것도 시작하지 않았고 비용도 쓰지 않았습니다. 시작하려면 승인이 필요합니다.", "booked": "예약은 바뀌지 않았습니다. 날짜와 시간을 알려 주시면 승인할 수 있게 변경을 준비하겠습니다.", "other": "이번에는 아무것도 바꾸지 않았습니다. 무엇을 할지 정확히 알려 주시면 결과를 여기에 보여 드리겠습니다."},
    "hi": {"sent": "कुछ भी नहीं भेजा गया है। बाहर जाने वाली हर चीज़ आपकी मंज़ूरी सूची में रुकती है और तभी जाती है जब आप वहाँ मंज़ूर दबाते हैं।", "published": "कुछ भी प्रकाशित नहीं हुआ है। प्रकाशन आपकी मंज़ूरी का इंतज़ार करता है।", "launched": "कुछ भी लॉन्च नहीं हुआ और कोई पैसा खर्च नहीं हुआ। लॉन्च आपकी मंज़ूरी का इंतज़ार करता है।",
           "booked": "बुकिंग नहीं बदली है। मुझे दिन और समय बताइए, मैं बदलाव मंज़ूरी के लिए तैयार कर दूँगा।", "other": "इस बार कुछ नहीं बदला। मुझे ठीक-ठीक बताइए क्या करना है, और मैं नतीजा यहीं दिखाऊँगा।"},
}
_SENT = re.compile(r"[^.!?…。！？।؟\n]+[.!?…。！？।؟]*[*_\"'”»)]*[ \t]*|\n|[.!?…。！？।؟]+[ \t]*")
_QUOTED = re.compile(r"[\"“„«「『][^\"”“»」』\n]*$")
_QUESTION = re.compile(r"[?？؟]\W*$")


def _w(rx): return rf"(?<!\w)(?:{rx})(?!\w)"


def _build():
    out = {}
    for lang, kinds in _PP.items():
        first, was, your, stop, after, done = _FRAME[lang]
        every = "|".join(kinds.values())
        out[lang] = {"kinds": {k: re.compile(v, re.I) for k, v in kinds.items()},
                     "first": re.compile(rf"(?<!\w)(?:{first})(?P<gap>[^.!?\n]{{0,90}}?)(?<!\w)(?P<v>{every})(?!\w)", re.I),
                     "own": re.compile(rf"(?<!\w)(?P<v>(?:{every}))(?!\w)", re.I), "own_form": re.compile(_OWN.get(lang, r"$^"), re.I),
                     "was": re.compile(rf"(?<!\w)(?:{was})\s+(?P<gap>[^.!?\n]{{0,90}}?)(?<!\w)(?P<v>{every})(?!\w)", re.I),
                     "bare": re.compile(rf"^\W*(?:(?:{done})\W+){{0,2}}(?:(?:{was})\s+)?(?P<v>{every})(?!\w)", re.I),
                     "your": re.compile(_w(your), re.I), "stop": re.compile(_w(stop), re.I), "after": re.compile(rf"^\W{{0,3}}(?:{after})(?!\w)", re.I), "done": re.compile(rf"^\W*(?:{done})\W*$", re.I)}
    return out


_RX = _build()
_RXW = {k: ({n: re.compile(rf"(?:{v})(?!\w)" if k == "ru" else v) for n, v in kinds.items()}, re.compile(stop, re.I), re.compile(done, re.I)) for k, (kinds, stop, done) in _WHOLE.items()}


def claims(sentence, lang):
    """{kind: "own" | "state"} for what this sentence says was done: "own" is the assistant saying it did it."""
    s = sentence or ""; out = {}
    if _QUESTION.search(s.strip()): return out
    if lang in _RXW:
        kinds, stop, _ = _RXW[lang]
        for k, rx in kinds.items():
            m = rx.search(s)
            if m and not stop.search(s[:m.start()] + " ") and not (lang in ("ja", "ko", "hi") and stop.search(s[m.end():m.end() + 6])) and not _QUOTED.search(s[:m.start()]): out[k] = "own"
        return out
    r = _RX.get(lang)
    if not r: return out
    for how in ("first", "own", "was", "bare"):
        for m in r[how].finditer(s):
            word = m["v"]; at = m.start("v"); head = s[:at]
            if how == "own" and not r["own_form"].fullmatch(word): continue
            check = m["gap"] if how == "first" else head   # "Ich habe dir ..." names the member as who it went to; "wenn ich ... gesendet habe" stops it from before
            lead = s[:m.start()] if how == "first" else ""
            if r["stop"].search(re.sub(_w(r"du|i|der|die|das|dat|that|que|som|at|te|si|en"), " ", check, flags=re.I) if how == "first" else re.sub(r["your"], " ", check)): continue
            if how == "first" and re.search(_w(r"non|no|não|nunca|mai|nie|nooit|aldri|aldrig") + r"\W*$", lead, re.I): continue
            if how == "first" and re.search(_w(r"wenn|sobald|falls|bevor|nachdem|när|om|innan|efter|når|hvis|før|etter|kun|jos|quand|dès|lorsque|si|avant|après|cuando|antes|después|quando|se|prima|dopo|depois|als|zodra|nadat|voordat"), lead, re.I): continue
            if r["after"].search(s[m.end("v"):]) or _QUOTED.search(head): continue
            kind = next((k for k, rx in r["kinds"].items() if rx.fullmatch(word)), None)
            if kind: out.setdefault(kind, "own" if how != "was" else "state")
    return out


_CLOSE = ({"sv", "no", "da"}, {"es", "pt", "it"})   # a short reply in one of these is easily read as another of them


def scrub(text, turn, draft="", queue_before=None, lang=None):
    """draft: the checked text before the language step. What it still claimed has been checked against this turn already.
    lang: the language this chat is in, which settles a short text that could be two."""
    if not isinstance(text, str) or not text.strip(): return text
    from . import action_claims as ac, translate, write_ask
    read = translate.detect(text)
    lang = lang if lang in HONEST and (read in ("en", lang) or any({read, lang} <= g for g in _CLOSE)) else read
    if lang not in HONEST: return text
    ask = ac._asked_text(turn); asked = bool(_ASK.search(ask) or ac.ASKED.search(ask))
    if (write_ask.is_writing_request(ask) or ac.writing_ask(turn)) and not (ac._THEN_DO.search(ask) or _THEN.search(ask)): return text
    have, keep, missing = None, [], []
    checked = {k for s in ac.SENT.findall(draft or "") for k in ac.claims(s)}
    files = bool(getattr(turn, "__dict__", {}).get("atts"))
    for s in _SENT.findall(text):
        got = claims(s, lang) if s != "\n" and not ac.vouched(turn, s) else {}
        if "updated" in got and not _THING.search(s): got.pop("updated")
        r = _RX.get(lang)
        if not asked: got = {k: h for k, h in got.items() if h == "own" and (r is None and k in STRICT or r is not None) or h == "state" and k in STRICT and not files and r["your"].search(s)}
        if got and have is None: have = ac.evidence(turn, turn.__dict__.get("queue_before") if queue_before is None else queue_before) | checked
        bad = [k for k in got if k not in have] if got else []
        if bad: missing += [k for k in bad if k not in missing]
        else: keep.append(s)
    if not missing: return text
    done = _RX[lang]["done"] if lang in _RX else _RXW[lang][2]
    t = re.sub(r"[ \t]+\n", "\n", "".join(s for s in keep if s == "\n" or not done.match(s.strip()))).strip()
    lines = list(dict.fromkeys(HONEST[lang].get(k) or HONEST[lang]["other"] for k in missing))
    return (re.sub(r"\n{3,}", "\n\n", t) + "\n\n" if t else "") + " ".join(lines)
