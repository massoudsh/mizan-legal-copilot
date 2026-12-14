const fa = new Intl.NumberFormat("fa-IR");
const amount = (value) => `${fa.format(value)} میلیون تومان`;
const hours = (value) => `${fa.format(value)} ساعت`;
const tons = (value) => `${fa.format(value)} تُن`;
const result = (title, value, note, next, attention = false) => ({ title, value, note, next, attention });

const scenarios = {
  contractor: {
    title: "تسویهٔ پیمانکار بدون مفاصاحساب", team: "مالی و امور پیمان‌ها", factor: "ارزش کل کار", unit: amount,
    min: 100, max: 2000, step: 100, initial: 800,
    story: "کار تحویل شده، اما مفاصاحساب هنوز نرسیده است. تیم مالی باید قبل از پرداخت نهایی تصمیم بگیرد.",
    fact: "مادهٔ ۳۸ برای قراردادهای مشمول، پرداخت پنج درصد بهای کل کار را به ارائهٔ مفاصاحساب موکول می‌کند؛ متن ماده دربارهٔ پرداخت آخرین قسط هم حکم جداگانه دارد.",
    source: ["متن مادهٔ ۳۸ (بازنشر)", "https://dadrahnama.ir/law/131/madde/38"],
    assumption: "قرارداد فرضی مشمول ماده است. مبلغ آخرین قسط، استثناها و حق بیمه در این تمرین محاسبه نمی‌شوند؛ عدد نمایش‌داده‌شده فقط جزء پنج‌درصدی است.",
    run: (value) => [
      result("پرداخت بدون کنترل مفاصاحساب", amount(value * 5 / 100), "جزء پنج‌درصدی که در این مسیر نگه داشته نمی‌شود.", "پرداخت را برای بررسی حقوقی و کنترل آخرین قسط متوقف کنید.", true),
      result("نگهداشت تا بررسی مدارک", amount(value * 5 / 100), "جزء پنج‌درصدی که تا بررسی مدارک نگه داشته می‌شود.", "مسئول قرارداد، شمول حکم و وضعیت آخرین قسط را هم بررسی کند."),
    ],
  },
  privacy: {
    title: "اطلاع‌رسانی پس از رخداد داده", team: "حریم خصوصی و حقوقی", factor: "زمان سپری‌شده از آگاهی", unit: hours,
    min: 0, max: 96, step: 1, initial: 60,
    story: "سازمان از یک رخداد دادهٔ شخصی آگاه شده و دربارهٔ زمان اطلاع‌رسانی تصمیم می‌گیرد.",
    fact: "مادهٔ ۳۳ GDPR اطلاع بدون تأخیر ناموجه و، در صورت امکان، ظرف ۷۲ ساعت از آگاهی را می‌خواهد، مگر رخداد احتمالاً برای حقوق و آزادی افراد ریسکی نداشته باشد. در صورت تأخیر، دلیل آن باید ارائه شود.",
    source: ["متن GDPR در EUR-Lex", "https://eur-lex.europa.eu/eli/reg/2016/679/oj/eng/"],
    assumption: "فرض شده سازمان کنترل‌گر مشمول GDPR است و رخداد نیاز به اطلاع‌رسانی دارد. تأخیر ۱۸ ساعته فرضی است؛ باقی‌بودن زمان مجوز تأخیر نیست.",
    run: (value) => [
      result("صبر برای تکمیل گزارش", hours(value + 18), "زمان اطلاع فرضی از لحظهٔ آگاهی؛ با مرز ۷۲ ساعت مقایسه کنید.", value + 18 > 72 ? "دلایل تأخیر را ثبت کنید؛ ارزیابی فوری انجام دهید." : "بدون تأخیر ناموجه اقدام کنید؛ سقف زمانی مجوز صبر نیست.", value + 18 > 72),
      result("ارسال اطلاعات موجود، تکمیل مرحله‌ای", hours(value), "زمان اطلاع اولیه در صورت اقدام اکنون.", value > 72 ? "اکنون اقدام کنید و علت تأخیر را توضیح دهید." : "اطلاعات موجود را ثبت کنید و موارد تکمیلی را پیگیری کنید.", value > 72),
    ],
  },
  recovery: {
    title: "بازیابی سامانهٔ سفارش", team: "عملیات و تداوم کسب‌وکار", factor: "زمان پیش‌بینی‌شدهٔ بازیابی", unit: hours,
    min: 1, max: 24, step: 1, initial: 10,
    story: "سامانهٔ ثبت سفارش از دسترس خارج است. تیم می‌تواند به مسیر معمول ادامه دهد یا بازیابی موازی را فعال کند.",
    fact: "NIST هدف زمان بازیابی (RTO) را حداکثر مدت از دسترس خارج‌بودن منبع پیش از غیرقابل‌قبول شدن اثر آن بر عملیات تعریف می‌کند.",
    source: ["تعریف RTO در NIST", "https://csrc.nist.gov/glossary/term/recovery_time_objective"],
    assumption: "هدف داخلی فرضی ۸ ساعت است؛ اجرای موازی در این تمرین زمان را ۴ ساعت کاهش می‌دهد، با کف یک ساعت. این اعداد از NIST نیستند.",
    run: (value) => {
      const faster = Math.max(1, value - 4);
      const path = (title, time) => result(title, hours(time), time > 8 ? `عبور از هدف داخلی: ${hours(time - 8)}.` : "در محدودهٔ هدف داخلی ۸ ساعته.", time > 8 ? "افزایش سطح پیگیری و اطلاع به مالک خدمت." : "آزمون صحت سفارش‌ها پیش از بازگشایی کامل.", time > 8);
      return [path("بازیابی معمول", value), path("بازیابی موازی", faster)];
    },
  },
  logistics: {
    title: "آسیب محموله در نقطهٔ تحویل", team: "خرید و لجستیک", factor: "وزن آسیب‌دیده", unit: tons,
    min: 1, max: 20, step: 1, initial: 6,
    story: "در سفارش فرضی با شرط FCA و محل نام‌بردهٔ انبار فروشنده، زمان آسیب نسبت به بارگیری قطعی نیست.",
    fact: "در FCA اگر محل نام‌برده محل فروشنده باشد، نقطهٔ تحویل و انتقال ریسک زمانی است که کالا روی وسیلهٔ اعزامی خریدار بارگیری شده باشد.",
    source: ["راهنمای Incoterms® در ICC", "https://academy.iccwbo.org/incoterms/article/incoterms-2020-fca-or-fob/"],
    assumption: "ارزش فرضی هر تُن ۱۲ میلیون تومان است؛ عدد برآورد ارزش کالای آسیب‌دیده است، نه مبلغ خسارت قابل وصول. صرفاً دو حالت وقوع آسیب مقایسه می‌شوند.",
    run: (value) => [
      result("آسیب پیش از تکمیل بارگیری", amount(value * 12), "در این فرض، ریسک هنوز منتقل نشده است.", "زمان حادثه را با صورت‌جلسه و شواهد بارگیری تطبیق دهید.", true),
      result("آسیب پس از تکمیل بارگیری", amount(value * 12), "در این فرض، ریسک منتقل شده است؛ این نتیجه تعیین نهایی مسئولیت نیست.", "مدارک تحویل و شرایط بیمه را بررسی کنید.", true),
    ],
  },
};

