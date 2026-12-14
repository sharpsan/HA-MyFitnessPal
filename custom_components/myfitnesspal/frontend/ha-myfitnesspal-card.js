// The integration loads this file with its version in the address
// (?v=<version>-<stamp>), which is the only place the version is written.
const HA_MFP_CARD_STAMP = new URL(import.meta.url).searchParams.get("v") || "";
const HA_MFP_CARD_VERSION = HA_MFP_CARD_STAMP.split("-")[0] || "dev";
const HA_MFP_ICON_URL = new URL(`./icon.png?v=${encodeURIComponent(HA_MFP_CARD_STAMP)}`, import.meta.url).href;

const I18N = {
  sv: {
    caloriesTitle: "Kalorier",
    remaining: "kvar",
    over: "över",
    carbohydrates: "Kolhydrater",
    fat: "Fett",
    protein: "Protein",
    water: "Vatten",
    fiber: "Fiber",
    sugar: "Socker",
    nutritionDetails: "Näringsdetaljer",
    nutrientValueOne: "värde",
    nutrientValueMany: "värden",
    saturatedFat: "Mättat fett",
    polyunsaturatedFat: "Fleromättat fett",
    monounsaturatedFat: "Enkelomättat fett",
    transFat: "Transfett",
    cholesterol: "Kolesterol",
    sodium: "Natrium",
    potassium: "Kalium",
    addedSugars: "Tillsatt socker",
    diary: "Dagbok",
    training: "Träning",
    showAll: "Se alla",
    hideAll: "Dölj alla",
    noFood: "Ingen mat loggad ännu.",
    noTraining: "Ingen träning loggad ännu.",
    unknownFood: "Okänd mat",
    other: "Övrigt",
    breakfast: "Frukost",
    lunch: "Lunch",
    snacks: "Mellanmål",
    dinner: "Middag",
    eveningSnacks: "Kvällssnacks",
    supplements: "Kosttillskott",
    workout: "Träning",
    strength: "Styrketräning",
    sets: "Set",
    repsPerSet: "Reps/set",
    totalReps: "Totalt reps",
    weightPerSet: "Vikt/set",
    duration: "Tid",
    calories: "Kalorier",
    start: "Start",
    avgHeartRate: "Medelpuls",
    maxHeartRate: "Maxpuls",
    details: "Detaljer",
    workoutCountOne: "pass",
    workoutCountMany: "pass",
    loading: "Laddar…",
    notSetUp: "MyFitnessPal är inte konfigurerat i Home Assistant.",
    noAccount: "Inget MyFitnessPal-konto är laddat.",
    severalAccounts: "Fler än ett MyFitnessPal-konto är konfigurerat. Välj ett med entry_id i kortets konfiguration.",
    noData: "Ingen data från MyFitnessPal just nu.",
    cardTooOld: "Kortet är äldre än integrationen. Ladda om sidan.",
    feedError: "Kunde inte hämta data från integrationen.",
    diaryUnavailable: "Dagboken är inte tillgänglig just nu.",
    trainingUnavailable: "Träningen är inte tillgänglig just nu.",
    kindDiary: "dagbok",
    kindGoals: "mål",
    kindWater: "vatten",
    kindDiaryThe: "dagboken",
    kindGoalsThe: "målen",
    kindWaterThe: "vattnet",
    listAnd: "och",
    listThe: "",
    noticeWaiting: "Frågar inte MyFitnessPal förrän {time}.",
    noticeStale: "Visar {kinds} från {time}.",
    noticeStaleNoTime: "Visar tidigare värden för {kinds}.",
    noticeMissing: "Inga uppgifter om {kinds} från MyFitnessPal just nu.",
  },
  en: {
    caloriesTitle: "Calories",
    remaining: "remaining",
    over: "over",
    carbohydrates: "Carbs",
    fat: "Fat",
    protein: "Protein",
    water: "Water",
    fiber: "Fiber",
    sugar: "Sugar",
    nutritionDetails: "Nutrition details",
    nutrientValueOne: "value",
    nutrientValueMany: "values",
    saturatedFat: "Saturated fat",
    polyunsaturatedFat: "Polyunsaturated fat",
    monounsaturatedFat: "Monounsaturated fat",
    transFat: "Trans fat",
    cholesterol: "Cholesterol",
    sodium: "Sodium",
    potassium: "Potassium",
    addedSugars: "Added sugars",
    diary: "Diary",
    training: "Exercise",
    showAll: "See all",
    hideAll: "Hide all",
    noFood: "No food logged yet.",
    noTraining: "No exercise logged yet.",
    unknownFood: "Unknown food",
    other: "Other",
    breakfast: "Breakfast",
    lunch: "Lunch",
    snacks: "Snacks",
    dinner: "Dinner",
    eveningSnacks: "Evening snacks",
    supplements: "Supplements",
    workout: "Exercise",
    strength: "Strength training",
    sets: "Sets",
    repsPerSet: "Reps/set",
    totalReps: "Total reps",
    weightPerSet: "Weight/set",
    duration: "Duration",
    calories: "Calories",
    start: "Start",
    avgHeartRate: "Average HR",
    maxHeartRate: "Max HR",
    details: "Details",
    workoutCountOne: "workout",
    workoutCountMany: "workouts",
    loading: "Loading…",
    notSetUp: "MyFitnessPal is not set up in Home Assistant.",
    noAccount: "No MyFitnessPal account is loaded.",
    severalAccounts: "More than one MyFitnessPal account is set up. Choose one with entry_id in the card's configuration.",
    noData: "No data from MyFitnessPal right now.",
    cardTooOld: "This card is older than the integration. Reload the page.",
    feedError: "Could not get data from the integration.",
    diaryUnavailable: "The diary is not available right now.",
    trainingUnavailable: "Exercise is not available right now.",
    kindDiary: "diary",
    kindGoals: "goals",
    kindWater: "water",
    kindDiaryThe: "diary",
    kindGoalsThe: "goals",
    kindWaterThe: "water",
    listAnd: "and",
    listThe: "the ",
    noticeWaiting: "Not asking MyFitnessPal until {time}.",
    noticeStale: "Showing {kinds} from {time}.",
    noticeStaleNoTime: "Showing earlier values for {kinds}.",
    noticeMissing: "No {kinds} from MyFitnessPal right now.",
  },
};

// Texts of the visual editor. They are chosen by the language of the Home
// Assistant interface, which the editor's label callbacks are not given, so
// formLanguage() looks for it.
const EDITOR_I18N = {
  sv: {
    entry_id: "Konto",
    language: "Språk",
    sections: "Delar och ordning",
    entry_idHelper: "Behövs bara om fler än ett MyFitnessPal-konto är konfigurerat.",
    languageHelper: "Automatiskt följer Home Assistants språk.",
    sectionsHelper: "Lämna tomt för att visa allt i vanlig ordning. Dra för att ändra ordningen.",
    auto: "Automatiskt",
    english: "English",
    swedish: "Svenska",
    calories: "Kalorier",
    macros: "Kolhydrater, fett och protein",
    nutrients: "Vatten, fiber och socker",
    details: "Näringsdetaljer",
    diary: "Dagbok",
    training: "Träning",
  },
  en: {
    entry_id: "Account",
    language: "Language",
    sections: "Sections and order",
    entry_idHelper: "Needed only when more than one MyFitnessPal account is set up.",
    languageHelper: "Automatic follows the Home Assistant language.",
    sectionsHelper: "Leave empty to show everything in the usual order. Drag to change the order.",
    auto: "Automatic",
    english: "English",
    swedish: "Svenska",
    calories: "Calories",
    macros: "Carbs, fat and protein",
    nutrients: "Water, fiber and sugar",
    details: "Nutrition details",
    diary: "Diary",
    training: "Exercise",
  },
};

