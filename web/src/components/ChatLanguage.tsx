import * as React from "react";
import { Languages } from "lucide-react";

// Local display choice, isolated from clients' saved audience and research settings.
const strings: Record<string, string> = {
  en: "English|New chat|Search chats|What can I help with?|Message|Send|Recent|Try again|Dismiss notice|Make me ads|Build my webinar|Review my sales call|Find my bottleneck|Replicate a winning ad|Enter to send · drop files to attach|Working…|Language|Personalize your work|Add details|Later|Next best steps for you today|Tell me what you sell|Everything is written for your business once I know your offer.|Progress|What you make will be counted here.|This week|Up to % credits per reply. Clarifications, pause and stop are free.|Everything I've made|Clients|Brand kit|Memory|Approvals|Connections|Settings|Credits and plan|Help and guides|Quick start|Finish setup|Pick up where you left off|Search screens, settings, connectors…|Sign out|Edit|See your work",
  es: "Español|Nuevo chat|Buscar chats|¿En qué puedo ayudarte?|Mensaje|Enviar|Recientes|Reintentar|Cerrar aviso|Crear anuncios|Preparar mi seminario web|Revisar mi llamada de ventas|Detectar obstáculos|Adaptar un anuncio de éxito|Intro para enviar · arrastra archivos para adjuntarlos|Trabajando…|Idioma|Personaliza tu trabajo|Añadir datos|Más tarde|Siguientes pasos para hoy|Cuéntame qué vendes|Con tu oferta puedo adaptar el contenido a tu negocio.|Progreso|Aquí verás el trabajo que crees.|Esta semana|Hasta % créditos por respuesta. Aclarar, pausar y detener es gratis.|Mis creaciones|Clientes|Identidad de marca|Memoria|Aprobaciones|Conexiones|Configuración|Créditos y plan|Ayuda y guías|Inicio rápido|Completar configuración|Continúa donde lo dejaste|Buscar pantallas, ajustes, conectores…|Cerrar sesión|Editar|Ver tu trabajo",
  fr: "Français|Nouvelle discussion|Rechercher|Comment puis-je vous aider ?|Message|Envoyer|Récentes|Réessayer|Fermer l’avis|Créer des publicités|Préparer mon webinaire|Analyser mon appel de vente|Identifier les obstacles|Adapter une publicité efficace|Entrée pour envoyer · déposez vos fichiers ici|En cours…|Langue|Personnalisez votre travail|Ajouter des détails|Plus tard|Vos prochaines étapes|Que vendez-vous ?|Votre offre me permet d’adapter les contenus à votre activité.|Progression|Vos créations seront comptabilisées ici.|Cette semaine|Jusqu’à % crédits par réponse. Précisions, pause et arrêt gratuits.|Mes créations|Clients|Identité de marque|Mémoire|Approbations|Connexions|Paramètres|Crédits et forfait|Aide et guides|Démarrage rapide|Terminer la configuration|Reprendre votre travail|Rechercher pages, paramètres, connexions…|Déconnexion|Modifier|Voir vos créations",
  pt: "Português|Nova conversa|Pesquisar conversas|Como posso ajudar?|Mensagem|Enviar|Recentes|Tentar novamente|Fechar aviso|Criar anúncios|Preparar meu webinar|Analisar minha ligação de vendas|Identificar obstáculos|Adaptar um anúncio de sucesso|Enter para enviar · arraste arquivos para anexar|Trabalhando…|Idioma|Personalize seu trabalho|Adicionar detalhes|Mais tarde|Próximos passos de hoje|O que você vende?|Ao conhecer sua oferta, adapto o conteúdo ao seu negócio.|Progresso|Suas criações serão contadas aqui.|Esta semana|Até % créditos por resposta. Esclarecer, pausar e parar é grátis.|Minhas criações|Clientes|Kit da marca|Memória|Aprovações|Conexões|Configurações|Créditos e plano|Ajuda e guias|Início rápido|Concluir configuração|Continue de onde parou|Buscar telas, ajustes e conexões…|Sair|Editar|Ver seu trabalho",
  de: "Deutsch|Neuer Chat|Chats suchen|Wie kann ich helfen?|Nachricht|Senden|Zuletzt|Erneut versuchen|Hinweis schließen|Anzeigen erstellen|Webinar erstellen|Verkaufsgespräch prüfen|Engpass finden|Erfolgreiche Anzeige anpassen|Enter zum Senden · Dateien hier ablegen|In Arbeit…|Sprache|Arbeit personalisieren|Details ergänzen|Später|Nächste Schritte für heute|Was verkaufen Sie?|Mit Ihrem Angebot kann ich Inhalte auf Ihre Firma zuschneiden.|Fortschritt|Ihre erstellten Inhalte werden hier gezählt.|Diese Woche|Bis zu % Credits pro Antwort. Rückfragen, Pausen und Stopps sind kostenlos.|Meine Inhalte|Kunden|Markenauftritt|Gedächtnis|Freigaben|Verbindungen|Einstellungen|Credits und Tarif|Hilfe und Anleitungen|Schnellstart|Einrichtung abschließen|Hier weitermachen|Seiten, Einstellungen und Verbindungen suchen…|Abmelden|Bearbeiten|Inhalte ansehen",
  it: "Italiano|Nuova chat|Cerca chat|Come posso aiutarti?|Messaggio|Invia|Recenti|Riprova|Chiudi avviso|Crea annunci|Prepara il webinar|Analizza la chiamata di vendita|Individua gli ostacoli|Adatta un annuncio efficace|Invio per inviare · trascina i file per allegarli|In corso…|Lingua|Personalizza il lavoro|Aggiungi dettagli|Più tardi|Prossimi passi di oggi|Cosa vendi?|Conoscendo la tua offerta posso adattare i testi alla tua attività.|Progressi|Qui vedrai il conteggio delle tue creazioni.|Questa settimana|Fino a % crediti per risposta. Chiarimenti, pausa e stop sono gratuiti.|Le mie creazioni|Clienti|Identità visiva|Memoria|Approvazioni|Connessioni|Impostazioni|Crediti e piano|Guida|Avvio rapido|Completa la configurazione|Riprendi il lavoro|Cerca pagine, impostazioni, connessioni…|Esci|Modifica|Vedi il tuo lavoro",
  nl: "Nederlands|Nieuwe chat|Chats zoeken|Waarmee kan ik helpen?|Bericht|Versturen|Recent|Opnieuw proberen|Melding sluiten|Advertenties maken|Webinar maken|Verkoopgesprek bekijken|Knelpunt vinden|Een succesvolle advertentie aanpassen|Enter om te sturen · sleep bestanden hierheen|Bezig…|Taal|Werk personaliseren|Details toevoegen|Later|Volgende stappen voor vandaag|Wat verkoop je?|Als ik je aanbod ken kan ik alle teksten afstemmen op je bedrijf.|Voortgang|Hier zie je hoeveel je hebt gemaakt.|Deze week|Maximaal % credits per antwoord. Verduidelijken, pauzeren en stoppen zijn gratis.|Mijn werk|Klanten|Huisstijl|Geheugen|Goedkeuringen|Verbindingen|Instellingen|Credits en abonnement|Hulp en uitleg|Snel starten|Installatie afronden|Ga verder waar je was|Schermen, instellingen en verbindingen zoeken…|Uitloggen|Bewerken|Je werk bekijken",
  ar: "العربية|محادثة جديدة|البحث في المحادثات|كيف يمكنني مساعدتك؟|رسالة|إرسال|الأخيرة|حاول مجددًا|إغلاق التنبيه|إنشاء إعلانات|إعداد ندوة عبر الإنترنت|مراجعة مكالمة المبيعات|تحديد العقبات|تكييف إعلان ناجح|اضغط على مفتاح الإدخال للإرسال واسحب الملفات لإرفاقها|جارٍ العمل…|اللغة|خصّص عملك|إضافة التفاصيل|لاحقًا|الخطوات المقترحة اليوم|أخبرني بما تبيعه|عندما أعرف عرضك سأكتب المحتوى بما يناسب نشاطك.|التقدم|سيظهر هنا عدد الأعمال التي أنشأتها.|هذا الأسبوع|حتى % وحدة لكل رد. طلب التوضيح والإيقاف المؤقت والتوقف مجانًا.|أعمالي|العملاء|هوية العلامة التجارية|الذاكرة|الموافقات|الاتصالات|الإعدادات|الرصيد والخطة|المساعدة والأدلة|البدء السريع|إكمال الإعداد|تابع من حيث توقفت|البحث في الصفحات والإعدادات والاتصالات…|تسجيل الخروج|تعديل|عرض أعمالك",
  ru: "Русский|Новый чат|Поиск чатов|Чем могу помочь?|Сообщение|Отправить|Недавние|Повторить|Закрыть уведомление|Создать рекламу|Подготовить вебинар|Разобрать звонок по продажам|Найти узкое место|Адаптировать успешную рекламу|Enter для отправки · перетащите файлы сюда|В работе…|Язык|Персонализируйте работу|Добавить сведения|Позже|Следующие шаги на сегодня|Расскажите, что вы продаёте|Зная ваше предложение, я смогу адаптировать тексты под ваш бизнес.|Прогресс|Здесь появится число ваших работ.|На этой неделе|До % кредитов за ответ. Уточнение, пауза и остановка бесплатны.|Мои работы|Клиенты|Фирменный стиль|Память|Согласования|Подключения|Настройки|Кредиты и тариф|Справка|Быстрый старт|Завершить настройку|Продолжить работу|Поиск страниц, настроек и подключений…|Выйти|Изменить|Посмотреть работы",
  zh: "中文|新建对话|搜索对话|有什么可以帮您？|消息|发送|最近|重试|关闭通知|制作广告|制作网络研讨会|分析销售电话|找出瓶颈|改编成功的广告|按回车发送 · 拖入文件即可添加附件|处理中…|语言|个性化设置|添加详情|稍后|今天的建议|介绍一下您销售的产品|了解您的产品后，我会为您的业务定制文案。|进度|这里会显示您的作品数量。|本周|每次回复最多使用 % 点。澄清、暂停和停止均免费。|我的作品|客户|品牌资料|记忆|审批|连接|设置|点数和套餐|帮助与指南|快速开始|完成设置|继续上次的工作|搜索页面、设置和连接…|退出登录|编辑|查看作品",
  ja: "日本語|新しいチャット|チャットを検索|何をお手伝いしましょうか？|メッセージ|送信|最近のチャット|再試行|通知を閉じる|広告を作る|ウェビナーを作る|営業電話を分析する|課題を見つける|効果的な広告を応用する|Enterで送信 · ファイルをドロップして添付|処理中…|言語|仕事に合わせて設定|詳細を追加|後で|今日のおすすめ|販売しているものを教えてください|商品やサービスに合わせて文章を作成します。|進捗|作成した件数がここに表示されます。|今週|返信ごとに最大 % クレジット。確認、一時停止、停止は無料です。|作成したもの|顧客|ブランドキット|メモリ|承認|接続|設定|クレジットとプラン|ヘルプ|クイックスタート|設定を完了|前回の続きから|画面、設定、接続を検索…|ログアウト|編集|作成したものを見る",
  ko: "한국어|새 채팅|채팅 검색|무엇을 도와드릴까요?|메시지|보내기|최근|다시 시도|알림 닫기|광고 만들기|웨비나 만들기|영업 통화 검토|문제점 찾기|성공한 광고 응용하기|Enter 키로 보내기 · 파일을 끌어 놓아 첨부|작업 중…|언어|맞춤 설정|세부 정보 추가|나중에|오늘의 추천 단계|무엇을 판매하시나요?|제품을 알려주시면 비즈니스에 맞춰 글을 작성합니다.|진행 상황|여기에 만든 작업 수가 표시됩니다.|이번 주|답변당 최대 % 크레딧입니다. 확인, 일시 중지 및 중지는 무료입니다.|내 작업|고객|브랜드 키트|메모리|승인|연결|설정|크레딧 및 요금제|도움말|빠른 시작|설정 완료|이어서 작업하기|화면, 설정 및 연결 검색…|로그아웃|편집|내 작업 보기",
  hi: "हिन्दी|नई चैट|चैट खोजें|मैं आपकी क्या मदद कर सकता हूँ?|संदेश|भेजें|हाल ही में|फिर प्रयास करें|सूचना बंद करें|विज्ञापन बनाएँ|वेबिनार तैयार करें|बिक्री कॉल की समीक्षा करें|बाधा पहचानें|सफल विज्ञापन को अपनाएँ|भेजने के लिए Enter दबाएँ · फ़ाइलें यहाँ छोड़ें|काम जारी है…|भाषा|अपना काम वैयक्तिकृत करें|विवरण जोड़ें|बाद में|आज के अगले कदम|बताएँ कि आप क्या बेचते हैं|आपके प्रस्ताव के अनुसार आपके व्यवसाय के लिए सामग्री लिखी जाएगी।|प्रगति|आपके बनाए काम की गिनती यहाँ दिखेगी।|इस सप्ताह|हर जवाब पर अधिकतम % क्रेडिट। स्पष्टीकरण, विराम और रोकना मुफ़्त है।|मेरा काम|ग्राहक|ब्रांड किट|मेमोरी|स्वीकृतियाँ|कनेक्शन|सेटिंग|क्रेडिट और योजना|मदद और गाइड|त्वरित शुरुआत|सेटअप पूरा करें|अधूरा काम जारी रखें|स्क्रीन, सेटिंग और कनेक्शन खोजें…|साइन आउट|संपादित करें|अपना काम देखें",
};

