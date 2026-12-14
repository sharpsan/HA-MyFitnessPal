// The card's data feed: subscription lifecycle, states and mapping.
// All data is invented.
import assert from "node:assert/strict";
import { afterEach, test, mock } from "node:test";
import { CardClass, dayMessage, fakeConnection, fakeHass, mount, q, qa, settle, text, unmount } from "./rig.mjs";

const SUBSCRIBE = "myfitnesspal/subscribe";
const cards = [];

function open(config, hass) {
  const card = mount(config, hass);
  cards.push(card);
  return card;
}

afterEach(() => {
  mock.timers.reset();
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

test("an empty config mounts and subscribes once, with no entry_id", async () => {
  const connection = fakeConnection();
  const card = open({}, fakeHass({ connection }));
  await settle();
  assert.deepEqual(connection.messages, [{ type: SUBSCRIBE }]);
  assert.equal("entry_id" in connection.messages[0], false);
  assert.equal(connection.subscriptions, 1);
  assert.ok(card.isConnected);
});

test("entry_id is passed on", async () => {
  const connection = fakeConnection();
  open({ entry_id: "abc123" }, fakeHass({ connection }));
  await settle();
  assert.deepEqual(connection.messages, [{ type: SUBSCRIBE, entry_id: "abc123" }]);
});

test("an old configuration with entity IDs works and passes neither", async () => {
  const connection = fakeConnection();
  const card = open(
    { nutrition_entity: "sensor.example_a", exercise_entity: "sensor.example_b", language: "en" },
    fakeHass({ connection }),
  );
  await settle();
  assert.deepEqual(connection.messages, [{ type: SUBSCRIBE }]);
  connection.push(dayMessage());
  assert.match(text(card), /Calories/);
  assert.doesNotMatch(text(card), /sensor\.example/);
});

test("setConfig rejects a config that is not an object", () => {
  const card = document.createElement("ha-myfitnesspal-card");
  assert.throws(() => card.setConfig(null));
  assert.throws(() => card.setConfig("sensor.example"));
  assert.throws(() => card.setConfig(undefined));
  assert.doesNotThrow(() => card.setConfig({}));
});

test("getStubConfig is an empty object", () => {
  assert.deepEqual(CardClass.getStubConfig(), {});
});

test("nothing is read from hass.states", () => {
  const connection = fakeConnection();
  const hass = fakeHass({ connection });
  assert.equal("states" in hass, false);
  const card = open({}, hass);
  connection.push(dayMessage({ meals: [meal("Breakfast", "Example oats")] }));
  assert.match(text(card), /Breakfast/);
});

test("before the first message the card says it is loading", () => {
  const connection = fakeConnection();
  const card = open({ language: "en" }, fakeHass({ connection }));
  assert.equal(qa(card, "ha-card").length, 1);
  assert.match(text(card), /Loading…/);
});

test("the loading text follows the language", () => {
  const card = open({}, fakeHass({ connection: fakeConnection(), language: "sv" }));
  assert.match(text(card), /Laddar…/);
});

const errors = [
  ["unknown_command", /MyFitnessPal is not set up in Home Assistant\./],
  ["not_found", /No MyFitnessPal account is loaded\./],
  ["ambiguous", /More than one MyFitnessPal account is set up\. Choose one with entry_id/],
  ["something_else", /Could not get data from the integration\./],
];
for (const [code, expected] of errors) {
  test(`a rejected subscription (${code}) shows its own text in one card`, async () => {
    const connection = fakeConnection({ reject: { code, message: "<b>raw server text</b>" } });
    const card = open({ language: "en" }, fakeHass({ connection }));
    await settle();
    assert.equal(qa(card, "ha-card").length, 1);
    assert.match(text(card), expected);
    assert.doesNotMatch(card.shadowRoot.innerHTML, /raw server text/);
  });
}

test("a rejected subscription is retried every 30 seconds until it works", async () => {
  mock.timers.enable({ apis: ["setTimeout"] });
  const connection = fakeConnection({ reject: { code: "not_found", message: "x" } });
  const card = open({ language: "en" }, fakeHass({ connection }));
  await settle();
  assert.equal(connection.attempts, 1);
  assert.match(text(card), /No MyFitnessPal account is loaded\./);

  mock.timers.tick(29999);
  await settle();
  assert.equal(connection.attempts, 1);
  mock.timers.tick(1);
  await settle();
  assert.equal(connection.attempts, 2);
  assert.match(text(card), /No MyFitnessPal account is loaded\./);

  connection.setReject(null);
  mock.timers.tick(30000);
  await settle();
  assert.equal(connection.attempts, 3);
  assert.equal(connection.subscriptions, 1);
  assert.doesNotMatch(text(card), /No MyFitnessPal account/);
  assert.match(text(card), /Loading…/);

  // No timer is left after success.
  mock.timers.tick(120000);
  await settle();
  assert.equal(connection.attempts, 3);
  connection.push(dayMessage());
  assert.match(text(card), /Calories/);
});

test("removing the card stops the retry timer", async () => {
  mock.timers.enable({ apis: ["setTimeout"] });
  const connection = fakeConnection({ reject: { code: "not_found", message: "x" } });
  const card = open({}, fakeHass({ connection }));
  await settle();
  card.remove();
  mock.timers.tick(120000);
  await settle();
  assert.equal(connection.attempts, 1);
  assert.equal(connection.subscriptions, 0);
});

test("setting hass again with the same connection neither resubscribes nor re-renders", async () => {
  const connection = fakeConnection();
  const card = open({ language: "en" }, fakeHass({ connection }));
  connection.push(dayMessage());
  await settle();
  const stack = q(card, ".stack");
  card.hass = fakeHass({ connection });
  card.hass = fakeHass({ connection });
  await settle();
  assert.equal(q(card, ".stack"), stack);
  assert.equal(connection.attempts, 1);
  assert.equal(connection.subscriptions, 1);
});

test("a changed language re-renders", async () => {
  const connection = fakeConnection();
  const card = open({}, fakeHass({ connection, language: "en" }));
  connection.push(dayMessage());
  assert.match(text(card), /Calories/);
  card.hass = fakeHass({ connection, language: "sv" });
  assert.match(text(card), /Kalorier/);
  assert.equal(connection.attempts, 1);
});

test("a changed mass unit re-renders", async () => {
  const connection = fakeConnection();
  const card = open({ language: "en" }, fakeHass({ connection }));
  connection.push(
    dayMessage({
      exercise: {
        entries: [{ id: "s", name: "Example press", type: "strength", sets: 3, reps_per_set: 5, weight_kg: 10 }],
        calorie_adjustments: [],
        calories: 0,
        duration_minutes: 0,
      },
    }),
  );
  assert.match(text(card), /10 kg/);
  card.hass = fakeHass({ connection, mass: "lb" });
  assert.match(text(card), /22 lb/);
});

test("removing the card unsubscribes and adding it again subscribes again", async () => {
  const connection = fakeConnection();
  const card = open({}, fakeHass({ connection }));
  await settle();
  assert.equal(connection.subscriptions, 1);
  card.remove();
  assert.equal(connection.subscriptions, 0);
  assert.equal(connection.unsubscribes, 1);
  document.body.appendChild(card);
  await settle();
  assert.equal(connection.subscriptions, 1);
  assert.equal(connection.attempts, 2);
});

test("removal before the subscribe promise resolves leaves no live subscription", async () => {
  const connection = fakeConnection({ defer: true });
  const card = open({}, fakeHass({ connection }));
  card.remove();
  connection.release();
  await settle();
  assert.equal(connection.subscriptions, 0);
  assert.equal(connection.unsubscribes, 1);
});

test("reconfiguring before the subscribe promise resolves leaves one live subscription", async () => {
  const connection = fakeConnection({ defer: true });
  const card = open({}, fakeHass({ connection }));
  card.setConfig({ entry_id: "second" });
  connection.release();
  await settle();
  assert.equal(connection.attempts, 2);
  assert.equal(connection.subscriptions, 1);
  assert.equal(connection.unsubscribes, 1);
  assert.deepEqual(connection.messages[1], { type: SUBSCRIBE, entry_id: "second" });
});

test("changing entry_id moves the subscription", async () => {
  const connection = fakeConnection();
  const card = open({ entry_id: "first" }, fakeHass({ connection }));
  await settle();
  card.setConfig({ entry_id: "first", language: "en" });
  await settle();
  assert.equal(connection.attempts, 1);
  card.setConfig({ entry_id: "second" });
  await settle();
  assert.equal(connection.attempts, 2);
  assert.equal(connection.subscriptions, 1);
  assert.equal(connection.unsubscribes, 1);
  assert.deepEqual(connection.messages[1], { type: SUBSCRIBE, entry_id: "second" });
  card.setConfig({});
  await settle();
  assert.equal(connection.attempts, 3);
  assert.equal("entry_id" in connection.messages[2], false);
  assert.equal(connection.subscriptions, 1);
});

test("a new connection object moves the subscription", async () => {
  const one = fakeConnection();
  const two = fakeConnection();
  const card = open({}, fakeHass({ connection: one }));
  await settle();
  card.hass = fakeHass({ connection: two });
  await settle();
  assert.equal(one.subscriptions, 0);
  assert.equal(two.subscriptions, 1);
  assert.equal(two.attempts, 1);
});

test("a hass without a connection does not subscribe, and one arriving later does", async () => {
  const card = open({}, fakeHass());
  const connection = fakeConnection();
  card.hass = fakeHass({ connection });
  await settle();
  assert.equal(connection.subscriptions, 1);
});

test("a pushed update changes what is shown", () => {
  const connection = fakeConnection();
  const card = open({ language: "en" }, fakeHass({ connection }));
  connection.push(dayMessage({ totals: { energy: 100 }, remaining: { energy: 1900 } }));
  assert.match(text(card), /100 kcal \/ 2,000 1,900 remaining/);
  connection.push(dayMessage({ totals: { energy: 600 }, remaining: { energy: 1400 } }));
  assert.match(text(card), /600 kcal \/ 2,000 1,400 remaining/);
});

test("an unloaded message shows the no-data state and a later message restores the day", () => {
  const connection = fakeConnection();
  const card = open({ language: "en" }, fakeHass({ connection }));
  connection.push(dayMessage({ meals: [meal("Lunch", "Example soup")] }));
  assert.match(text(card), /Lunch/);
  connection.push(dayMessage({ date: null, ok: false, totals: {}, goals: {}, remaining: {}, has_diary: false, exercise: null }));
  assert.equal(qa(card, "ha-card").length, 1);
  assert.match(text(card), /No data from MyFitnessPal right now\./);
  connection.push(dayMessage({ meals: [meal("Lunch", "Example soup")] }));
  assert.match(text(card), /Lunch/);
  assert.doesNotMatch(text(card), /No data from/);
});

test("without a diary the section says so and has no show-all button", () => {
  const connection = fakeConnection();
  const card = open({ language: "en" }, fakeHass({ connection }));
  connection.push(dayMessage({ has_diary: false, meals: [] }));
  assert.match(text(card), /The diary is not available right now\./);
  assert.equal(q(card, '[data-action="toggle-all-meals"]'), null);
});

test("without exercise data the section says so, and show_training false hides it", () => {
  const connection = fakeConnection();
  const card = open({ language: "en" }, fakeHass({ connection }));
  connection.push(dayMessage({ exercise: null }));
  assert.match(text(card), /Exercise is not available right now\./);
  assert.doesNotMatch(text(card), /workouts/);
  card.setConfig({ language: "en", show_training: false });
  assert.doesNotMatch(text(card), /Exercise is not available/);
});

test("the training section needs no exercise entity", () => {
  const connection = fakeConnection();
  const card = open({ language: "en" }, fakeHass({ connection }));
  connection.push(
    dayMessage({
      exercise: {
        entries: [{ id: "e", name: "Example run", type: "cardio", calories: 120, duration_minutes: 20 }],
        calorie_adjustments: [],
        calories: 120,
        duration_minutes: 20,
      },
    }),
  );
  assert.match(text(card), /1 workout · 120 kcal · 20 min/);
  assert.match(text(card), /Example run/);
});

test("show all and hide all read the meals from the feed", () => {
  const connection = fakeConnection();
  const card = open({ language: "en" }, fakeHass({ connection }));
  connection.push(dayMessage({ meals: [meal("Breakfast", "Example oats"), meal("Dinner", "Example stew")] }));
  assert.doesNotMatch(text(card), /Example oats/);
  q(card, '[data-action="toggle-all-meals"]').click();
  assert.match(text(card), /Example oats/);
  assert.match(text(card), /Example stew/);
});

test("an error is cleared when a later subscription works", async () => {
  mock.timers.enable({ apis: ["setTimeout"] });
  const connection = fakeConnection({ reject: { code: "ambiguous", message: "x" } });
  const card = open({}, fakeHass({ connection }));
  await settle();
  connection.setReject(null);
  card.setConfig({ entry_id: "chosen" });
  await settle();
  connection.push(dayMessage());
  assert.doesNotMatch(text(card), /More than one/);
  assert.match(text(card), /Calories|Kalorier/);
  mock.timers.tick(120000);
  await settle();
  assert.equal(connection.attempts, 2);
});

test("a failed update is not shown as the current day", async () => {
  const connection = fakeConnection();
  const card = mount({}, fakeHass({ connection }));
  await settle();
  connection.push(dayMessage({ ok: false }));
  assert.match(text(card), /No data from MyFitnessPal right now/);
  assert.equal(q(card, "[data-meal-key]"), null);
  connection.push(dayMessage());
  assert.doesNotMatch(text(card), /No data from MyFitnessPal/);
  unmount(card);
});

test("a feed version the card does not know is refused, not guessed at", async () => {
  const connection = fakeConnection();
  const card = mount({}, fakeHass({ connection }));
  await settle();
  connection.push(dayMessage({ version: 2 }));
  assert.match(text(card), /older than the integration/);
  assert.equal(q(card, "[data-meal-key]"), null);
  unmount(card);
});

test("values that are not numbers are missing, not zero", async () => {
  const connection = fakeConnection();
  const card = mount({}, fakeHass({ connection }));
  await settle();
  connection.push(
    dayMessage({
      totals: { energy: " ", carbohydrates: false, fat: [], protein: "0x10" },
      water_ml: true,
    }),
  );
  const out = text(card);
  assert.doesNotMatch(out, /\b0 kcal \//);
  assert.doesNotMatch(out, /16 g|1 mL/);
  assert.match(out, /Water –/);
  unmount(card);
});

test("a workout without an id never shares its state with one whose id is its place", async () => {
  const connection = fakeConnection();
  const card = mount({}, fakeHass({ connection }));
  await settle();
  const workout = (extra) => ({ name: "Example", type: "cardio", duration_minutes: 10, calories: 50, ...extra });
  connection.push(
    dayMessage({
      exercise: {
        entries: [workout({ id: "1" }), workout({})],
        calorie_adjustments: [],
        calories: 100,
        duration_minutes: 20,
      },
    }),
  );
  const buttons = qa(card, ".workout-toggle");
  assert.equal(buttons.length, 2);
  assert.notEqual(buttons[0].dataset.workoutKey, buttons[1].dataset.workoutKey);
  buttons[0].click();
  assert.equal(qa(card, '.workout-toggle[aria-expanded="true"]').length, 1);
  const ids = qa(card, "[id]").map((node) => node.id);
  assert.equal(new Set(ids).size, ids.length);
  unmount(card);
});

test("an unsubscribe that fails later is not left unhandled", async () => {
  const connection = fakeConnection();
  const original = connection.subscribeMessage.bind(connection);
  connection.subscribeMessage = (callback, message) =>
    original(callback, message).then((unsubscribe) => () => {
      unsubscribe();
      return Promise.reject(new Error("closed"));
    });
  const card = mount({}, fakeHass({ connection }));
  await settle();
  unmount(card);
  await settle();
  assert.equal(connection.subscriptions, 0);
});
