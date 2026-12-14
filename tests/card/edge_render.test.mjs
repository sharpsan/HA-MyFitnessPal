// What the card shows for odd and borderline feeds: text from the feed, row
// keys, toggles, states, malformed shapes, numbers, bars, meals, workouts and
// food rows. Loaded by wording.test.mjs. All data is invented.
import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { click, dayMessage, fakeConnection, fakeHass, mount, q, qa, settle, text, unmount } from "./rig.mjs";

const cards = [];

function open(message, { config = { language: "en" }, ...hassOptions } = {}) {
  const connection = fakeConnection();
  const card = mount(config, fakeHass({ connection, ...hassOptions }));
  cards.push(card);
  if (message !== undefined) connection.push(message);
  return { card, connection };
}

const sv = { config: { language: "sv" } };

afterEach(() => {
  while (cards.length) unmount(cards.pop());
});

const food = (meal, extra = {}) => ({ id: `${meal}-${extra.food ?? "x"}`, meal, food: "Example", nutrients: { energy: 10 }, ...extra });
const mealsOf = (...entries) => [{ name: "x", calories: null, entries }];
const exercise = (...entries) => ({ entries, calorie_adjustments: [], calories: 0, duration_minutes: 0 });
const run = (id, extra = {}) => ({ id, name: `Example ${id}`, type: "cardio", calories: 10, ...extra });
const withTotals = (totals, extra = {}) =>
  dayMessage({ totals: { energy: 0, carbohydrates: 0, fat: 0, protein: 0, ...totals }, ...extra });

const openMeals = (entries, options) => {
  const result = open(dayMessage({ meals: mealsOf(...entries) }), options);
  click(result.card, "[data-action=toggle-all-meals]");
  return result.card;
};
const openWorkouts = (entries, options, extra = {}) => {
  const result = open(dayMessage({ exercise: exercise(...entries), ...extra }), options);
  click(result.card, "[data-action=toggle-all-workouts]");
  return result.card;
};
const mealLabels = (card) => qa(card, ".meal-toggle > span:first-child").map((node) => node.textContent);
const workoutNames = (card) => qa(card, ".workout-name").map((node) => node.textContent);
const expandedNames = (card) =>
  qa(card, ".workout-toggle")
    .filter((node) => node.getAttribute("aria-expanded") === "true")
    .map((node) => node.querySelector(".workout-name").textContent);
const summaryOf = (card) => qa(card, ".workout-toggle .summary-right").map((node) => node.firstChild.textContent.trim());
const detailRow = (card, label) => {
  const row = qa(card, ".detail-row").find((node) => node.firstChild.textContent === label);
  return row ? row.querySelector("b").textContent : null;
};
const kcalLine = (card) => q(card, ".calories-line");

// T1 ---------------------------------------------------------------------------

test("brand, serving unit and ampersands from the feed stay text", () => {
  const card = openMeals([
    food("Lunch", {
      id: "a",
      food: "Fish & chips",
      brand: "<img src=x onerror=1>",
      servings: 1,
      serving_size: { value: 2, unit: '<b>"g"</b>' },
      nutrients: { energy: 100 },
    }),
  ]);
  assert.deepEqual(qa(card, "img").filter((node) => !node.classList.contains("brand-icon")), []);
  assert.equal(qa(card, "b").length, 0);
  assert.equal(q(card, ".food-name").textContent, "Fish & chips");
  const meta = q(card, ".food-meta").textContent;
  assert.ok(meta.includes("<img src=x onerror=1>"), meta);
  assert.ok(meta.includes('<b>"g"</b>'), meta);
});

// T12 --------------------------------------------------------------------------

test("two workouts without an id expand one at a time", () => {
  const { card } = open(dayMessage({ exercise: exercise(run("", { name: "First" }), run("", { name: "Second" })) }));
  click(card, ".workout-toggle");
  assert.deepEqual(expandedNames(card), ["First"]);
  assert.equal(qa(card, ".training-body").length, 1);
});

