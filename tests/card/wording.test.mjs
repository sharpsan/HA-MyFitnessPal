// The card's wording and states: counts, remaining or over, meals, water,
// start times and the notice about old or missing data. All data is invented.
import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { click, dayMessage, fakeConnection, fakeHass, mount, q, qa, text, unmount } from "./rig.mjs";

const cards = [];

function open(message, { config = { language: "en" }, ...hassOptions } = {}) {
  const connection = fakeConnection();
  const card = mount(config, fakeHass({ connection, ...hassOptions }));
  cards.push(card);
  if (message) connection.push(message);
  return { card, connection };
}

const render = (message, options) => text(open(message, options).card);
const sv = { config: { language: "sv" } };

afterEach(() => {
  while (cards.length) unmount(cards.pop());
});

const mealOf = (name, ...nutrients) => ({
  name: typeof name === "string" ? name : "x",
  calories: null,
  entries: nutrients.map((nutrient, index) => ({
    id: `m${index}`,
    meal: name,
    food: `Example ${index}`,
    nutrients: nutrient,
  })),
});
const exercise = (...entries) => ({ entries, calorie_adjustments: [], calories: 0, duration_minutes: 0 });
const run = (id, extra = {}) => ({ id, name: `Example ${id}`, type: "cardio", calories: 10, ...extra });
const labels = (card) => qa(card, ".expand-head > span:first-child").map((node) => node.textContent);

// 1. Singular and plural ------------------------------------------------------

test("workouts are counted in the singular and the plural", () => {
  assert.match(render(dayMessage({ exercise: exercise(run("a")) })), /1 workout ·/);
  assert.doesNotMatch(render(dayMessage({ exercise: exercise(run("a")) })), /1 workouts/);
  assert.match(render(dayMessage({ exercise: exercise(run("a"), run("b")) })), /2 workouts ·/);
  assert.match(render(dayMessage({ exercise: exercise() })), /0 workouts/);
});

test("workouts are counted in Swedish with 'pass' in both forms", () => {
  assert.match(render(dayMessage({ exercise: exercise(run("a")) }), sv), /1 pass ·/);
  assert.match(render(dayMessage({ exercise: exercise(run("a"), run("b")) }), sv), /2 pass ·/);
  assert.doesNotMatch(render(dayMessage({ exercise: exercise(run("a")) }), sv), /workout/);
});

test("nutrition detail values are counted in the singular and the plural", () => {
  assert.match(render(dayMessage({ totals: { saturated_fat: 3 } })), /1 value\b/);
  assert.match(render(dayMessage({ totals: { saturated_fat: 3, sodium: 5 } })), /2 values/);
  assert.match(render(dayMessage({ totals: { saturated_fat: 3 } }), sv), /1 värde\b/);
  assert.match(render(dayMessage({ totals: { saturated_fat: 3, sodium: 5 } }), sv), /2 värden/);
});

test("the Swedish table has no English leftovers in what the card shows", () => {
  const entries = [{ ...run("s"), type: "strength", sets: 3, reps_per_set: 5, total_reps: 15, weight_kg: 10 }];
  const message = dayMessage({
    totals: { saturated_fat: 3 },
    meals: [mealOf("Evening Snacks", { energy: 100 })],
    exercise: exercise(...entries),
  });
  const { card } = open(message, sv);
  click(card, "[data-meal-key]");
  click(card, "[data-workout-key]");
  const out = text(card);
  assert.match(out, /Kvällssnacks/);
  assert.doesNotMatch(out, /Evening|workout/i);
  assert.match(out, /Reps\/set/);
  assert.match(out, /Totalt reps/);
});

// 2. Remaining and over -------------------------------------------------------

test("a difference that rounds to 0 reads remaining, never over", () => {
  for (const left of [-0.3, 0.3, 0, -0.49]) {
    const out = render(dayMessage({ totals: { energy: 2000 }, remaining: { energy: left } }));
    assert.match(out, /\b0 remaining/, String(left));
    assert.doesNotMatch(out, /over/, String(left));
  }
  assert.match(render(dayMessage({ remaining: { energy: -0.3 } }), sv), /\b0 kvar/);
});

test("a difference that rounds to 1 or more below the goal reads over", () => {
  assert.match(render(dayMessage({ remaining: { energy: -0.6 } })), /\b1 over/);
  assert.match(render(dayMessage({ remaining: { energy: -1 } })), /\b1 over/);
  assert.match(render(dayMessage({ remaining: { energy: -250 } })), /\b250 over/);
  assert.match(render(dayMessage({ remaining: { energy: -250 } }), sv), /\b250 över/);
});

