// Tests of the rig itself, against the card as it behaves today.
import assert from "node:assert/strict";
import { test } from "node:test";
import { activeElement, click, dayMessage, fakeConnection, fakeHass, mount, q, qa, text, unmount, window } from "./rig.mjs";

const message = dayMessage({
  totals: { energy: 100 },
  remaining: { energy: 1900 },
  meals: [
    {
      name: "Breakfast",
      calories: 100,
      entries: [{ id: "a", meal: "Breakfast", food: "Example oats", nutrients: { energy: 100 } }],
    },
  ],
});
const config = { language: "en" };
function mountFed() {
  const connection = fakeConnection();
  const card = mount(config, fakeHass({ connection }));
  connection.push(message);
  return card;
}

test("mounting renders into a real shadow root", () => {
  const card = mountFed();
  assert.equal(card.shadowRoot.constructor.name, "ShadowRoot");
  assert.ok(card.isConnected);
  assert.ok(q(card, ".stack"));
  assert.match(text(card), /Breakfast/);
  assert.doesNotMatch(text(card), /\{|font-family/);
  unmount(card);
  assert.equal(card.isConnected, false);
});

test("a click on a meal header expands the meal", () => {
  const card = mountFed();
  assert.doesNotMatch(text(card), /Example oats/);
  click(card, "[data-meal-key]");
  assert.match(text(card), /Example oats/);
  assert.equal(qa(card, "[data-meal-key]").length, 1);
  unmount(card);
});

test("known defect: a click re-renders everything, so the focused header is dropped", () => {
  const card = mountFed();
  const header = q(card, "[data-meal-key]");
  header.focus();
  assert.equal(activeElement(card), header);
  click(card, "[data-meal-key]");
  assert.equal(header.isConnected, false);
  assert.equal(activeElement(card), null);
  assert.notEqual(q(card, "[data-meal-key]"), header);
  unmount(card);
});

test("fakeConnection delivers a pushed payload and stops after unsubscribe", async () => {
  const connection = fakeConnection();
  const received = [];
  const unsubscribe = await connection.subscribeMessage((p) => received.push(p), { type: "example/subscribe" });
  assert.equal(connection.subscriptions, 1);
  assert.deepEqual(connection.messages, [{ type: "example/subscribe" }]);
  connection.push({ n: 1 });
  unsubscribe();
  connection.push({ n: 2 });
  assert.deepEqual(received, [{ n: 1 }]);
  assert.equal(connection.subscriptions, 0);
  assert.ok(window.document);
});
