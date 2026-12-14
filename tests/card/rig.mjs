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

export function fakeConnection() {
  const live = new Set();
  const messages = [];
  return {
    messages,
    get subscriptions() {
      return live.size;
    },
    subscribeMessage(callback, message) {
      const entry = { callback, message };
      messages.push(message);
      live.add(entry);
      return Promise.resolve(() => {
        live.delete(entry);
      });
    },
    push(payload) {
      for (const entry of [...live]) entry.callback(payload);
    },
  };
}

export function fakeHass({ states = {}, language = "en", connection } = {}) {
  const hass = {
    states,
    locale: { language },
    config: { unit_system: { mass: "kg" } },
  };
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
