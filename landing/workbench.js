const byId = (id) => document.getElementById(id);
const make = (tag, text) => Object.assign(document.createElement(tag), { textContent: text ?? "" });
const login = byId("workbench-login");
const content = byId("workbench-content");
const statusLine = byId("workbench-status");
const confirmForm = byId("impact-confirm");
let token = "";
let session = 0;
let canWrite = false;
let impactQuery;
let originalUrl;
const faNumber = new Intl.NumberFormat("fa-IR");
const faDate = new Intl.DateTimeFormat("fa-IR-u-ca-persian", { dateStyle: "medium", timeZone: "UTC" });
const dateText = (date) => date ? faDate.format(new Date(date + "T00:00:00Z")) : "نامشخص";

async function api(path, options = {}) {
  const response = await fetch(path, { ...options, headers: { ...options.headers, Authorization: `Bearer ${token}` }, cache: "no-store" });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new Error(typeof body.detail === "string" && response.status !== 401 ? body.detail :
      response.status === 401 ? "توکن معتبر نیست." : "درخواست پذیرفته نشد؛ مقادیر و سطح دسترسی را بررسی کنید.");
  }
  return response;
}

function optionList(select, entries) {
  const placeholder = make("option", "انتخاب کنید");
  placeholder.value = "";
  select.replaceChildren(placeholder, ...entries.map(([value, title]) => Object.assign(make("option", title), { value })));
}

function resetImpact() {
  impactQuery = undefined;
  confirmForm.reset();
  confirmForm.hidden = true;
  confirmForm.elements.contract_id.replaceChildren();
  byId("impact/confirm-result").replaceChildren();
}

