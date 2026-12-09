export type Lang = 'ru' | 'en' | 'ar';

// The phone's language when we speak it, Russian otherwise.
const device = Intl.DateTimeFormat().resolvedOptions().locale.slice(0, 2);
let current: Lang = device === 'en' || device === 'ar' ? device : 'ru';
export const language = () => current;
export const setLanguage = (lang: Lang) => { current = lang; };
export const isRTL = () => current === 'ar';

const ru = {
  appName: 'Глагол', tagline: 'Бюро переводов', phone: 'Телефон', password: 'Пароль', signIn: 'Войти',
  wrongLogin: 'Неверный телефон или пароль', offline: 'Нет связи с сервером. Проверьте интернет и повторите.',
  retry: 'Повторить', error: 'Что-то пошло не так. Повторите попытку.',
  codeTitle: 'Подтверждение входа', codeApp: 'Введите 6-значный код из приложения-аутентификатора',
  codeEmail: 'Мы отправили 6-значный код на вашу почту', code: 'Код', confirm: 'Подтвердить',
  resend: 'Отправить новый код', recoveryHint: 'Нет доступа к коду? Введите резервный код.', back: 'Назад',
  noAccount: 'Нет аккаунта? Регистрация на сайте', forgot: 'Забыли пароль?',
  tabOrders: 'Заказы', tabNew: 'Новый заказ', tabPrices: 'Цены', tabProfile: 'Профиль',
  myOrders: 'Мои заказы', empty: 'Заказов пока нет', order: 'Заказ', total: 'Сумма', remaining: 'К оплате',
  timeline: 'История', files: 'Документы', quoteTitle: 'Расчёт готов', accept: 'Принять расчёт',
  reject: 'Отказаться', change: 'Попросить изменить', changeHint: 'Что изменить в расчёте?', send: 'Отправить',
  pay: 'Оплатить онлайн', checkPayment: 'Проверить оплату', paid: 'Оплата подтверждена',
  pendingPay: 'Оплата ещё обрабатывается', result: 'Скачать готовый перевод', tracking: 'Трек-номер',
  service: 'Услуга', from: 'Язык оригинала', to: 'Язык перевода', city: 'Город', delivery: 'Получение',
  payment: 'Оплата', comment: 'Комментарий', camera: 'Сфотографировать', gallery: 'Из галереи', file: 'Файл PDF/Word',
  consent: 'Согласен на обработку персональных данных', submit: 'Отправить заказ', sent: 'Заказ отправлен',
  alreadySent: 'Этот заказ уже получен', choose: 'Выберите', fromPrice: 'от', profile: 'Профиль',
  twoFactor: 'Двухэтапный вход', on: 'включён', off: 'выключен', manageOnSite: 'Настроить на сайте',
  logout: 'Выйти', language: 'Язык', address: 'Адрес доставки', removeFile: 'Убрать',
};

const en: typeof ru = {
  appName: 'Glagol', tagline: 'Translation office', phone: 'Phone', password: 'Password', signIn: 'Sign in',
  wrongLogin: 'Wrong phone or password', offline: 'No connection to the server. Check the internet and retry.',
  retry: 'Retry', error: 'Something went wrong. Please try again.',
  codeTitle: 'Confirm sign-in', codeApp: 'Enter the 6-digit code from your authenticator app',
  codeEmail: 'We sent a 6-digit code to your email', code: 'Code', confirm: 'Confirm',
  resend: 'Send a new code', recoveryHint: 'No access to the code? Enter a recovery code.', back: 'Back',
  noAccount: 'No account? Register on the website', forgot: 'Forgot password?',
  tabOrders: 'Orders', tabNew: 'New order', tabPrices: 'Prices', tabProfile: 'Profile',
  myOrders: 'My orders', empty: 'No orders yet', order: 'Order', total: 'Total', remaining: 'To pay',
  timeline: 'History', files: 'Documents', quoteTitle: 'Your quote is ready', accept: 'Accept the quote',
  reject: 'Decline', change: 'Ask for changes', changeHint: 'What should change in the quote?', send: 'Send',
  pay: 'Pay online', checkPayment: 'Check payment', paid: 'Payment confirmed',
  pendingPay: 'Payment is still being processed', result: 'Download the translation', tracking: 'Tracking number',
  service: 'Service', from: 'Source language', to: 'Target language', city: 'City', delivery: 'Delivery',
  payment: 'Payment', comment: 'Comment', camera: 'Take a photo', gallery: 'From gallery', file: 'PDF/Word file',
  consent: 'I agree to the processing of personal data', submit: 'Send the order', sent: 'Order sent',
  alreadySent: 'This order was already received', choose: 'Choose', fromPrice: 'from', profile: 'Profile',
  twoFactor: 'Two-step sign-in', on: 'on', off: 'off', manageOnSite: 'Manage on the website',
  logout: 'Sign out', language: 'Language', address: 'Delivery address', removeFile: 'Remove',
};