test("a workout with a number as id keeps its state when the order changes", () => {
  const first = run(1, { name: "Alpha" });
  const second = run(2, { name: "Beta" });
  const { card, connection } = open(dayMessage({ exercise: exercise(first, second) }));
  click(card, ".expand-row:nth-child(2) .workout-toggle");
  assert.deepEqual(expandedNames(card), ["Beta"]);
  connection.push(dayMessage({ exercise: exercise(second, first) }));
  assert.deepEqual(workoutNames(card), ["Beta", "Alpha"]);
  assert.deepEqual(expandedNames(card), ["Beta"]);
});

// T13 --------------------------------------------------------------------------

test("the details toggle opens and closes", () => {
  const { card } = open(withTotals({ saturated_fat: 2 }));
  assert.equal(q(card, ".nutrition-details-body"), null);
  click(card, ".nutrition-details-toggle");
  assert.ok(q(card, ".nutrition-details-body"));
  click(card, ".nutrition-details-toggle");
  assert.equal(q(card, ".nutrition-details-body"), null);
  assert.equal(q(card, ".nutrition-details-toggle").getAttribute("aria-expanded"), "false");
});

test("a workout header opens and closes", () => {
  const { card } = open(dayMessage({ exercise: exercise(run("w1")) }));
  click(card, ".workout-toggle");
  assert.ok(q(card, ".training-body"));
  click(card, ".workout-toggle");
  assert.equal(q(card, ".training-body"), null);
});

test("see all and hide all work for meals and for workouts", () => {
  const { card } = open(
    dayMessage({
      meals: [
        { name: "Lunch", calories: null, entries: [food("Lunch", { id: "a" })] },
        { name: "Dinner", calories: null, entries: [food("Dinner", { id: "b" })] },
      ],
      exercise: exercise(run("w1"), run("w2")),
    }),
  );
  for (const [action, header, toggle] of [
    ["toggle-all-meals", ".expand-head.meal-toggle", ".meal-toggle"],
    ["toggle-all-workouts", ".workout-toggle", ".workout-toggle"],
  ]) {
    const button = () => q(card, `[data-action=${action}]`);
    assert.equal(button().textContent, "See all");
    click(card, `[data-action=${action}]`);
    assert.equal(button().textContent, "Hide all");
    assert.ok(qa(card, header).every((node) => node.getAttribute("aria-expanded") === "true"));
    click(card, `[data-action=${action}]`);
    assert.equal(button().textContent, "See all");
    assert.ok(qa(card, toggle).every((node) => node.getAttribute("aria-expanded") === "false"));

    // With only one of two open it still reads see all.
    click(card, toggle);
    assert.equal(button().textContent, "See all");
    // ...and pressing it opens the other one too.
    click(card, `[data-action=${action}]`);
    assert.equal(button().textContent, "Hide all");
  }
});

// T14 --------------------------------------------------------------------------

test("each state of the card is on a card of the right kind", async () => {
  const cls = (card) => q(card, "ha-card").className;
  const { card: loading } = open(undefined);
  assert.equal(cls(loading), "state-message");
  const { card: tooOld } = open(dayMessage({ version: 2 }));
  assert.equal(cls(tooOld), "config-error");
  const { card: noData } = open(dayMessage({ ok: false }));
  assert.equal(cls(noData), "state-message");
  const connection = fakeConnection({ reject: { code: "not_found" } });
  const failed = mount({ language: "en" }, fakeHass({ connection }));
  cards.push(failed);
  await settle();
  assert.equal(cls(failed), "config-error");
});

test("a message that is not an object shows loading", () => {
  for (const message of ["oops", 5, true, null]) {
    assert.equal(text(open(message).card), "Loading…", String(message));
  }
});

test("a version other than the number 1 is a card that is too old", () => {
  for (const version of [0, "1", 2, null, undefined]) {
    const message = dayMessage();
    if (version === undefined) delete message.version;
    else message.version = version;
    assert.equal(text(open(message).card), "This card is older than the integration. Reload the page.", String(version));
  }
});

