// The card updates its shadow DOM in place: focus and nodes survive a click or
// a pushed update, buttons and progress bars are described to assistive
// technology, and the patching function handles each kind of change.
// jsdom has no layout, so nothing visual is tested. All data is invented.
import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { activeElement, click, dayMessage, document, fakeConnection, fakeHass, mount, q, qa, text, unmount } from "./rig.mjs";

const cards = [];

function open(message, config = { language: "en" }) {
  const connection = fakeConnection();
  const card = mount(config, fakeHass({ connection }));
  cards.push(card);
  if (message) connection.push(message);
  return { card, connection };
}

afterEach(() => {
  while (cards.length) unmount(cards.pop());
});

const meal = (name, ...foods) => ({
  name,
  calories: null,
  entries: foods.map((food, index) => ({
    id: `${name}-${index}`,
    meal: name,
    food,
    nutrients: { energy: 100 },
  })),
});

const exercise = (...entries) => ({ entries, calorie_adjustments: [], calories: 0, duration_minutes: 0 });
const run = (id) => ({ id, name: `Example ${id}`, type: "cardio", calories: 100, duration_minutes: 10 });
const header = (card, key) => q(card, `[data-meal-key="${key}"]`);

function expectKept(card, selector) {
  const element = q(card, selector);
  assert.ok(element, `${selector} exists`);
  element.focus();
  assert.equal(activeElement(card), element);
  click(card, selector);
  assert.equal(q(card, selector), element, `${selector} is the same element`);
  assert.equal(element.isConnected, true);
  assert.equal(activeElement(card), element, `${selector} keeps focus`);
}

// Updates in place ------------------------------------------------------------

test("a click on a meal header, a workout header, the details toggle and show all keeps the button and its focus", () => {
  const { card } = open(
    dayMessage({
      totals: { energy: 100, saturated_fat: 3 },
      meals: [meal("Lunch", "Example soup")],
      exercise: exercise(run("r1")),
    }),
  );
  expectKept(card, '[data-meal-key="lunch"]');
  expectKept(card, '[data-meal-key="lunch"]');
  expectKept(card, '[data-workout-key="id:r1"]');
  expectKept(card, '[data-action="toggle-nutrition-details"]');
  expectKept(card, '[data-action="toggle-nutrition-details"]');
  expectKept(card, '[data-action="toggle-all-meals"]');
  expectKept(card, '[data-action="toggle-all-meals"]');
  expectKept(card, '[data-action="toggle-all-workouts"]');
  expectKept(card, '[data-action="toggle-all-workouts"]');
});

test("a click still opens and closes what it should", () => {
  const { card } = open(dayMessage({ meals: [meal("Lunch", "Example soup")] }));
  assert.equal(qa(card, ".food-item").length, 0);
  click(card, '[data-meal-key="lunch"]');
  assert.equal(qa(card, ".food-item").length, 1);
  assert.match(text(card), /Example soup/);
  click(card, '[data-meal-key="lunch"]');
  assert.equal(qa(card, ".food-item").length, 0);
});

test("a pushed update keeps unchanged nodes, focus and expanded rows", () => {
  const { card, connection } = open(
    dayMessage({ totals: { energy: 100 }, remaining: { energy: 1900 }, meals: [meal("Lunch", "Example soup")] }),
  );
  click(card, '[data-meal-key="lunch"]');
  const lunch = header(card, "lunch");
  lunch.focus();
  const stack = q(card, ".stack");
  const macros = q(card, '[data-key="macros"]');
  const calories = q(card, ".main-value");
  const food = q(card, ".food-item");
  const style = card.shadowRoot.querySelector("style");

  connection.push(
    dayMessage({ totals: { energy: 600 }, remaining: { energy: 1400 }, meals: [meal("Lunch", "Example soup")] }),
  );

  assert.equal(q(card, ".stack"), stack);
  assert.equal(q(card, '[data-key="macros"]'), macros);
  assert.equal(q(card, ".main-value"), calories);
  assert.equal(q(card, ".food-item"), food);
  assert.equal(card.shadowRoot.querySelector("style"), style);
  assert.equal(header(card, "lunch"), lunch);
  assert.equal(activeElement(card), lunch);
  assert.equal(lunch.getAttribute("aria-expanded"), "true");
  assert.match(text(card), /600 kcal/);
  assert.match(text(card), /Example soup/);
});