function simulate(id, value) {
  const scenario = Object.hasOwn(scenarios, id) ? scenarios[id] : null;
  if (!scenario || !Number.isInteger(value) || value < scenario.min || value > scenario.max || (value - scenario.min) % scenario.step) {
    throw new RangeError("ورودی سناریو نامعتبر است.");
  }
  return { scenario, input: scenario.unit(value), alternatives: scenario.run(value) };
}

function brief({ scenario, input, alternatives }) {
  return ["میزان — تمرین فرضی تصمیم سازمانی", scenario.title, `${scenario.factor}: ${input}`,
    ...alternatives.map((item) => `${item.title}: ${item.value}\n${item.note}\nگام بعد: ${item.next}`),
    `منبع عمومی: ${scenario.source[1]}\n${scenario.fact}`, `فرض‌ها: ${scenario.assumption}`].join("\n\n");
}

function mount(doc) {
  const get = (id) => doc.getElementById(id);
  const make = (tag, text) => Object.assign(doc.createElement(tag), { textContent: text });
  const select = get("lab-case"), slider = get("lab-value");
  let current;
  for (const [id, scenario] of Object.entries(scenarios)) select.append(Object.assign(make("option", scenario.title), { value: id }));
  function render() {
    current = simulate(select.value, Number(slider.value));
    const { scenario, input, alternatives } = current;
    slider.setAttribute("aria-valuetext", input);
    get("lab-value-text").textContent = input;
    get("lab-results").replaceChildren(...alternatives.map((item, index) => {
      const card = make("article", "");
      card.className = "admin-card lab-option";
      card.dataset.attention = String(item.attention);
      card.append(make("span", `مسیر ${fa.format(index + 1)}${item.attention ? " · نیازمند بررسی" : ""}`), make("h3", item.title),
        make("strong", item.value), make("p", item.note), make("p", `گام بعد: ${item.next}`));
      return card;
    }));
    get("lab-status").textContent = alternatives.map((item) => `${item.title}: ${item.value}`).join("؛ ");
  }
  function reset() {
    const scenario = scenarios[select.value];
    Object.assign(slider, { min: scenario.min, max: scenario.max, step: scenario.step, value: scenario.initial });
    for (const [id, text] of Object.entries({ team: scenario.team, title: scenario.title, story: scenario.story, factor: scenario.factor, fact: scenario.fact, assumption: scenario.assumption })) {
      get(`lab-${id}`).textContent = text;
    }
    const link = get("lab-source");
    [link.textContent, link.href] = scenario.source;
    render();
  }
  slider.addEventListener("input", render);
  select.addEventListener("change", reset);
  get("lab-reset").addEventListener("click", reset);
  get("lab-export").addEventListener("click", () => {
    const url = URL.createObjectURL(new Blob([brief(current)], { type: "text/plain;charset=utf-8" }));
    const link = make("a", "");
    link.href = url;
    link.download = "mizan-scenario.txt";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  });
  reset();
  get("lab").hidden = false;
}

if (typeof document !== "undefined") mount(document);
if (typeof module !== "undefined") module.exports = { scenarios, simulate, brief, mount };