test("a message without ok still shows the day", () => {
  const message = dayMessage();
  delete message.ok;
  assert.match(text(open(message).card), /Calories/);
});

test("a message with no date shows the no-data text", () => {
  const missing = dayMessage();
  delete missing.date;
  for (const message of [dayMessage({ date: null }), missing]) {
    assert.equal(text(open(message).card), "No data from MyFitnessPal right now.");
  }
});

// T15 --------------------------------------------------------------------------

test("a diary flag that is missing or null means there is a diary", () => {
  const missing = dayMessage();
  delete missing.has_diary;
  for (const message of [missing, dayMessage({ has_diary: null })]) {
    const out = text(open(message).card);
    assert.match(out, /No food logged yet\./);
    assert.doesNotMatch(out, /not available/);
  }
});

test("no diary hides the meals and the button, even when meals are sent", () => {
  const { card } = open(dayMessage({ has_diary: false, meals: mealsOf(food("Lunch")) }));
  assert.match(text(card), /The diary is not available right now\./);
  assert.equal(qa(card, ".expand-row").length, 0);
  assert.equal(q(card, "[data-action=toggle-all-meals]"), null);
});

// T16 --------------------------------------------------------------------------

test("malformed exercise and meals do not throw and show the empty text", () => {
  const cases = [
    [{ exercise: "bad" }, /Exercise is not available right now\./],
    [{ exercise: { entries: "oops" } }, /No exercise logged yet\./],
    [{ meals: "oops" }, /No food logged yet\./],
    [{ meals: [{ entries: "oops" }] }, /No food logged yet\./],
    [{ meals: [null] }, /No food logged yet\./],
  ];
  for (const [extra, expected] of cases) {
    assert.match(text(open(dayMessage(extra)).card), expected, JSON.stringify(extra));
  }
});

// T17 --------------------------------------------------------------------------

test("energy given as text is read when it is a plain number and a dash when not", () => {
  const shown = (energy, options) => q(open(withTotals({ energy }), options).card, ".main-value").textContent;
  assert.equal(shown("1e3"), "1,000 kcal");
  // Rounded half up, like every other number the card rounds.
  assert.equal(shown(".5"), "1 kcal");
  assert.equal(shown("+5"), "5 kcal");
  assert.equal(shown("-5"), "-5 kcal");
  assert.equal(shown(" 7 "), "7 kcal");
  assert.equal(shown("1e999"), "–");
  assert.equal(shown("1,5"), "–");
  assert.equal(shown(""), "–");
});

test("a negative that rounds to zero shows no minus sign, in either language", () => {
  const value = q(open(withTotals({ energy: -0.2 }), sv).card, ".main-value").textContent;
  assert.equal(value, "0 kcal");
  assert.ok(!/[-−]/.test(value));
  assert.equal(q(open(withTotals({ energy: -0.2 })).card, ".main-value").textContent, "0 kcal");
});

// T18 --------------------------------------------------------------------------

test("remaining is worked out from the goal when the feed has none", () => {
  const over = open(withTotals({ energy: 2300 }, { remaining: {} })).card;
  assert.equal(kcalLine(over).lastElementChild.textContent, "300 over");
  const under = open(withTotals({ energy: 1500 }, { remaining: {} })).card;
  assert.equal(kcalLine(under).lastElementChild.textContent, "500 remaining");
});

test("a remaining value that is negative reads over, rounded, without the sign", () => {
  const a = open(withTotals({ energy: 1 }, { remaining: { energy: -2.5 } })).card;
  assert.equal(kcalLine(a).lastElementChild.textContent, "3 over");
  const b = open(withTotals({ energy: 1 }, { remaining: { energy: -100 } })).card;
  assert.equal(q(b, ".remaining-value").textContent, "100");
});