test("a food added to an expanded meal is added without touching the others", () => {
  const { card, connection } = open(dayMessage({ meals: [meal("Lunch", "Example soup")] }));
  click(card, '[data-meal-key="lunch"]');
  const lunch = header(card, "lunch");
  lunch.focus();
  const first = q(card, ".food-item");
  const row = q(card, ".expand-row");

  connection.push(dayMessage({ meals: [meal("Lunch", "Example soup", "Example bread")] }));

  assert.equal(qa(card, ".food-item").length, 2);
  assert.equal(qa(card, ".food-item")[0], first);
  assert.equal(q(card, ".expand-row"), row);
  assert.equal(activeElement(card), lunch);
  assert.match(text(card), /Example bread/);
});

test("a new meal above an expanded one does not move state between rows", () => {
  const { card, connection } = open(dayMessage({ meals: [meal("Lunch", "Example soup")] }));
  click(card, '[data-meal-key="lunch"]');
  const lunch = header(card, "lunch");
  lunch.focus();
  const lunchRow = lunch.closest(".expand-row");

  connection.push(dayMessage({ meals: [meal("Breakfast", "Example oats"), meal("Lunch", "Example soup")] }));

  const rows = qa(card, ".expand-row");
  assert.equal(rows.length, 2);
  assert.equal(rows[1], lunchRow);
  assert.equal(header(card, "lunch"), lunch);
  assert.equal(activeElement(card), lunch);
  assert.equal(lunch.getAttribute("aria-expanded"), "true");
  const breakfast = header(card, "breakfast");
  assert.equal(breakfast.closest(".expand-row"), rows[0]);
  assert.equal(breakfast.getAttribute("aria-expanded"), "false");
  assert.doesNotMatch(rows[0].textContent, /Example oats/);
  assert.match(rows[1].textContent, /Example soup/);
});

test("when the focused row disappears from the data nothing throws", () => {
  const { card, connection } = open(dayMessage({ meals: [meal("Lunch", "Example soup")] }));
  click(card, '[data-meal-key="lunch"]');
  const lunch = header(card, "lunch");
  lunch.focus();
  assert.doesNotThrow(() => connection.push(dayMessage({ meals: [] })));
  assert.equal(lunch.isConnected, false);
  assert.notEqual(activeElement(card), lunch);
  assert.match(text(card), /No food logged yet\./);
  assert.doesNotThrow(() => connection.push(dayMessage({ meals: [meal("Lunch", "Example soup")] })));
  assert.ok(header(card, "lunch"));
});

test("moving between the state cards and the day leaves no leftover nodes", () => {
  const { card, connection } = open(null);
  const shape = () => [...card.shadowRoot.childNodes].map((node) => node.localName);
  const style = card.shadowRoot.querySelector("style");
  assert.deepEqual(shape(), ["style", "ha-card"]);
  assert.match(text(card), /Loading…/);

  connection.push(dayMessage({ meals: [meal("Lunch", "Example soup")], exercise: exercise(run("r1")) }));
  assert.deepEqual(shape(), ["style", "div"]);
  assert.equal(qa(card, "ha-card").length, 5);

  connection.push(dayMessage({ date: null, ok: false, totals: {}, goals: {}, remaining: {}, has_diary: false, exercise: null }));
  assert.deepEqual(shape(), ["style", "ha-card"]);
  assert.match(text(card), /No data from MyFitnessPal right now\./);
  assert.doesNotMatch(text(card), /Calories|Loading/);

  connection.push(dayMessage({ meals: [meal("Lunch", "Example soup")] }));
  assert.deepEqual(shape(), ["style", "div"]);
  assert.match(text(card), /Lunch/);
  assert.doesNotMatch(text(card), /No data from/);
  assert.equal(card.shadowRoot.querySelector("style"), style);
  assert.equal(card.shadowRoot.querySelectorAll("style").length, 1);
});

