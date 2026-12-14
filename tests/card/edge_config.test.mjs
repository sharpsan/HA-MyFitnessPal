// More of the card's configuration: sizing, the editor's texts and language
// choice, the config object itself, the language rules and loading the module
// twice. Loaded by config.test.mjs. All data is invented.
import assert from "node:assert/strict";
import path from "node:path";
import { afterEach, test } from "node:test";
import { pathToFileURL } from "node:url";
import { CardClass, dayMessage, document, fakeConnection, fakeHass, mount, q, qa, settle, window, unmount } from "./rig.mjs";

const cards = [];

function open(config, hass = {}) {
  const connection = fakeConnection();
  const card = mount(config, fakeHass({ connection, ...hass }));
  cards.push(card);
  connection.push(dayMessage({ totals: { energy: 100, carbohydrates: 10, fat: 5, protein: 8, saturated_fat: 2 } }));
  return { card, connection };
}

const keys = (card) => qa(card, ".stack > ha-card").map((node) => node.dataset.key);

afterEach(() => {
  while (cards.length) unmount(cards.pop());
  window.document.documentElement.removeAttribute("lang");
  delete window.document.querySelector;
  for (const node of window.document.querySelectorAll("home-assistant")) node.remove();
});

// T28 --------------------------------------------------------------------------

test("hiding the details lowers the card size by their row", () => {
  const sized = (config) => {
    const card = document.createElement("ha-myfitnesspal-card");
    card.setConfig(config);
    return card.getCardSize();
  };
  const full = sized({});
  assert.equal(sized({ show_nutrition_details: false }), full - 1);
  assert.equal(sized({ show_training: false }), full - 4);
});

test("only false switches a section off", () => {
  // The README says "false hides" for both options.
  const { card } = open({ language: "en", show_training: null, show_nutrition_details: 0 });
  assert.ok(keys(card).includes("training"));
  assert.ok(keys(card).includes("nutrition-details"));
});

test("the size before any configuration is the default one", () => {
  const configured = document.createElement("ha-myfitnesspal-card");
  configured.setConfig({});
  assert.equal(document.createElement("ha-myfitnesspal-card").getCardSize(), configured.getCardSize());
});

test("sections as a list of lists falls back to the default", () => {
  assert.deepEqual(keys(open({ language: "en", sections: [["diary"]] }).card), [
    "calories",
    "macros",
    "small",
    "nutrition-details",
    "diary",
    "training",
  ]);
});

// T29 --------------------------------------------------------------------------

const withLang = (lang) => {
  window.document.documentElement.lang = lang;
  return CardClass.getConfigForm();
};
const section = (form) => form.schema.find((field) => field.name === "sections").selector.select;

test("the language choice is a list", () => {
  const field = CardClass.getConfigForm().schema.find((item) => item.name === "language");
  assert.equal(field.selector.select.mode, "list");
});

test("the section options are labelled in the editor's language", () => {
  const labels = (form) => section(form).options.map((option) => [option.value, option.label]);
  assert.deepEqual(labels(withLang("en")), [
    ["calories", "Calories"],
    ["macros", "Carbs, fat and protein"],
    ["nutrients", "Water, fiber and sugar"],
    ["details", "Nutrition details"],
    ["diary", "Diary"],
    ["training", "Exercise"],
  ]);
  assert.deepEqual(labels(withLang("sv")), [
    ["calories", "Kalorier"],
    ["macros", "Kolhydrater, fett och protein"],
    ["nutrients", "Vatten, fiber och socker"],
    ["details", "Näringsdetaljer"],
    ["diary", "Dagbok"],
    ["training", "Träning"],
  ]);
});

test("the helper of the account field is in the editor's language", () => {
  const helper = (lang) => withLang(lang).computeHelper({ name: "entry_id" });
  assert.equal(helper("en"), "Needed only when more than one MyFitnessPal account is set up.");
  assert.equal(helper("sv"), "Behövs bara om fler än ett MyFitnessPal-konto är konfigurerat.");
});