test("without totals, goals or remaining there are dashes and the remaining label", () => {
  const card = open(dayMessage({ totals: undefined, goals: undefined, remaining: undefined })).card;
  assert.equal(q(card, ".main-value").textContent, "–");
  assert.equal(q(card, ".remaining-value").textContent, "–");
  assert.equal(kcalLine(card).lastElementChild.textContent, "– remaining");
});

// T19 --------------------------------------------------------------------------

const calorieBar = (energy, goal) => {
  const card = open(withTotals({ energy }, { goals: { energy: goal, carbohydrates: 250, fat: 70, protein: 100 } })).card;
  return { track: q(card, ".calories-card .track"), card };
};
const width = (node) => parseFloat(node.style.width);

test("a goal of zero gives an empty bar that is hidden from assistive technology", () => {
  const { track } = calorieBar(500, 0);
  assert.equal(width(track.querySelector(".fill")), 0);
  assert.equal(track.querySelector(".overflow-fill"), null);
  assert.equal(track.getAttribute("aria-hidden"), "true");
  assert.equal(track.hasAttribute("role"), false);
});

test("bars clamp below zero and fill to the goal exactly", () => {
  assert.equal(width(calorieBar(-50, 2000).track.querySelector(".fill")), 0);
  const full = calorieBar(2000, 2000).track;
  assert.equal(width(full.querySelector(".fill")), 100);
  assert.equal(full.querySelector(".overflow-fill"), null);
  assert.equal(full.classList.contains("over-goal"), false);
  assert.equal(width(calorieBar(1000, 2000).track.querySelector(".fill")), 50);
});

test("past the goal the bar splits into the part up to the goal and the part over it", () => {
  const { track } = calorieBar(3000, 2000);
  assert.ok(track.classList.contains("over-goal"));
  assert.ok(Math.abs(width(track.querySelector(".fill")) - 200 / 3) < 0.001);
  assert.ok(Math.abs(width(track.querySelector(".overflow-fill")) - 100 / 3) < 0.001);
});

test("a bar says its value and goal with the unit", () => {
  const { track, card } = calorieBar(1500, 2000);
  assert.equal(track.getAttribute("aria-valuetext"), "1,500 / 2,000 kcal");
  const macro = open(withTotals({ carbohydrates: 100 })).card;
  assert.equal(q(macro, '[data-key="carbs"] .track').getAttribute("aria-valuetext"), "100 / 250 g");
  assert.ok(card);
});

// T20 --------------------------------------------------------------------------

test("a meal header rounds the sum, not each food", () => {
  const card = open(
    dayMessage({
      meals: mealsOf(food("Lunch", { id: "a", nutrients: { energy: 0.4 } }), food("Lunch", { id: "b", nutrients: { energy: 0.4 } })),
    }),
  ).card;
  assert.equal(q(card, ".meal-toggle .summary-right").firstChild.textContent.trim(), "1 kcal");
});

test("a food without calories shows exactly a dash", () => {
  const card = openMeals([food("Lunch", { id: "a", nutrients: { energy: null } })]);
  assert.equal(q(card, ".food-kcal").textContent, "–");
});

// T21 --------------------------------------------------------------------------

test("the built-in meals come out in their usual order, whatever order they came in", () => {
  const names = ["Dinner", "Supplements", "Breakfast", "Evening snacks", "Lunch", "Snacks"];
  const card = open(dayMessage({ meals: mealsOf(...names.map((name) => food(name, { id: name }))) })).card;
  assert.deepEqual(mealLabels(card), ["Breakfast", "Lunch", "Snacks", "Dinner", "Evening snacks", "Supplements"]);
});

test("unknown meals follow in the order first seen, and blank ones are Other", () => {
  const names = ["", "Zebra", "brunch", "BRUNCH ", "Mid"];
  const card = open(dayMessage({ meals: mealsOf(...names.map((name, i) => food(name, { id: `f${i}` }))) })).card;
  assert.deepEqual(mealLabels(card), ["Other", "Zebra", "brunch", "Mid"]);
});

