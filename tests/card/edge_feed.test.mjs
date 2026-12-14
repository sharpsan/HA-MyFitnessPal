// More of the card's data feed: late messages and rejections, moves between
// subscriptions, when it subscribes at all, and what it leaves untouched.
// Loaded by feed.test.mjs. All data is invented.
import assert from "node:assert/strict";
import { afterEach, mock, test } from "node:test";
import { click, dayMessage, document, fakeConnection, fakeHass, mount, q, qa, settle, text, unmount, window } from "./rig.mjs";

const SUBSCRIBE = "myfitnesspal/subscribe";
const cards = [];

function open(config, hass) {
  const card = mount(config, hass);
  cards.push(card);
  return card;
}

afterEach(() => {
  mock.timers.reset();
  mock.restoreAll();
  while (cards.length) unmount(cards.pop());
});

const withEnergy = (energy) => dayMessage({ totals: { energy, carbohydrates: 0, fat: 0, protein: 0 } });
const exercise = (...entries) => ({ entries, calorie_adjustments: [], calories: 0, duration_minutes: 0 });

test("a late message from a replaced subscription is ignored", async () => {
  const connection = fakeConnection();
  const card = open({ language: "en", entry_id: "a" }, fakeHass({ connection }));
  await settle();
  card.setConfig({ language: "en", entry_id: "b" });
  await settle();
  assert.deepEqual(connection.messages.map((message) => message.entry_id), ["a", "b"]);

  connection.push(withEnergy(111));
  assert.match(text(card), /111 kcal/);
  connection.calls[0].callback(withEnergy(999));
  assert.match(text(card), /111 kcal/);
  assert.doesNotMatch(text(card), /999/);
});

test("a late rejection from a replaced subscription is ignored", async () => {
  mock.timers.enable({ apis: ["setTimeout"] });
  const connection = fakeConnection({ defer: true });
  const card = open({ language: "en", entry_id: "a" }, fakeHass({ connection }));
  card.setConfig({ language: "en", entry_id: "b" });
  assert.equal(connection.calls.length, 2);
  connection.calls[1].resolve();
  await settle();
  connection.calls[1].callback(withEnergy(111));
  assert.match(text(card), /111 kcal/);

  connection.calls[0].fail({ code: "unknown_command" });
  await settle();
  assert.match(text(card), /111 kcal/);
  assert.doesNotMatch(text(card), /not set up/);
  // It left no retry behind.
  mock.timers.tick(120000);
  await settle();
  assert.equal(connection.attempts, 2);
});

test("a move to another account clears the old day at once", async () => {
  const connection = fakeConnection();
  const card = open({ language: "en", entry_id: "a" }, fakeHass({ connection }));
  await settle();
  connection.push(withEnergy(111));
  assert.match(text(card), /111 kcal/);
  card.setConfig({ language: "en", entry_id: "b" });
  assert.equal(text(card), "Loading…");
});

// _sync clears the error when the connection changes, but the hass setter
// renders only when a displayed setting changed, so the old error stays on
// screen until the new subscription delivers something (set hass and _sync in
// ha-myfitnesspal-card.js).
test("a new connection clears the old error at once", async () => {
  const failing = fakeConnection({ reject: { code: "not_found", message: "x" } });
  const other = open({ language: "en" }, fakeHass({ connection: failing }));
  await settle();
  assert.match(text(other), /No MyFitnessPal account is loaded\./);
  const fresh = fakeConnection();
  other.hass = fakeHass({ connection: fresh });
  assert.equal(text(other), "Loading…");
  assert.doesNotMatch(text(other), /account/);
});

test("an entry_id that is not text is not sent", async () => {
  const connection = fakeConnection();
  open({ entry_id: 123 }, fakeHass({ connection }));
  await settle();
  assert.deepEqual(connection.messages, [{ type: SUBSCRIBE }]);
  assert.equal("entry_id" in connection.messages[0], false);
});

test("assigning hass again with unchanged values neither renders nor resubscribes", async () => {
  const connection = fakeConnection();
  const card = open({ language: "en" }, fakeHass({ connection, timeZone: "UTC", timeFormat: "24", volume: "L" }));
  await settle();
  connection.push(dayMessage());
  const render = mock.method(card, "_render");
  card.hass = fakeHass({ connection, timeZone: "UTC", timeFormat: "24", volume: "L" });
  card.hass = fakeHass({ connection, timeZone: "UTC", timeFormat: "24", volume: "L" });
  assert.equal(render.mock.callCount(), 0);
  assert.equal(connection.attempts, 1);

  card.hass = fakeHass({ connection, timeZone: "UTC", timeFormat: "12", volume: "L" });
  assert.equal(render.mock.callCount(), 1);
});

