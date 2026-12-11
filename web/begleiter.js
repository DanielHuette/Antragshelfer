import * as pdfjs from './lib/pdf.min.js';
import { direction, language } from './sprache.js';

pdfjs.GlobalWorkerOptions.workerSrc = 'lib/pdf.worker.min.js';

const TEXT = {
  de: {
    vorzeile: 'Modus 2 · Antrag ausfüllen', titel: 'Ich führe Sie durch Ihren Antrag.',
    einleitung: 'Wir gehen das echte amtliche Formular Frage für Frage durch. Ich erkläre jede Frage in Ihrer Sprache und sage Ihnen, welche Anlagen Sie zusätzlich brauchen.',
    marke_geraet: 'Ihre Eingaben bleiben auf Ihrem Gerät', marke_ki: 'Tipps von einer KI, geprüft am amtlichen Text', marke_inoffiziell: 'Inoffiziell – kein Angebot des Jobcenters',
    wahl_ha: 'Ich stelle den Antrag zum ersten Mal', wahl_ha_text: 'Hauptantrag – danach die Anlagen, die Sie brauchen',
    wahl_wba: 'Ich beantrage die Weiterbewilligung', wahl_wba_text: 'Weiterbewilligungsantrag, wenn Ihr Bewilligungszeitraum endet',
    wahl_anlage: 'Ich brauche nur eine Anlage', original: 'Original bei der Bundesagentur', zurueck: 'Zurück', weiter: 'Weiter',
    abschnitt: 'Abschnitt überspringen', herunterladen: 'Formular herunterladen', abschnitt_ort: 'Abschnitt', frage: 'Frage', von: 'von',
    kein_tipp: 'Zu dieser Frage habe ich keinen geprüften Tipp. Lesen Sie die Frage im Formular genau.',
    ki: 'Tipp einer KI · Beleg', hinweis: 'Amtlicher Ausfüllhinweis', stand: 'Stand', seite: 'Seite',
    anlage_dazu: (forms) => `Dafür brauchen Sie zusätzlich: ${forms}. Ich habe es in Ihre Liste aufgenommen.`,
    sprung: (n) => `Dann geht es weiter mit Frage ${n}.`,
    liste: 'Ihre Formulare', fertig_titel: 'Geschafft!',
    fertig_text: 'Laden Sie das ausgefüllte Formular herunter, drucken Sie es aus und unterschreiben Sie es. Geben Sie es mit Kopien Ihrer Nachweise beim Jobcenter ab.',
    naechstes: 'Weiter mit', alle_fertig: 'Alle Formulare aus Ihrer Liste sind ausgefüllt.', name_frau: 'Ihre Begleiterin · KI-erzeugtes Bild', name_mann: 'Ihr Begleiter · KI-erzeugtes Bild',
    feld_datum: 'TT.MM.JJJJ', verlassen: 'Ihre Eingaben gehen beim Verlassen verloren. Laden Sie das Formular vorher herunter.', laden: 'Das Formular wird geladen …',
    fehler: 'Das Formular konnte nicht geladen werden. Bitte laden Sie die Seite neu.', zeile: 'Zeile',
  },
  en: {
    vorzeile: 'Mode 2 · Fill in the application', titel: 'I will guide you through your application.',
    einleitung: 'We go through the real official form question by question. I explain every question in your language and tell you which annexes you also need.',
    marke_geraet: 'Your entries stay on your device', marke_ki: 'Tips written by an AI, checked against the official text', marke_inoffiziell: 'Unofficial – not a Jobcenter service',
    wahl_ha: 'I am applying for the first time', wahl_ha_text: 'Main application – then the annexes you need',
    wahl_wba: 'I am applying for continued payment', wahl_wba_text: 'Continuation application when your approval period ends',
    wahl_anlage: 'I only need one annex', original: 'Original from the Federal Employment Agency', zurueck: 'Back', weiter: 'Next',
    abschnitt: 'Skip section', herunterladen: 'Download form', abschnitt_ort: 'Section', frage: 'Question', von: 'of',
    kein_tipp: 'I have no checked tip for this question. Please read the question in the form carefully.',
    ki: 'Tip by an AI · source', hinweis: 'Official filling-in note', stand: 'As of', seite: 'Page',
    anlage_dazu: (forms) => `For this you also need: ${forms}. I have added it to your list.`,
    sprung: (n) => `Then continue with question ${n}.`,
    liste: 'Your forms', fertig_titel: 'Done!',
    fertig_text: 'Download the completed form, print it and sign it. Hand it in at the Jobcenter together with copies of your documents.',
    naechstes: 'Continue with', alle_fertig: 'All forms on your list are filled in.', name_frau: 'Your guide · AI-generated image', name_mann: 'Your guide · AI-generated image',
    feld_datum: 'DD.MM.YYYY', verlassen: 'Your entries will be lost when you leave. Download the form first.', laden: 'Loading the form …',
    fehler: 'The form could not be loaded. Please reload the page.', zeile: 'Row',
  },
  uk: {
    vorzeile: 'Режим 2 · Заповнення заяви', titel: 'Я проведу вас через вашу заяву.',
    einleitung: 'Ми пройдемо справжню офіційну форму питання за питанням. Я поясню кожне питання вашою мовою і скажу, які додатки (Anlagen) вам ще потрібні.',
    marke_geraet: 'Ваші дані залишаються на вашому пристрої', marke_ki: 'Поради написав ШІ, перевірено за офіційним текстом', marke_inoffiziell: 'Неофіційно – не послуга Jobcenter',
    wahl_ha: 'Я подаю заяву вперше', wahl_ha_text: 'Основна заява (Hauptantrag) – потім потрібні додатки',
    wahl_wba: 'Я подаю заяву на продовження', wahl_wba_text: 'Заява на продовження (Weiterbewilligungsantrag), коли закінчується період',
    wahl_anlage: 'Мені потрібен лише один додаток', original: 'Оригінал Федерального агентства зайнятості', zurueck: 'Назад', weiter: 'Далі',
    abschnitt: 'Пропустити розділ', herunterladen: 'Завантажити форму', abschnitt_ort: 'Розділ', frage: 'Питання', von: 'з',
    kein_tipp: 'Для цього питання немає перевіреної поради. Уважно прочитайте питання у формі.',
    ki: 'Порада ШІ · джерело', hinweis: 'Офіційна підказка до заповнення', stand: 'Стан', seite: 'Сторінка',
    anlage_dazu: (forms) => `Для цього вам також потрібно: ${forms}. Я додала це до вашого списку.`,
    sprung: (n) => `Далі переходьте до питання ${n}.`,
    liste: 'Ваші форми', fertig_titel: 'Готово!',
    fertig_text: 'Завантажте заповнену форму, роздрукуйте та підпишіть її. Здайте її в Jobcenter разом з копіями документів.',
    naechstes: 'Далі', alle_fertig: 'Усі форми з вашого списку заповнені.', name_frau: 'Ваша супровідниця · зображення створене ШІ', name_mann: 'Ваш супровідник · зображення створене ШІ',
    feld_datum: 'ДД.ММ.РРРР', verlassen: 'Після виходу ваші дані зникнуть. Спочатку завантажте форму.', laden: 'Форма завантажується …',
    fehler: 'Не вдалося завантажити форму. Оновіть сторінку.', zeile: 'Рядок',
  },
  ar: {
    vorzeile: 'الوضع 2 · تعبئة الطلب', titel: 'سأرشدك خلال طلبك.',
    einleitung: 'سنمرّ على النموذج الرسمي الحقيقي سؤالاً بسؤال. أشرح لك كل سؤال بلغتك وأخبرك بالملاحق (Anlagen) التي تحتاجها أيضاً.',
    marke_geraet: 'بياناتك تبقى على جهازك', marke_ki: 'نصائح كتبها ذكاء اصطناعي ومُراجَعة وفق النص الرسمي', marke_inoffiziell: 'غير رسمي – ليس خدمة من Jobcenter',
    wahl_ha: 'أقدّم الطلب لأول مرة', wahl_ha_text: 'الطلب الرئيسي (Hauptantrag) – ثم الملاحق التي تحتاجها',
    wahl_wba: 'أطلب استمرار الصرف', wahl_wba_text: 'طلب الاستمرار (Weiterbewilligungsantrag) عند انتهاء فترة الموافقة',
    wahl_anlage: 'أحتاج ملحقاً واحداً فقط', original: 'النسخة الأصلية من الوكالة الاتحادية للعمل', zurueck: 'رجوع', weiter: 'التالي',
    abschnitt: 'تخطي القسم', herunterladen: 'تنزيل النموذج', abschnitt_ort: 'القسم', frage: 'السؤال', von: 'من',
    kein_tipp: 'لا توجد لديّ نصيحة مُراجَعة لهذا السؤال. اقرأ السؤال في النموذج بعناية.',
    ki: 'نصيحة من ذكاء اصطناعي · المصدر', hinweis: 'إرشاد التعبئة الرسمي', stand: 'بتاريخ', seite: 'الصفحة',
    anlage_dazu: (forms) => `لهذا تحتاج أيضاً إلى: ${forms}. أضفته إلى قائمتك.`,
    sprung: (n) => `ثم تابع بالسؤال ${n}.`,
    liste: 'نماذجك', fertig_titel: 'تم!',
    fertig_text: 'نزّل النموذج المعبّأ واطبعه ووقّع عليه. سلّمه إلى Jobcenter مع نسخ من مستنداتك.',
    naechstes: 'المتابعة مع', alle_fertig: 'تم ملء جميع النماذج في قائمتك.', name_frau: 'مرافقتك · صورة مولّدة بالذكاء الاصطناعي', name_mann: 'مرافقك · صورة مولّدة بالذكاء الاصطناعي',
    feld_datum: 'TT.MM.JJJJ', verlassen: 'ستفقد بياناتك عند المغادرة. نزّل النموذج أولاً.', laden: 'جارٍ تحميل النموذج …',
    fehler: 'تعذّر تحميل النموذج. يرجى إعادة تحميل الصفحة.', zeile: 'سطر',
  },
  tr: {
    vorzeile: 'Mod 2 · Başvuruyu doldurma', titel: 'Başvurunuzda size eşlik ediyorum.',
    einleitung: 'Gerçek resmi formu soru soru birlikte dolduruyoruz. Her soruyu kendi dilinizde açıklıyor ve ek olarak hangi eklere (Anlagen) ihtiyacınız olduğunu söylüyorum.',
    marke_geraet: 'Girdileriniz cihazınızda kalır', marke_ki: 'İpuçlarını bir yapay zekâ yazdı, resmi metne göre kontrol edildi', marke_inoffiziell: 'Resmi değil – Jobcenter hizmeti değildir',
    wahl_ha: 'İlk kez başvuruyorum', wahl_ha_text: 'Ana başvuru (Hauptantrag) – ardından gereken ekler',
    wahl_wba: 'Devam başvurusu yapıyorum', wahl_wba_text: 'Onay süreniz bittiğinde devam başvurusu (Weiterbewilligungsantrag)',
    wahl_anlage: 'Sadece bir eke ihtiyacım var', original: 'Federal İş Ajansı’ndaki asıl form', zurueck: 'Geri', weiter: 'İleri',
    abschnitt: 'Bölümü atla', herunterladen: 'Formu indir', abschnitt_ort: 'Bölüm', frage: 'Soru', von: '/',
    kein_tipp: 'Bu soru için kontrol edilmiş bir ipucum yok. Lütfen formdaki soruyu dikkatlice okuyun.',
    ki: 'Yapay zekâ ipucu · kaynak', hinweis: 'Resmi doldurma açıklaması', stand: 'Tarih', seite: 'Sayfa',
    anlage_dazu: (forms) => `Bunun için ayrıca şunlar gerekir: ${forms}. Listenize ekledim.`,
    sprung: (n) => `Ardından ${n}. soru ile devam edin.`,
    liste: 'Formlarınız', fertig_titel: 'Tamamlandı!',
    fertig_text: 'Doldurulmuş formu indirin, yazdırın ve imzalayın. Belgelerinizin kopyalarıyla birlikte Jobcenter’e teslim edin.',
    naechstes: 'Devam:', alle_fertig: 'Listenizdeki tüm formlar dolduruldu.', name_frau: 'Rehberiniz · yapay zekâ ile üretilmiş görsel', name_mann: 'Rehberiniz · yapay zekâ ile üretilmiş görsel',
    feld_datum: 'GG.AA.YYYY', verlassen: 'Sayfadan çıkınca girdileriniz kaybolur. Önce formu indirin.', laden: 'Form yükleniyor …',
    fehler: 'Form yüklenemedi. Lütfen sayfayı yenileyin.', zeile: 'Satır',
  },
  ru: {
    vorzeile: 'Режим 2 · Заполнение заявления', titel: 'Я проведу вас через ваше заявление.',
    einleitung: 'Мы пройдём настоящий официальный бланк вопрос за вопросом. Я объясню каждый вопрос на вашем языке и скажу, какие приложения вам ещё понадобятся.',
    marke_geraet: 'Ваши данные остаются на вашем устройстве', marke_ki: 'Подсказки написал ИИ, проверены по официальному тексту', marke_inoffiziell: 'Неофициально – не услуга Jobcenter',
    wahl_ha: 'Я подаю заявление впервые', wahl_ha_text: 'Основное заявление (Hauptantrag) – затем нужные вам приложения',
    wahl_wba: 'Я подаю заявление на продление', wahl_wba_text: 'Заявление на продление (Weiterbewilligungsantrag), когда заканчивается период выплат',
    wahl_anlage: 'Мне нужно только одно приложение', original: 'Оригинал Федерального агентства по труду', zurueck: 'Назад', weiter: 'Далее',
    abschnitt: 'Пропустить раздел', herunterladen: 'Скачать бланк', abschnitt_ort: 'Раздел', frage: 'Вопрос', von: 'из',
    kein_tipp: 'К этому вопросу у меня нет проверенной подсказки. Внимательно прочитайте вопрос в бланке.',
    ki: 'Подсказка ИИ · источник', hinweis: 'Официальная подсказка по заполнению', stand: 'Редакция', seite: 'Страница',
    anlage_dazu: (forms) => `Для этого вам также нужно: ${forms}. Я добавила это в ваш список.`,
    sprung: (n) => `Затем переходите к вопросу ${n}.`,
    liste: 'Ваши бланки', fertig_titel: 'Готово!',
    fertig_text: 'Скачайте заполненный бланк, распечатайте и подпишите его. Сдайте его в Jobcenter вместе с копиями подтверждающих документов.',
    naechstes: 'Далее', alle_fertig: 'Все бланки из вашего списка заполнены.', name_frau: 'Ваша помощница · изображение создано ИИ', name_mann: 'Ваш помощник · изображение создано ИИ',
    feld_datum: 'ДД.ММ.ГГГГ', verlassen: 'При уходе со страницы ваши данные пропадут. Сначала скачайте бланк.', laden: 'Бланк загружается …',
    fehler: 'Не удалось загрузить бланк. Пожалуйста, обновите страницу.', zeile: 'Строка',
  },
};

