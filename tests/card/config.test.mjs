// The card's configuration: sections, the visual editor's form, sizing and
// the card picker entry. All data is invented.
import assert from "node:assert/strict";
import { afterEach, test } from "node:test";
import { CardClass, dayMessage, fakeConnection, fakeHass, mount, qa, window, unmount } from "./rig.mjs";

const cards = [];
const DEFAULT_ORDER = ["calories", "macros", "small", "nutrition-details", "diary", "training"];

const message = dayMessage({
  totals: { energy: 100, carbohydrates: 10, fat: 5, protein: 8, saturated_fat: 2 },
});

function open(config) {
  const connection = fakeConnection();
  const card = mount({ language: "en", ...config }, fakeHass({ connection }));
  cards.push(card);
  connection.push(message);
  return { card, connection };
}

const order = (card) => qa(card, ".stack > ha-card").map((node) => node.dataset.key);

afterEach(() => {
  while (cards.length) unmount(cards.pop());
  window.document.documentElement.removeAttribute("lang");
});

test("without sections the card shows everything in the usual order", () => {
  assert.deepEqual(order(open({}).card), DEFAULT_ORDER);
});

test("sections picks and orders what is shown", () => {
  const { card } = open({ sections: ["diary", "calories"] });
  assert.deepEqual(order(card), ["diary", "calories"]);
});

test("unknown names are ignored and repeated names count once, at the first place", () => {
  const { card } = open({ sections: ["training", "bogus", 7, null, "macros", "training", "macros"] });
  assert.deepEqual(order(card), ["training", "macros"]);
});

test("an empty list, a list with no valid name and a non-list show the default", () => {
  for (const sections of [[], ["bogus", 1], "bogus", 5, null, {}]) {
    assert.deepEqual(order(open({ sections }).card), DEFAULT_ORDER, JSON.stringify(sections));
  }
});

test("a single name given as text is a list of one", () => {
  assert.deepEqual(order(open({ sections: "diary" }).card), ["diary"]);
});

test("show_training and show_nutrition_details false remove their sections even when listed", () => {
  const listed = ["training", "details", "calories"];
  assert.deepEqual(order(open({ sections: listed, show_training: false }).card), ["nutrition-details", "calories"]);
  assert.deepEqual(order(open({ sections: listed, show_nutrition_details: false }).card), ["training", "calories"]);
  assert.deepEqual(
    order(open({ sections: listed, show_training: false, show_nutrition_details: false }).card),
    ["calories"],
  );
  assert.deepEqual(
    order(open({ show_training: false, show_nutrition_details: false }).card),
    ["calories", "macros", "small", "diary"],
  );
});

test("a list that the flags empty falls back to the rest, never a blank card", () => {
  const { card } = open({ sections: ["training"], show_training: false });
  assert.deepEqual(order(card), ["calories", "macros", "small", "nutrition-details", "diary"]);
});

test("the notice is not a section and stays first", () => {
  const connection = fakeConnection();
  const card = mount({ language: "en", sections: ["diary"] }, fakeHass({ connection }));
  cards.push(card);
  connection.push({ ...message, waiting_until: "2099-01-01T12:30:00" });
  assert.equal(card.shadowRoot.querySelector(".stack").firstElementChild.dataset.key, "notice");
  assert.deepEqual(order(card), ["diary"]);
});

test("the whole-card states ignore sections", () => {
  const connection = fakeConnection();
  const card = mount({ language: "en", sections: ["diary"] }, fakeHass({ connection }));
  cards.push(card);
  assert.deepEqual(qa(card, "ha-card").map((node) => node.dataset.key), ["state"]);
});

test("a setConfig that only reorders keeps the section nodes", () => {
  const { card } = open({ sections: ["calories", "macros", "diary"] });
  const before = new Map(qa(card, ".stack > ha-card").map((node) => [node.dataset.key, node]));
  card.setConfig({ language: "en", sections: ["diary", "calories", "macros"] });
  assert.deepEqual(order(card), ["diary", "calories", "macros"]);
  for (const node of qa(card, ".stack > ha-card")) {
    assert.equal(node, before.get(node.dataset.key), node.dataset.key);
    assert.equal(node.isConnected, true);
  }
});

test("a setConfig that adds a section keeps the nodes that stay", () => {
  const { card } = open({ sections: ["calories"] });
  const calories = qa(card, ".stack > ha-card")[0];
  card.setConfig({ language: "en", sections: ["macros", "calories"] });
  assert.deepEqual(order(card), ["macros", "calories"]);
  assert.equal(qa(card, ".stack > ha-card")[1], calories);
});

// The visual editor

const FORM_FIELDS = ["entry_id", "language", "sections"];

