// Probes that pin down what the card renders today, bugs included.
// Run: node --test tests/card/probe.mjs
// The card runs in a real DOM (see rig.mjs). All data is invented.
import assert from "node:assert/strict";
import { test } from "node:test";
import { CardClass, click, dayMessage, fakeConnection, fakeHass, mount, q, text, unmount } from "./rig.mjs";

// The card is fed through a fake connection, as Home Assistant feeds it.
function open(message, config = {}) {
  const connection = fakeConnection();
  const card = mount({ language: "en", ...config }, fakeHass({ connection }));
  connection.push(message);
  return card;
}

function render(message, config = {}) {
  const card = open(message, config);
  const out = text(card);
  unmount(card);
  return out;
}

// One meal per entry is enough for these probes.
const mealsOf = (entries) => entries.map((entry) => ({ name: entry.meal, calories: null, entries: [entry] }));
const withExercise = (entries) => ({
  entries,
  calorie_adjustments: [],
  calories: 0,
  duration_minutes: 0,
});

test("empty day shows zero and the full goal remaining", () => {
  const out = render(dayMessage());
  assert.match(out, /Calories 0 kcal \/ 2,000 2,000 remaining/);
  assert.match(out, /Carbs 0 g \/ 250/);
});

test("a diary that is not available is not shown as an empty day", () => {
  const out = render(dayMessage({ has_diary: false }));
  assert.match(out, /The diary is not available right now\./);
  assert.doesNotMatch(out, /No food logged yet\./);
  assert.doesNotMatch(out, /See all/);
});

test("exercise that is not known is not shown as zero workouts", () => {
  const out = render(dayMessage({ exercise: null }));
  assert.match(out, /Exercise is not available right now\./);
  assert.doesNotMatch(out, /workouts/);
  assert.doesNotMatch(out, /No exercise logged yet\./);
});

test("the picker's stub config needs no entity IDs and no language", () => {
  assert.deepEqual(CardClass.getStubConfig({}, [], []), {});
});

test("a render keeps the existing shadow DOM, and the meal header says whether it is expanded", () => {
  const entries = [{ id: "a", meal: "Breakfast", food: "Example", nutrients: { energy: 100 } }];
  const card = open(dayMessage({ meals: mealsOf(entries) }));
  const before = q(card, ".stack");
  const header = q(card, "[data-meal-key]");
  assert.equal(header.getAttribute("aria-expanded"), "false");
  click(card, "[data-meal-key]");
  assert.equal(q(card, ".stack"), before);
  assert.equal(q(card, "[data-meal-key]"), header);
  assert.equal(header.isConnected, true);
  assert.equal(header.getAttribute("aria-expanded"), "true");
  unmount(card);
});

test("known defect: Swedish 'Evening snacks' label is not Swedish; water is always mL", () => {
  const entries = [{ id: "a", meal: "Evening Snacks", food: "Example", nutrients: { energy: 100 } }];
  const out = render(dayMessage({ meals: mealsOf(entries), water_ml: 500 }), { language: "sv" });
  assert.match(out, /Eveningsnacks/);
  assert.match(out, /500 mL/);
});

test("sound: diary text is escaped on its way into the markup", () => {
  const evil = `<img src=x onerror=alert(1)>"'`;
  const entries = [
    { id: evil, meal: evil, food: evil, brand: evil, servings: 1, serving_size: { value: 1, unit: evil }, nutrients: { energy: 100 } },
  ];
  const message = dayMessage({
    meals: mealsOf(entries),
    exercise: withExercise([{ id: evil, name: evil, type: "cardio", calories: 10 }]),
  });
  const card = open(message, { entry_id: evil });
  card._expandedMeals = new Set([card._mealInfo(evil).key]);
  card._expandedWorkouts = new Set([evil]);
  card._render();
  const html = card.shadowRoot.innerHTML;
  assert.match(html, /&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.doesNotMatch(html, /<img src=x/);
  unmount(card);
});

// More known defects ----------------------------------------------------------

test("a meal whose foods have no calories is headed '0 kcal'", () => {
  const entries = [{ id: "a", meal: "Lunch", food: "Example", nutrients: {} }];
  assert.match(render(dayMessage({ meals: mealsOf(entries) })), /Lunch 0 kcal/);
});

test("singular counts and a rounded-to-zero overshoot read wrongly", () => {
  const message = dayMessage({
    totals: { energy: 2000.3 },
    remaining: { energy: -0.3 },
    exercise: withExercise([{ id: "e", name: "Example", type: "cardio", calories: 10 }]),
  });
  const out = render(message);
  assert.match(out, /0 over/);
  assert.match(out, /1 workouts/);
});