// The sections of the card in their usual order, with the rough height of
// each in masonry rows (what getCardSize adds up).
const SECTION_ROWS = {
  calories: 2,
  macros: 2,
  nutrients: 1,
  details: 1,
  diary: 2,
  training: 4,
};
const SECTION_NAMES = Object.keys(SECTION_ROWS);

// The sections to show, in order, for a card configuration: the names from
// `sections` that exist (the first of any repeated name), or all of them
// when there are none; then without those that show_training and
// show_nutrition_details switch off. If that leaves nothing, the usual
// sections minus the switched-off ones.
function resolveSections(config) {
  const listed = typeof config?.sections === "string" ? [config.sections] : config?.sections;
  const wanted = [];
  for (const name of Array.isArray(listed) ? listed : []) {
    if (typeof name === "string" && SECTION_NAMES.includes(name) && !wanted.includes(name)) wanted.push(name);
  }
  const allowed = (name) =>
    !(name === "training" && config?.show_training === false) &&
    !(name === "details" && config?.show_nutrition_details === false);
  const shown = wanted.filter(allowed);
  return shown.length ? shown : SECTION_NAMES.filter(allowed);
}

function formLanguage() {
  let language = "";
  try {
    language = String(
      window.document.querySelector("home-assistant")?.hass?.locale?.language || window.document.documentElement?.lang || ""
    );
  } catch {
    // No document to ask: English.
  }
  return language.toLowerCase().startsWith("sv") ? "sv" : "en";
}

class HAMyFitnessPalCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._config = null;
    this._hass = null;
    this._message = null;
    this._error = null;
    this._subKey = null;
    this._unsubscribe = null;
    this._token = 0;
    this._retryTimer = null;
    this._nutritionDetailsExpanded = false;
    this._expandedMeals = new Set();
    this._expandedWorkouts = new Set();
    this._boundClick = this._handleClick.bind(this);
    this.shadowRoot.addEventListener("click", this._boundClick);
  }

  connectedCallback() {
    this._sync();
  }

  disconnectedCallback() {
    this._stopFeed();
  }

  setConfig(config) {
    if (!config || typeof config !== "object" || Array.isArray(config)) {
      throw new Error("The card configuration must be an object");
    }

    this._config = {
      show_training: true,
      show_nutrition_details: true,
      ...config,
    };
    this._sections = resolveSections(this._config);
    this._sync();
    this._render();
  }

  set hass(hass) {
    const previous = this._hass;
    this._hass = hass;

    const changed =
      previous?.locale?.language !== hass?.locale?.language ||
      previous?.locale?.time_format !== hass?.locale?.time_format ||
      previous?.config?.unit_system?.mass !== hass?.config?.unit_system?.mass ||
      previous?.config?.unit_system?.volume !== hass?.config?.unit_system?.volume ||
      previous?.config?.time_zone !== hass?.config?.time_zone;

    // A feed that moved has dropped what it showed: draw that at once.
    const moved = this._sync();
    if (changed || moved) this._render();
  }

  getCardSize() {
    const sections = this._sections || resolveSections(this._config);
    return sections.reduce((sum, name) => sum + SECTION_ROWS[name], 0);
  }

  // For the sections view: the whole width of a section, as tall as the
  // content, and not narrower than half a section.
  getGridOptions() {
    return { columns: 12, rows: "auto", min_columns: 6 };
  }

  static getStubConfig() {
    return {};
  }

  // The visual editor: Home Assistant draws a form from this schema. Keys
  // that are not in it (nutrition_entity and exercise_entity from earlier
  // versions, show_training, show_nutrition_details) are kept as they are.
  static getConfigForm() {
    const e = EDITOR_I18N[formLanguage()];
    return {
      schema: [
        {
          name: "entry_id",
          required: false,
          selector: { config_entry: { integration: "myfitnesspal" } },
        },
        {
          name: "language",
          required: false,
          selector: {
            select: {
              mode: "list",
              options: [
                { value: "auto", label: e.auto },
                { value: "en", label: e.english },
                { value: "sv", label: e.swedish },
              ],
            },
          },
        },
        {
          name: "sections",
          required: false,
          selector: {
            select: {
              multiple: true,
              reorder: true,
              options: SECTION_NAMES.map((name) => ({ value: name, label: e[name] })),
            },
          },
        },
      ],
      computeLabel: (schema) => EDITOR_I18N[formLanguage()][schema?.name],
      computeHelper: (schema) => EDITOR_I18N[formLanguage()][`${schema?.name}Helper`],
    };
  }

  _entryId() {
    const id = this._config?.entry_id;
    return typeof id === "string" && id ? id : undefined;
  }

  // Keeps exactly one subscription that matches the element's state: it is
  // connected, configured and has a connection. A different connection or
  // entry_id moves it.
  _sync() {
    const connection = this._hass?.connection;
    if (!this.isConnected || !this._config || !connection) {
      this._stopFeed();
      return false;
    }

    const entryId = this._entryId();
    if (this._subKey && this._subKey.connection === connection && this._subKey.entryId === entryId) {
      return false;
    }

    const moved = this._subKey !== null;
    this._stopFeed();
    if (moved) {
      this._message = null;
      this._error = null;
    }
    this._subKey = { connection, entryId };
    this._subscribe();
    return moved;
  }

  _stopFeed() {
    this._token += 1;
    this._clearRetry();
    if (this._unsubscribe) {
      const unsubscribe = this._unsubscribe;
      this._unsubscribe = null;
      this._release(unsubscribe);
    }
    this._subKey = null;
  }

  // Ends a subscription. A connection that is already gone may refuse, at
  // once or later; there is nothing more to do about either.
  _release(unsubscribe) {
    try {
      Promise.resolve(unsubscribe()).catch(() => {});
    } catch {
      // Already closed.
    }
  }

  // A key for a row that has an id or only a place in the list. The two
  // kinds are marked apart, so an id can never equal another row's place.
  _rowKey(id, index) {
    const known = (typeof id === "string" && id !== "") || (typeof id === "number" && Number.isFinite(id));
    return known ? `id:${id}` : `at:${index}`;
  }

  _clearRetry() {
    if (this._retryTimer !== null) {
      clearTimeout(this._retryTimer);
      this._retryTimer = null;
    }
  }

  _subscribe() {
    const { connection, entryId } = this._subKey;
    const token = ++this._token;
    const request = { type: "myfitnesspal/subscribe" };
    if (entryId !== undefined) request.entry_id = entryId;

    let pending;
    try {
      pending = Promise.resolve(
        connection.subscribeMessage((message) => {
          if (token !== this._token) return;
          // Data arriving means the subscription works, whatever came before.
          this._error = null;
          this._clearRetry();
          this._message = message;
          this._render();
        }, request)
      );
    } catch (error) {
      pending = Promise.reject(error);
    }

    pending.then(
      (unsubscribe) => {
        if (token !== this._token) {
          // The element moved on while this was pending: let go of it.
          if (typeof unsubscribe === "function") this._release(unsubscribe);
          return;
        }
        this._unsubscribe = typeof unsubscribe === "function" ? unsubscribe : null;
        this._clearRetry();
        if (this._error) {
          this._error = null;
          this._render();
        }
      },
      (error) => {
        if (token !== this._token) return;
        this._error = { code: String(error?.code ?? "") };
        this._message = null;
        this._render();
        this._clearRetry();
        this._retryTimer = setTimeout(() => {
          this._retryTimer = null;
          if (token === this._token && this._subKey) this._subscribe();
        }, 30000);
      }
    );
  }

  _nutritionView() {
    const message = this._message;
    if (!message) return null;
    const entries = (Array.isArray(message.meals) ? message.meals : []).flatMap((meal) =>
      Array.isArray(meal?.entries) ? meal.entries : []
    );
    return {
      diaryAvailable: message.has_diary !== false,
      attributes: {
        totals: message.totals,
        goals: message.goals,
        remaining: message.remaining,
        water_ml: message.water_ml,
        entries,
      },
    };
  }

  _exerciseView() {
    const exercise = this._message?.exercise;
    if (!exercise || typeof exercise !== "object") return null;
    return {
      attributes: {
        entries: exercise.entries,
        exercise_calories: exercise.calories,
        exercise_duration_minutes: exercise.duration_minutes,
      },
    };
  }

  _language() {
    const configured = String(this._config?.language || "").toLowerCase();
    if (configured.startsWith("sv")) return "sv";
    if (configured.startsWith("en")) return "en";

    const hassLanguage = String(this._hass?.locale?.language || "").toLowerCase();
    return hassLanguage.startsWith("sv") ? "sv" : "en";
  }

  _locale() {
    return this._language() === "sv" ? "sv-SE" : "en-US";
  }

  _t() {
    return I18N[this._language()];
  }

  _escape(value) {
    return String(value ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/\"/g, "&quot;")
      .replace(/'/g, "&#039;");
  }

  _number(value) {
    // Only a number, or text that is nothing but a number: anything else
    // (blank text, true, a list) is missing, not zero.
    if (typeof value === "string") {
      if (!/^\s*[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?\s*$/i.test(value)) return NaN;
    } else if (typeof value !== "number") {
      return NaN;
    }
    const number = Number(value);
    return Number.isFinite(number) ? number : NaN;
  }

  _formatNumber(value, decimals = 0) {
    const number = this._number(value);
    if (!Number.isFinite(number)) return "–";
    const text = new Intl.NumberFormat(this._locale(), {
      minimumFractionDigits: 0,
      maximumFractionDigits: decimals,
    }).format(number);
    // A value just under zero rounds to zero: without its minus sign.
    return /^[-\u2212]0(?:[.,]0+)?$/.test(text) ? text.slice(1) : text;
  }

  _progress(value, goal) {
    const current = this._number(value);
    const target = this._number(goal);
    if (!Number.isFinite(current) || !Number.isFinite(target) || target <= 0) {
      return { primary: 0, overflow: 0, over: false };
    }

    const safeCurrent = Math.max(0, current);
    if (safeCurrent <= target) {
      return {
        primary: Math.min(100, (safeCurrent / target) * 100),
        overflow: 0,
        over: false,
      };
    }

    return {
      primary: (target / safeCurrent) * 100,
      overflow: ((safeCurrent - target) / safeCurrent) * 100,
      over: true,
    };
  }

  _progressBar(value, goal, className, large = false, label = "", unit = "") {
    const progress = this._progress(value, goal);
    const classes = ["track", large ? "large-track" : "", progress.over ? "over-goal" : ""]
      .filter(Boolean)
      .join(" ");

    // Only a bar with a known value and goal says anything to a screen reader.
    const current = this._number(value);
    const target = this._number(goal);
    let semantics = ' aria-hidden="true"';
    if (Number.isFinite(current) && Number.isFinite(target) && target > 0) {
      const now = Math.min(target, Math.max(0, current));
      const text = `${this._formatNumber(current)} / ${this._formatNumber(target)}${unit ? ` ${unit}` : ""}`;
      semantics =
        ` role="progressbar" aria-label="${this._escape(label)}" aria-valuemin="0"` +
        ` aria-valuemax="${target}" aria-valuenow="${now}" aria-valuetext="${this._escape(text)}"`;
    }

    return `
      <div class="${classes}"${semantics}>
        <div class="fill ${className}-fill" style="width:${progress.primary}%"></div>
        ${progress.over ? `<div class="overflow-fill ${className}-overflow" style="width:${progress.overflow}%"></div>` : ""}
      </div>`;
  }

  _normalizeMeal(value) {
    return value
      .trim()
      .toLowerCase()
      .normalize("NFD")
      .replace(/[\u0300-\u036f]/g, "")
      .replace(/[_-]+/g, " ")
      .replace(/\s+/g, " ")
      .trim();
  }

  _mealInfo(raw) {
    const t = this._t();
    // A missing, blank or non-text name, or the word for "other" itself, all
    // go to one group.
    const named = typeof raw === "string" && raw.trim() !== "";
    const normalized = named ? this._normalizeMeal(raw) : "";
    const defs = [
      { id: "breakfast", rank: 0, label: t.breakfast, aliases: ["breakfast", "frukost"] },
      { id: "lunch", rank: 1, label: t.lunch, aliases: ["lunch"] },
      { id: "snacks", rank: 2, label: t.snacks, aliases: ["snacks", "snack", "mellanmal"] },
      { id: "dinner", rank: 3, label: t.dinner, aliases: ["dinner", "middag"] },
      {
        id: "evening_snacks",
        rank: 4,
        label: t.eveningSnacks,
        aliases: [
          "eveningsnacks",
          "evening snacks",
          "evening snack",
          "kvallssnacks",
          "kvalls snacks",
          "kvallssnack",
        ],
      },
      {
        id: "supplements",
        rank: 5,
        label: t.supplements,
        aliases: ["kosttillskott", "supplements", "supplement"],
      },
    ];

    const match = defs.find((item) => item.aliases.includes(normalized));
    if (match) return { key: match.id, rank: match.rank, label: match.label };
    if (!named || normalized === "other" || normalized === "ovrigt") {
      return { key: "other", rank: 100, label: t.other };
    }
    return { key: `other:${normalized}`, rank: 100, label: raw };
  }

  _groupMeals(entries) {
    const grouped = new Map();

    for (const item of entries) {
      const info = this._mealInfo(item?.meal);
      if (!grouped.has(info.key)) grouped.set(info.key, { info, items: [] });
      grouped.get(info.key).items.push(item);
    }

    // The sort is stable, so groups of the same rank stay in the order the
    // feed first named them.
    return [...grouped.values()].sort((a, b) => a.info.rank - b.info.rank);
  }

  _portion(item) {
    const servings = this._number(item?.servings);
    const size = item?.serving_size || {};
    const value = this._number(size.value);
    const unit = String(size.unit || "");

    if (!Number.isFinite(servings) || !Number.isFinite(value)) return "";

    const amount = servings * value;
    const rounded = Number.isInteger(amount) ? amount : Math.round(amount * 10) / 10;
    const lang = this._language();
    const unitMap = lang === "sv"
      ? { piece: "st", pieces: "st", gram: "g", grams: "g", milliliter: "mL", milliliters: "mL" }
      : { piece: "pc", pieces: "pcs", gram: "g", grams: "g", milliliter: "mL", milliliters: "mL" };
    const translatedUnit = unitMap[unit.toLowerCase()] || unit;

    return translatedUnit ? `${this._formatNumber(rounded, 1)} ${translatedUnit}` : this._formatNumber(rounded, 1);
  }

  _weight(valueKg) {
    const value = this._number(valueKg);
    if (!Number.isFinite(value)) return null;

    const massUnit = String(this._hass?.config?.unit_system?.mass || "kg").toLowerCase();
    if (massUnit.startsWith("lb")) {
      return `${this._formatNumber(value * 2.2046226218, 1)} lb`;
    }

    return `${this._formatNumber(value, 1)} kg`;
  }

  // A time of day for a moment. One with an offset or Z is converted to Home
  // Assistant's time zone (the browser's if that is missing or not a zone).
  // One without is a wall-clock time and is shown as written.
  _time(value) {
    // Only text with a time of day in it: a bare date or a number would get
    // a time invented for it.
    if (typeof value !== "string" || !/[T ]\d{2}:\d{2}/.test(value)) return null;
    const options = { hour: "2-digit", minute: "2-digit" };
    // The person's own choice of 12 or 24 hours, when they made one.
    const format = this._hass?.locale?.time_format;
    if (format === "12") options.hour12 = true;
    else if (format === "24") options.hourCycle = "h23";

    if (typeof value === "string") {
      const clock = /[T ](\d{2}):(\d{2})(?::\d{2}(?:[.,]\d+)?)?\s*(Z|[+-]\d{2}(?::?\d{2})?)?\s*$/i.exec(value.trim());
      if (clock && clock[3] === undefined) {
        const hours = Number(clock[1]);
        const minutes = Number(clock[2]);
        if (hours > 23 || minutes > 59) return null;
        return new Date(Date.UTC(1970, 0, 1, hours, minutes)).toLocaleTimeString(this._locale(), {
          ...options,
          timeZone: "UTC",
        });
      }
    }

    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return null;

    const timeZone = this._hass?.config?.time_zone;
    if (typeof timeZone === "string" && timeZone) {
      try {
        return date.toLocaleTimeString(this._locale(), { ...options, timeZone });
      } catch {
        // Not a time zone the browser knows: use its own.
      }
    }
    return date.toLocaleTimeString(this._locale(), options);
  }

  _usesFluidOunces() {
    return String(this._hass?.config?.unit_system?.volume || "").toLowerCase() === "gal";
  }

  _water(milliliters) {
    const value = this._number(milliliters);
    if (!Number.isFinite(value)) return "–";
    if (this._usesFluidOunces()) return `${this._formatNumber(value / 29.5735)} fl oz`;
    return `${this._formatNumber(value)} mL`;
  }

  _count(number, one, many) {
    return `${this._formatNumber(number)} ${number === 1 ? one : many}`;
  }

  // The notice about data that is old or missing, or "" when all is well.
  _renderNotice() {
    const message = this._message;
    const t = this._t();
    const sources = message?.sources && typeof message.sources === "object" ? message.sources : {};
    const kinds = [
      ["diary", t.kindDiary, t.kindDiaryThe],
      ["goals", t.kindGoals, t.kindGoalsThe],
      ["water", t.kindWater, t.kindWaterThe],
    ];
    const join = (names) =>
      names.length < 2
        ? names.join("")
        : `${names.slice(0, -1).join(", ")} ${t.listAnd} ${names[names.length - 1]}`;
    const fill = (template, values) => template.replace(/\{(\w+)\}/g, (_, name) => values[name]);
    const parts = [];

    // A wait that has already ended is not announced.
    const until = Date.parse(message?.waiting_until);
    const waiting = until > Date.now() ? this._time(message.waiting_until) : null;
    if (waiting) parts.push(fill(t.noticeWaiting, { time: waiting }));

    const stale = kinds.filter(([name]) => sources[name]?.stale === true);
    if (stale.length) {
      const moments = stale
        .map(([name]) => sources[name].updated)
        .filter((value) => typeof value === "string" && !Number.isNaN(new Date(value).getTime()))
        .sort((a, b) => new Date(a).getTime() - new Date(b).getTime());
      const time = moments.length ? this._time(moments[0]) : null;
      const names = t.listThe + join(stale.map(([, , definite]) => definite));
      parts.push(fill(time ? t.noticeStale : t.noticeStaleNoTime, { kinds: names, time }));
    }

    const missing = kinds.filter(([name]) => sources[name]?.ok === false && sources[name]?.stale !== true);
    if (missing.length) {
      parts.push(fill(t.noticeMissing, { kinds: join(missing.map(([, bare]) => bare)) }));
    }

    if (!parts.length) return "";
    return `<div class="notice" role="status" data-key="notice">${this._escape(parts.join(" "))}</div>`;
  }

  _renderCalories(nutritionEntity) {
    const t = this._t();
    const attrs = nutritionEntity?.attributes || {};
    const totals = attrs.totals || {};
    const goals = attrs.goals || {};
    const remaining = attrs.remaining || {};
    const value = this._number(totals.energy);
    const goal = this._number(goals.energy);
    let left = this._number(remaining.energy);

    if (!Number.isFinite(left) && Number.isFinite(value) && Number.isFinite(goal)) {
      left = goal - value;
    }

    const valueText = Number.isFinite(value) ? `${this._formatNumber(value)} kcal` : "–";
    const goalText = Number.isFinite(goal) ? this._formatNumber(goal) : "–";
    // The label follows the number as shown: a difference that rounds to 0 is
    // not "over".
    const rounded = Number.isFinite(left) ? Math.sign(left) * Math.round(Math.abs(left)) : NaN;
    const remainingText = Number.isFinite(rounded) ? this._formatNumber(Math.abs(rounded)) : "–";
    const remainingLabel = rounded < 0 ? t.over : t.remaining;

    return `
      <ha-card class="mfp-card calories-card" data-key="calories">
        <div class="calories-title-row">
          <img class="brand-icon" src="${HA_MFP_ICON_URL}" alt="MyFitnessPal">
          <div class="calories-title">${t.caloriesTitle}</div>
        </div>
        <div class="calories-line">
          <div><span class="main-value">${valueText}</span><span class="muted"> / ${goalText}</span></div>
          <div><span class="remaining-value">${remainingText}</span><span class="muted"> ${remainingLabel}</span></div>
        </div>
        ${this._progressBar(value, goal, "calories", true, t.caloriesTitle, "kcal")}
      </ha-card>`;
  }

  _macroBlock(label, value, goal, className) {
    const valueNumber = this._number(value);
    const goalNumber = this._number(goal);
    const valueText = Number.isFinite(valueNumber) ? `${this._formatNumber(valueNumber)} g` : "–";
    const goalText = Number.isFinite(goalNumber) ? this._formatNumber(goalNumber) : "–";

    return `
      <div class="macro-item" data-key="${className}">
        <div class="macro-title">${label}</div>
        <div class="macro-value">${valueText} <span>/ ${goalText}</span></div>
        ${this._progressBar(valueNumber, goalNumber, className, false, label, "g")}
      </div>`;
  }

  _renderMacros(nutritionEntity) {
    const t = this._t();
    const attrs = nutritionEntity?.attributes || {};
    const totals = attrs.totals || {};
    const goals = attrs.goals || {};

    return `
      <ha-card class="mfp-card macros-card" data-key="macros">
        <div class="macro-grid">
          ${this._macroBlock(t.carbohydrates, totals.carbohydrates, goals.carbohydrates, "carbs")}
          ${this._macroBlock(t.fat, totals.fat, goals.fat, "fat")}
          ${this._macroBlock(t.protein, totals.protein, goals.protein, "protein")}
        </div>
      </ha-card>`;
  }

  _smallValue(label, valueText, goalText = "", key = label) {
    return `
      <div class="small-item" data-key="${this._escape(key)}">
        <div class="small-title">${label}</div>
        <div class="small-value">${valueText}${goalText ? `<span>${goalText}</span>` : ""}</div>
      </div>`;
  }

  _renderSmallNutrients(nutritionEntity) {
    const t = this._t();
    const attrs = nutritionEntity?.attributes || {};
    const totals = attrs.totals || {};
    const goals = attrs.goals || {};

    const water = this._number(attrs.water_ml);
    const fiber = this._number(totals.fiber);
    const fiberGoal = this._number(goals.fiber);
    const sugar = this._number(totals.sugar);
    const sugarGoal = this._number(goals.sugar);

    const waterText = this._water(water);
    const fiberText = Number.isFinite(fiber) ? `${this._formatNumber(fiber, 1)} g` : "–";
    const fiberGoalText = Number.isFinite(fiberGoal) ? ` / ${this._formatNumber(fiberGoal)} g` : "";
    const sugarText = Number.isFinite(sugar) ? `${this._formatNumber(sugar, 1)} g` : "–";
    const sugarGoalText = Number.isFinite(sugarGoal) ? ` / ${this._formatNumber(sugarGoal)} g` : "";

    return `
      <ha-card class="mfp-card small-card" data-key="small">
        <div class="small-grid">
          ${this._smallValue(t.water, waterText, "", "water")}
          ${this._smallValue(t.fiber, fiberText, fiberGoalText, "fiber")}
          ${this._smallValue(t.sugar, sugarText, sugarGoalText, "sugar")}
        </div>
      </ha-card>`;
  }

  _renderNutritionDetails(nutritionEntity) {
    if (this._config?.show_nutrition_details === false) return "";

    const t = this._t();
    const totals = nutritionEntity?.attributes?.totals || {};
    const defs = [
      ["saturated_fat", t.saturatedFat, "g", 1],
      ["polyunsaturated_fat", t.polyunsaturatedFat, "g", 1],
      ["monounsaturated_fat", t.monounsaturatedFat, "g", 1],
      ["trans_fat", t.transFat, "g", 1],
      ["cholesterol", t.cholesterol, "mg", 0],
      ["sodium", t.sodium, "mg", 0],
      ["potassium", t.potassium, "mg", 0],
      ["added_sugars", t.addedSugars, "g", 1],
    ];

    const rows = defs.flatMap(([key, label, unit, decimals]) => {
      const value = this._number(totals[key]);
      if (!Number.isFinite(value)) return [];
      return [
        `<div class="nutrition-detail-row" data-key="${key}"><span>${label}</span><b>${this._formatNumber(value, decimals)} ${unit}</b></div>`,
      ];
    });

    if (!rows.length) return "";

    const expanded = this._nutritionDetailsExpanded;
    return `
      <ha-card class="mfp-card nutrition-details-card ${expanded ? "expanded" : ""}" data-key="nutrition-details">
        <button class="nutrition-details-toggle" type="button" data-action="toggle-nutrition-details" aria-expanded="${expanded}"${expanded ? ' aria-controls="mfp-nutrition-details-body"' : ""}>
          <span>${t.nutritionDetails}</span>
          <span class="nutrition-details-summary">${this._count(rows.length, t.nutrientValueOne, t.nutrientValueMany)}<span class="chevron" aria-hidden="true">⌄</span></span>
        </button>
        ${expanded ? `<div class="nutrition-details-body" id="mfp-nutrition-details-body">${rows.join("")}</div>` : ""}
      </ha-card>`;
  }

  _renderDiary(nutritionEntity) {
    const t = this._t();
    const entries = Array.isArray(nutritionEntity?.attributes?.entries)
      ? nutritionEntity.attributes.entries
      : [];
    const diaryAvailable = nutritionEntity?.diaryAvailable !== false;
    const groups = diaryAvailable ? this._groupMeals(entries) : [];
    const allExpanded = groups.length > 0 && groups.every((group) => this._expandedMeals.has(group.info.key));

    const rows = groups.map((group) => {
      const key = group.info.key;
      const expanded = this._expandedMeals.has(key);
      const energies = group.items
        .map((item) => this._number(item?.nutrients?.energy))
        .filter((value) => Number.isFinite(value));
      const mealKcalText = energies.length
        ? `${this._formatNumber(energies.reduce((sum, value) => sum + value, 0))} kcal`
        : "–";

      const foods = group.items.map((item, index) => {
        const kcal = this._number(item?.nutrients?.energy);
        const foodName = this._escape(item?.food || t.unknownFood);
        const brand = item?.brand ? this._escape(item.brand) : "";
        const portion = this._escape(this._portion(item));
        const meta = [brand, portion].filter(Boolean).join(" · ");
        const kcalText = Number.isFinite(kcal) ? `${this._formatNumber(kcal)} kcal` : "–";

        return `
          <div class="food-item" data-key="${this._escape(`food:${this._rowKey(item?.id, index)}`)}">
            <div class="food-copy">
              <div class="food-name">${foodName}</div>
              ${meta ? `<div class="food-meta">${meta}</div>` : ""}
            </div>
            <div class="food-kcal">${kcalText}</div>
          </div>`;
      }).join("");

      return `
        <div class="expand-row ${expanded ? "expanded" : ""}" data-key="${this._escape(`meal:${key}`)}">
          <button class="expand-head meal-toggle" type="button" data-meal-key="${this._escape(key)}" aria-expanded="${expanded}"${expanded ? ` aria-controls="${this._bodyId("meal", key)}"` : ""}>
            <span>${this._escape(group.info.label)}</span>
            <span class="summary-right">${mealKcalText} <span class="chevron" aria-hidden="true">⌄</span></span>
          </button>
          ${expanded ? `<div class="expand-body" id="${this._bodyId("meal", key)}">${foods}</div>` : ""}
        </div>`;
    }).join("");

    return `
      <ha-card class="mfp-card" data-key="diary">
        <div class="section-header">
          <span>${t.diary}</span>
          ${groups.length ? `<button class="header-action" type="button" data-action="toggle-all-meals">${allExpanded ? t.hideAll : t.showAll}</button>` : ""}
        </div>
        <div class="section-body">
          ${groups.length ? rows : `<div class="empty">${diaryAvailable ? t.noFood : t.diaryUnavailable}</div>`}
        </div>
      </ha-card>`;
  }

  _workoutSummary(item) {
    const t = this._t();
    const type = String(item?.type || "").toLowerCase();
    const strength = type === "strength";
    const parts = [];

    if (strength) {
      const sets = this._number(item?.sets);
      const reps = this._number(item?.reps_per_set);
      const weight = this._weight(item?.weight_kg);
      if (Number.isFinite(sets) && Number.isFinite(reps)) parts.push(`${this._formatNumber(sets)} × ${this._formatNumber(reps)}`);
      if (weight) parts.push(weight);
    } else {
      const minutes = this._number(item?.duration_minutes);
      const calories = this._number(item?.calories);
      if (Number.isFinite(minutes) && minutes > 0) parts.push(`${this._formatNumber(minutes)} min`);
      if (Number.isFinite(calories)) parts.push(`${this._formatNumber(calories)} kcal`);
    }

    return parts.join(" · ") || t.details;
  }

  _workoutDetails(item) {
    const t = this._t();
    const type = String(item?.type || "").toLowerCase();
    const strength = type === "strength";
    const rows = [];

    if (strength) {
      const sets = this._number(item?.sets);
      const reps = this._number(item?.reps_per_set);
      const totalReps = this._number(item?.total_reps);
      const weight = this._weight(item?.weight_kg);
      if (Number.isFinite(sets)) rows.push([t.sets, this._formatNumber(sets)]);
      if (Number.isFinite(reps)) rows.push([t.repsPerSet, this._formatNumber(reps)]);
      if (Number.isFinite(totalReps)) rows.push([t.totalReps, this._formatNumber(totalReps)]);
      if (weight) rows.push([t.weightPerSet, weight]);
    } else {
      const minutes = this._number(item?.duration_minutes);
      const calories = this._number(item?.calories);
      const mets = this._number(item?.mets);
      const start = this._time(item?.start_time);
      const avgHr = this._number(item?.avg_heart_rate);
      const maxHr = this._number(item?.max_heart_rate);
      if (Number.isFinite(minutes) && minutes > 0) rows.push([t.duration, `${this._formatNumber(minutes)} min`]);
      if (Number.isFinite(calories)) rows.push([t.calories, `${this._formatNumber(calories)} kcal`]);
      if (Number.isFinite(mets) && mets > 0) rows.push(["METS", this._formatNumber(mets, 2)]);
      if (start) rows.push([t.start, start]);
      if (Number.isFinite(avgHr)) rows.push([t.avgHeartRate, `${this._formatNumber(avgHr)} bpm`]);
      if (Number.isFinite(maxHr)) rows.push([t.maxHeartRate, `${this._formatNumber(maxHr)} bpm`]);
    }

    return rows
      .map(([label, value]) => `<div class="detail-row" data-key="${this._escape(label)}"><span>${this._escape(label)}</span><b>${this._escape(value)}</b></div>`)
      .join("");
  }

  _renderTraining(exerciseEntity) {
    const t = this._t();
    if (!exerciseEntity) {
      return `
      <ha-card class="mfp-card" data-key="training">
        <div class="section-header training-header">
          <span>${t.training}</span>
        </div>
        <div class="section-body">
          <div class="empty">${t.trainingUnavailable}</div>
        </div>
      </ha-card>`;
    }
    const attrs = exerciseEntity?.attributes || {};
    const entries = Array.isArray(attrs.entries) ? attrs.entries : [];
    const kcal = this._number(attrs.exercise_calories);
    const minutes = this._number(attrs.exercise_duration_minutes);
    const summary = [this._count(entries.length, t.workoutCountOne, t.workoutCountMany)];
    if (Number.isFinite(kcal)) summary.push(`${this._formatNumber(kcal)} kcal`);
    if (Number.isFinite(minutes) && minutes > 0) summary.push(`${this._formatNumber(minutes)} min`);

    const allExpanded = entries.length > 0 && entries.every((item, index) => {
      const key = this._rowKey(item?.id, index);
      return this._expandedWorkouts.has(key);
    });

    const rows = entries.map((item, index) => {
      const key = this._rowKey(item?.id, index);
      const expanded = this._expandedWorkouts.has(key);
      const type = String(item?.type || "").toLowerCase();
      const fallbackName = type === "strength" ? t.strength : t.workout;
      const name = this._escape(item?.name || fallbackName);

      return `
        <div class="expand-row ${expanded ? "expanded" : ""}" data-key="${this._escape(`workout:${key}`)}">
          <button class="expand-head workout-toggle" type="button" data-workout-key="${this._escape(key)}" aria-expanded="${expanded}"${expanded ? ` aria-controls="${this._bodyId("workout", key)}"` : ""}>
            <span class="workout-name">${name}</span>
            <span class="summary-right">${this._escape(this._workoutSummary(item))} <span class="chevron" aria-hidden="true">⌄</span></span>
          </button>
          ${expanded ? `<div class="training-body" id="${this._bodyId("workout", key)}">${this._workoutDetails(item)}</div>` : ""}
        </div>`;
    }).join("");

    return `
      <ha-card class="mfp-card" data-key="training">
        <div class="section-header training-header">
          <span>${t.training}</span>
          <div class="training-header-right">
            <span class="training-summary">${this._escape(summary.join(" · "))}</span>
            ${entries.length ? `<button class="header-action" type="button" data-action="toggle-all-workouts">${allExpanded ? t.hideAll : t.showAll}</button>` : ""}
          </div>
        </div>
        <div class="section-body">
          ${entries.length ? rows : `<div class="empty">${t.noTraining}</div>`}
        </div>
      </ha-card>`;
  }

  _styles() {
    return `
      :host {
        display: block;
        color: var(--primary-text-color);
        font-family: var(--ha-font-family-body, inherit);
      }

      .stack {
        display: grid;
        gap: 10px;
      }

      button:focus-visible {
        outline: 2px solid var(--primary-color);
        outline-offset: -2px;
      }

      .mfp-card {
        padding: 20px 22px 22px;
        border-radius: var(--ha-card-border-radius, 22px);
        background: var(--ha-card-background, var(--card-background-color, #fff));
        box-shadow: var(--ha-card-box-shadow, none);
      }

      .calories-card {
        padding: 26px 28px 24px;
        border-radius: var(--ha-card-border-radius, 28px);
      }

      .calories-title-row {
        display: flex;
        align-items: center;
        gap: 10px;
        margin-bottom: 18px;
      }

      .brand-icon {
        width: 30px;
        height: 30px;
        flex: 0 0 30px;
        object-fit: contain;
        border-radius: 7px;
      }

      .calories-title {
        font-size: 22px;
        font-weight: 500;
        margin: 0;
      }

      .calories-line {
        display: flex;
        align-items: flex-end;
        justify-content: space-between;
        gap: 18px;
        margin-bottom: 18px;
      }

      .main-value {
        font-size: 30px;
        font-weight: 700;
      }

      .remaining-value {
        font-size: 28px;
        font-weight: 700;
      }

      .muted {
        font-size: 22px;
        color: var(--secondary-text-color);
      }

      .track {
        position: relative;
        width: 100%;
        height: 14px;
        border-radius: 999px;
        overflow: hidden;
        background: color-mix(in srgb, var(--primary-text-color) 18%, transparent);
      }

      .fill,
      .overflow-fill {
        position: absolute;
        top: 0;
        bottom: 0;
        transition: width .35s ease;
      }

      .fill {
        left: 0;
        border-radius: inherit;
      }

      .overflow-fill {
        right: 0;
        box-sizing: border-box;
        border-radius: 0 999px 999px 0;
        box-shadow: -4px 0 0 var(--ha-card-background, var(--card-background-color, #fff));
      }

      .over-goal .fill {
        border-radius: 999px 0 0 999px;
      }

      .calories-fill { background: var(--mfp-calories-color, #18bdf2); }
      .carbs-fill { background: var(--mfp-carbs-color, #00c9bd); }
      .fat-fill { background: var(--mfp-fat-color, #cc62df); }
      .protein-fill { background: var(--mfp-protein-color, #ffac18); }

      .calories-overflow {
        background: repeating-linear-gradient(
          135deg,
          var(--mfp-calories-color, #18bdf2) 0 6px,
          color-mix(in srgb, var(--mfp-calories-color, #18bdf2) 22%, var(--ha-card-background, var(--card-background-color, #fff))) 6px 12px
        );
      }

      .carbs-overflow {
        background: repeating-linear-gradient(
          135deg,
          var(--mfp-carbs-color, #00c9bd) 0 6px,
          color-mix(in srgb, var(--mfp-carbs-color, #00c9bd) 22%, var(--ha-card-background, var(--card-background-color, #fff))) 6px 12px
        );
      }

      .fat-overflow {
        background: repeating-linear-gradient(
          135deg,
          var(--mfp-fat-color, #cc62df) 0 6px,
          color-mix(in srgb, var(--mfp-fat-color, #cc62df) 22%, var(--ha-card-background, var(--card-background-color, #fff))) 6px 12px
        );
      }

      .protein-overflow {
        background: repeating-linear-gradient(
          135deg,
          var(--mfp-protein-color, #ffac18) 0 6px,
          color-mix(in srgb, var(--mfp-protein-color, #ffac18) 22%, var(--ha-card-background, var(--card-background-color, #fff))) 6px 12px
        );
      }

      .macros-card {
        padding: 24px 26px 26px;
        border-radius: var(--ha-card-border-radius, 28px);
      }

      .macro-grid,
      .small-grid {
        display: grid;
        grid-template-columns: repeat(3, minmax(0, 1fr));
        gap: 22px;
      }

      .macro-title,
      .small-title {
        font-size: var(--ha-font-size-l, 16px);
        color: var(--secondary-text-color);
        margin-bottom: 7px;
      }

      .macro-value,
      .small-value {
        font-size: var(--ha-font-size-xl, 20px);
        font-weight: 700;
        white-space: nowrap;
      }

      .macro-value {
        margin-bottom: 16px;
      }

      .macro-value span,
      .small-value span {
        font-weight: 400;
        color: var(--secondary-text-color);
      }

      .small-card {
        padding: 20px 26px;
      }

      .nutrition-details-card {
        padding: 0;
        overflow: hidden;
      }

      .nutrition-details-toggle {
        appearance: none;
        width: 100%;
        border: 0;
        background: transparent;
        color: inherit;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 16px;
        padding: 18px 24px;
        cursor: pointer;
        text-align: left;
        font: inherit;
        font-size: 18px;
        font-weight: 600;
      }

      .nutrition-details-card.expanded .nutrition-details-toggle {
        border-bottom: 1px solid var(--divider-color, color-mix(in srgb, var(--primary-text-color) 14%, transparent));
      }

      .nutrition-details-summary {
        flex: 0 0 auto;
        font-size: 13px;
        font-weight: 500;
        color: var(--secondary-text-color);
        white-space: nowrap;
      }

      .nutrition-details-body {
        padding: 4px 24px 16px;
      }

      .nutrition-detail-row {
        display: flex;
        justify-content: space-between;
        gap: 16px;
        padding: 7px 0;
        font-size: 15px;
      }

      .nutrition-detail-row + .nutrition-detail-row {
        border-top: 1px solid var(--divider-color, color-mix(in srgb, var(--primary-text-color) 14%, transparent));
      }

      .nutrition-detail-row span {
        color: var(--secondary-text-color);
      }

      .nutrition-detail-row b {
        font-weight: 600;
        white-space: nowrap;
      }

      .section-header {
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 16px;
        margin-bottom: 12px;
        font-size: var(--ha-font-size-xl, 20px);
        font-weight: 600;
      }

      .header-action {
        appearance: none;
        border: 0;
        background: transparent;
        color: var(--primary-color);
        font: inherit;
        font-size: var(--ha-font-size-m, 14px);
        font-weight: 500;
        padding: 5px 2px;
        cursor: pointer;
      }

      .training-header-right {
        min-width: 0;
        display: flex;
        align-items: center;
        justify-content: flex-end;
        gap: 12px;
      }

      .training-summary {
        font-size: 13px;
        font-weight: 400;
        color: var(--secondary-text-color);
        white-space: nowrap;
      }

      .expand-row {
        border-radius: 15px;
        background: color-mix(in srgb, var(--primary-text-color) 4.5%, transparent);
        overflow: hidden;
      }

      .expand-row + .expand-row {
        margin-top: 10px;
      }

      .expand-head {
        appearance: none;
        width: 100%;
        border: 0;
        background: transparent;
        color: inherit;
        display: flex;
        align-items: center;
        justify-content: space-between;
        gap: 14px;
        padding: 15px 16px;
        cursor: pointer;
        text-align: left;
        font: inherit;
        font-size: var(--ha-font-size-l, 16px);
        font-weight: 600;
      }

      .expanded .expand-head {
        border-bottom: 1px solid var(--divider-color, color-mix(in srgb, var(--primary-text-color) 14%, transparent));
      }

      .summary-right {
        flex: 0 0 auto;
        font-size: var(--ha-font-size-m, 14px);
        font-weight: 500;
        color: var(--secondary-text-color);
        white-space: nowrap;
      }

      .chevron {
        display: inline-block;
        margin-left: 7px;
        opacity: .45;
        transition: transform .16s ease;
      }

      .expanded .chevron {
        transform: rotate(180deg);
      }

      .workout-name {
        min-width: 0;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }

      .expand-body {
        padding: 2px 16px 10px;
      }

      .food-item {
        display: flex;
        align-items: flex-start;
        justify-content: space-between;
        gap: 16px;
        padding: 11px 0;
      }

      .food-item + .food-item,
      .detail-row + .detail-row {
        border-top: 1px solid var(--divider-color, color-mix(in srgb, var(--primary-text-color) 10%, transparent));
      }

      .food-copy {
        min-width: 0;
        text-align: left;
      }

      .food-name {
        font-size: 15px;
        font-weight: 500;
        overflow: hidden;
        text-overflow: ellipsis;
        white-space: nowrap;
      }

      .food-meta {
        margin-top: 3px;
        font-size: 13px;
        color: var(--secondary-text-color);
      }

      .food-kcal {
        font-size: var(--ha-font-size-m, 14px);
        color: var(--secondary-text-color);
        white-space: nowrap;
      }

      .training-body {
        padding: 5px 16px 10px;
      }

      .detail-row {
        display: flex;
        justify-content: space-between;
        gap: 16px;
        padding: 7px 0;
        font-size: var(--ha-font-size-m, 14px);
      }

      .detail-row span {
        color: var(--secondary-text-color);
      }

      .detail-row b {
        font-weight: 600;
        white-space: nowrap;
      }

      .empty {
        color: var(--secondary-text-color);
        padding: 8px 0;
      }

      .notice {
        padding: 0 6px;
        font-size: 13px;
        color: var(--secondary-text-color);
      }

      .config-error,
      .state-message {
        padding: 20px 22px;
      }

      .config-error {
        color: var(--error-color, #db4437);
      }

      .state-message {
        color: var(--secondary-text-color);
      }

      @media (max-width: 520px) {
        .calories-card {
          padding: 24px 22px 22px;
        }

        .main-value {
          font-size: 27px;
        }

        .remaining-value {
          font-size: 25px;
        }

        .muted {
          font-size: 18px;
        }

        .macro-grid,
        .small-grid {
          gap: 12px;
        }

        .macro-title,
        .small-title {
          font-size: var(--ha-font-size-m, 14px);
        }

        .macro-value,
        .small-value {
          font-size: 18px;
        }
      }

      @media (max-width: 430px) {
        .mfp-card {
          padding: 18px 16px 20px;
        }

        .calories-card {
          padding: 22px 18px 20px;
        }

        .brand-icon {
          width: 28px;
          height: 28px;
          flex-basis: 28px;
        }

        .calories-title {
          font-size: var(--ha-font-size-xl, 20px);
        }

        .calories-line {
          gap: 10px;
        }

        .main-value {
          font-size: 24px;
        }

        .remaining-value {
          font-size: 22px;
        }

        .muted {
          font-size: var(--ha-font-size-l, 16px);
        }

        .macros-card {
          padding: 20px 16px 22px;
        }

        .macro-grid,
        .small-grid {
          gap: 10px;
        }

        .macro-title,
        .small-title {
          font-size: 13px;
        }

        .macro-value,
        .small-value {
          font-size: var(--ha-font-size-l, 16px);
        }

        .track {
          height: 11px;
        }

        .small-card {
          padding: 18px 16px;
        }

        .nutrition-details-toggle {
          padding: 16px;
          gap: 10px;
          font-size: 17px;
        }

        .nutrition-details-body {
          padding: 4px 16px 14px;
        }

        .section-header {
          gap: 10px;
        }

        .training-header-right {
          gap: 8px;
        }

        .training-summary {
          display: none;
        }

        .expand-head {
          padding: 14px 13px;
        }

        .summary-right {
          font-size: 13px;
        }
      }
    `;
  }

  _render() {
    if (!this.shadowRoot || !this._config) return;

    const t = this._t();
    const state = (className, message) => {
      this._paint(`<ha-card class="${className}" data-key="state">${message}</ha-card>`);
    };

    if (this._error) {
      const messages = {
        unknown_command: t.notSetUp,
        not_found: t.noAccount,
        ambiguous: t.severalAccounts,
      };
      state("config-error", messages[this._error.code] || t.feedError);
      return;
    }
    if (!this._message || typeof this._message !== "object") {
      state("state-message", t.loading);
      return;
    }
    if (this._message.version !== 1) {
      // A feed this card does not know: better to say so than to guess.
      state("config-error", t.cardTooOld);
      return;
    }
    // ok false is the integration saying its sensors are unavailable: what it
    // still holds is from before, and the card does not show it as current.
    if (this._message.ok === false || this._message.date === null || this._message.date === undefined) {
      state("state-message", t.noData);
      return;
    }

    const nutritionEntity = this._nutritionView();
    const exerciseEntity = this._exerciseView();
    const renderers = {
      calories: () => this._renderCalories(nutritionEntity),
      macros: () => this._renderMacros(nutritionEntity),
      nutrients: () => this._renderSmallNutrients(nutritionEntity),
      details: () => this._renderNutritionDetails(nutritionEntity),
      diary: () => this._renderDiary(nutritionEntity),
      training: () => this._renderTraining(exerciseEntity),
    };
    const body = (this._sections || resolveSections(this._config)).map((name) => renderers[name]()).join("");

    this._paint(`<div class="stack" data-key="stack">${this._renderNotice()}${body}</div>`);
  }

  // Puts the markup into the live shadow DOM by patching it, so nodes that
  // did not change stay (and keep focus, scroll and selection). The style
  // element is made once. The markup is parsed in a detached template and
  // never assigned to a live node.
  _paint(markup) {
    const root = this.shadowRoot;
    if (!this._styleElement) {
      this._styleElement = this.ownerDocument.createElement("style");
      this._styleElement.textContent = this._styles();
      root.appendChild(this._styleElement);
    }

    const template = this.ownerDocument.createElement("template");
    template.innerHTML = markup;

    const focused = root.activeElement;
    this._morph(root, template.content, this._styleElement);
    if (focused && focused.isConnected && root.activeElement !== focused) focused.focus();
  }

  // The key of a node, or null when it has none. Keyed nodes are matched by
  // key, the others by position among the other unkeyed nodes.
  _keyOf(node) {
    if (node.nodeType !== 1) return null;
    for (const [attribute, prefix] of [
      ["data-key", "k:"],
      ["data-meal-key", "m:"],
      ["data-workout-key", "w:"],
    ]) {
      const value = node.getAttribute(attribute);
      if (value !== null) return prefix + value;
    }
    return null;
  }

  _sameKind(a, b) {
    return a.nodeType === b.nodeType && (a.nodeType !== 1 || a.localName === b.localName);
  }

  // Makes the children of `parent` match those of `source`, reusing nodes
  // where it can. A node in `source` with a key takes the old child with the
  // same key and tag; one without takes the next old child without a key, if
  // it is the same kind of node. Anything else is created from `source` or,
  // if left over, removed. `ignore` is a child of `parent` to leave alone,
  // and to keep first.
  _morph(parent, source, ignore = null) {
    const olds = [...parent.childNodes].filter((node) => node !== ignore);
    const keyed = new Map();
    const loose = [];
    for (const node of olds) {
      const key = this._keyOf(node);
      if (key === null) loose.push(node);
      else if (!keyed.has(key)) keyed.set(key, node);
    }

    const used = new Set();
    const result = [];
    let next = 0;
    for (const wanted of source.childNodes) {
      const key = this._keyOf(wanted);
      let match = null;
      if (key !== null) {
        const candidate = keyed.get(key);
        if (candidate && this._sameKind(candidate, wanted)) {
          match = candidate;
          keyed.delete(key);
        }
      } else if (next < loose.length) {
        const candidate = loose[next++];
        if (this._sameKind(candidate, wanted)) match = candidate;
      }

      if (match) {
        this._patch(match, wanted);
        used.add(match);
        result.push(match);
      } else {
        result.push(parent.ownerDocument.importNode(wanted, true));
      }
    }

    for (const node of olds) {
      if (!used.has(node)) parent.removeChild(node);
    }

    let reference = ignore ? ignore.nextSibling : parent.firstChild;
    for (const node of result) {
      if (node === reference) reference = reference.nextSibling;
      else parent.insertBefore(node, reference);
    }
  }

  // Makes `node` match `wanted`, which is the same kind of node.
  _patch(node, wanted) {
    if (node.nodeType !== 1) {
      if (node.data !== wanted.data) node.data = wanted.data;
      return;
    }

    for (const name of node.getAttributeNames()) {
      if (!wanted.hasAttribute(name)) node.removeAttribute(name);
    }
    for (const name of wanted.getAttributeNames()) {
      const value = wanted.getAttribute(name);
      if (node.getAttribute(name) !== value) node.setAttribute(name, value);
    }
    this._morph(node, wanted);
  }

  // An id for a body that a button controls. It comes from a counter, not
  // from the key (which is text from MyFitnessPal), and is the same for the
  // same key for as long as the card lives.
  _bodyId(kind, key) {
    if (!this._bodyIds) this._bodyIds = new Map();
    const name = `${kind}:${key}`;
    if (!this._bodyIds.has(name)) this._bodyIds.set(name, `mfp-${kind}-${this._bodyIds.size + 1}`);
    return this._bodyIds.get(name);
  }

  _handleClick(event) {
    const path = event.composedPath();
    const target = path.find((node) => node instanceof HTMLElement);
    if (!target) return;

    const actionButton = target.closest?.("[data-action]");
    if (actionButton) {
      const action = actionButton.dataset.action;
      if (action === "toggle-nutrition-details") {
        this._nutritionDetailsExpanded = !this._nutritionDetailsExpanded;
        this._render();
        return;
      }
      if (action === "toggle-all-meals") {
        this._toggleAllMeals();
        return;
      }
      if (action === "toggle-all-workouts") {
        this._toggleAllWorkouts();
        return;
      }
    }

    const mealButton = target.closest?.("[data-meal-key]");
    if (mealButton) {
      const key = mealButton.dataset.mealKey;
      if (this._expandedMeals.has(key)) this._expandedMeals.delete(key);
      else this._expandedMeals.add(key);
      this._render();
      return;
    }

    const workoutButton = target.closest?.("[data-workout-key]");
    if (workoutButton) {
      const key = workoutButton.dataset.workoutKey;
      if (this._expandedWorkouts.has(key)) this._expandedWorkouts.delete(key);
      else this._expandedWorkouts.add(key);
      this._render();
    }
  }

  _toggleAllMeals() {
    const nutritionEntity = this._nutritionView();
    const entries =
      nutritionEntity && nutritionEntity.diaryAvailable ? nutritionEntity.attributes.entries : [];
    const groups = this._groupMeals(entries);
    const allExpanded = groups.length > 0 && groups.every((group) => this._expandedMeals.has(group.info.key));

    if (allExpanded) this._expandedMeals.clear();
    else this._expandedMeals = new Set(groups.map((group) => group.info.key));

    this._render();
  }

  _toggleAllWorkouts() {
    const exerciseEntity = this._exerciseView();
    const entries = Array.isArray(exerciseEntity?.attributes?.entries)
      ? exerciseEntity.attributes.entries
      : [];
    const keys = entries.map((item, index) => this._rowKey(item?.id, index));
    const allExpanded = keys.length > 0 && keys.every((key) => this._expandedWorkouts.has(key));

    if (allExpanded) this._expandedWorkouts.clear();
    else this._expandedWorkouts = new Set(keys);

    this._render();
  }
}

if (!customElements.get("ha-myfitnesspal-card")) {
  customElements.define("ha-myfitnesspal-card", HAMyFitnessPalCard);
}

window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === "ha-myfitnesspal-card")) {
  window.customCards.push({
    type: "ha-myfitnesspal-card",
    name: "MyFitnessPal",
    description: "Read-only MyFitnessPal nutrition diary and exercise dashboard for Home Assistant.",
    preview: true,
    documentationURL: "https://github.com/sharpsan/HA-MyFitnessPal#first-party-ha-myfitnesspal-card",
  });
}

console.info(`%c HA-MyFitnessPal Card ${HA_MFP_CARD_VERSION} `, "color: #18bdf2; font-weight: 700;");