function download(file, name) {
  const url = URL.createObjectURL(file);
  const link = make("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function renewals(current) {
  const stages = { overdue: "گذشته", due: "امروز", urgent: "تا ۷ روز", upcoming: "تا ۳۰ روز", scheduled: "برنامه‌ریزی‌شده" };
  const data = await (await api("/workbench/renewals")).json();
  if (current !== session) return;
  const rows = data.map((item) => {
    const row = make("li");
    const detail = make("details");
    detail.append(make("summary", "شاهد بند اخطار"), make("p", item.evidence));
    const calendar = make("button", "دریافت یادآوری تقویم");
    calendar.type = "button";
    calendar.className = "button button-outline button-small";
    calendar.addEventListener("click", async () => {
      try {
        const response = await api(`/workbench/renewals/${item.obligation_id}/calendar`);
        const file = await response.blob();
        if (current === session) download(file, "mizan-renewal.ics");
      } catch (error) { if (current === session) statusLine.textContent = error.message; }
    });
    row.append(make("strong", `${item.contract_key} · ${item.version} · ${stages[item.stage]}`),
      make("p", `اخطار: ${dateText(item.notice_deadline)} | پایان دوره: ${dateText(item.term_end)} | ${item.owner_email}`), detail, calendar);
    return row;
  });
  byId("renewal-list").replaceChildren(...(rows.length ? rows : [make("li", "یادآوری بازی ثبت نشده است.")]));
}

login.addEventListener("submit", async (event) => {
  event.preventDefault();
  const current = ++session;
  const button = login.querySelector("button");
  button.disabled = true;
  token = login.elements.token.value.trim();
  statusLine.textContent = "در حال ورود…";
  try {
    const [identity, sources] = await Promise.all(["/me", "/workbench/impact/sources"].map(async (path) => (await api(path)).json()));
    if (current !== session) return;
    canWrite = ["owner", "admin", "analyst"].includes(identity.role);
    document.querySelectorAll("[data-write]").forEach((item) => { item.hidden = !canWrite; });
    byId("identity").textContent = identity.email;
    const entries = sources.map((r) => [r.id, `${r.title} · ${r.source_version} · ${dateText(r.effective_from)}`]);
    const impact = byId("impact-form");
    for (const name of ["previous_id", "current_id"]) optionList(impact.elements[name], entries);
    impact.querySelector("button").disabled = entries.length < 2;
    login.reset();
    login.hidden = true;
    content.hidden = false;
    statusLine.textContent = entries.length < 2 ? "برای بررسی اثر، دو نسخهٔ رسمی را ابتدا در فهرست مقررات ثبت کنید." : "";
    await renewals(current);
  } catch (error) {
    if (current === session) {
      if (content.hidden) token = "";
      statusLine.textContent = error.message;
    }
  } finally { button.disabled = false; }
});

byId("sign-out").addEventListener("click", () => {
  ++session;
  token = "";
  if (originalUrl) URL.revokeObjectURL(originalUrl);
  originalUrl = undefined;
  canWrite = false;
  resetImpact();
  for (const form of content.querySelectorAll("form")) form.reset();
  for (const result of content.querySelectorAll('[id$="-result"], #identity, #renewal-list')) result.replaceChildren();
  for (const entry of byId("impact-form").querySelectorAll("select")) entry.replaceChildren();
  statusLine.textContent = "";
  content.hidden = true;
  login.hidden = false;
  login.elements.token.focus();
});
byId("refresh-renewals").addEventListener("click", async () => {
  const current = session;
  try { await renewals(current); } catch (error) { if (current === session) statusLine.textContent = error.message; }
});
byId("impact-form").addEventListener("input", resetImpact);

function renderImpact(out, data, payload) {
  const versions = make("div");
  versions.className = "workbench-split";
  for (const [label, row, text] of [["نسخهٔ قبلی", data.previous, data.previous_text], ["نسخهٔ جدید", data.current, data.current_text]]) {
    const box = make("article");
    const source = make("a", "متن منبع رسمی");
    source.href = row.source_url;
    source.target = "_blank";
    source.rel = "noopener noreferrer";
    box.append(make("h3", `${label} · ${row.title}`), make("p", `تاریخ اجرا: ${dateText(row.effective_from)}`), source, make("pre", text));
    versions.append(box);
  }
  const changes = make("details");
  changes.append(make("summary", "اختلاف متن‌ها"), make("pre", data.diff.join("\n") || "تغییر متنی در بخش بررسی‌شده پیدا نشد."));
  const list = make("ul");
  for (const row of data.candidates) {
    const item = make("li");
    item.append(make("strong", `${row.contract_key} · ${row.version}${row.obligation_id ? " · وظیفه ثبت شده" : ""}`),
      ...row.evidence.map(({ line, excerpt }) => make("blockquote", `خط ${faNumber.format(line)}: ${excerpt}`)));
    list.append(item);
  }
  out.replaceChildren(versions, changes, make("h3", "قراردادهای احتمالاً مرتبط"), data.candidates.length ? list : make("p", "شاهدی پیدا نشد."));
  if (data.truncated) out.append(make("p", "نمایش محدود است و همهٔ متن یا قراردادها را شامل نمی‌شود."));
  const candidates = data.candidates.filter((row) => !row.obligation_id);
  if (canWrite && candidates.length) {
    impactQuery = payload;
    optionList(confirmForm.elements.contract_id, candidates.map((row) => [row.id, `${row.contract_key} · ${row.version}`]));
    confirmForm.hidden = false;
  }
}

function renderIntake(out, data, original) {
  if (originalUrl) URL.revokeObjectURL(originalUrl);
  originalUrl = URL.createObjectURL(original);
  const originalLink = make("a", "دریافت فایل اصلی برای تطبیق");
  originalLink.href = originalUrl;
  originalLink.download = original.name;
  const split = make("div");
  split.className = "workbench-split";
  const pages = make("article");
  const fields = make("article");
  pages.append(make("h3", "متن استخراج‌شده"), originalLink);
  if (["image/png", "image/jpeg", "image/webp"].includes(original.type)) {
    const image = make("img");
    image.src = originalUrl;
    image.alt = "نمای فایل اصلی بارگذاری‌شده";
    pages.append(image);
  }
  for (const page of data.excerpts) {
    const detail = make("details");
    detail.id = `intake-page-${page.page}`;
    detail.open = page.page === 1;
    detail.append(make("summary", `بخش ${faNumber.format(page.page)}`), make("pre", page.text || "متن قابل استخراج نیست."));
    pages.append(detail);
  }
  fields.append(make("h3", "موارد نیازمند تأیید"));
  if (!data.candidates.length) fields.append(make("p", "تاریخ، مبلغ یا شمارهٔ قرارداد یافت نشد."));
  for (const item of data.candidates) {
    const label = make("label");
    const check = make("input");
    check.type = "checkbox";
    label.className = "workbench-check";
    const pageLink = make("a", `بخش ${faNumber.format(item.page)}، خط ${faNumber.format(item.line)}`);
    pageLink.href = `#intake-page-${item.page}`;
    pageLink.addEventListener("click", () => { byId(`intake-page-${item.page}`).open = true; });
    label.append(check, make("span", `${item.label}: ${item.value} — با اصل سند تطبیق دادم`));
    fields.append(label, pageLink, make("blockquote", item.evidence));
  }
  split.append(pages, fields);
  out.replaceChildren(split);
  if (data.truncated) out.append(make("p", "نمایش به بخشی از متن محدود شده است."));
}

function renderFinance(out, data) {
  const labels = { match: "منطبق", missing: "بدون پرداخت", underpaid: "کسری", overpaid: "مازاد", unplanned: "بدون مرحلهٔ مصوب" };
  const table = make("table");
  const header = make("tr");
  header.append(...["قرارداد", "مرحله", "مصوب", "پرداخت", "اختلاف", "وضعیت"].map((value) => Object.assign(make("th", value), { scope: "col" })));
  table.createTHead().append(header);
  const body = table.createTBody();
  for (const row of data.rows.slice(0, 500)) {
    const line = body.insertRow();
    [row.contract_key, row.milestone, ...[row.expected_toman, row.paid_toman, row.variance_toman].map((value) => faNumber.format(value)), labels[row.status]].forEach((value) => { line.insertCell().textContent = value; });
  }
  const wrap = make("div");
  wrap.className = "workbench-table";
  wrap.append(table);
  const exceptions = data.rows.filter((row) => row.status !== "match").length;
  out.replaceChildren(make("p", `تطبیق ستون‌ها: ${data.approved_columns.join(" · ")} ↔ ${data.payment_columns.join(" · ")}`),
    make("p", `${faNumber.format(exceptions)} مغایرت از ${faNumber.format(data.rows.length)} مرحله. مبالغ به تومان؛ نمایش حداکثر ۵۰۰ ردیف.`), wrap);
}

for (const form of content.querySelectorAll("[data-action]")) form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const current = session;
  const action = form.dataset.action;
  const out = byId(`${action}-result`);
  const button = form.querySelector("button");
  const formData = new FormData(form);
  const body = Object.fromEntries(formData);
  let payload;
  if (action === "impact/preview") {
    resetImpact();
    payload = { previous_id: Number(body.previous_id), current_id: Number(body.current_id), terms: body.terms.split(/[,،]/).map((term) => term.trim()).filter(Boolean) };
  } else if (action === "impact/confirm") {
    if (!impactQuery) return;
    payload = { ...impactQuery, contract_id: Number(body.contract_id), owner_email: body.owner_email, due_on: body.due_on, verified: form.elements.verified.checked };
  } else if (action === "renewals") {
    payload = { ...body, notice_days: Number(body.notice_days), verified: form.elements.verified.checked };
  }
  button.disabled = true;
  out.textContent = "در حال پردازش…";
  const controls = [...form.elements].filter((element) => element !== button && !element.disabled);
  controls.forEach((element) => { element.disabled = true; });
  try {
    const response = await api(`/workbench/${action}`, { method: "POST", body: payload ? JSON.stringify(payload) : formData,
      headers: payload ? { "Content-Type": "application/json" } : {} });
    const data = action === "redline" ? await response.blob() : await response.json();
    if (current !== session) return;
    if (action === "impact/preview") renderImpact(out, data, payload);
    if (action === "impact/confirm") {
      resetImpact();
      byId("impact/preview-result").replaceChildren();
      out.textContent = `وظیفهٔ ${faNumber.format(data.obligation_id)} ثبت شد.`;
    }
    if (action === "intake") renderIntake(out, data, body.file);
    if (action === "renewals") {
      out.textContent = `مهلت اخطار ثبت شد: ${dateText(data.notice_deadline)}`;
      await renewals(current).catch(() => { if (current === session) statusLine.textContent = "مهلت ثبت شد؛ فهرست را دوباره بارگذاری کنید."; });
    }
    if (action === "redline") {
      download(data, "mizan-redline.docx");
      out.textContent = "فایل Word اصلاح‌شده آماده شد.";
    }
    if (action === "reconciliation") renderFinance(out, data);
  } catch (error) { if (current === session) out.textContent = error.message; }
  finally {
    button.disabled = false;
    controls.forEach((element) => { element.disabled = false; });
  }
});
