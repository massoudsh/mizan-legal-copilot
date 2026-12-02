const dayMs = 86_400_000;
const cases = {
  cloud: {
    title: "پشتیبانی زیرساختِ سپهر آزمایشی", asOf: "2026-12-02", termEnd: "2027-01-11", notice: 30,
    renewalCost: 420_000_000, exitCost: 85_000_000, financeLimit: 300_000_000,
    exitSteps: ["تحویل نسخهٔ پشتیبان", "آزمایش بازیابی", "قطع دسترسی پیمانکار"],
    renewSteps: ["ثبت دورهٔ جدید", "کنترل سطح خدمت", "بازبینی نخستین صورت‌حساب"],
  },
  warehouse: {
    title: "انبارداریِ نارون آزمایشی", asOf: "2026-12-02", termEnd: "2026-12-27", notice: 20,
    renewalCost: 180_000_000, exitCost: 45_000_000, financeLimit: 300_000_000,
    exitSteps: ["شمارش موجودی", "تطبیق اقلام تحویلی", "انتقال موجودی به انبار جایگزین"],
    renewSteps: ["ثبت دورهٔ جدید", "کنترل ظرفیت رزروشده", "بازبینی نخستین صورت‌حساب"],
  },
};

const dateFormat = new Intl.DateTimeFormat("fa-IR-u-ca-persian", { dateStyle: "medium", timeZone: "UTC" });
const numberFormat = new Intl.NumberFormat("fa-IR");
const number = (value) => numberFormat.format(value);
const money = (value) => `${number(value)} تومان`;
const date = (value) => dateFormat.format(value);
const addDays = (value, days) => value + days * dayMs;

function rehearse(scenario, decision, delay) {
  const asOf = Date.parse(scenario.asOf);
  const termEnd = Date.parse(scenario.termEnd);
  const deadline = addDays(termEnd, -scenario.notice);
  const action = addDays(asOf, delay);
  const daysLeft = (deadline - action) / dayMs;
  const lateExit = decision === "exit" && daysLeft < 0;
  const exits = decision === "exit" && !lateExit;
  const cost = exits ? scenario.exitCost : scenario.renewalCost;
  const steps = (exits ? scenario.exitSteps : scenario.renewSteps).map((title, index) => ({
    title, needs: index ? index - 1 : null,
  }));
  const approvals = [{ owner: "مالک قرارداد", reason: "ثبت تصمیم و تأیید آمادگی تیم اجرایی" }];
  if (decision === "exit") approvals.push({ owner: "حقوقی", reason: lateExit ? "بررسی پیامد گذشت مهلت اخطار" : "بازبینی متن و روش ارسال اخطار" });
  if (cost >= scenario.financeLimit) approvals.push({ owner: "مالی", reason: `هزینه به آستانهٔ ${money(scenario.financeLimit)} رسیده یا از آن گذشته است` });
  if (lateExit) approvals.push({ owner: "مدیر عملیات", reason: "تصمیم دربارهٔ ادامهٔ خدمت پس از از دست رفتن مهلت" });
  return { asOf, termEnd, deadline, action, daysLeft, lateExit, exits, cost, steps, approvals };
}

function mountRehearsal(doc) {
  const get = (id) => doc.getElementById(id);
  const make = (tag, text) => {
    const node = doc.createElement(tag);
    if (text !== undefined) node.textContent = text;
    return node;
  };
  const form = get("rehearsal-controls");
  const casePicker = get("case");
  for (const [id, scenario] of Object.entries(cases)) {
    const option = make("option", scenario.title);
    option.value = id;
    casePicker.append(option);
  }
  const list = (id, items) => get(id).replaceChildren(...items.map((text) => make("li", text)));
  const evidence = (id, heading, quote) => {
    const row = make("article");
    row.id = `evidence-${id}`;
    row.tabIndex = -1;
    row.append(make("h3", heading), make("blockquote", quote));
    return row;
  };
  function render() {
    const scenario = cases[casePicker.value];
    const decision = get("decision").value;
    const result = rehearse(scenario, decision, Number(get("delay").value));
    const verdict = result.lateExit ? "مهلت اخطار گذشته است؛ قرارداد خودکار تمدید می‌شود."
      : result.exits ? "اقدام در مهلت است؛ مسیر عدم تمدید باز است."
        : "تمدید انتخاب شده است؛ برنامهٔ دورهٔ بعد را ببینید.";
    const summary = get("summary");
    summary.dataset.late = String(result.lateExit);
    summary.replaceChildren(make("strong", verdict), make("span", `هزینهٔ مسیر فعلی: ${money(result.cost)}`));

    const eventRows = [
      [result.asOf, "تاریخ مبنای تمرین"], [result.action, "تاریخ اقدام شما"],
      [result.deadline, "آخرین روز اخطار"], [result.termEnd, "پایان دورهٔ فعلی"],
    ].sort(([left], [right]) => left - right);
    const noticeText = result.daysLeft < 0 ? `${number(-result.daysLeft)} روز بعد از مهلت`
      : result.daysLeft === 0 ? "اقدام در آخرین روز مجاز" : `${number(result.daysLeft)} روز فرصت تا مهلت`;
    list("timeline", [...eventRows.map(([when, title]) => `${title}: ${date(when)}`), noticeText]);
    list("obligations", result.steps.map(({ title, needs }) => needs === null ? title : `${title} ← پس از «${result.steps[needs].title}»`));
    list("costs", [
      `عدم تمدید به‌موقع: ${money(scenario.exitCost)}${result.exits ? " · مسیر فعلی" : ""}`,
      `تمدید: ${money(scenario.renewalCost)}${result.exits ? "" : " · مسیر فعلی"}`,
      `اختلاف دو مسیر: ${money(scenario.renewalCost - scenario.exitCost)}`,
    ]);
    list("approvals", result.approvals.map(({ owner, reason }) => `${owner} — ${reason}`));
    get("evidence").replaceChildren(
      evidence("notice", "بند ۴ · اخطار و تمدید", `دورهٔ جاری در ${date(result.termEnd)} پایان می‌یابد. اخطار عدم تمدید باید حداکثر تا ${number(scenario.notice)} روز پیش از پایان دوره برسد؛ در غیر این صورت قرارداد تمدید می‌شود.`),
      evidence("handover", "بند ۶ · ترتیب تعهدات", `در صورت عدم تمدید: ${scenario.exitSteps.join("، سپس ")}. در صورت تمدید: ${scenario.renewSteps.join("، سپس ")}.`),
      evidence("cost", "بند ۸ · هزینهٔ دو مسیر", `هزینهٔ تحویل در صورت عدم تمدید ${money(scenario.exitCost)} و بهای یک دورهٔ تمدید ${money(scenario.renewalCost)} است.`),
    );
  }
  form.addEventListener("submit", (event) => event.preventDefault());
  form.addEventListener("change", render);
  render();
  form.hidden = false;
  get("rehearsal-results").hidden = false;
}

if (typeof document !== "undefined") mountRehearsal(document);
if (typeof module !== "undefined") module.exports = { cases, rehearse, mountRehearsal };