const CHOICE_KINDS = new Set(['check', 'radio']);
const FORM_REFERENCE = /Anlage ([A-Z][A-Z0-9]{1,3})\b/g;
const REQUIRED_FORM = /Anlage ([A-Z][A-Z0-9]{1,3}): Dieses Formular füllen Sie/g;
const SKIP_REFERENCE = /weiter mit ([0-9]{1,3})/;
const RENDER_SCALE_LIMIT = 2.5;
const FIELD_FONT_SHARE = 0.62;
const MAX_FIELD_FONT_PX = 15;

const state = {
  lang: language(),
  overview: [],
  queue: [],
  done: new Set(),
  values: new Map(),
  form: null,
  questions: [],
  index: 0,
  documents: new Map(),
  renderedPage: null,
  finished: false,
};

const $ = (id) => document.getElementById(id);
const escape = (text) => String(text ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const t = (key) => TEXT[state.lang][key] ?? TEXT.de[key];
const person = () => (state.lang === 'ar' ? 'mann' : 'frau');

function applyLanguage() {
  document.querySelectorAll('[data-t]').forEach((node) => { node.textContent = t(node.dataset.t); });
  $('start-text').dir = direction(state.lang);
  $('begleitung').dir = direction(state.lang);
  $('start-bild').src = `bilder/${person()}_grundbild.webp`;
  $('person-name').textContent = t(person() === 'mann' ? 'name_mann' : 'name_frau');
  if (state.form) showStep();
}

function formValues(key) {
  if (!state.values.has(key)) state.values.set(key, new Map());
  return state.values.get(key);
}

function readValue(field) {
  const stored = formValues(state.form.key).get(field.name);
  if (field.kind === 'check') return stored === true;
  if (field.kind === 'radio') return stored === field.value;
  return stored ?? '';
}

function writeValue(field, value) {
  formValues(state.form.key).set(field.name, value);
  syncInputs(field);
}

function syncInputs(field) {
  document.querySelectorAll(`[data-feld="${CSS.escape(field.name)}"]`).forEach((input) => {
    if (input.type === 'checkbox') input.checked = formValues(state.form.key).get(field.name) === true;
    else if (input.type === 'radio') input.checked = formValues(state.form.key).get(field.name) === input.value;
    else if (document.activeElement !== input) input.value = formValues(state.form.key).get(field.name) ?? '';
  });
}

function onInput(field, input) {
  if (field.kind === 'check') writeValue(field, input.checked);
  else if (field.kind === 'radio') { if (input.checked) writeValue(field, field.value); }
  else writeValue(field, input.value);
  setExpression('hoert');
}

function makeInput(field, inPanel) {
  let input;
  if (field.kind === 'area') input = document.createElement('textarea');
  else {
    input = document.createElement('input');
    input.type = field.kind === 'check' ? 'checkbox' : field.kind === 'radio' ? 'radio' : 'text';
  }
  input.dataset.feld = field.name;
  if (field.kind === 'radio') { input.name = `${inPanel ? 'p' : 'f'}-${field.name}`; input.value = field.value; }
  if (field.kind === 'date') input.placeholder = inPanel ? t('feld_datum') : '';
  if (field.kind === 'number') input.inputMode = 'decimal';
  if (field.kind === 'check' || field.kind === 'radio') input.checked = readValue(field);
  else input.value = readValue(field);
  if (!inPanel) input.setAttribute('aria-label', field.label);
  input.addEventListener(field.kind === 'check' || field.kind === 'radio' ? 'change' : 'input', () => onInput(field, input));
  return input;
}

function flatten(form) {
  return form.sections.flatMap((section) => section.questions.map((question) => ({ section, question })));
}

async function openForm(key) {
  if (!state.queue.includes(key)) state.queue.push(key);
  $('start').hidden = true;
  $('arbeit').classList.add('an');
  $('blase').innerHTML = `<p>${escape(t('laden'))}</p>`;
  try {
    const response = await fetch(`formulare/${key}.json`);
    if (!response.ok) throw new Error(response.statusText);
    state.form = await response.json();
    state.form.key = key;
  } catch (error) {
    $('blase').innerHTML = `<p>${escape(t('fehler'))}</p>`;
    return;
  }
  state.questions = flatten(state.form.form);
  state.index = 0;
  state.finished = false;
  state.renderedPage = null;
  for (const required of requiredForms(state.form.form)) addToQueue(required);
  $('formular-titel').textContent = state.form.form.title;
  $('original').href = state.form.form.url;
  window.scrollTo({ top: 0 });
  await showStep();
}

function requiredForms(form) {
  const notes = form.sections.filter((section) => !section.questions.length).map((section) => section.note).join(' ');
  return [...notes.matchAll(REQUIRED_FORM)].map((match) => match[1]);
}

function addToQueue(key) {
  if (state.overview.some((form) => form.key === key) && !state.queue.includes(key)) state.queue.push(key);
}

async function loadDocument(file) {
  if (!state.documents.has(file)) state.documents.set(file, pdfjs.getDocument(`formulare/${file}`).promise);
  return state.documents.get(file);
}

async function renderPage(pageNumber) {
  const viewer = $('blattansicht');
  if (state.renderedPage === `${state.form.key}:${pageNumber}`) return;
  const documentProxy = await loadDocument(state.form.form.file);
  const page = await documentProxy.getPage(pageNumber);
  const base = page.getViewport({ scale: 1 });
  const cssWidth = Math.min(viewer.clientWidth - 28, 900);
  const cssScale = cssWidth / base.width;
  const pixelScale = Math.min(cssScale * (window.devicePixelRatio || 1), RENDER_SCALE_LIMIT);
  const viewport = page.getViewport({ scale: pixelScale });
  const cssViewport = page.getViewport({ scale: cssScale });
  const sheet = document.createElement('div');
  sheet.className = 'seite';
  sheet.style.width = `${cssWidth}px`;
  const canvas = document.createElement('canvas');
  canvas.width = Math.round(viewport.width);
  canvas.height = Math.round(viewport.height);
  sheet.append(canvas);
  await page.render({ canvasContext: canvas.getContext('2d'), viewport }).promise;
  const layer = document.createElement('div');
  layer.className = 'feldlage';
  for (const { question } of state.questions) {
    for (const field of question.fields) {
      if (field.page !== pageNumber) continue;
      const [x1, y1, x2, y2] = cssViewport.convertToViewportRectangle(field.rect);
      const input = makeInput(field, false);
      input.dataset.frage = question.number;
      const height = Math.abs(y2 - y1);
      Object.assign(input.style, {
        left: `${Math.min(x1, x2)}px`, top: `${Math.min(y1, y2)}px`,
        width: `${Math.abs(x2 - x1)}px`, height: `${height}px`,
        fontSize: `${Math.min(MAX_FIELD_FONT_PX, height * FIELD_FONT_SHARE)}px`,
      });
      layer.append(input);
    }
  }
  sheet.append(layer);
  const label = document.createElement('p');
  label.className = 'seitenzahl';
  label.textContent = `${t('seite')} ${pageNumber} ${t('von')} ${state.form.form.pages}`;
  viewer.replaceChildren(sheet, label);
  state.renderedPage = `${state.form.key}:${pageNumber}`;
}

function setExpression(expression) {
  const image = $('person');
  const source = `bilder/${person()}_${expression}.webp`;
  if (!image.src.endsWith(source)) image.src = source;
}

function choiceFields(question) {
  return question.fields.filter((field) => CHOICE_KINDS.has(field.kind));
}

function panelInputs(question, translation) {
  const box = document.createElement('div');
  box.className = 'eingaben';
  const choices = choiceFields(question);
  const translatedOptions = translation?.options || [];
  const rows = new Map();
  for (const field of question.fields) {
    if (CHOICE_KINDS.has(field.kind)) {
      const wrapper = document.createElement('label');
      wrapper.className = 'wahlfeld';
      const index = choices.indexOf(field);
      const extra = state.lang !== 'de' && translatedOptions[index] ? `<small dir="auto">${escape(translatedOptions[index])}</small>` : '';
      wrapper.append(makeInput(field, true));
      wrapper.insertAdjacentHTML('beforeend', `<span>${escape(field.label)}${extra}</span>`);
      box.append(wrapper);
    } else if (field.row != null) {
      if (!rows.has(field.row)) rows.set(field.row, []);
      rows.get(field.row).push(field);
    } else {
      const wrapper = document.createElement('label');
      wrapper.innerHTML = `<span>${escape(field.label)}</span>`;
      wrapper.append(makeInput(field, true));
      box.append(wrapper);
    }
  }
  if (rows.size) {
    const columns = [...rows.values()][0].map((field) => field.label);
    const table = document.createElement('table');
    table.innerHTML = `<tr><th>${escape(t('zeile'))}</th>${columns.map((c) => `<th>${escape(c)}</th>`).join('')}</tr>`;
    for (const [row, fields] of rows) {
      const line = document.createElement('tr');
      line.innerHTML = `<td>${row}</td>`;
      for (const field of fields) { const cell = document.createElement('td'); cell.append(makeInput(field, true)); line.append(cell); }
      table.append(line);
    }
    const holder = document.createElement('div');
    holder.className = 'tabelle';
    holder.append(table);
    box.append(holder);
  }
  return box;
}

function selectedLabels(question) {
  return choiceFields(question).filter((field) => readValue(field)).map((field) => field.label);
}

function followUps(question) {
  const labels = selectedLabels(question).join(' ');
  return [...new Set([...labels.matchAll(FORM_REFERENCE)].map((match) => match[1]))];
}

function hintHtml(question) {
  return question.hints.map((name) => {
    const hint = state.form.hints[hintKey(name)];
    if (!hint) return '';
    return `<details dir="ltr" lang="de"><summary>${escape(t('hinweis'))}: ${escape(hint.title)}</summary><p>${escape(hint.text)}</p>
      <p><small><a href="${escape(hint.url)}" target="_blank" rel="noopener">arbeitsagentur.de</a> · ${escape(t('stand'))} ${escape(hint.stand)}</small></p></details>`;
  }).join('');
}

function hintKey(title) {
  return title.replace(/\b(\w+)\/in\b/g, '$1in $1').toLowerCase().replace(/[^a-zäöüß]+/g, ' ').trim();
}

async function showStep() {
  if (state.finished) { showFinished(); return; }
  const { section, question } = state.questions[state.index];
  const tip = state.form.tips[`${state.form.key}:${question.number}`];
  const translation = state.lang === 'de' ? null : tip?.translations?.[state.lang];
  setExpression(tip?.mood === 'warnt' ? 'tipp' : 'zeigt');
  const sectionTitle = section.letter ? `${t('abschnitt_ort')} ${section.letter} · ${section.title}` : state.form.form.title;
  const tipText = translation?.tip || tip?.tip;
  const tipBlock = tipText
    ? `<div class="tipp ${tip.mood === 'warnt' ? 'warnt' : ''}"><div dir="auto">${escape(tipText)}</div><small>${escape(t('ki'))}: ${escape(tip.sources.join(' · '))}</small></div>`
    : `<div class="tipp"><div>${escape(t('kein_tipp'))}</div></div>`;
  const blase = $('blase');
  blase.innerHTML = `<div class="ort">${escape(sectionTitle)}</div>
    <div class="ort">${escape(t('frage'))} ${question.number} · ${state.index + 1} ${escape(t('von'))} ${state.questions.length}</div>
    ${question.note ? `<p class="notiz" lang="de" dir="ltr">${escape(question.note)}</p>` : ''}
    <p class="frage" lang="de" dir="ltr">${escape(question.text)}</p>
    ${translation?.question ? `<p class="uebersetzt" dir="auto">${escape(translation.question)}</p>` : ''}
    ${tipBlock}${hintHtml(question)}<div id="folge"></div>`;
  blase.append(panelInputs(question, translation));
  $('begleitung').scrollTop = 0;
  blase.querySelectorAll('input,textarea').forEach((input) => input.addEventListener('change', () => updateFollowUp(question)));
  updateFollowUp(question);
  $('fortschritt').querySelector('i').style.width = `${(state.index / state.questions.length) * 100}%`;
  $('zurueck').disabled = state.index === 0;
  renderList();
  await renderPage(question.page);
  highlight(question);
}

function updateFollowUp(question) {
  const box = $('folge');
  if (!box) return;
  const forms = followUps(question);
  const skip = selectedLabels(question).map((label) => label.match(SKIP_REFERENCE)).find(Boolean);
  const parts = [];
  if (forms.length) parts.push(TEXT[state.lang].anlage_dazu(forms.map((key) => `Anlage ${key}`).join(', ')));
  if (skip) parts.push(TEXT[state.lang].sprung(skip[1]));
  box.innerHTML = parts.length ? `<p class="tipp" dir="auto">${escape(parts.join(' '))}</p>` : '';
  forms.forEach(addToQueue);
  renderList();
}

function highlight(question) {
  const viewer = $('blattansicht');
  let first = null;
  viewer.querySelectorAll('.feldlage > *').forEach((input) => {
    const active = Number(input.dataset.frage) === question.number;
    input.classList.toggle('aktiv', active);
    if (active && !first) first = input;
  });
  if (first) viewer.scrollTo({ top: Math.max(0, first.offsetTop - viewer.clientHeight / 3), behavior: 'smooth' });
}

function next() {
  const { question } = state.questions[state.index];
  const skip = selectedLabels(question).map((label) => label.match(SKIP_REFERENCE)).find(Boolean);
  if (skip) {
    const target = state.questions.findIndex((item) => item.question.number === Number(skip[1]));
    if (target > state.index) { state.index = target; showStep(); return; }
  }
  if (state.index + 1 < state.questions.length) { state.index += 1; showStep(); return; }
  state.finished = true;
  state.done.add(state.form.key);
  showStep();
}

function previous() {
  if (state.finished) { state.finished = false; showStep(); return; }
  if (state.index > 0) { state.index -= 1; showStep(); }
}

function skipSection() {
  const current = state.questions[state.index].section;
  const target = state.questions.findIndex((item, index) => index > state.index && item.section !== current);
  if (target < 0) { state.index = state.questions.length - 1; next(); return; }
  state.index = target;
  showStep();
}

function showFinished() {
  setExpression('freut');
  $('fortschritt').querySelector('i').style.width = '100%';
  const upcoming = state.queue.find((key) => !state.done.has(key));
  const nextForm = state.overview.find((form) => form.key === upcoming);
  $('blase').innerHTML = `<div class="fertig-blase" dir="auto"><p class="frage">${escape(t('fertig_titel'))}</p><p>${escape(t('fertig_text'))}</p>
    ${nextForm ? `<button class="knopf haupt" type="button" id="naechstes">${escape(t('naechstes'))} ${escape(nextForm.title)}</button>` : `<p>${escape(t('alle_fertig'))}</p>`}</div>`;
  if (nextForm) $('naechstes').addEventListener('click', () => openForm(nextForm.key));
  renderList();
}

function renderList() {
  const items = state.queue.map((key) => {
    const form = state.overview.find((item) => item.key === key);
    const classes = [state.done.has(key) ? 'fertig' : '', state.form?.key === key ? 'jetzt' : ''].join(' ').trim();
    return `<li class="${classes}"><button class="knopf" type="button" data-oeffnen="${key}" ${state.form?.key === key ? 'disabled' : ''}>${escape(form ? form.title : key)}</button></li>`;
  }).join('');
  $('liste').innerHTML = `<b>${escape(t('liste'))}</b><ol>${items}</ol>`;
  $('liste').querySelectorAll('[data-oeffnen]').forEach((button) => button.addEventListener('click', () => openForm(button.dataset.oeffnen)));
}

async function download() {
  const { PDFDocument } = window.PDFLib;
  const bytes = await (await fetch(`formulare/${state.form.form.file}`)).arrayBuffer();
  const pdf = await PDFDocument.load(bytes);
  const form = pdf.getForm();
  const values = formValues(state.form.key);
  for (const { question } of state.questions) {
    for (const field of question.fields) {
      const value = values.get(field.name);
      if (value === undefined || value === '' || value === false) continue;
      if (field.kind === 'check') form.getCheckBox(field.name).check();
      else if (field.kind === 'radio') {
        if (value !== field.value) continue;
        const group = form.getRadioGroup(field.name);
        const options = group.getOptions();
        group.select(options.includes(value) ? value : options[Number(value)]);
      } else form.getTextField(field.name).setText(String(value));
    }
  }
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([await pdf.save()], { type: 'application/pdf' }));
  link.download = `${state.form.key}-ausgefuellt.pdf`;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 10000);
}