const ar: typeof ru = {
  appName: 'غلاغول', tagline: 'مكتب ترجمة', phone: 'رقم الهاتف', password: 'كلمة المرور', signIn: 'دخول',
  wrongLogin: 'رقم الهاتف أو كلمة المرور غير صحيحة', offline: 'لا اتصال بالخادم. تحقق من الإنترنت وأعد المحاولة.',
  retry: 'إعادة المحاولة', error: 'حدث خطأ. أعد المحاولة.',
  codeTitle: 'تأكيد الدخول', codeApp: 'أدخل الرمز المكوّن من 6 أرقام من تطبيق المصادقة',
  codeEmail: 'أرسلنا رمزًا من 6 أرقام إلى بريدك', code: 'الرمز', confirm: 'تأكيد',
  resend: 'إرسال رمز جديد', recoveryHint: 'لا يمكنك الوصول إلى الرمز؟ أدخل رمزًا احتياطيًا.', back: 'رجوع',
  noAccount: 'لا تملك حسابًا؟ سجّل في الموقع', forgot: 'نسيت كلمة المرور؟',
  tabOrders: 'طلباتي', tabNew: 'طلب جديد', tabPrices: 'الأسعار', tabProfile: 'الحساب',
  myOrders: 'طلباتي', empty: 'لا توجد طلبات بعد', order: 'طلب', total: 'المبلغ', remaining: 'المتبقي للدفع',
  timeline: 'مسار الطلب', files: 'المستندات', quoteTitle: 'عرض السعر جاهز', accept: 'قبول العرض',
  reject: 'رفض', change: 'طلب تعديل', changeHint: 'ما الذي تريد تعديله في العرض؟', send: 'إرسال',
  pay: 'الدفع عبر الإنترنت', checkPayment: 'التحقق من الدفع', paid: 'تم تأكيد الدفع',
  pendingPay: 'الدفع قيد المعالجة', result: 'تنزيل الترجمة الجاهزة', tracking: 'رقم التتبع',
  service: 'الخدمة', from: 'لغة الأصل', to: 'لغة الترجمة', city: 'المدينة', delivery: 'الاستلام',
  payment: 'الدفع', comment: 'ملاحظة', camera: 'تصوير المستند', gallery: 'من المعرض', file: 'ملف PDF أو Word',
  consent: 'أوافق على معالجة البيانات الشخصية', submit: 'إرسال الطلب', sent: 'أُرسل الطلب',
  alreadySent: 'هذا الطلب مستلم مسبقًا', choose: 'اختر', fromPrice: 'من', profile: 'الحساب',
  twoFactor: 'المصادقة الثنائية', on: 'مفعّلة', off: 'غير مفعّلة', manageOnSite: 'الإعداد من الموقع',
  logout: 'خروج', language: 'اللغة', address: 'عنوان التوصيل', removeFile: 'إزالة',
};

const tables = { ru, en, ar };
export const t = (key: keyof typeof ru) => tables[current][key];