// 3. Meals without calories ---------------------------------------------------

test("a meal header sums its foods, shows a dash when none has calories and 0 for a real 0", () => {
  const { card } = open(
    dayMessage({
      meals: [
        mealOf("Breakfast", { energy: 100 }, { energy: 50 }, {}),
        mealOf("Lunch", {}, { energy: null }),
        mealOf("Dinner", { energy: 0 }),
      ],
    }),
  );
  const heads = qa(card, ".meal-toggle").map((node) => node.textContent.replace(/\s+/g, " ").trim());
  assert.match(heads[0], /^Breakfast 150 kcal/);
  assert.match(heads[1], /^Lunch –/);
  assert.doesNotMatch(heads[1], /kcal/);
  assert.match(heads[2], /^Dinner 0 kcal/);
});

// 4. Meal names ---------------------------------------------------------------

test("blank, missing and non-text meal names share one Other group and nothing throws", () => {
  const names = ["", "   ", undefined, null, 5, { a: 1 }, ["x"], "Other"];
  const meals = [mealOf("Lunch", { energy: 1 })];
  for (const name of names) meals.push(mealOf(name, { energy: 10 }));
  const { card } = open(dayMessage({ meals }));
  assert.deepEqual(labels(card), ["Lunch", "Other"]);
  click(card, '[data-key="meal:other"] button');
  assert.equal(qa(card, ".food-item").length, names.length);
  assert.match(text(card), /Other 80 kcal/);
});

test("the Other label is Swedish in Swedish", () => {
  const { card } = open(dayMessage({ meals: [mealOf(null, { energy: 1 })] }), sv);
  assert.deepEqual(labels(card), ["Övrigt"]);
});

test("known meals keep their labels and order, others follow in the order first seen", () => {
  const meals = [
    mealOf("Zeta brunch", { energy: 1 }),
    mealOf("dinner", { energy: 1 }),
    mealOf("Alpha <b>", { energy: 1 }),
    mealOf("Breakfast", { energy: 1 }),
    mealOf("Zeta brunch", { energy: 1 }),
    mealOf("Kvällssnacks", { energy: 1 }),
  ];
  const { card } = open(dayMessage({ meals }));
  assert.deepEqual(labels(card), ["Breakfast", "Dinner", "Evening snacks", "Zeta brunch", "Alpha <b>"]);
  assert.equal(qa(card, ".expand-head b").length, 0);
  const swedish = open(dayMessage({ meals }), sv).card;
  assert.deepEqual(labels(swedish), ["Frukost", "Middag", "Kvällssnacks", "Zeta brunch", "Alpha <b>"]);
});

test("meal names with separators at either end join their meal", () => {
  const meals = [
    mealOf("Dinner", { energy: 1 }),
    mealOf("Dinner-", { energy: 2 }),
    mealOf("_Dinner", { energy: 4 }),
    mealOf("-evening_snacks_", { energy: 8 }),
  ];
  const { card } = open(dayMessage({ meals }));
  assert.deepEqual(labels(card), ["Dinner", "Evening snacks"]);
  assert.match(text(card), /Dinner 7 kcal/);
});

// 5. Water unit ---------------------------------------------------------------

test("water is shown in mL by default and with metric units", () => {
  assert.match(render(dayMessage({ water_ml: 1500 })), /Water 1,500 mL/);
  assert.match(render(dayMessage({ water_ml: 1500 }), { volume: "L" }), /Water 1,500 mL/);
  assert.match(render(dayMessage({ water_ml: 1500 }), { volume: "L", ...sv }), /Vatten 1\s?500 mL/);
});

test("water is shown in US fluid ounces on US volume units, without decimals", () => {
  assert.match(render(dayMessage({ water_ml: 1500 }), { volume: "gal" }), /Water 51 fl oz/);
  assert.match(render(dayMessage({ water_ml: 1500 }), { volume: "GAL" }), /Water 51 fl oz/);
  assert.match(render(dayMessage({ water_ml: 29.5735 }), { volume: "gal" }), /Water 1 fl oz/);
  assert.match(render(dayMessage({ water_ml: 0 }), { volume: "gal" }), /Water 0 fl oz/);
  assert.match(render(dayMessage({ water_ml: 1500 }), { volume: "gal", ...sv }), /Vatten 51 fl oz/);
});

