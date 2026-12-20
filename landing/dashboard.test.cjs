const test = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const vm = require("node:vm");

function workspace(role = "analyst") {
  const elements = new Map();
  const element = (selector) => {
    if (!elements.has(selector)) elements.set(selector, {
      innerHTML: "", textContent: "", disabled: false, hidden: false, value: "",
      listeners: {}, addEventListener(name, fn) { this.listeners[name] = fn; },
      reset() {}, focus() {}, replaceChildren() { this.innerHTML = ""; },
      querySelector: (child) => element(`${selector} ${child}`),
    });
    return elements.get(selector);
  };
  const data = {
    "/me": { role, email: "reviewer@example.com", user_id: 7 },
    "/dashboard": { decision_count: 55, critical_decision_count: 2, unread_alert_count: 1, risk_distribution: { high: 2 }, recent_decisions: [] },
    "/obligations": [{ id: 1, title: "<script>unsafe</script>", due_on: "2027-01-01", status: "open" }],
    "/reviews": [{ id: 1, decision_id: 1, reviewer_email: "reviewer@example.com", status: "pending" }, { id: 2, decision_id: 2, reviewer_email: "other@example.com", status: "pending" }],
    "/portfolio": { contracts: [{ contract_key: "<b>alpha</b>", versions: 2, latest_version: "2" }] },
  };
  const context = vm.createContext({
    document: { querySelector: element, getElementById: (id) => element(`#${id}`) },
    fetch: async (path) => ({ ok: true, json: async () => data[path] }),
    URLSearchParams,
  });
  data["/legal-requests?offset=0&limit=10"] = { items: [], next_offset: null };
  vm.runInContext(readFileSync(join(__dirname, "intake.js"), "utf8"), context);
  vm.runInContext(readFileSync(join(__dirname, "dashboard.js"), "utf8"), context);
  return { context, element, data };
}

test("viewers see escaped records without mutation controls", async () => {
  const { context, element } = workspace("viewer");
  assert.equal(await vm.runInContext("loadDashboard()", context), true);
  assert.match(element("#obligations").innerHTML, /&lt;script&gt;/);
  assert.doesNotMatch(element("#obligations").innerHTML, /<select/);
  assert.doesNotMatch(element("#reviews").innerHTML, /data-review/);
  assert.match(element("#portfolio").innerHTML, /&lt;b&gt;alpha&lt;\/b&gt;/);
});

test("analysts can update obligations and only their assigned pending review", async () => {
  const { context, element } = workspace();
  await vm.runInContext("loadDashboard()", context);
  assert.match(element("#obligations").innerHTML, /data-obligation="1"/);
  assert.match(element("#reviews").innerHTML, /data-review="1"/);
  assert.doesNotMatch(element("#reviews").innerHTML, /data-review="2"/);
});

test("logout clears sensitive records and ignores pending dashboard responses", async () => {
  const { context, element } = workspace();
  const pending = vm.runInContext("loadDashboard()", context);
  element("#logout").listeners.click();
  assert.equal(await pending, false);
  assert.equal(element("#reviews").innerHTML, "");
  assert.equal(element("#obligations").innerHTML, "");
  assert.equal(element("#dashboard").hidden, true);
});

test("permission failures produce a localized error", async () => {
  const { context } = workspace();
  context.fetch = async () => ({ ok: false, status: 403 });
  await assert.rejects(vm.runInContext('api("/dashboard")', context), /اجازهٔ انجام/);
});

test("intake renders safe content and only offers the assigned analyst review actions", async () => {
  const { context, element, data } = workspace();
  const item = { id: 1, title: "<b>پرونده</b>", description: "<em>شرح</em>", status: "in_review",
    priority: "urgent", category: "contract", due_at: "2027-01-01T00:00:00Z", overdue: true,
    created_by: 6, assignee_id: 7, revision: 2,
    events: [{ action: "assign", actor_id: 6, created_at: "2026-12-31T00:00:00Z", note: "<b>یادداشت</b>" }] };
  data["/legal-requests?offset=0&limit=10"].items.push(item);
  data["/legal-requests/1"] = item;
  await vm.runInContext("loadDashboard()", context);
  await element("#intake-filters").listeners.submit({ preventDefault() {} });
  assert.match(element("#intake-list").innerHTML, /&lt;b&gt;پرونده/);
  assert.match(element("#intake-list").innerHTML, /گذشته از هدف/);
  await element("#intake-list").listeners.click({ target: { closest: () => ({ dataset: { intakeId: 1 } }) } });
  assert.match(element("#intake-detail").innerHTML, /data-action="resolve"/);
  assert.doesNotMatch(element("#intake-detail").innerHTML, /data-action="assign"/);
  assert.match(element("#intake-detail").innerHTML, /&lt;b&gt;یادداشت/);
  element("#logout").listeners.click();
  assert.equal(element("#intake-detail").innerHTML, "");
  assert.equal(element("#intake-list").innerHTML, "");
});

test("viewers do not request the confidential inbox", async () => {
  const { context, element, data } = workspace("viewer");
  const calls = [];
  context.fetch = async (path) => { calls.push(path); return { ok: true, json: async () => data[path] }; };
  await vm.runInContext("loadDashboard()", context);
  assert.equal(calls.some((path) => path.startsWith("/legal-requests")), false);
  assert.equal(element("#intake-list").innerHTML, "");
});

test("intake sends Persian searches in the body and keeps applied filters on the next page", async () => {
  const { context, element, data } = workspace();
  const calls = [];
  context.fetch = async (path, options) => {
    calls.push({ path, options });
    const body = options.body && JSON.parse(options.body);
    return { ok: true, json: async () => path.endsWith("/search")
      ? { items: [], next_offset: body.offset === 0 ? 10 : null,
          counts: { open: 23, needs_info: 1, unassigned: 2, due_soon: 3, overdue: 4 } }
      : data[path] };
  };
  await vm.runInContext("loadDashboard()", context);
  element("#intake-compose-category").value = "employment";
  element("#intake-compose-category").listeners.change();
  assert.match(element("#intake-guide").innerHTML, /نوع رابطهٔ کاری/);
  element("#intake-search").value = " همکاری ۱۴۰۵ ";
  element("#intake-view").value = "due_soon";
  await element("#intake-filters").listeners.submit({ preventDefault() {} });
  assert.match(element("#intake-counts").innerHTML, /۲۳/);
  element("#intake-search").value = "پیش‌نویس فیلتر جدید";
  await element("#intake-next").listeners.click();
  assert.equal(calls.at(-1).path, "/legal-requests/search");
  assert.equal(calls.at(-1).options.method, "POST");
  assert.deepEqual(JSON.parse(calls.at(-1).options.body), { offset: 10, limit: 10, view: "due_soon", q: "همکاری ۱۴۰۵" });
  element("#logout").listeners.click();
  assert.equal(element("#intake-counts").innerHTML, "");
});