test("a language change re-renders the text in place", () => {
  const { card, connection } = open(dayMessage({ meals: [meal("Lunch", "Example soup")] }), {});
  const title = q(card, ".calories-title");
  const lunch = header(card, "lunch");
  assert.equal(title.textContent, "Calories");
  card.hass = fakeHass({ connection, language: "sv" });
  assert.equal(q(card, ".calories-title"), title);
  assert.equal(title.textContent, "Kalorier");
  assert.equal(header(card, "lunch"), lunch);
  assert.match(text(card), /Dagbok/);
  card.hass = fakeHass({ connection, language: "en" });
  assert.equal(title.textContent, "Calories");
});

test("the icon image is kept across updates", () => {
  const { card, connection } = open(dayMessage());
  const icon = q(card, ".brand-icon");
  connection.push(dayMessage({ totals: { energy: 5 } }));
  assert.equal(q(card, ".brand-icon"), icon);
  assert.equal(icon.getAttribute("alt"), "MyFitnessPal");
});

test("text from the feed stays text, whatever it contains", () => {
  const evil = `<img src=x onerror=alert(1)>" onmouseover="x" '`;
  const message = dayMessage({
    meals: [meal(evil, evil)],
    exercise: exercise({ id: evil, name: evil, type: "cardio", calories: 1 }),
  });
  const { card, connection } = open(message);
  click(card, "[data-meal-key]");
  click(card, "[data-workout-key]");
  connection.push(message);
  for (const element of qa(card, "*")) {
    for (const name of element.getAttributeNames()) {
      assert.doesNotMatch(name, /^on/, `no ${name} attribute`);
    }
  }
  assert.deepEqual(qa(card, "img").map((image) => image.className), ["brand-icon"]);
  assert.ok(text(card).includes(evil));
});

// Accessibility ---------------------------------------------------------------

test("every expand button says whether it is expanded and points at its body", () => {
  const { card } = open(
    dayMessage({
      totals: { energy: 100, saturated_fat: 3 },
      meals: [meal("Lunch", "Example soup"), meal("Dinner", "Example stew")],
      exercise: exercise(run("r1"), run("r2")),
    }),
  );
  const buttons = () => qa(card, "[data-meal-key], [data-workout-key], .nutrition-details-toggle");
  assert.equal(buttons().length, 5);
  for (const button of buttons()) {
    assert.equal(button.getAttribute("aria-expanded"), "false");
    assert.equal(button.hasAttribute("aria-controls"), false);
  }

  click(card, '[data-meal-key="lunch"]');
  click(card, '[data-workout-key="id:r2"]');
  click(card, ".nutrition-details-toggle");

  const ids = [];
  for (const button of buttons()) {
    const open = ["lunch", "id:r2"].includes(button.dataset.mealKey ?? button.dataset.workoutKey) || button.matches(".nutrition-details-toggle");
    assert.equal(button.getAttribute("aria-expanded"), String(open));
    if (!open) {
      assert.equal(button.hasAttribute("aria-controls"), false);
      continue;
    }
    const id = button.getAttribute("aria-controls");
    assert.match(id, /^[a-z][a-z0-9-]*$/);
    const body = card.shadowRoot.getElementById(id);
    assert.ok(body, `body ${id} exists`);
    assert.equal(body.parentElement, button.parentElement);
    ids.push(id);
  }
  assert.equal(ids.length, 3);
  assert.equal(new Set(ids).size, 3);
  const all = qa(card, "[id]").map((element) => element.id);
  assert.equal(new Set(all).size, all.length);
});