function hasEntries() {
  return [...state.values.values()].some((values) => [...values.values()].some((value) => value !== '' && value !== false));
}

async function start() {
  applyLanguage();
  try {
    state.overview = (await (await fetch('formulare/index.json')).json()).forms;
  } catch (error) {
    $('anlagen').textContent = t('fehler');
    return;
  }
  $('anlagen').replaceChildren(...state.overview.filter((form) => !['HA', 'WBA'].includes(form.key)).map((form) => {
    const button = document.createElement('button');
    button.className = 'knopf';
    button.type = 'button';
    button.textContent = form.title;
    button.addEventListener('click', () => openForm(form.key));
    return button;
  }));
  document.querySelectorAll('.wahl [data-form]').forEach((button) => button.addEventListener('click', () => openForm(button.dataset.form)));
  window.addEventListener('pagelanguage', (event) => { state.lang = event.detail; applyLanguage(); });
  $('weiter').addEventListener('click', next);
  $('zurueck').addEventListener('click', previous);
  $('abschnitt').addEventListener('click', skipSection);
  $('herunterladen').addEventListener('click', download);
  window.addEventListener('beforeunload', (event) => { if (hasEntries()) { event.preventDefault(); event.returnValue = t('verlassen'); } });
  let resizeTimer;
  window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => { if (state.form && !state.finished) { state.renderedPage = null; showStep(); } }, 250);
  });
}

start();