test("water that is missing is a dash in either unit", () => {
  assert.match(render(dayMessage({ water_ml: null })), /Water –/);
  assert.match(render(dayMessage({ water_ml: null }), { volume: "gal" }), /Water –/);
});

test("a change of the volume unit re-renders", () => {
  const { card, connection } = open(dayMessage({ water_ml: 1500 }), { volume: "L" });
  assert.match(text(card), /1,500 mL/);
  card.hass = fakeHass({ connection, volume: "gal" });
  assert.match(text(card), /51 fl oz/);
  card.hass = fakeHass({ connection, volume: "L" });
  assert.match(text(card), /1,500 mL/);
});

// 6. Workout start time -------------------------------------------------------

function startRow(start, options = {}) {
  const { card } = open(dayMessage({ exercise: exercise(run("a", { start_time: start })) }), options);
  click(card, "[data-workout-key]");
  const row = qa(card, ".detail-row").find((node) => node.firstChild.textContent === "Start");
  return row ? row.querySelector("b").textContent : null;
}

test("a start time with an offset or Z is shown in Home Assistant's time zone", () => {
  assert.equal(startRow("2026-01-01T12:15:00+00:00", { timeZone: "Asia/Tokyo" }), "09:15 PM");
  assert.equal(startRow("2026-01-01T12:15:00Z", { timeZone: "America/New_York" }), "07:15 AM");
  assert.equal(startRow("2026-01-01T12:15:00+02:00", { timeZone: "UTC" }), "10:15 AM");
  assert.equal(startRow("2026-01-01T12:15:00Z", { timeZone: "Asia/Tokyo", config: { language: "sv" } }), "21:15");
});

test("a start time with no offset is a wall-clock time and is not shifted", () => {
  assert.equal(startRow("2026-01-01T07:30:00", { timeZone: "Asia/Tokyo" }), "07:30 AM");
  assert.equal(startRow("2026-01-01T07:30:00", { timeZone: "America/New_York" }), "07:30 AM");
  assert.equal(startRow("2026-01-01 19:05:00.250", { timeZone: "Asia/Tokyo" }), "07:05 PM");
  assert.equal(startRow("2026-01-01T19:05:00", {}), "07:05 PM");
  assert.equal(startRow("2026-01-01T19:05:00", { timeZone: "Asia/Tokyo", config: { language: "sv" } }), "19:05");
});

test("a missing or invalid time zone falls back without throwing", () => {
  for (const timeZone of [undefined, "", "Not/AZone", 5]) {
    assert.match(startRow("2026-01-01T12:15:00Z", { timeZone }), /^\d{2}:\d{2} [AP]M$/);
  }
});

test("a start time that is not a time is left out", () => {
  assert.equal(startRow("not a time", {}), null);
  assert.equal(startRow("2026-01-01T25:99:00", {}), null);
});

// The person's own choice of a 12 or 24 hour clock.
const sv24 = "21:15";
const swedishTwelve = /^09:15\s?\S+/;

test("the 12/24-hour setting decides how workout start times are shown", () => {
  const start = "2026-01-01T12:15:00Z";
  const tokyo = { timeZone: "Asia/Tokyo" };
  assert.equal(startRow(start, { ...tokyo, timeFormat: "12" }), "09:15 PM");
  assert.equal(startRow(start, { ...tokyo, timeFormat: "24" }), "21:15");
  assert.equal(startRow(start, { ...tokyo, timeFormat: "24", ...sv }), sv24);
  const twelve = startRow(start, { ...tokyo, timeFormat: "12", ...sv });
  assert.match(twelve, swedishTwelve);
  assert.notEqual(twelve, sv24);
  // Wall-clock times follow it too.
  assert.equal(startRow("2026-01-01T19:05:00", { timeFormat: "24" }), "19:05");
});

test("with the language's own default chosen, or none, the language decides", () => {
  const start = "2026-01-01T12:15:00Z";
  for (const timeFormat of ["language", "system", undefined, "", 5]) {
    const options = { timeZone: "Asia/Tokyo", timeFormat };
    assert.equal(startRow(start, options), "09:15 PM", String(timeFormat));
    assert.equal(startRow(start, { ...options, ...sv }), sv24, String(timeFormat));
  }
});