test("body ids do not contain the key and stay the same across renders", () => {
  const evil = `x" onclick="y <b> `;
  const message = dayMessage({ meals: [meal(evil, "Example soup")] });
  const { card, connection } = open(message);
  click(card, "[data-meal-key]");
  const id = q(card, "[data-meal-key]").getAttribute("aria-controls");
  assert.match(id, /^[a-z][a-z0-9-]*$/);
  assert.equal(q(card, ".expand-body").id, id);
  connection.push(message);
  connection.push(dayMessage({ meals: [meal(evil, "Example soup", "Example bread")] }));
  assert.equal(q(card, "[data-meal-key]").getAttribute("aria-controls"), id);
  assert.equal(q(card, ".expand-body").id, id);
  click(card, "[data-meal-key]");
  click(card, "[data-meal-key]");
  assert.equal(q(card, "[data-meal-key]").getAttribute("aria-controls"), id);
});

test("the show all and hide all buttons stay plain buttons", () => {
  const { card } = open(dayMessage({ meals: [meal("Lunch", "Example soup")], exercise: exercise(run("r1")) }));
  for (const action of ["toggle-all-meals", "toggle-all-workouts"]) {
    const button = q(card, `[data-action="${action}"]`);
    assert.equal(button.hasAttribute("aria-expanded"), false);
    const label = button.textContent;
    button.click();
    assert.notEqual(q(card, `[data-action="${action}"]`).textContent, label);
  }
});

test("the chevron is hidden from assistive technology", () => {
  const { card } = open(dayMessage({ totals: { saturated_fat: 3 }, meals: [meal("Lunch", "x")], exercise: exercise(run("r1")) }));
  const chevrons = qa(card, ".chevron");
  assert.equal(chevrons.length, 3);
  for (const chevron of chevrons) assert.equal(chevron.getAttribute("aria-hidden"), "true");
});

test("progress bars are progress bars with a label, a range and a clamped value", () => {
  const { card } = open(
    dayMessage({
      totals: { energy: 500, carbohydrates: 300, fat: 35, protein: -5 },
      goals: { energy: 2000, carbohydrates: 250, fat: 70, protein: 100 },
    }),
  );
  const bars = qa(card, '[role="progressbar"]');
  assert.equal(bars.length, 4);
  const byLabel = Object.fromEntries(bars.map((bar) => [bar.getAttribute("aria-label"), bar]));
  assert.deepEqual(Object.keys(byLabel).sort(), ["Calories", "Carbs", "Fat", "Protein"]);
  const values = (label) => ["aria-valuemin", "aria-valuemax", "aria-valuenow"].map((n) => byLabel[label].getAttribute(n));
  assert.deepEqual(values("Calories"), ["0", "2000", "500"]);
  assert.deepEqual(values("Carbs"), ["0", "250", "250"]);
  assert.deepEqual(values("Fat"), ["0", "70", "35"]);
  assert.deepEqual(values("Protein"), ["0", "100", "0"]);
  assert.match(byLabel.Carbs.getAttribute("aria-valuetext"), /300 \/ 250/);
});

test("progress bar labels follow the language", () => {
  const { card } = open(dayMessage(), { language: "sv" });
  assert.deepEqual(
    qa(card, '[role="progressbar"]').map((bar) => bar.getAttribute("aria-label")),
    ["Kalorier", "Kolhydrater", "Fett", "Protein"],
  );
});