test("the form has exactly the fields of the options it covers", () => {
  const form = CardClass.getConfigForm();
  assert.deepEqual(form.schema.map((field) => field.name), FORM_FIELDS);
});

test("the form's selectors are plain data", () => {
  const { schema } = CardClass.getConfigForm();
  assert.deepEqual(JSON.parse(JSON.stringify(schema)), schema);
  const [entry, language, sections] = schema;
  assert.deepEqual(entry.selector, { config_entry: { integration: "myfitnesspal" } });
  assert.deepEqual(language.selector.select.options.map((option) => option.value), ["auto", "en", "sv"]);
  assert.equal(sections.selector.select.multiple, true);
  assert.equal(sections.selector.select.reorder, true);
  assert.deepEqual(
    sections.selector.select.options.map((option) => option.value),
    ["calories", "macros", "nutrients", "details", "diary", "training"],
  );
  for (const field of schema) assert.equal(field.required, false);
});

test("the form has a label and a helper in both languages for every field", () => {
  for (const lang of ["en", "sv"]) {
    window.document.documentElement.lang = lang;
    const form = CardClass.getConfigForm();
    for (const field of form.schema) {
      assert.ok(form.computeLabel(field), `${lang} label ${field.name}`);
      assert.ok(form.computeHelper(field), `${lang} helper ${field.name}`);
    }
    for (const field of form.schema.filter((item) => item.selector.select)) {
      for (const option of field.selector.select.options) assert.ok(option.label, `${lang} ${option.value}`);
    }
  }
  const labels = (lang) => {
    window.document.documentElement.lang = lang;
    const form = CardClass.getConfigForm();
    return form.schema.map((field) => form.computeLabel(field));
  };
  const sv = labels("sv");
  const en = labels("en");
  sv.forEach((label, index) => assert.notEqual(label, en[index], FORM_FIELDS[index]));
  const form = CardClass.getConfigForm();
  assert.equal(form.computeLabel({ name: "other" }), undefined);
});

test("with no known language the form is in English", () => {
  window.document.documentElement.removeAttribute("lang");
  const form = CardClass.getConfigForm();
  assert.equal(form.computeLabel({ name: "language" }), "Language");
});

test("leftover entity keys are not a problem for the form or the card", () => {
  const form = CardClass.getConfigForm();
  const config = {
    type: "custom:ha-myfitnesspal-card",
    nutrition_entity: "sensor.example_nutrition",
    exercise_entity: "sensor.example_exercise",
    show_training: false,
  };
  // The form editor keeps keys outside the schema and runs assertConfig, if
  // there is one, on the whole config.
  if (form.assertConfig) assert.doesNotThrow(() => form.assertConfig(config));
  assert.equal(form.schema.some((field) => field.name in config && field.name !== "type"), false);
  const { card } = open(config);
  assert.equal(order(card).includes("training"), false);
});

test("choosing automatic language (the form stores it as auto) follows Home Assistant", () => {
  const connection = fakeConnection();
  const card = mount({ language: "auto" }, fakeHass({ language: "sv", connection }));
  cards.push(card);
  connection.push(message);
  assert.match(card.shadowRoot.textContent, /Kalorier/);
  card.setConfig({ language: "" });
  assert.match(card.shadowRoot.textContent, /Kalorier/);
});

test("an empty entry_id from the account picker means no choice", async () => {
  const connection = fakeConnection();
  const card = mount({ entry_id: "" }, fakeHass({ connection }));
  cards.push(card);
  assert.equal("entry_id" in connection.messages[0], false);
});

// Sizing and the picker

test("getGridOptions is full width, content tall, and not narrower than half", () => {
  const { card } = open({});
  assert.deepEqual(card.getGridOptions(), { columns: 12, rows: "auto", min_columns: 6 });
  assert.deepEqual(open({ sections: ["diary"] }).card.getGridOptions(), card.getGridOptions());
});

test("getCardSize adds up the sections shown", () => {
  const size = (config) => open(config).card.getCardSize();
  assert.equal(size({}), 12);
  assert.equal(size({ show_training: false }), 8);
  assert.equal(size({ sections: ["calories"] }), 2);
  assert.equal(size({ sections: ["training", "diary"] }), 6);
  assert.equal(size({ sections: ["training"], show_training: false }), 8);
  assert.ok(size({ sections: ["calories", "macros", "nutrients"] }) < size({}));
});

test("the picker entry", () => {
  const entries = window.customCards.filter((entry) => entry.type === "ha-myfitnesspal-card");
  assert.equal(entries.length, 1);
  const [entry] = entries;
  assert.equal(entry.name, "MyFitnessPal");
  assert.ok(entry.description);
  assert.equal(entry.preview, true);
  assert.equal(entry.documentationURL, "https://github.com/sharpsan/HA-MyFitnessPal#first-party-ha-myfitnesspal-card");
});
