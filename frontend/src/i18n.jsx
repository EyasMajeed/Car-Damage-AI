// Language: English and Arabic strings, plus a provider that sets lang/dir on <html>.
import { createContext, useContext, useEffect, useState } from 'react'

const STORAGE_KEY = 'cdai-lang'

const strings = {
  en: {
    appName: 'Car Damage AI',
    switchTo: 'العربية',
    switchLabel: 'Switch to Arabic',
    skip: 'Skip to content',

    // Home
    homeTitle: 'A condition report for your car, from one photo.',
    homeLead:
      'Take a photo of the damage. Two AI models find what is damaged and which part of the car it is on.',
    startReport: 'Start a report',
    example: 'Example',
    exampleNote: 'Example report. Your results will be based on your own photo.',
    stepPhoto: 'Photo',
    stepPhotoText: 'One clear photo of the damaged area. JPG or PNG, up to 10 MB.',
    stepCheck: 'Two models check it',
    stepCheckText: 'One finds the damage, the other finds the car parts. Each damage is matched to its part.',
    stepReport: 'Your report',
    stepReportText: 'What is damaged, where, how sure the AI is, and how much of the photo it covers.',
    privacy: 'Photos are deleted from the server after 10 minutes.',
    disclaimer: 'This is an AI estimate, not an insurance assessment. Repair costs are not estimated.',

    // Upload
    uploadTitle: 'New report',
    uploadLead: 'Add one photo of the damaged area.',
    photoCaption: 'Photo of the damage',
    choosePhoto: 'Choose or take a photo',
    dropHint: 'or drop or paste it here',
    formats: 'JPG or PNG, up to 10 MB',
    replacePhoto: 'Change photo',
    removePhoto: 'Remove photo',
    analyze: 'Analyze photo',
    analyzing: 'Analyzing…',
    analyzingTitle: 'Checking your photo',
    analyzingSteps: 'Looking for damage, then matching it to car parts. This usually takes a few seconds.',
    tipsCaption: 'For the best result',
    tip1: 'Get close enough that the damage fills most of the photo.',
    tip2: 'Use daylight and avoid glare or reflections.',
    tip3: 'Keep the camera steady so the photo is sharp.',
    fileCaption: 'File',
    serviceDown: 'The analysis service is not reachable right now. You can still pick a photo; try again in a moment.',
    backHome: 'Back',

    // Results
    resultsTitle: 'Condition report',
    reportNo: 'Report no.',
    date: 'Date',
    timeTaken: 'Time taken',
    findingsCount: 'Findings',
    seconds: (n) => `${n} s`,
    ms: (n) => `${n} ms`,
    diagramCaption: 'Damage on the car',
    diagramLabel: (n) => `Top view of a car with ${n} damaged ${String(n) === '1' ? 'part' : 'parts'} marked`,
    front: 'Front',
    rear: 'Rear',
    findingCaption: (n) => `Finding ${n}`,
    sentence: (damage, part) => `${damage} on the ${part}`,
    sentenceUnknown: (damage) => `${damage}, part not identified`,
    confidence: 'AI confidence',
    area: 'Area',
    areaValue: (p) => `${p}% of photo`,
    areaOf: 'of the visible photo',
    needsCheck: 'Needs a human check',
    needsCheckText: 'The AI is not sure about this one. Have a person look at it.',
    sideUnknown: 'Side not detected',
    noDamageTitle: 'No damage found',
    noDamageText: 'The AI did not find damage it was sure about.',
    remarks: 'Remarks',
    photoCaptionResults: 'Photo',
    original: 'Original',
    aiMarked: 'AI marked',
    imageExpired: 'The marked photo is no longer available. Photos are deleted after 10 minutes.',
    newReport: 'New report',
    noReportTitle: 'No report yet',
    noReportText: 'Reports are not saved. Start a new report to analyze a photo.',
    legendDamage: 'Damaged',
    legendCheck: 'Needs a check',
    legendOk: 'No damage',
    partCaption: 'Part',
    heroDrawingLabel: 'Engineering sketch of a car seen from above, assembling part by part as you scroll, then marked with damage.',
    heroStep1: 'The parts model maps the car',
    heroStep1Text: 'It separates the car into 13 parts: bumpers, hood, doors, mirrors, lamps, glass, trunk and wheels.',
    heroStep2: 'The damage model marks what is wrong',
    heroStep2Text: 'Dents, scratches, cracks, shattered glass, broken lamps and flat tires, each placed on its part. Unsure findings are flagged for a person.',
    heroStep3: 'You get a condition report',
    heroStep3Text: 'Every finding in plain words, with confidence, affected area and your photo side by side.',
    heroScroll: 'Scroll to draw the car',
    heroNotes: 'Notes',
    heroNoteGo: (n, title) => `Show note ${n}: ${title}`,
    heroTbView: 'TOP VIEW',
    heroTbParts: '13 PARTS',
    heroTbModels: '2 MODELS',
    heroTbScale: 'NOT TO SCALE',
    homeSampleTitle: 'What your report looks like',
    homeSampleLead: 'Tap the car or a finding to see how each damage is tied to its part.',
    exploreHint: 'Tap any part of the car to see what was found there.',
    partNone: 'No damage found on this part.',
    partFindings: (n) => `${n} ${String(n) === '1' ? 'finding' : 'findings'}`,
    compare: 'Compare',
    compareLabel: 'Slide to compare the original photo with the AI-marked photo',
    copySummary: 'Copy summary',
    copied: 'Copied',
    print: 'Print or save PDF',
    summaryHeader: (id, date) => `Car condition report ${id} (${date})`,
    summaryLine: (n, sentence, conf, area) => `${n}. ${sentence}: ${conf}% AI confidence, ${area}% of the photo`,
    legendSide: 'Side not detected',
    summaryUnknown: (n) => `${n} with no place on the outline`,
    findingsCaption: 'Findings',
    summaryParts: (n) => `${n} ${String(n) === '1' ? 'part' : 'parts'} affected`,
    summaryChecks: (n) => `${n} to check by a person`,

    // Errors
    errors: {
      invalid_file_type: 'This file type is not supported. Use a JPG or PNG photo.',
      file_too_large: 'This photo is larger than 10 MB. Use a smaller photo.',
      unreadable_image: 'This file could not be opened as an image. Try another photo.',
      not_found: 'This result is no longer available.',
      network: 'Could not reach the analysis service. Check your connection and try again.',
      timeout: 'The analysis took too long. Please try again.',
      server: 'Something went wrong on the server. Please try again.',
    },
    tryAgain: 'Try again',

    damage: {
      dent: 'Dent',
      scratch: 'Scratch',
      crack: 'Crack',
      glass_shatter: 'Shattered glass',
      lamp_broken: 'Broken lamp',
      tire_flat: 'Flat tire',
    },
    part: {
      rear_bumper: 'rear bumper',
      rear_door: 'rear door',
      rear_windshield: 'rear windshield',
      taillight: 'taillight',
      front_bumper: 'front bumper',
      front_door: 'front door',
      windshield: 'windshield',
      headlight: 'headlight',
      hood: 'hood',
      mirror: 'side mirror',
      tailgate: 'tailgate',
      trunk: 'trunk',
      wheel: 'wheel',
      unknown: 'unidentified part',
    },
  },

  ar: {
    appName: 'Car Damage AI',
    switchTo: 'English',
    switchLabel: 'التبديل إلى الإنجليزية',
    skip: 'تخطَّ إلى المحتوى',

    homeTitle: 'تقرير حالة لسيارتك من صورة واحدة.',
    homeLead: 'صوّر الضرر، ويحدد نموذجان للذكاء الاصطناعي نوع الضرر والجزء المتضرر من السيارة.',
    startReport: 'ابدأ تقريرًا',
    example: 'مثال',
    exampleNote: 'تقرير توضيحي. نتائجك ستعتمد على صورتك أنت.',
    stepPhoto: 'الصورة',
    stepPhotoText: 'صورة واضحة واحدة للمنطقة المتضررة. JPG أو PNG بحجم حتى 10 ميجابايت.',
    stepCheck: 'يفحصها نموذجان',
    stepCheckText: 'الأول يكتشف الضرر، والثاني يحدد أجزاء السيارة، ثم يُربط كل ضرر بجزئه.',
    stepReport: 'تقريرك',
    stepReportText: 'ما المتضرر، وأين، ومدى ثقة الذكاء الاصطناعي، وكم يغطي من الصورة.',
    privacy: 'تُحذف الصور من الخادم بعد 10 دقائق.',
    disclaimer: 'هذا تقدير من الذكاء الاصطناعي وليس تقييمًا تأمينيًا. لا يتم تقدير تكلفة الإصلاح.',

    uploadTitle: 'تقرير جديد',
    uploadLead: 'أضف صورة واحدة للمنطقة المتضررة.',
    photoCaption: 'صورة الضرر',
    choosePhoto: 'اختر صورة أو التقطها',
    dropHint: 'أو أفلتها أو الصقها هنا',
    formats: 'JPG أو PNG بحجم حتى 10 ميجابايت',
    replacePhoto: 'تغيير الصورة',
    removePhoto: 'إزالة الصورة',
    analyze: 'حلّل الصورة',
    analyzing: 'جارٍ التحليل…',
    analyzingTitle: 'نفحص صورتك',
    analyzingSteps: 'نبحث عن الضرر ثم نربطه بأجزاء السيارة. يستغرق ذلك عادةً ثوانيَ قليلة.',
    tipsCaption: 'لأفضل نتيجة',
    tip1: 'اقترب بحيث يملأ الضرر معظم الصورة.',
    tip2: 'صوّر في ضوء النهار وتجنب الانعكاسات.',
    tip3: 'ثبّت الكاميرا لتكون الصورة واضحة.',
    fileCaption: 'الملف',
    serviceDown: 'خدمة التحليل غير متاحة الآن. يمكنك اختيار صورة، ثم المحاولة بعد قليل.',
    backHome: 'رجوع',

    resultsTitle: 'تقرير الحالة',
    reportNo: 'رقم التقرير',
    date: 'التاريخ',
    timeTaken: 'المدة',
    findingsCount: 'الملاحظات',
    seconds: (n) => `${n} ث`,
    ms: (n) => `${n} مللي ثانية`,
    diagramCaption: 'الضرر على السيارة',
    diagramLabel: (n) => `منظر علوي لسيارة مع تحديد ${n} من الأجزاء المتضررة`,
    front: 'الأمام',
    rear: 'الخلف',
    findingCaption: (n) => `الملاحظة ${n}`,
    sentence: (damage, part) => `${damage} في ${part}`,
    sentenceUnknown: (damage) => `${damage}، الجزء غير محدد`,
    confidence: 'ثقة الذكاء الاصطناعي',
    area: 'المساحة',
    areaValue: (p) => `${p}% من الصورة`,
    areaOf: 'من الصورة الظاهرة',
    needsCheck: 'تحتاج فحصًا بشريًا',
    needsCheckText: 'الذكاء الاصطناعي غير متأكد من هذه الملاحظة. اطلب من شخص مراجعتها.',
    sideUnknown: 'الجهة غير محددة',
    noDamageTitle: 'لم يُعثر على ضرر',
    noDamageText: 'لم يجد الذكاء الاصطناعي ضررًا بثقة كافية.',
    remarks: 'ملاحظات',
    photoCaptionResults: 'الصورة',
    original: 'الأصلية',
    aiMarked: 'بتحديد الذكاء الاصطناعي',
    imageExpired: 'الصورة المحددة لم تعد متاحة. تُحذف الصور بعد 10 دقائق.',
    newReport: 'تقرير جديد',
    noReportTitle: 'لا يوجد تقرير بعد',
    noReportText: 'التقارير لا تُحفظ. ابدأ تقريرًا جديدًا لتحليل صورة.',
    legendDamage: 'متضرر',
    legendCheck: 'يحتاج فحصًا',
    legendOk: 'لا ضرر',
    partCaption: 'الجزء',
    heroDrawingLabel: 'رسم هندسي لسيارة من الأعلى، تُجمَّع أجزاؤها أثناء التمرير ثم يُحدَّد عليها الضرر.',
    heroStep1: 'نموذج الأجزاء يرسم خريطة السيارة',
    heroStep1Text: 'يقسّم السيارة إلى 13 جزءًا: الصدامات وغطاء المحرك والأبواب والمرايا والمصابيح والزجاج وصندوق الأمتعة والعجلات.',
    heroStep2: 'نموذج الضرر يحدد ما المتضرر',
    heroStep2Text: 'الانبعاجات والخدوش والشروخ والزجاج المحطم والمصابيح المكسورة والإطارات المثقوبة، وكلٌّ على جزئه. الملاحظات غير المؤكدة تُحال إلى شخص.',
    heroStep3: 'تحصل على تقرير حالة',
    heroStep3Text: 'كل ملاحظة بكلمات واضحة، مع نسبة الثقة والمساحة المتأثرة وصورتك جنبًا إلى جنب.',
    heroScroll: 'مرّر لرسم السيارة',
    heroNotes: 'ملاحظات',
    heroNoteGo: (n, title) => `اعرض الملاحظة ${n}: ${title}`,
    heroTbView: 'منظر علوي',
    heroTbParts: '13 جزءًا',
    heroTbModels: 'نموذجان',
    heroTbScale: 'بدون مقياس',
    homeSampleTitle: 'هكذا يبدو تقريرك',
    homeSampleLead: 'اضغط على السيارة أو على ملاحظة لترى كيف يرتبط كل ضرر بجزئه.',
    exploreHint: 'اضغط على أي جزء من السيارة لترى ما وُجد فيه.',
    partNone: 'لم يُعثر على ضرر في هذا الجزء.',
    partFindings: (n) => `عدد الملاحظات: ${n}`,
    compare: 'مقارنة',
    compareLabel: 'اسحب للمقارنة بين الصورة الأصلية والصورة المحددة بالذكاء الاصطناعي',
    copySummary: 'نسخ الملخص',
    copied: 'تم النسخ',
    print: 'طباعة أو حفظ PDF',
    summaryHeader: (id, date) => `تقرير حالة السيارة ${id} (${date})`,
    summaryLine: (n, sentence, conf, area) => `${n}. ${sentence}: ثقة الذكاء الاصطناعي ${conf}%، ${area}% من الصورة`,
    legendSide: 'الجهة غير محددة',
    summaryUnknown: (n) => `بلا موضع على المخطط: ${n}`,
    findingsCaption: 'الملاحظات',
    summaryParts: (n) => `عدد الأجزاء المتضررة: ${n}`,
    summaryChecks: (n) => `تحتاج فحصًا بشريًا: ${n}`,

    errors: {
      invalid_file_type: 'نوع الملف غير مدعوم. استخدم صورة JPG أو PNG بدلًا منه.',
      file_too_large: 'حجم الصورة أكبر من 10 ميجابايت. استخدم صورة أصغر.',
      unreadable_image: 'تعذّر فتح الملف كصورة. جرّب صورة أخرى.',
      not_found: 'هذه النتيجة لم تعد متاحة.',
      network: 'تعذّر الوصول إلى خدمة التحليل. تحقق من الاتصال وحاول مجددًا.',
      timeout: 'استغرق التحليل وقتًا طويلًا. حاول مرة أخرى.',
      server: 'حدث خطأ في الخادم. حاول مرة أخرى.',
    },
    tryAgain: 'حاول مجددًا',

    damage: {
      dent: 'انبعاج',
      scratch: 'خدش',
      crack: 'شرخ',
      glass_shatter: 'زجاج محطم',
      lamp_broken: 'مصباح مكسور',
      tire_flat: 'إطار مثقوب',
    },
    part: {
      rear_bumper: 'الصدام الخلفي',
      rear_door: 'الباب الخلفي',
      rear_windshield: 'الزجاج الخلفي',
      taillight: 'المصباح الخلفي',
      front_bumper: 'الصدام الأمامي',
      front_door: 'الباب الأمامي',
      windshield: 'الزجاج الأمامي',
      headlight: 'المصباح الأمامي',
      hood: 'غطاء المحرك',
      mirror: 'المرآة الجانبية',
      tailgate: 'باب الصندوق الخلفي',
      trunk: 'صندوق الأمتعة',
      wheel: 'العجلة',
      unknown: 'جزء غير محدد',
    },
  },
}