test("a change of the 12/24-hour setting re-renders", () => {
  const message = withSources({}, { waiting_until: "2099-01-01T12:15:00+00:00" });
  const { card, connection } = open(message, { timeZone: "UTC", timeFormat: "12" });
  assert.equal(notice(card).textContent, "Not asking MyFitnessPal until 12:15 PM.");
  card.hass = fakeHass({ connection, timeZone: "UTC", timeFormat: "24" });
  assert.equal(notice(card).textContent, "Not asking MyFitnessPal until 12:15.");
  card.hass = fakeHass({ connection, timeZone: "UTC", timeFormat: "12" });
  assert.equal(notice(card).textContent, "Not asking MyFitnessPal until 12:15 PM.");
});

test("the notice's times follow the setting in both languages", () => {
  const message = withSources(
    { diary: source({ ok: false, stale: true, updated: "2026-01-01T15:45:00+00:00" }) },
    { waiting_until: "2099-01-01T13:00:00+00:00" },
  );
  const options = { timeZone: "UTC", timeFormat: "24" };
  assert.equal(
    notice(open(message, options).card).textContent,
    "Not asking MyFitnessPal until 13:00. Showing the diary from 15:45.",
  );
  assert.equal(
    notice(open(message, { ...options, ...sv }).card).textContent,
    "Frågar inte MyFitnessPal förrän 13:00. Visar dagboken från 15:45.",
  );
  const twelve = notice(open(message, { ...options, timeFormat: "12", ...sv }).card).textContent;
  assert.match(twelve, /förrän 01:00\s?\S+\. Visar dagboken från 03:45\s?\S+\./);
  assert.equal(
    notice(open(message, { ...options, timeFormat: "12" }).card).textContent,
    "Not asking MyFitnessPal until 01:00 PM. Showing the diary from 03:45 PM.",
  );
});

test("_time gives nothing where there is no time of day, and invents none", () => {
  const card = open(null).card;
  for (const value of ["2026-01-01", "12:15", "12:15:00", 1767269700000, 12, null, undefined, "", {}]) {
    assert.equal(card._time(value), null, String(value));
  }
  assert.notEqual(card._time("2026-01-01T12:15:00"), null);
});

test("a number never reads -0", () => {
  const card = open(null).card;
  assert.equal(card._formatNumber(-0), "0");
  assert.equal(card._formatNumber(-0.4), "0");
  assert.equal(card._formatNumber(-0.04, 1), "0");
  assert.equal(card._formatNumber(-0.4, 0), "0");
  assert.equal(card._formatNumber(-3, 0), "-3");
  assert.equal(card._formatNumber(-0.06, 1), "-0.1");
  assert.equal(card._formatNumber(0.04, 1), "0");
});

// 7. Notices ------------------------------------------------------------------

const source = (extra = {}) => ({ ok: true, stale: false, error: null, updated: "2026-01-01T12:00:00+00:00", ...extra });
const withSources = (sources, extra = {}) =>
  dayMessage({ sources: { diary: source(), goals: source(), water: source(), ...sources }, ...extra });
const notice = (card) => q(card, '[role="status"]');

test("there is no notice when every source is fine", () => {
  const { card } = open(dayMessage());
  assert.equal(notice(card), null);
  assert.equal(q(card, '[data-key="notice"]'), null);
});

test("a notice is one themed status line above the first section, keyed", () => {
  const { card } = open(withSources({ goals: source({ ok: false, error: "boom" }) }), {});
  const line = notice(card);
  assert.equal(line.getAttribute("data-key"), "notice");
  assert.equal(line.parentElement, q(card, ".stack"));
  assert.equal(line, q(card, ".stack").firstElementChild);
  assert.match(card.shadowRoot.querySelector("style").textContent, /\.notice\s*\{[^}]*var\(--secondary-text-color\)/);
});

test("waiting names the time in Home Assistant's time zone", () => {
  // A time still to come: a wait that has ended is not announced.
  const message = withSources({}, { waiting_until: "2099-01-01T12:15:00+00:00" });
  assert.equal(notice(open(message, { timeZone: "Asia/Tokyo" }).card).textContent, "Not asking MyFitnessPal until 09:15 PM.");
  assert.equal(
    notice(open(message, { timeZone: "Asia/Tokyo", config: { language: "sv" } }).card).textContent,
    "Frågar inte MyFitnessPal förrän 21:15.",
  );
});