const storageKey = "mb-chat-locale";
function read() {
  try {
    const code = localStorage.getItem(storageKey);
    if (code && Object.hasOwn(strings, code)) return code;
  } catch { /* storage is optional */ }
  return "";
}
let locale = read();
function watch(update: () => void) {
  window.addEventListener("mb-chat-language", update);
  return () => window.removeEventListener("mb-chat-language", update);
}
const keys = strings.en.split("|");
export function useChatLanguage() {
  const code = React.useSyncExternalStore(watch, () => locale, () => "");
  const labels = strings[code || "en"].split("|");
  const t = (english: string) => labels[keys.indexOf(english)] || english;
  return { code, t };
}

export function ChatLanguage() {
  const {code, t} = useChatLanguage();
  return <label className="flex min-h-11 items-center gap-2 px-3 text-[13px]">
    <Languages aria-hidden size={16}/><span>{t("Language")}</span>
    <select value={code} aria-label={t("Language")} className="ms-auto min-h-10 min-w-0 max-w-[58%] rounded-lg border border-border bg-card px-2 text-foreground"
      onChange={e => {
        locale = e.target.value;
        try { localStorage.setItem(storageKey, locale); } catch { /* current tab only */ }
        window.dispatchEvent(new Event("mb-chat-language"));
      }}>
      <option value="">Auto</option>
      {Object.entries(strings).map(([k,v])=><option key={k} lang={k} value={k}>{v.split("|")[0]}</option>)}
    </select>
  </label>;
}
