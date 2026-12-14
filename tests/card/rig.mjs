// Test rig for the card: a real DOM (jsdom) with the card loaded as an ES
// module by Node. All data used with it is invented.
import path from "node:path";
import { pathToFileURL } from "node:url";
import { JSDOM } from "jsdom";

const dom = new JSDOM("<!doctype html><html><body></body></html>", {
  url: "http://localhost/",
  pretendToBeVisual: true,
});
const { window } = dom;

for (const name of [
  "window",
  "document",
  "HTMLElement",
  "Element",
  "Node",
  "customElements",
  "Event",
  "MouseEvent",
  "CustomEvent",
]) {
  const value = name === "window" ? window : window[name];
  Object.defineProperty(globalThis, name, { value, configurable: true, writable: true });
}

console.info = () => {};

const cardPath = path.resolve(
  import.meta.dirname,
  "../../custom_components/myfitnesspal/frontend/ha-myfitnesspal-card.js",
);
await import(pathToFileURL(cardPath).href);

export const CardClass = window.customElements.get("ha-myfitnesspal-card");
const { document } = window;
export { window, document };

// A stand-in for hass.connection. `reject` makes subscribeMessage fail with
// that {code, message}; change it later with setReject(). `defer` holds each
// subscribe promise until release() is called. The subscription is live from
// the call on, as it is on a real server, so a late unsubscribe is needed.
// `calls` keeps every subscribe call with its callback (so a test can deliver
// a late message) and, when deferred, its own resolve() and fail(error).
// `throwOnSubscribe` makes subscribeMessage throw at once, as a connection
// that is already closed can.
export function fakeConnection({ reject = null, defer = false, throwOnSubscribe = null } = {}) {
  const live = new Set();
  const messages = [];
  const calls = [];
  const waiting = [];
  let rejecting = reject;
  let throwing = throwOnSubscribe;
  let unsubscribes = 0;
  return {
    messages,
    calls,
    setThrow(value) {
      throwing = value;
    },
    get subscriptions() {
      return live.size;
    },
    get unsubscribes() {
      return unsubscribes;
    },
    get attempts() {
      return messages.length;
    },
    setReject(value) {
      rejecting = value;
    },
    subscribeMessage(callback, message) {
      messages.push(message);
      const call = { callback, message };
      calls.push(call);
      if (throwing) throw throwing;
      if (rejecting) return Promise.reject(rejecting);
      const entry = { callback, message };
      live.add(entry);
      const unsubscribe = () => {
        if (live.delete(entry)) unsubscribes += 1;
      };
      if (!defer) return Promise.resolve(unsubscribe);
      return new Promise((resolve, fail) => {
        call.resolve = () => resolve(unsubscribe);
        call.fail = fail;
        waiting.push(call.resolve);
      });
    },
    release() {
      for (const resolve of waiting.splice(0)) resolve();
    },
    push(payload) {
      for (const entry of [...live]) entry.callback(payload);
    },
  };
}

export function fakeHass({ language = "en", mass = "kg", volume, timeZone, timeFormat, connection } = {}) {
  const unitSystem = { mass };
  if (volume !== undefined) unitSystem.volume = volume;
  const hass = {
    locale: { language },
    config: { unit_system: unitSystem },
  };
  if (timeFormat !== undefined) hass.locale.time_format = timeFormat;
  if (timeZone !== undefined) hass.config.time_zone = timeZone;
  if (connection) hass.connection = connection;
  return hass;
}

export function mount(config, hass) {
  const card = document.createElement("ha-myfitnesspal-card");
  card.setConfig(config);
  document.body.appendChild(card);
  if (hass) card.hass = hass;
  return card;
}

// Lets promise callbacks run.
export const settle = () => new Promise((resolve) => setImmediate(resolve));

// A feed message with invented data, as the integration sends it.
export function dayMessage(overrides = {}) {
  return {
    version: 1,
    entry_id: "0123456789abcdef",
    date: "2026-01-01",
    ok: true,
    waiting_until: null,
    sources: {
      diary: { ok: true, stale: false, error: null, updated: "2026-01-01T12:00:00+00:00" },
      goals: { ok: true, stale: false, error: null, updated: "2026-01-01T12:00:00+00:00" },
      water: { ok: true, stale: false, error: null, updated: "2026-01-01T12:00:00+00:00" },
    },
    totals: { energy: 0, carbohydrates: 0, fat: 0, protein: 0 },
    goals: { energy: 2000, carbohydrates: 250, fat: 70, protein: 100 },
    base_goals: { energy: 2000, carbohydrates: 250, fat: 70, protein: 100 },
    remaining: { energy: 2000, carbohydrates: 250, fat: 70, protein: 100 },
    goal_adjustment: "off",
    goal_source: "default",
    water_ml: 0,
    has_diary: true,
    meals: [],
    exercise: { entries: [], calorie_adjustments: [], calories: 0, duration_minutes: 0 },
    ...overrides,
  };
}

export function unmount(card) {
  card.remove();
}

export function text(card) {
  // Text nodes are joined with a space so adjacent elements don't run together.
  const parts = [];
  const walk = (node) => {
    for (const child of node.childNodes) {
      if (child.nodeType === 3) parts.push(child.data);
      else if (child.nodeType === 1 && child.localName !== "style") walk(child);
    }
  };
  walk(card.shadowRoot);
  return parts.join(" ").replace(/\s+/g, " ").trim();
}

export const q = (card, selector) => card.shadowRoot.querySelector(selector);
export const qa = (card, selector) => [...card.shadowRoot.querySelectorAll(selector)];

export function click(card, selector) {
  const element = q(card, selector);
  if (!element) throw new Error(`No element matches ${selector}`);
  element.dispatchEvent(new window.MouseEvent("click", { bubbles: true, composed: true, cancelable: true }));
  return element;
}

export const activeElement = (card) => card.shadowRoot.activeElement;
