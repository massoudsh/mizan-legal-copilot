function makeIntake(api, escape) {
  const get = (name) => document.querySelector(`#intake${name ? `-${name}` : ""}`);
  const panel = get(), form = get("form"), filter = get("filter"), list = get("list");
  const detail = get("detail"), status = get("status"), prev = get("prev"), next = get("next");
  const filters = get("filters"), counts = get("counts"), composeCategory = get("compose-category");
  const fields = { status: filter, category: get("category"), priority: get("priority"), view: get("view"), q: get("search") };
  const countLabels = { open: "پروندهٔ باز", needs_info: "نیازمند اطلاعات", unassigned: "بدون مسئول", due_soon: "تا ۲۴ ساعت آینده", overdue: "گذشته از هدف" };
  const guides = {
    contract: ["نوع قرارداد و بند مورد اختلاف یا نیازمند بررسی", "مرحلهٔ مذاکره و تصمیمی که از تیم حقوقی می‌خواهید"],
    compliance: ["نام یا شمارهٔ مقرره و تاریخ اجرا، اگر مشخص است", "فرایندهای متأثر و پرسش دقیق واحد درخواست‌کننده"],
    employment: ["نوع رابطهٔ کاری و تاریخ رویدادهای اصلی", "واحد درگیر و اقدام موردنظر؛ اطلاعات شخصی غیرضروری وارد نکنید"],
    other: ["خلاصهٔ مسئله، ریسک احتمالی و تصمیم موردنیاز", "تاریخ‌های مهم و سوابق مرتبط"],
  };
  const names = {
    submitted: "ثبت‌شده", in_review: "در حال بررسی", needs_info: "نیازمند اطلاعات", resolved: "مختومه",
    contract: "قرارداد", compliance: "انطباق", employment: "روابط کار", other: "سایر",
    urgent: "فوری", standard: "عادی", low: "کم", submit: "ثبت درخواست", assign: "ارجاع",
    request_info: "درخواست اطلاعات", provide_info: "ارسال اطلاعات", resolve: "ثبت نتیجه و بستن",
  };
  const datetime = new Intl.DateTimeFormat("fa-IR-u-ca-persian", { dateStyle: "medium", timeStyle: "short", timeZone: "Asia/Tehran" });
  const number = new Intl.NumberFormat("fa-IR");
  const managers = ["owner", "admin"];
  const limit = 10;
  let identity, epoch = 0, pageRead = 0, detailRead = 0, offset = 0, nextOffset = null;
  let applied = {}, statusRead = 0;

  function showGuide() {
    get("guide").innerHTML = (guides[composeCategory.value] || guides.contract).map((text) => `<li>${escape(text)}</li>`).join("");
  }

  function resetFilters() {
    filters.reset();
    applied = {};
  }

  async function loadPage(at = 0) {
    const active = ++pageRead;
    const body = { offset: at, limit, ...applied };
    const page = body.q
      ? await api("/legal-requests/search", { method: "POST", body: JSON.stringify(body) })
      : await api(`/legal-requests?${new URLSearchParams(body)}`);
    if (active !== pageRead) return;
    offset = at;
    nextOffset = page.next_offset;
    prev.hidden = offset === 0;
    next.hidden = nextOffset === null;
    counts.innerHTML = Object.entries(countLabels).map(([key, label]) =>
      `<div><dt>${escape(label)}</dt><dd>${Number.isInteger(page.counts?.[key]) ? number.format(page.counts[key]) : "—"}</dd></div>`).join("");
    list.innerHTML = page.items.length ? page.items.map((row) => `<article class="intake-row">
      <div><strong dir="auto">${escape(row.title)}</strong><small>${escape(names[row.category])} · ${escape(names[row.priority])} · ${escape(datetime.format(new Date(row.due_at)))}</small></div>
      <div class="intake-toolbar"><span class="intake-badge">${escape(names[row.status])}</span>${row.overdue ? '<span class="intake-badge intake-overdue">گذشته از هدف</span>' : row.due_soon ? '<span class="intake-badge intake-due-soon">سررسید نزدیک</span>' : ""}
      <button type="button" class="button button-outline" data-intake-id="${Number(row.id)}" aria-label="جزئیات درخواست ${number.format(row.id)}">جزئیات</button></div></article>`).join("") : "<p>درخواستی برای نمایش نیست.</p>";
  }

  function actions(item, assignees) {
    if (item.status === "resolved") return [];
    const result = [];
    if (managers.includes(identity.role) && assignees.some((user) => user.id !== item.assignee_id)) result.push("assign");
    if (item.status === "in_review" && item.assignee_id === identity.user_id) result.push("request_info", "resolve");
    if (item.status === "needs_info" && item.created_by === identity.user_id) result.push("provide_info");
    return result;
  }

  function renderDetail(item, assignees) {
    const activity = item.events.map((event) => `<li><strong>${escape(names[event.action])}</strong> · کاربر ${number.format(event.actor_id)} · ${escape(datetime.format(new Date(event.created_at)))}${event.assignee_id ? ` · ارجاع به کاربر ${number.format(event.assignee_id)}` : ""}${event.note ? `<p dir="auto">${escape(event.note)}</p>` : ""}</li>`).join("");
    const allowed = actions(item, assignees);
    const controls = allowed.map((action) => `<form class="intake-form" data-action="${action}" data-request-id="${Number(item.id)}" data-revision="${Number(item.revision)}">
      ${action === "assign" ? `<label>مسئول بررسی<select name="assignee_id" required><option value="">انتخاب کنید</option>${assignees.filter((user) => user.id !== item.assignee_id).map((user) => `<option value="${Number(user.id)}">${escape(user.email)}</option>`).join("")}</select></label>` : `<label>${escape(names[action])}<textarea name="note" required minlength="3" maxlength="2000" rows="2"></textarea></label>`}
      <button type="submit" class="button button-outline">${escape(names[action])}</button></form>`).join("");
    detail.innerHTML = `<div class="intake-toolbar"><h3 dir="auto">${escape(item.title)}</h3><button type="button" class="button button-outline" data-close-intake>بستن جزئیات</button></div>
      <p>${escape(names[item.status])} · مسئول: ${item.assignee_id ? `کاربر ${number.format(item.assignee_id)}` : "تعیین نشده"}</p>
      ${item.contract_key ? `<p>قرارداد <bdi>${escape(item.contract_key)}</bdi> · نسخهٔ <bdi>${escape(item.version)}</bdi></p>` : ""}
      <p class="intake-description" dir="auto">${escape(item.description)}</p><h4>تاریخچهٔ پرونده</h4><ol class="intake-history">${activity}</ol>${controls}`;
    detail.hidden = false;
    detail.focus();
  }

  async function openDetail(id) {
    const active = ++detailRead;
    const [item, assignees] = await Promise.all([
      api(`/legal-requests/${id}`), managers.includes(identity.role) ? api("/legal-requests/assignees") : [],
    ]);
    if (active === detailRead) renderDetail(item, assignees);
  }

  function closeDetail() {
    detailRead += 1;
    detail.replaceChildren();
    detail.hidden = true;
  }

  async function run(work, success = "") {
    const active = epoch;
    const latest = ++statusRead;
    const stillActive = () => active === epoch;
    status.textContent = "در حال انجام…";
    try {
      await work(stillActive);
      if (stillActive() && latest === statusRead) status.textContent = success;
    } catch (error) {
      if (stillActive() && latest === statusRead) status.textContent = error.message;
    }
  }

  filters.addEventListener("submit", (event) => {
    event.preventDefault();
    applied = Object.fromEntries(Object.entries(fields).map(([name, field]) => [name, (field.value || "").trim()]).filter(([, value]) => value));
    closeDetail();
    return run(() => loadPage());
  });
  get("reset").addEventListener("click", () => { resetFilters(); closeDetail(); return run(() => loadPage()); });
  composeCategory.addEventListener("change", showGuide);
  prev.addEventListener("click", () => { closeDetail(); return run(() => loadPage(Math.max(0, offset - limit))); });
  next.addEventListener("click", () => { if (nextOffset !== null) { closeDetail(); return run(() => loadPage(nextOffset)); } });
  list.addEventListener("click", (event) => {
    const button = event.target.closest("[data-intake-id]");
    if (button) return run(() => openDetail(Number(button.dataset.intakeId)));
  });
  detail.addEventListener("click", (event) => {
    if (event.target.closest("[data-close-intake]")) { closeDetail(); filter.focus(); }
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const fields = new FormData(form);
    const key = fields.get("contract_key").trim(), version = fields.get("version").trim();
    if (Boolean(key) !== Boolean(version)) { status.textContent = "برای پیوند قرارداد، شناسه و نسخه را با هم وارد کنید."; return; }
    const body = Object.fromEntries(["title", "category", "priority", "description"].map((key) => [key, fields.get(key).trim()]));
    if (key) body.contract = { key, version };
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      await run(async (stillActive) => {
        const item = await api("/legal-requests", { method: "POST", body: JSON.stringify(body) });
        if (!stillActive()) return;
        form.reset();
        showGuide();
        get("compose").open = false;
        resetFilters();
        await Promise.all([loadPage(), openDetail(item.id)]);
      }, "درخواست ثبت شد.");
    } finally { button.disabled = false; }
  });
  detail.addEventListener("submit", async (event) => {
    event.preventDefault();
    const control = event.target, fields = new FormData(control);
    const { requestId, revision, action } = control.dataset;
    const body = { action, revision: Number(revision) };
    if (action === "assign") body.assignee_id = Number(fields.get("assignee_id"));
    else body.note = fields.get("note").trim();
    const button = control.querySelector("button[type=submit]");
    button.disabled = true;
    const view = detailRead;
    try {
      await run(async (stillActive) => {
        await api(`/legal-requests/${Number(requestId)}`, { method: "PUT", body: JSON.stringify(body) });
        if (!stillActive()) return;
        await Promise.all([loadPage(), view === detailRead ? openDetail(Number(requestId)) : undefined]);
      }, "پرونده به‌روزرسانی شد.");
    } finally { button.disabled = false; }
  });

  return {
    activate(user) {
      if (identity || ![...managers, "analyst"].includes(user.role)) return;
      identity = user;
      panel.hidden = false;
      showGuide();
      run(() => loadPage());
    },
    clear() {
      epoch += 1;
      pageRead += 1;
      identity = null;
      form.reset();
      get("compose").open = false;
      resetFilters();
      offset = 0;
      nextOffset = null;
      prev.hidden = next.hidden = true;
      list.replaceChildren();
      counts.replaceChildren();
      closeDetail();
      status.textContent = "";
      panel.hidden = true;
    },
  };
}