test("a progress bar without a known value or goal has no values", () => {
  const { card, connection } = open(
    dayMessage({ totals: { energy: 100 }, goals: { energy: null, carbohydrates: 0, fat: 70 } }),
  );
  const bars = qa(card, ".track");
  assert.equal(bars.length, 4);
  for (const bar of bars.slice(0, 3)) {
    assert.equal(bar.hasAttribute("role"), false);
    for (const name of bar.getAttributeNames()) assert.doesNotMatch(name, /^aria-value/);
    assert.equal(bar.getAttribute("aria-hidden"), "true");
  }
  // Goal known, value not: still no bogus value.
  connection.push(dayMessage({ totals: { energy: 100 }, goals: { energy: 2000, carbohydrates: 250, fat: 70, protein: 100 } }));
  assert.equal(qa(card, '[role="progressbar"]').length, 1);
  assert.equal(q(card, '[role="progressbar"]').getAttribute("aria-label"), "Calories");
  // Back to unknown: the semantics are removed from the same bar.
  const bar = q(card, ".track");
  connection.push(dayMessage({ totals: { energy: 100 }, goals: {} }));
  assert.equal(q(card, ".track"), bar);
  assert.equal(bar.hasAttribute("role"), false);
  assert.equal(bar.hasAttribute("aria-valuenow"), false);
});

test("buttons have a visible focus outline from a theme color", () => {
  const { card } = open(dayMessage());
  const css = card.shadowRoot.querySelector("style").textContent;
  assert.match(css, /button:focus-visible\s*\{[^}]*outline:[^;}]*var\(--primary-color\)/);
});

test("the macro colors can be set with custom properties", () => {
  const { card } = open(dayMessage());
  const css = card.shadowRoot.querySelector("style").textContent;
  for (const name of ["calories", "carbs", "fat", "protein"]) {
    assert.match(css, new RegExp(`var\\(--mfp-${name}-color, #[0-9a-f]{6}\\)`));
  }
});

// The patching function -------------------------------------------------------

const card = document.createElement("ha-myfitnesspal-card");
function box(html) {
  const element = document.createElement("div");
  element.innerHTML = html;
  return element;
}
const morph = (target, html) => card._morph(target, box(html));

test("morph: an attribute is changed, added and removed on the same node", () => {
  const target = box('<p class="a" title="t" id="i">x</p>');
  const p = target.firstChild;
  morph(target, '<p class="b" lang="sv">x</p>');
  assert.equal(target.firstChild, p);
  assert.equal(p.getAttribute("class"), "b");
  assert.equal(p.getAttribute("lang"), "sv");
  assert.equal(p.hasAttribute("title"), false);
  assert.equal(p.hasAttribute("id"), false);
  assert.equal(target.innerHTML, '<p class="b" lang="sv">x</p>');
});

test("morph: text is updated in place and children are patched recursively", () => {
  const target = box("<p>one <b>two</b></p>");
  const p = target.firstChild;
  const bold = p.querySelector("b");
  const textNode = p.firstChild;
  morph(target, "<p>uno <b>dos</b></p>");
  assert.equal(target.firstChild, p);
  assert.equal(p.firstChild, textNode);
  assert.equal(p.querySelector("b"), bold);
  assert.equal(target.innerHTML, "<p>uno <b>dos</b></p>");
});

const list = (...keys) => `<ul>${keys.map((key) => `<li data-key="${key}">${key}</li>`).join("")}</ul>`;
const keys = (target) => [...target.querySelectorAll("li")].map((li) => li.dataset.key);

test("morph: nodes are inserted at the start, in the middle and at the end", () => {
  const target = box(list("b", "d"));
  const [b, d] = target.querySelectorAll("li");
  morph(target, list("a", "b", "c", "d", "e"));
  assert.deepEqual(keys(target), ["a", "b", "c", "d", "e"]);
  const items = target.querySelectorAll("li");
  assert.equal(items[1], b);
  assert.equal(items[3], d);
  assert.equal(target.querySelector("ul").children.length, 5);
});

test("morph: nodes are removed from the start, the middle and the end", () => {
  const target = box(list("a", "b", "c", "d", "e"));
  const [, b, , d] = target.querySelectorAll("li");
  morph(target, list("b", "d"));
  assert.deepEqual(keys(target), ["b", "d"]);
  assert.equal(target.querySelectorAll("li")[0], b);
  assert.equal(target.querySelectorAll("li")[1], d);
  morph(target, "<ul></ul>");
  assert.deepEqual(keys(target), []);
});