test("the editor is Swedish for sv-SE and SV in the page language", () => {
  for (const lang of ["sv-SE", "SV", "sv"]) {
    assert.equal(withLang(lang).computeLabel({ name: "language" }), "Språk", lang);
  }
  assert.equal(withLang("de").computeLabel({ name: "language" }), "Language");
});

test("the language of Home Assistant itself wins over the page's", () => {
  window.document.documentElement.lang = "en";
  const element = document.createElement("home-assistant");
  element.hass = { locale: { language: "sv" } };
  document.body.appendChild(element);
  assert.equal(CardClass.getConfigForm().computeLabel({ name: "language" }), "Språk");
});

test("a document that throws when asked leaves the editor in English", () => {
  window.document.documentElement.lang = "sv";
  window.document.querySelector = () => {
    throw new Error("no document");
  };
  const form = CardClass.getConfigForm();
  assert.equal(form.computeLabel({ name: "language" }), "Language");
  assert.equal(form.computeHelper({ name: "entry_id" }), "Needed only when more than one MyFitnessPal account is set up.");
});

// T30 --------------------------------------------------------------------------

test("a configuration that is a list or nothing is refused with a clear message", () => {
  const card = document.createElement("ha-myfitnesspal-card");
  for (const config of [[], null]) {
    assert.throws(
      () => card.setConfig(config),
      (error) => error instanceof Error && /configuration must be an object/.test(error.message),
    );
  }
});

test("changing the caller's config afterwards changes nothing", async () => {
  const config = { language: "en", entry_id: "a", sections: ["calories", "training"] };
  const { card, connection } = open(config);
  config.entry_id = "z";
  config.language = "sv";
  config.show_training = false;
  config.sections.push("diary");
  config.sections[0] = "macros";
  card.hass = fakeHass({ connection });
  card._render();
  await settle();
  assert.deepEqual(connection.messages, [{ type: "myfitnesspal/subscribe", entry_id: "a" }]);
  assert.deepEqual(keys(card), ["calories", "training"]);
  assert.match(card.shadowRoot.textContent, /Calories/);
});

// T31 --------------------------------------------------------------------------

const title = (config, hass) => q(open(config, hass).card, ".calories-title").textContent;

test("the card's own language beats Home Assistant's, in any case and with a region", () => {
  assert.equal(title({ language: "en" }, { language: "sv" }), "Calories");
  assert.equal(title({ language: "SV" }, { language: "en" }), "Kalorier");
  assert.equal(title({ language: "sv-SE" }, { language: "en" }), "Kalorier");
});

test("without one, Home Assistant's language decides, and anything but Swedish is English", () => {
  assert.equal(title({}, { language: "SV" }), "Kalorier");
  assert.equal(title({}, { language: "sv-SE" }), "Kalorier");
  assert.equal(title({}, { language: "de" }), "Calories");
  const connection = fakeConnection();
  const card = mount({}, { config: { unit_system: {} }, connection });
  cards.push(card);
  connection.push(dayMessage());
  assert.equal(q(card, ".calories-title").textContent, "Calories");
});

// T32 --------------------------------------------------------------------------

test("loading the card file a second time is harmless", async () => {
  const other = { type: "another-card", name: "Another" };
  window.customCards.push(other);
  const url = pathToFileURL(
    path.resolve(import.meta.dirname, "../../custom_components/myfitnesspal/frontend/ha-myfitnesspal-card.js"),
  ).href;
  await import(`${url}?again`);
  const ours = window.customCards.filter((entry) => entry.type === "ha-myfitnesspal-card");
  assert.equal(ours.length, 1);
  assert.ok(window.customCards.includes(other));
  assert.equal(window.customElements.get("ha-myfitnesspal-card"), CardClass);
  window.customCards.splice(window.customCards.indexOf(other), 1);
});
