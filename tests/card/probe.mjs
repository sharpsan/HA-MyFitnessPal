// Probes that pin down what the card renders today, bugs included.
// Run: node --test tests/card/probe.mjs
// No DOM library: the card only needs a shadow root with innerHTML, so the
// few globals it touches are stubbed here. All data is invented.
import assert from "node:assert/strict";
import { test } from "node:test";
import { pathToFileURL } from "node:url";
import path from "node:path";

let CardClass;
globalThis.HTMLElement = class {
  attachShadow() {
    this.shadowRoot = { innerHTML: "", addEventListener() {} };
    return this.shadowRoot;
  }
};
globalThis.customElements = {
  get: () => CardClass,
  define: (_name, cls) => {
    CardClass = cls;
  },
};
globalThis.window = globalThis;
console.info = () => {};

const cardPath = path.resolve(
  import.meta.dirname,
  "../../custom_components/myfitnesspal/frontend/ha-myfitnesspal-card.js",
);
await import(pathToFileURL(cardPath).href);

const NUTRITION = "sensor.example_nutrition";
const EXERCISE = "sensor.example_exercise";

function render(states, config = {}) {
  const card = new CardClass();
  card.setConfig({
    nutrition_entity: NUTRITION,
    exercise_entity: EXERCISE,
    language: "en",
    ...config,
  });
  card.hass = { states, locale: { language: "en" }, config: { unit_system: { mass: "kg" } } };
  return card.shadowRoot.innerHTML.replace(/<style>[\s\S]*?<\/style>/, "");
}

const text = (html) => html.replace(/<[^>]+>/g, " ").replace(/\s+/g, " ").trim();

// What sensor.py produces for a day with nothing logged (see the Python probe
// test_empty_day_is_unknown_not_zero): no totals, goals present, no remaining.
const emptyDay = {
  state: "0",
  attributes: {
    date: "2026-01-01",
    entries: [],
    totals: {},
    base_goals: { energy: 2000, carbohydrates: 250, fat: 70, protein: 100 },
    goals: { energy: 2000, carbohydrates: 250, fat: 70, protein: 100 },
    goal_source: "default",
    goal_adjustment_calories: 0,
    remaining: {},
    water_ml: 0,
  },
};
const noExercise = {
  state: "0",
  attributes: { entries: [], calorie_adjustments: [], exercise_calories: 0, exercise_duration_minutes: 0 },
};
// Home Assistant gives an unavailable entity no integration attributes.
const unavailable = { state: "unavailable", attributes: { friendly_name: "x" } };

test("known defect: empty day shows dashes, not zero and the goal", () => {
  const out = text(render({ [NUTRITION]: emptyDay, [EXERCISE]: noExercise }));
  assert.match(out, /Calories – \/ 2,000 – remaining/);
  assert.match(out, /Carbs – \/ 250/);
});

test("known defect: unavailable nutrition sensor looks like an empty day", () => {
  const out = text(render({ [NUTRITION]: unavailable, [EXERCISE]: noExercise }));
  assert.match(out, /No food logged yet\./);
  assert.doesNotMatch(out, /unavailable/i);
});

test("known defect: unavailable exercise sensor shows zero workouts", () => {
  const out = text(render({ [NUTRITION]: emptyDay, [EXERCISE]: unavailable }));
  assert.match(out, /0 workouts/);
  assert.match(out, /No exercise logged yet\./);
});

test("exercise entity configured but missing from Home Assistant also shows zero workouts", () => {
  const out = text(render({ [NUTRITION]: emptyDay }));
  assert.match(out, /0 workouts/);
});

test("known defect: the picker's stub config is fixed Swedish entity IDs", () => {
  assert.deepEqual(CardClass.getStubConfig({ states: {} }, [NUTRITION], []), {
    nutrition_entity: "sensor.myfitnesspal_naringsdagbok",
    exercise_entity: "sensor.ovrigt_myfitnesspal_traningsdagbok",
    language: "sv",
    show_training: true,
  });
});

test("known defect: every render replaces the whole shadow DOM, and no aria-expanded", () => {
  const card = new CardClass();
  card.setConfig({ nutrition_entity: NUTRITION, language: "en" });
  const day = structuredClone(emptyDay);
  day.attributes.entries = [{ id: "a", meal: "Breakfast", food: "Example", nutrients: { energy: 100 } }];
  let writes = 0;
  let html = "";
  Object.defineProperty(card.shadowRoot, "innerHTML", {
    get: () => html,
    set: (value) => {
      writes += 1;
      html = value;
    },
  });
  card.hass = { states: { [NUTRITION]: day } };
  const before = writes;
  card._handleClick({
    composedPath: () => [Object.assign(new HTMLElement(), { closest: (s) => (s === "[data-meal-key]" ? { dataset: { mealKey: "breakfast" } } : null) })],
  });
  assert.equal(writes, before + 1);
  assert.doesNotMatch(html, /aria-expanded/);
});

test("known defect: Swedish 'Evening snacks' label is not Swedish; water is always mL", () => {
  const day = structuredClone(emptyDay);
  day.attributes.entries = [{ id: "a", meal: "Evening Snacks", food: "Example", nutrients: { energy: 100 } }];
  day.attributes.water_ml = 500;
  const out = text(render({ [NUTRITION]: day }, { language: "sv" }));
  assert.match(out, /Eveningsnacks/);
  assert.match(out, /500 mL/);
});

test("sound: diary text is escaped on its way into the markup", () => {
  const day = structuredClone(emptyDay);
  const evil = `<img src=x onerror=alert(1)>"'`;
  day.attributes.entries = [
    { id: evil, meal: evil, food: evil, brand: evil, servings: 1, serving_size: { value: 1, unit: evil }, nutrients: { energy: 100 } },
  ];
  const exercise = structuredClone(noExercise);
  exercise.attributes.entries = [{ id: evil, name: evil, type: "cardio", calories: 10 }];
  const card = new CardClass();
  card.setConfig({ nutrition_entity: NUTRITION, exercise_entity: EXERCISE, language: "en" });
  card.hass = { states: { [NUTRITION]: day, [EXERCISE]: exercise } };
  card._expandedMeals = new Set([card._mealInfo(evil).key]);
  card._expandedWorkouts = new Set([evil]);
  card._render();
  const html = card.shadowRoot.innerHTML;
  assert.match(html, /&lt;img src=x onerror=alert\(1\)&gt;/);
  assert.doesNotMatch(html, /<img src=x/);
});

// Found by the independent audit ---------------------------------------------

test("a meal whose foods have no calories is headed '0 kcal'", () => {
  const day = structuredClone(emptyDay);
  day.attributes.entries = [{ id: "a", meal: "Lunch", food: "Example", nutrients: {} }];
  assert.match(text(render({ [NUTRITION]: day })), /Lunch 0 kcal/);
});

test("singular counts and a rounded-to-zero overshoot read wrongly", () => {
  const day = structuredClone(emptyDay);
  day.attributes.totals = { energy: 2000.3 };
  day.attributes.remaining = { energy: -0.3 };
  const one = structuredClone(noExercise);
  one.attributes.entries = [{ id: "e", name: "Example", type: "cardio", calories: 10 }];
  const out = text(render({ [NUTRITION]: day, [EXERCISE]: one }));
  assert.match(out, /0 over/);
  assert.match(out, /1 workouts/);
});