test("a change of time zone re-renders a workout start time", async () => {
  const connection = fakeConnection();
  const card = open({ language: "en" }, fakeHass({ connection, timeZone: "UTC" }));
  connection.push(
    dayMessage({
      exercise: exercise({ id: "w1", name: "Example", type: "cardio", start_time: "2026-01-01T12:00:00+00:00" }),
    }),
  );
  click(card, "[data-action=toggle-all-workouts]");
  const start = () => {
    const row = qa(card, ".detail-row").find((node) => node.firstChild.textContent === "Start");
    return row.querySelector("b").textContent;
  };
  assert.equal(start(), "12:00 PM");
  card.hass = fakeHass({ connection, timeZone: "Asia/Tokyo" });
  assert.equal(start(), "09:00 PM");
});

test("nothing is subscribed to before the card is both attached and configured", async () => {
  const connection = fakeConnection();
  const hass = fakeHass({ connection });

  const loose = document.createElement("ha-myfitnesspal-card");
  cards.push(loose);
  loose.setConfig({});
  loose.hass = hass;
  await settle();
  assert.equal(connection.attempts, 0);
  document.body.appendChild(loose);
  assert.equal(connection.attempts, 1);

  const plain = fakeConnection();
  const unconfigured = document.createElement("ha-myfitnesspal-card");
  cards.push(unconfigured);
  document.body.appendChild(unconfigured);
  unconfigured.hass = fakeHass({ connection: plain });
  await settle();
  assert.equal(plain.attempts, 0);
  unconfigured.setConfig({});
  assert.equal(plain.attempts, 1);
});

test("data that arrives while a retry is pending wins over the error and cancels the retry", async () => {
  mock.timers.enable({ apis: ["setTimeout"] });
  const connection = fakeConnection({ reject: { code: "not_found", message: "x" } });
  const card = open({ language: "en" }, fakeHass({ connection }));
  await settle();
  assert.match(text(card), /No MyFitnessPal account is loaded\./);

  connection.calls[0].callback(withEnergy(111));
  assert.match(text(card), /111 kcal/);
  assert.doesNotMatch(text(card), /No MyFitnessPal account/);
  mock.timers.tick(120000);
  await settle();
  assert.equal(connection.attempts, 1);
  assert.match(text(card), /111 kcal/);
});

test("an unsubscribe that throws does not break removing the card", async () => {
  const errors = [];
  const listen = (event) => errors.push(event);
  window.addEventListener("error", listen);
  try {
    const connection = {
      subscribeMessage: () =>
        Promise.resolve(() => {
          throw new Error("closed");
        }),
    };
    const hass = { locale: { language: "en" }, config: { unit_system: {} }, connection };
    const first = open({}, hass);
    const second = open({}, hass);
    await settle();
    assert.equal(typeof first._unsubscribe, "function");
    assert.doesNotThrow(() => first.remove());
    assert.equal(first._unsubscribe, null);
    assert.doesNotThrow(() => second._stopFeed());
    assert.equal(second._unsubscribe, null);
    await settle();
    assert.deepEqual(errors, []);
  } finally {
    window.removeEventListener("error", listen);
  }
});

test("a subscribeMessage that throws shows the error and is retried after 30 seconds", async () => {
  mock.timers.enable({ apis: ["setTimeout"] });
  const connection = fakeConnection({ throwOnSubscribe: new Error("closed") });
  const card = open({ language: "en" }, fakeHass({ connection }));
  await settle();
  assert.match(text(card), /Could not get data from the integration\./);
  assert.equal(connection.attempts, 1);
  mock.timers.tick(29999);
  await settle();
  assert.equal(connection.attempts, 1);
  connection.setThrow(null);
  mock.timers.tick(1);
  await settle();
  assert.equal(connection.attempts, 2);
  assert.doesNotMatch(text(card), /Could not get data/);
});

test("pushing an identical payload changes nothing in the DOM", async () => {
  const connection = fakeConnection();
  const card = open({ language: "en" }, fakeHass({ connection }));
  const payload = () =>
    JSON.parse(
      JSON.stringify(
        dayMessage({
          totals: { energy: 400, carbohydrates: 40, fat: 10, protein: 20, saturated_fat: 2 },
          meals: [
            {
              name: "Lunch",
              calories: null,
              entries: [
                { id: "f1", meal: "Lunch", food: "Example soup", brand: "Example", servings: 1, serving_size: { value: 2, unit: "g" }, nutrients: { energy: 400 } },
              ],
            },
          ],
          exercise: exercise({ id: "w1", name: "Example run", type: "cardio", duration_minutes: 20, calories: 100 }),
        }),
      ),
    );
  connection.push(payload());
  click(card, "[data-action=toggle-all-meals]");
  click(card, "[data-action=toggle-all-workouts]");
  assert.ok(q(card, ".food-item"));
  assert.ok(q(card, ".training-body"));

  const observer = new window.MutationObserver(() => {});
  observer.observe(card.shadowRoot, { subtree: true, childList: true, attributes: true, characterData: true });
  connection.push(payload());
  connection.push(payload());
  assert.deepEqual(observer.takeRecords(), []);
  observer.disconnect();
});
