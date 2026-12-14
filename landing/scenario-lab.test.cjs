const assert = require("node:assert/strict");
const test = require("node:test");
const { brief, mount, simulate } = require("./scenario-lab.js");

test("contractor calculation isolates the five percent and discloses the final installment", () => {
  const data = simulate("contractor", 800);
  assert.match(data.alternatives[0].value, /^۴۰ /);
  assert.match(data.scenario.assumption, /آخرین قسط/);
});

test("privacy treats exactly 72 hours differently from later notification", () => {
  assert.equal(simulate("privacy", 54).alternatives[0].attention, false);
  assert.equal(simulate("privacy", 55).alternatives[0].attention, true);
  assert.equal(simulate("privacy", 72).alternatives[1].attention, false);
  assert.equal(simulate("privacy", 73).alternatives[1].attention, true);
});

test("recovery compares both paths against the assumed target and applies the floor", () => {
  assert.deepEqual(simulate("recovery", 10).alternatives.map((item) => item.attention), [true, false]);
  assert.match(simulate("recovery", 1).alternatives[1].value, /^۱ /);
});

test("logistics compares the same damaged value under two risk transfer assumptions", () => {
  const data = simulate("logistics", 6);
  assert.deepEqual(data.alternatives.map((item) => item.value), ["۷۲ میلیون تومان", "۷۲ میلیون تومان"]);
  assert.notEqual(data.alternatives[0].note, data.alternatives[1].note);
  assert.match(brief(data), /academy\.iccwbo\.org/);
  assert.match(brief(data), /فرض‌ها/);
});

test("invalid scenario or out-of-range and off-step values fail", () => {
  for (const [id, value] of [["toString", 10], ["recovery", 0], ["contractor", 150], ["privacy", 97]]) {
    assert.throws(() => simulate(id, value), RangeError);
  }
});

function element() {
  return {
    hidden: true, children: [], events: {}, dataset: {},
    append(...items) { this.children.push(...items); this.value ??= items[0].value; },
    replaceChildren(...items) { this.children = items; },
    addEventListener(name, fn) { this.events[name] = fn; },
    setAttribute(name, value) { this[name] = value; },
  };
}

test("changing case and moving the slider updates comparison cards and reset restores defaults", () => {
  const elements = new Map();
  const get = (id) => {
    if (!elements.has(id)) elements.set(id, element());
    return elements.get(id);
  };
  mount({ getElementById: get, createElement: element });
  assert.equal(get("lab").hidden, false);
  assert.equal(get("lab-case").children.length, 4);
  get("lab-case").value = "privacy";
  get("lab-case").events.change();
  assert.match(get("lab-source").href, /eur-lex/);
  const slider = get("lab-value");
  slider.value = 50;
  slider.events.input();
  assert.equal(get("lab-results").children[0].dataset.attention, "false");
  get("lab-reset").events.click();
  assert.equal(slider.value, 60);
  assert.equal(get("lab-results").children[0].dataset.attention, "true");
});