test("each alias joins the group of its meal", () => {
  const aliases = [
    ["Frukost", "Breakfast"],
    ["Mellanmål", "Snacks"],
    ["Kvällssnack", "Evening snacks"],
    ["Supplement", "Supplements"],
    ["Middag", "Dinner"],
    ["Övrigt", "Other"],
    ["evening   snacks", "Evening snacks"],
  ];
  for (const [alias, label] of aliases) {
    const second = label === "Other" ? "" : label;
    const card = open(dayMessage({ meals: mealsOf(food(alias, { id: "a" }), food(second, { id: "b" })) })).card;
    assert.deepEqual(mealLabels(card), [label], alias);
  }
});

// T22 --------------------------------------------------------------------------

const lift = (extra = {}) => ({ id: "s1", name: "Example press", type: "strength", sets: 3, reps_per_set: 10, ...extra });

test("a weight is shown in pounds when Home Assistant uses them", () => {
  for (const mass of ["lb", "LB"]) {
    const card = openWorkouts([lift({ weight_kg: 100 })], { mass });
    assert.equal(summaryOf(card)[0], "3 × 10 · 220.5 lb", mass);
    assert.equal(detailRow(card, "Weight/set"), "220.5 lb");
  }
});

test("any other mass unit shows kilograms", () => {
  for (const mass of ["g", "oz", "", "kg"]) {
    assert.equal(summaryOf(openWorkouts([lift({ weight_kg: 100 })], { mass }))[0], "3 × 10 · 100 kg", mass);
  }
  assert.equal(summaryOf(openWorkouts([lift({ weight_kg: 72.5 })]))[0], "3 × 10 · 72.5 kg");
});

test("a lift without weight shows only sets and reps, and no weight row", () => {
  const card = openWorkouts([lift()]);
  assert.equal(summaryOf(card)[0], "3 × 10");
  assert.equal(detailRow(card, "Weight/set"), null);
});

// T23 --------------------------------------------------------------------------

test("a start time that cannot exist is left out", () => {
  const card = openWorkouts([run("w1", { start_time: "2026-01-01T25:61:00Z" })]);
  assert.equal(detailRow(card, "Start"), null);
});

test("midnight is 00:30 on a 24-hour clock, not 24:30", () => {
  const card = openWorkouts([run("w1", { start_time: "2026-01-01T00:30:00" })], { timeFormat: "24" });
  assert.equal(detailRow(card, "Start"), "00:30");
});

// T24 --------------------------------------------------------------------------

const source = (extra = {}) => ({ ok: true, stale: false, error: null, updated: "2026-01-01T12:00:00+00:00", ...extra });
const withSources = (sources) => dayMessage({ sources: { diary: source(), goals: source(), water: source(), ...sources } });
const notice = (card) => q(card, '[role="status"]');

test("only a stale of exactly true makes a notice", () => {
  for (const stale of ["false", 1, "true", null]) {
    assert.equal(notice(open(withSources({ diary: source({ stale }) })).card), null, String(stale));
  }
});

test("a stale source without a usable time does not hide the time of another", () => {
  for (const updated of ["not a time", null]) {
    const card = open(
      withSources({
        diary: source({ stale: true, updated }),
        goals: source({ stale: true, updated: "2026-01-01T09:00:00+00:00" }),
      }),
      { timeZone: "UTC" },
    ).card;
    assert.equal(notice(card).textContent, "Showing the diary and goals from 09:00 AM.", String(updated));
  }
});

// T25 --------------------------------------------------------------------------

test("workouts without a name are named after their kind, and Strength counts in any case", () => {
  const card = open(
    dayMessage({
      exercise: exercise(
        { id: "a", type: "strength" },
        { id: "b", type: "Strength" },
        { id: "c", type: "cardio" },
        { id: "d" },
      ),
    }),
  ).card;
  assert.deepEqual(workoutNames(card), ["Strength training", "Strength training", "Exercise", "Exercise"]);
});