test("a wait that has already ended is not announced", () => {
  for (const waitingUntil of ["2020-01-01T12:15:00+00:00", "2020-01-01T12:15:00", "not a time"]) {
    const message = withSources({}, { waiting_until: waitingUntil });
    assert.equal(notice(open(message, { timeZone: "UTC" }).card), null, waitingUntil);
  }
  const stale = withSources(
    { diary: source({ ok: false, stale: true, updated: "2026-01-01T12:15:00+00:00" }) },
    { waiting_until: "2020-01-01T12:15:00+00:00" },
  );
  assert.equal(notice(open(stale, { timeZone: "UTC" }).card).textContent, "Showing the diary from 12:15 PM.");
});

test("stale kinds are named in a list with the oldest time", () => {
  const message = withSources({
    diary: source({ stale: true, ok: false, updated: "2026-01-01T12:15:00+00:00" }),
    water: source({ stale: true, ok: false, updated: "2026-01-01T11:45:00+00:00" }),
  });
  const options = { timeZone: "UTC" };
  assert.equal(notice(open(message, options).card).textContent, "Showing the diary and water from 11:45 AM.");
  assert.equal(
    notice(open(message, { ...options, ...sv }).card).textContent,
    "Visar dagboken och vattnet från 11:45.",
  );
  const all = withSources({
    diary: source({ stale: true }),
    goals: source({ stale: true }),
    water: source({ stale: true }),
  });
  assert.equal(notice(open(all, options).card).textContent, "Showing the diary, goals and water from 12:00 PM.");
});

test("stale without a usable time says earlier values", () => {
  const message = withSources({ goals: source({ stale: true, updated: null }), water: source({ stale: true, updated: "x" }) });
  assert.equal(notice(open(message).card).textContent, "Showing earlier values for the goals and water.");
  assert.equal(
    notice(open(message, sv).card).textContent,
    "Visar tidigare värden för målen och vattnet.",
  );
});

test("sources with no value at all are named, and the error code is never shown", () => {
  const message = withSources({
    goals: source({ ok: false, error: "secret_code_123", updated: null }),
    water: source({ ok: false, error: "other_code", updated: null }),
  });
  const { card } = open(message);
  assert.equal(notice(card).textContent, "No goals and water from MyFitnessPal right now.");
  assert.doesNotMatch(card.shadowRoot.innerHTML, /secret_code|other_code/);
  assert.equal(
    notice(open(withSources({ goals: source({ ok: false }) })).card).textContent,
    "No goals from MyFitnessPal right now.",
  );
  assert.equal(
    notice(open(withSources({ goals: source({ ok: false }) }), sv).card).textContent,
    "Inga uppgifter om mål från MyFitnessPal just nu.",
  );
});

test("the parts are combined in a fixed order: waiting, stale, missing", () => {
  const message = withSources(
    {
      diary: source({ ok: false, stale: true, updated: "2026-01-01T12:15:00+00:00" }),
      goals: source({ ok: false }),
    },
    { waiting_until: "2099-01-01T13:00:00+00:00" },
  );
  const { card } = open(message, { timeZone: "UTC" });
  assert.equal(
    notice(card).textContent,
    "Not asking MyFitnessPal until 01:00 PM. Showing the diary from 12:15 PM. No goals from MyFitnessPal right now.",
  );
  assert.equal(qa(card, '[role="status"]').length, 1);
});

test("missing goals and water still show dashes, and the notice goes when things recover", () => {
  const broken = withSources({ goals: source({ ok: false }), water: source({ ok: false }) }, { goals: {}, water_ml: null });
  const { card, connection } = open(broken);
  const line = notice(card);
  assert.match(text(card), /Calories 0 kcal \/ – /);
  assert.match(text(card), /Water –/);
  connection.push(dayMessage());
  assert.equal(notice(card), null);
  assert.equal(line.isConnected, false);
});

test("a notice is updated in place and is not shown on the whole-card states", () => {
  const { card, connection } = open(withSources({ goals: source({ ok: false }) }));
  const line = notice(card);
  connection.push(withSources({ water: source({ ok: false }) }));
  assert.equal(notice(card), line);
  assert.equal(line.textContent, "No water from MyFitnessPal right now.");
  connection.push(dayMessage({ date: null, ok: false, sources: { goals: source({ ok: false }) } }));
  assert.equal(notice(card), null);
  assert.match(text(card), /No data from MyFitnessPal right now\./);
});

test("a message without sources has no notice and nothing throws", () => {
  for (const sources of [undefined, null, {}, { diary: null }, "x"]) {
    const { card } = open(dayMessage({ sources }));
    assert.equal(notice(card), null);
  }
});