function initialLang() {
  try {
    const saved = localStorage.getItem(STORAGE_KEY)
    if (saved === 'en' || saved === 'ar') return saved
  } catch {
    /* storage blocked: fall through */
  }
  return navigator.language?.startsWith('ar') ? 'ar' : 'en'
}

const LanguageContext = createContext(null)

export function LanguageProvider({ children }) {
  const [lang, setLang] = useState(initialLang)

  useEffect(() => {
    document.documentElement.lang = lang
    document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr'
    try {
      localStorage.setItem(STORAGE_KEY, lang)
    } catch {
      /* not critical */
    }
  }, [lang])

  const value = {
    lang,
    t: strings[lang],
    toggle: () => setLang((l) => (l === 'en' ? 'ar' : 'en')),
    // Western digits in both languages, the common choice in Saudi apps.
    num: (n, digits = 0) =>
      new Intl.NumberFormat(lang === 'ar' ? 'ar-SA-u-nu-latn' : 'en-US', {
        minimumFractionDigits: digits,
        maximumFractionDigits: digits,
      }).format(n),
  }
  return <LanguageContext.Provider value={value}>{children}</LanguageContext.Provider>
}

export function useLang() {
  return useContext(LanguageContext)
}

/** "Dent on the rear bumper" / "انبعاج في الصدام الخلفي" */
export function findingSentence(t, damage) {
  const type = t.damage[damage.type] ?? damage.type
  if (damage.part === 'unknown') return t.sentenceUnknown(type)
  return t.sentence(type, t.part[damage.part] ?? damage.part)
}