test("a lift with only sets has the Details summary", () => {
  const card = open(dayMessage({ exercise: exercise({ id: "a", name: "Example", type: "strength", sets: 3 }) })).card;
  assert.deepEqual(summaryOf(card), ["Details"]);
});

test("a workout with no time and no calories has the Details summary and no Duration row", () => {
  const entry = { id: "a", name: "Example", type: "cardio", duration_minutes: 0, calories: null };
  const card = openWorkouts([entry], undefined, {
    exercise: { entries: [entry], calorie_adjustments: [], calories: null, duration_minutes: 0 },
  });
  assert.deepEqual(summaryOf(card), ["Details"]);
  assert.equal(detailRow(card, "Duration"), null);
  assert.equal(q(card, ".training-summary").textContent, "1 workout");
});

test("METS is left out at zero and shown with two decimals", () => {
  assert.equal(detailRow(openWorkouts([run("a", { mets: 0 })]), "METS"), null);
  assert.equal(detailRow(openWorkouts([run("a", { mets: 8.333 })]), "METS"), "8.33");
});

// T26 --------------------------------------------------------------------------

const metaOf = (item, options) => {
  const node = q(openMeals([food("Lunch", item)], options), ".food-meta");
  return node ? node.textContent : null;
};

test("a food with nothing in it is Unknown food", () => {
  assert.equal(q(openMeals([{}]), ".food-name").textContent, "Unknown food");
  assert.equal(q(openMeals([{}], sv), ".food-name").textContent, "Okänd mat");
});

test("the portion is servings times size, rounded to one decimal, with the unit", () => {
  assert.equal(metaOf({ servings: 2, serving_size: { value: 1.5, unit: "Gram" } }), "3 g");
  assert.equal(metaOf({ servings: 1, serving_size: { value: 1.26, unit: "g" } }), "1.3 g");
  assert.equal(metaOf({ serving_size: { value: 1, unit: "g" } }), null);
  assert.equal(metaOf({ servings: 1, serving_size: { value: 1, unit: "piece" } }), "1 pc");
  assert.equal(metaOf({ servings: 1, serving_size: { value: 1, unit: "piece" } }, sv), "1 st");
  assert.equal(metaOf({ servings: 1, serving_size: { value: 250, unit: "milliliter" } }), "250 mL");
  assert.equal(metaOf({ servings: 1, serving_size: { value: 2 } }), "2");
});

test("the brand is shown alone or before the portion", () => {
  assert.equal(metaOf({ brand: "Example Brand" }), "Example Brand");
  assert.equal(
    metaOf({ brand: "Example Brand", servings: 2, serving_size: { value: 1.5, unit: "g" } }),
    "Example Brand · 3 g",
  );
});

test("cholesterol is rounded to whole milligrams", () => {
  const { card } = open(withTotals({ cholesterol: 12.5 }));
  click(card, ".nutrition-details-toggle");
  assert.equal(q(card, '[data-key="cholesterol"] b').textContent, "13 mg");
});

// T27 --------------------------------------------------------------------------

test("a macro without a total shows a dash for its value", () => {
  const totals = { energy: 0, carbohydrates: 0, protein: 0 };
  const card = open(dayMessage({ totals })).card;
  assert.equal(q(card, '[data-key="fat"] .macro-value').textContent, "– / 70");
});

test("fiber and sugar show a goal only when there is one, and sugar has one decimal", () => {
  const card = open(withTotals({ fiber: 5, sugar: 12.34 })).card;
  assert.equal(q(card, '[data-key="fiber"] .small-value').textContent, "5 g");
  assert.equal(q(card, '[data-key="sugar"] .small-value').textContent, "12.3 g");
  const goal = open(withTotals({ fiber: 5 }, { goals: { energy: 2000, fiber: 30 } })).card;
  assert.equal(q(goal, '[data-key="fiber"] .small-value').textContent, "5 g / 30 g");
});
