const test = require("node:test");
const assert = require("node:assert/strict");
const { cases, rehearse, mountRehearsal } = require("./rehearsal.js");

const roles = (result) => result.approvals.map(({ owner }) => owner);

test("notice is allowed on the last day, but not the following day", () => {
  const onTime = rehearse(cases.cloud, "exit", 10);
  assert.equal(onTime.deadline, Date.parse("2026-12-12"));
  assert.equal(onTime.daysLeft, 0);
  assert.equal(onTime.exits, true);
  const late = rehearse(cases.cloud, "exit", 11);
  assert.equal(late.daysLeft, -1);
  assert.equal(late.exits, false);
  assert.equal(late.lateExit, true);
});

test("missing the notice switches the cost, obligation chain, and approvals together", () => {
  const onTime = rehearse(cases.cloud, "exit", 0);
  const late = rehearse(cases.cloud, "exit", 14);
  assert.equal(onTime.cost, 85_000_000);
  assert.equal(late.cost, 420_000_000);
  assert.deepEqual(onTime.steps.map(({ title }) => title), cases.cloud.exitSteps);
  assert.deepEqual(late.steps.map(({ title }) => title), cases.cloud.renewSteps);
  assert.deepEqual(late.steps.map(({ needs }) => needs), [null, 0, 1]);
  assert.deepEqual(roles(onTime), ["مالک قرارداد", "حقوقی"]);
  assert.deepEqual(roles(late), ["مالک قرارداد", "حقوقی", "مالی", "مدیر عملیات"]);
});

test("voluntary renewal differs from a missed notice and uses the selected case's cost", () => {
  const voluntary = rehearse(cases.cloud, "renew", 14);
  const cheaper = rehearse(cases.warehouse, "renew", 14);
  assert.equal(voluntary.lateExit, false);
  assert.deepEqual(roles(voluntary), ["مالک قرارداد", "مالی"]);
  assert.deepEqual(roles(cheaper), ["مالک قرارداد"]);
  assert.equal(cheaper.cost, 180_000_000);
  assert.equal(rehearse(cases.warehouse, "exit", 7).lateExit, true);
});

function node() {
  return {
    dataset: {}, hidden: true, children: [], events: {},
    append(...items) { this.children.push(...items); this.value ||= items[0].value; },
    replaceChildren(...items) { this.children = items; },
    addEventListener(name, listener) { this.events[name] = listener; },
  };
}

test("changing case and timing re-renders the labeled sandbox and source clauses", () => {
  const ids = new Map();
  const get = (id) => {
    if (!ids.has(id)) ids.set(id, node());
    return ids.get(id);
  };
  get("decision").value = "exit";
  get("delay").value = "0";
  mountRehearsal({ getElementById: get, createElement: node });
  assert.equal(get("rehearsal-results").hidden, false);
  assert.equal(get("case").children.length, 2);
  assert.equal(get("summary").dataset.late, "false");
  assert.match(get("obligations").children[0].textContent, /نسخهٔ پشتیبان/);

  get("case").value = "warehouse";
  get("delay").value = "7";
  get("rehearsal-controls").events.change();
  assert.equal(get("summary").dataset.late, "true");
  assert.match(get("summary").children[1].textContent, /۱۸۰٬۰۰۰٬۰۰۰/);
  const handover = get("evidence").children.find(({ id }) => id === "evidence-handover");
  assert.match(handover.children[1].textContent, /شمارش موجودی/);
  assert.match(get("obligations").children[1].textContent, /ظرفیت رزروشده/);
});