test("morph: keyed nodes are reordered, not rebuilt", () => {
  const target = box(list("a", "b", "c"));
  const [a, b, c] = target.querySelectorAll("li");
  morph(target, list("c", "a", "b"));
  assert.deepEqual([...target.querySelectorAll("li")], [c, a, b]);
  morph(target, list("b", "c", "a"));
  assert.deepEqual([...target.querySelectorAll("li")], [b, c, a]);
});

test("morph: a keyed node keeps its place in the data when others change around it", () => {
  const target = box(list("a", "b"));
  const [a, b] = target.querySelectorAll("li");
  b.setAttribute("data-state", "open");
  morph(target, list("z", "b", "y"));
  const items = target.querySelectorAll("li");
  assert.equal(items[1], b);
  assert.equal(b.getAttribute("data-state"), null);
  assert.equal(a.isConnected, false);
});

test("morph: a node whose tag changes is replaced", () => {
  const target = box("<p>x</p><i>y</i>");
  const [p, i] = target.children;
  morph(target, "<div>x</div><i>y</i>");
  assert.equal(target.firstChild.localName, "div");
  assert.notEqual(target.firstChild, p);
  assert.equal(p.isConnected, false);
  assert.equal(target.children[1], i);
  assert.equal(target.innerHTML, "<div>x</div><i>y</i>");
});

test("morph: a keyed node whose tag changes is replaced, not patched", () => {
  const target = box('<p data-key="k">x</p>');
  const p = target.firstChild;
  morph(target, '<div data-key="k">x</div>');
  assert.equal(target.firstChild.localName, "div");
  assert.equal(p.isConnected, false);
});

test("morph: a text node can turn into an element and back", () => {
  const target = box("plain");
  morph(target, "<b>bold</b>");
  assert.equal(target.innerHTML, "<b>bold</b>");
  morph(target, "plain");
  assert.equal(target.innerHTML, "plain");
});

test("morph: unkeyed nodes are matched by position", () => {
  const target = box("<p>a</p><p>b</p>");
  const [first, second] = target.children;
  morph(target, "<p>c</p><p>d</p><p>e</p>");
  assert.equal(target.children[0], first);
  assert.equal(target.children[1], second);
  assert.equal(target.children.length, 3);
  assert.equal(target.textContent, "cde");
  morph(target, "<p>f</p>");
  assert.equal(target.children[0], first);
  assert.equal(target.textContent, "f");
});

test("morph: repeated keys do not throw and end up matching the markup", () => {
  const target = box(list("a", "a", "b"));
  assert.doesNotThrow(() => morph(target, list("b", "a", "a", "a")));
  assert.deepEqual(keys(target), ["b", "a", "a", "a"]);
  assert.doesNotThrow(() => morph(target, list("a")));
  assert.deepEqual(keys(target), ["a"]);
});

test("morph: a node left out of the patch stays first", () => {
  const target = box("<style>x</style><p>a</p>");
  const style = target.firstChild;
  card._morph(target, box("<p>b</p><p>c</p>"), style);
  assert.equal(target.firstChild, style);
  assert.equal(target.firstChild.textContent, "x");
  assert.equal(target.textContent, "xbc");
  card._morph(target, box(""), style);
  assert.equal(target.innerHTML, "<style>x</style>");
});

test("morph: the source is left as it was and no markup is parsed from its text", () => {
  const target = box("<p>a</p>");
  const source = box("<p>&lt;b&gt;x&lt;/b&gt;</p>");
  card._morph(target, source);
  assert.equal(target.querySelector("b"), null);
  assert.equal(target.firstChild.textContent, "<b>x</b>");
  assert.equal(source.innerHTML, "<p>&lt;b&gt;x&lt;/b&gt;</p>");
});
