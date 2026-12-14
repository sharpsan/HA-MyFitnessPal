# HA-MyFitnessPal

A Home Assistant custom integration for MyFitnessPal. It exposes the current day's food diary, nutrient totals, nutrient goals, water and exercise as sensors, and bundles a Lovelace card.

- **Read-only.** It makes no write requests to MyFitnessPal and has no service or entity that could.
- **Unofficial.** It authenticates with your MyFitnessPal credentials through [`mfp-api`](https://github.com/Rift-Walker/mfp-api), a third-party client for the API the MyFitnessPal mobile app uses. It is not affiliated with MyFitnessPal and can break when that API changes.
- **Requires Home Assistant 2025.3.0 or later.**

Contents: [Installation](#installation) · [Configuration](#configuration) · [Entities](#entities) · [Card](#card) · [Options](#options) · [Request behavior](#request-behavior) · [Multiple accounts](#multiple-accounts) · [Websocket API](#websocket-api) · [Troubleshooting](#troubleshooting) · [Privacy](#privacy) · [Development](#development) · [Credits and license](#credits-and-license)

## Installation

### HACS

1. In HACS, open the menu and select **Custom repositories**.
2. Add `https://github.com/sharpsan/HA-MyFitnessPal` with type **Integration**.
3. Download **HA-MyFitnessPal**.
4. Restart Home Assistant.

If the original HA-MyFitnessPal repository is installed through HACS, remove it from HACS first. Both install to the same directory, so only one can be managed by HACS. If removing it also removes the configured account, add the account again after installing this repository; entities that get the same entity IDs keep their history.

### Manual

Copy `custom_components/myfitnesspal` to `/config/custom_components/myfitnesspal` and restart Home Assistant.

## Configuration

1. Open **Settings → Devices & services → Add integration** and select **MyFitnessPal**.
2. Enter your MyFitnessPal email or username and password.

The password is used for the initial sign-in only and is not stored. The config entry stores the username, the MyFitnessPal user ID and a refresh token.

If MyFitnessPal rejects the token later, Home Assistant starts a reauthentication flow. It accepts only the same account.

Each account gets one device. The first is named `MyFitnessPal`; further accounts are `MyFitnessPal 2`, `MyFitnessPal 3` and so on. Entity names are translated (English and Swedish), and entity IDs derive from the names in the language active when the entities were created. This document uses the English names.

## Entities

### Sensors

| Entity | Description | Unit | Enabled by default |
| --- | --- | --- | --- |
| Calories | Energy consumed today | kcal | Yes |
| Carbohydrates, Protein, Fat, Fiber, Sugar | Consumed today | g | Yes |
| Calorie goal | Today's effective calorie goal (see [Goals](#goals)) | kcal | Yes |
| Calories remaining | Calorie goal minus calories consumed; negative when exceeded | kcal | Yes |
| Water | Water logged today | mL | Yes |
| Nutrition diary | Number of food entries today; entries and totals as attributes | none | Yes |
| Exercise calories | Energy of today's exercise entries, excluding partner calorie adjustments | kcal | Yes |
| Exercise duration | Total duration of today's exercise entries that have one | min | Yes |
| Exercise diary | Number of exercise entries today; entries as attributes | none | Yes |
| Saturated fat, Polyunsaturated fat, Monounsaturated fat, Trans fat, Added sugars | Consumed today | g | No |
| Cholesterol, Sodium, Potassium | Consumed today | mg | No |
| Carbohydrates goal, Protein goal, Fat goal | Today's effective goal | g | No |
| Carbohydrates remaining, Protein remaining, Fat remaining | Goal minus consumed; negative when exceeded | g | No |

Disabled entities use data that is already fetched; enabling them adds no requests.

A **Refresh** button entity triggers an update on demand (see [Options](#options)).

### States

| Condition | State |
| --- | --- |
| Nothing logged today | Every nutrient sensor is `0`; remaining equals the goal |
| A logged food has no value for a nutrient | `unknown` for that nutrient (an explicit zero stays `0`) |
| MyFitnessPal has no goal for a nutrient | Goal sensor `unknown` |
| No goals held (not read yet, or last successful read older than 12 hours) | Goal and remaining sensors `unavailable` |
| Diary or water request failed | Dependent sensors keep the last value from the same day for up to 1 hour, then `unavailable` |
| Goals request failed | The last goals are used for up to 12 hours, evaluated against today's date, then `unavailable` |

Food and exercise come from one diary request, so they fail together. A failed request never produces a zero.

### Goals

When MyFitnessPal is configured to add exercise energy to the daily budget, the integration applies the same adjustment: effective goal = base goal + exercise calories + partner calorie adjustments. A negative adjustment (for example from Garmin Connect) lowers the goal. Carbohydrate, fat and protein goals are adjusted using MyFitnessPal's exercise percentages. Adjusted goals are clamped at zero. A goal defined for a weekday applies on that weekday.

The `goal_adjustment` attribute reports the outcome:

| Value | Meaning |
| --- | --- |
| `applied` | The setting is on and the day's exercise energy is known. |
| `off` | The setting is off; goals are the base goals. |
| `unknown` | The setting or the day's exercise energy could not be determined; goals are the base goals. |

Energy is accepted in kilocalories or kilojoules (converted). Any other unit is treated as unknown.

### Attributes

| Entity | Attributes |
| --- | --- |
| Nutrient sensors | `date`, `goal_source`, and when known `base_goal`, `goal`, `goal_adjustment`, `remaining`, `percent_of_goal` |
| Calorie goal | `date`, `base_goal`, `goal_adjustment`, `goal_source` |
| Other goal and remaining sensors, Water, Exercise calories, Exercise duration | `date` |
| Nutrition diary | `date`, `entries`, `totals`, `base_goals`, `goals`, `goal_source`, `goal_adjustment_calories`, `goal_adjustment`, `remaining`, `water_ml` |
| Exercise diary | `date`, `entries`, `calorie_adjustments`, `exercise_calories`, `exercise_duration_minutes`, `goal_adjustment_calories` |

- `goal_source` is `default`, `daily` (a weekday-specific goal) or `unavailable`.
- `goals`, `base_goals` and `remaining` are keyed by nutrient (`energy`, `carbohydrates`, `protein`, `fat`, and others MyFitnessPal supplies).
- `goal_adjustment_calories` is the sum of exercise calories and partner calorie adjustments applied to the goals.
- `entries` (both diary sensors) and `calorie_adjustments` are excluded from the recorder because they are large and change on every update. They remain available to templates and automations. Dashboards should use the [websocket API](#websocket-api).
- Exercise entries are separated into exercise and partner calorie adjustments. Cardio entries can include duration, energy, start time, METs and heart rate. Strength entries include sets, repetitions and weight, normalized to kilograms with the original value and unit retained. See [`docs/read-only-api-scope.md`](docs/read-only-api-scope.md).

## Card

The integration serves and registers its own Lovelace card. No dashboard resource and no other custom card is required. The card reads from the [websocket API](#websocket-api) and needs no entity IDs.

Add it from the dashboard editor (**Add card → MyFitnessPal**) or in YAML:

```yaml
type: custom:ha-myfitnesspal-card
```

It shows calories (consumed, goal, remaining or over), macro bars against the effective goals, water, fiber and sugar, a collapsible section for other reported nutrients, the food diary grouped by meal, and the day's workouts. Meals and workouts expand to show details. A bar that exceeds its goal shows a striped overflow segment.

Units and formats follow Home Assistant: strength weight uses the configured mass unit, water is shown in US fluid ounces under the US customary system, and times use the configured time zone and 12/24-hour format.

All options are optional. The visual editor covers `entry_id`, `language` and `sections`; the other two are YAML-only.

| Option | Description |
| --- | --- |
| `entry_id` | Config entry ID of the account to show. Required only when several accounts are loaded. The visual editor lists them. |
| `language` | `en` or `sv`. Default: Swedish when Home Assistant is set to Swedish, otherwise English. |
| `sections` | Ordered list from `calories`, `macros`, `nutrients` (water, fiber, sugar), `details` (other nutrients), `diary`, `training`. Unknown names are ignored and duplicates count once. An empty list, or one containing only sections disabled by the two options below, shows the default set. Default: all, in this order. |
| `show_training` | `false` hides the exercise section. Default `true`. |
| `show_nutrition_details` | `false` hides the other-nutrients section. Default `true`. |

```yaml
type: custom:ha-myfitnesspal-card
language: en
sections: [calories, diary, macros]
```

See also [`examples/lovelace-ha-myfitnesspal-card.yaml`](examples/lovelace-ha-myfitnesspal-card.yaml). The `nutrition_entity` and `exercise_entity` options of earlier versions are ignored.

### Status messages

- A placeholder message replaces the day while the card waits for data, when no account is loaded, when several accounts are loaded and none is selected, and when the integration holds no data.
- A section whose data is unknown says so instead of rendering as empty.
- One notice line appears above the day when data is stale or missing: updates are paused until a given time, some values are from an earlier read, or some values are absent.
- When the latest update failed completely, the card shows "No data from MyFitnessPal right now." instead of the previous day's data.
- When the feed reports a version the card does not support, the card asks for a page reload.
- When the websocket subscription fails, the card retries every 30 seconds. This sends nothing to MyFitnessPal.

### Theming

Typography, text colors, dividers, background, border radius and focus outline come from the active theme. Bar colors are set by these CSS custom properties, which a theme or card-mod can override:

| Property | Default | Bar |
| --- | --- | --- |
| `--mfp-calories-color` | `#18bdf2` | Calories |
| `--mfp-carbs-color` | `#00c9bd` | Carbohydrates |
| `--mfp-fat-color` | `#cc62df` | Fat |
| `--mfp-protein-color` | `#ffac18` | Protein |

### Screenshots

Taken with version 0.4.0; the card has changed slightly since.

| Swedish | English |
| --- | --- |
| <img src="examples/ha-myfitnesspal_se.png" alt="HA-MyFitnessPal card in Swedish" width="420"> | <img src="examples/ha-myfitnesspal_en.png" alt="HA-MyFitnessPal card in English" width="420"> |

## Options

**Settings → Devices & services → MyFitnessPal → Configure.**

| Option | Description |
| --- | --- |
| Minutes between updates | 15, 30 or 60. Default 15, which is also the minimum polling interval. |
| Update hourly from 00:00 to 06:00 | Default on. Between 00:00 and 06:00 in Home Assistant's time zone the interval is 60 minutes; the first daytime update runs at 06:00 or within one interval after it. No effect when the interval is already 60. |

Changing an option does not reload the entry or send a request. It takes effect at the next scheduled update.

Two updates run outside the schedule, subject to the same limits as any other:

- **Midnight refresh.** One update at 00:00:30 local time, so the previous day's totals are replaced promptly.
- **Refresh button.** Requests the diary, water and goals immediately. It is limited to once per minute; an earlier press raises an error stating the remaining seconds and sends nothing. While updates are paused it raises an error stating when they resume. Both error messages are English-only.

## Request behavior

The integration polls your own account and is designed to send few requests, and fewer after an error.

- **Per update:** two requests, sent consecutively: the diary (food and exercise) and water.
- **Goals:** read at startup and then at most every 6 hours, as a third request. The Refresh button reads them immediately. A failed goals request is retried after 1 hour. A goal changed in MyFitnessPal can therefore take up to 6 hours to appear unless you press Refresh.
- **Token renewal:** approximately hourly, against MyFitnessPal's identity server.
- **Rate limit:** at most one update per minute per account, and one update at a time, regardless of the trigger (schedule, Refresh button, midnight refresh, `homeassistant.update_entity`). The first update of a new day is exempt.
- **Reload:** within one minute of the last update a reload sends no request and restores the previous data, unless that update failed completely, in which case setup is retried. After that it requests only what is due (goals are not re-read within their 6 hours). The first request after a reload renews the token, which costs two requests to the identity server. A reload waits for an update in progress, and preserves active pauses, the goals retry delay and a rejected sign-in.
- **Restart:** no state is persisted. After a restart the integration signs in, reads everything once, and any active pause is discarded.

Error handling:

| Condition | Behavior |
| --- | --- |
| HTTP 429 or 403 | All requests pause for at least 1 hour, or for the `Retry-After` period, up to 24 hours. The pause applies to every account. Sensors keep same-day values for up to 1 hour (goals up to 12), then become unavailable until the pause ends. If only the water request receives it, only water pauses. |
| No response from any request (outage) | The account pauses for 14 minutes, including across setup retries. |
| HTTP 401 on the diary request, or a rejected token renewal | Requests stop for that account until reauthentication completes. |
| HTTP 401 on the goals request after a successful diary request | Treated as a failed goals request; no reauthentication. |
| Water request rejected or unusable | Water is retried after 1 hour; no reauthentication. |
| Goals request failed | Retried after 1 hour. The held goals are used for up to 12 hours. Goals that were due but skipped because the diary request failed are requested at the next update that sends requests. |
| Network failure during token renewal | The remaining requests of that update are skipped, since each would repeat the renewal. |
| Update failed completely | Sensors become unavailable; previous data is not presented as current. A further update within the same minute fails without sending requests. |

Network errors, timeouts and server errors never trigger reauthentication. If the system clock is set back, the one-minute limit is treated as elapsed.

[`docs/read-only-api-scope.md`](docs/read-only-api-scope.md) lists the requests made and those deliberately not made.

## Multiple accounts

Add the integration again and sign in with another account. An account that is already configured is rejected; when the entered username matches a configured one, this happens before any request is sent.

- Each account has its own device, entities, options, Refresh button and diagnostics. The first account keeps the device name `MyFitnessPal`, so its entity IDs are stable. The sign-in name is never used in a device name or entity ID.
- Each account sends its own requests and has its own one-minute limit and outage pause.
- An HTTP 429 or 403 pause applies to all accounts.
- A rejected sign-in affects only that account.
- The card shows one account; select it with `entry_id` or in the visual editor.

## Websocket API

The integration publishes the current day's data over Home Assistant's websocket API for custom cards. Subscribing sends no request to MyFitnessPal: it delivers the data already held, once immediately and again after each update.

| Command | Access | Description |
| --- | --- | --- |
| `myfitnesspal/accounts` | Administrators | Returns `{"accounts": [{"entry_id": "...", "title": "..."}]}` for each loaded account, sorted by title. The title is the sign-in name. Other users receive `unauthorized`. |
| `myfitnesspal/subscribe` | Any authenticated user | Optional `entry_id`. Returns a result, then one `event` immediately and one after each update, until unsubscribed. Errors: `not_found` (unknown or unloaded `entry_id`, or no loaded account), `ambiguous` (several accounts loaded and no `entry_id`). |

```javascript
const unsubscribe = await hass.connection.subscribeMessage(
  (day) => console.log(day.totals, day.goals),
  { type: "myfitnesspal/subscribe" }
);
```

Event payload:

```json
{
  "version": 1,
  "entry_id": "0123456789abcdef",
  "date": "2026-03-10",
  "ok": true,
  "waiting_until": null,
  "sources": {
    "diary": {"ok": true, "stale": false, "error": null, "updated": "2026-03-10T12:00:00+00:00"},
    "goals": {"ok": true, "stale": false, "error": null, "updated": "2026-03-10T12:00:00+00:00"},
    "water": {"ok": false, "stale": true, "error": "unavailable", "updated": "2026-03-10T11:45:00+00:00"}
  },
  "totals": {"energy": 450.0},
  "goals": {"energy": 2000.0},
  "base_goals": {"energy": 2000.0},
  "remaining": {"energy": 1550.0},
  "goal_adjustment": "off",
  "goal_source": "default",
  "water_ml": 500.0,
  "has_diary": true,
  "meals": [
    {"name": "Breakfast", "calories": 450.0, "entries": [{"id": "...", "meal": "Breakfast", "food": "Example Oats", "...": "..."}]}
  ],
  "exercise": {"entries": [], "calorie_adjustments": [], "calories": 0.0, "duration_minutes": 0.0}
}
```

| Field | Notes |
| --- | --- |
| `version` | Currently `1`. A client that does not recognize the version should not interpret the payload. |
| `ok` | `true` when the latest update succeeded and data is held. When `false`, the latest update failed completely and the remaining fields are not current. |
| `date` | `null` when no data is held; `sources`, `totals`, `goals`, `base_goals` and `remaining` are then empty. |
| `waiting_until` | Time at which updates resume while all requests are paused; otherwise `null`. |
| `sources` | Per source (`diary`, `goals`, `water`): whether the latest request succeeded (`ok`), whether the value is an earlier one retained from the same day (`stale`), the error kind (`error`) and the time of the read (`updated`). |
| `has_diary` | `true` when a diary is available, current or retained. When `false`, `meals` is empty. |
| `meals` | In order of first appearance in the diary. `entries` are the same objects as the Nutrition diary sensor's `entries` attribute. `calories` is the meal's energy sum, or `null` when no entry has an energy value. An unnamed meal has the name `""`. |
| `exercise` | `null` when exercise data is unknown. Otherwise the exercise entries, the partner calorie adjustments, total calories (`null` when unknown) and total minutes (`0` when no entry has a usable duration). |

When the config entry is unloaded, for example during a reload, subscribers receive one event with `ok` `false` and no data. The subscription persists and events resume when the entry is loaded again.

## Troubleshooting

**Diagnostics:** **Settings → Devices & services → MyFitnessPal → ⋮ → Download diagnostics**. The integration's section contains versions, options, the status of each request, pause state and the shape of the data (counts and key names). It contains no tokens, names, dates of diary entries or values. It does include the time of the last update. Home Assistant adds its own sections to the file, including the system time zone and the list of installed custom integrations; review them before posting the file publicly.

| Symptom | Cause and action |
| --- | --- |
| Home Assistant requests reauthentication | MyFitnessPal rejected the stored token. Sign in with the same account. No requests are sent until you do. |
| "Could not connect to MyFitnessPal" during sign-in | The server was unreachable, or the sign-in returned something other than a success or a credential rejection (for example an additional step the integration cannot complete). The Home Assistant log contains a `Signing in to MyFitnessPal failed` line with the reason. Verify that the credentials work in MyFitnessPal's own app, then retry later. |
| "This MyFitnessPal account is already configured" | The entered username, or the account behind it, is already configured. To sign in again, use the reauthentication prompt for that account. |
| "MyFitnessPal is limiting sign-ins right now" | The identity server returned a rate-limit response. Retry later. |
| Sensors are unavailable | A request failed and no value from the last hour is retained (12 hours for goals), or requests are paused after HTTP 429 or 403. The Refresh button, the card and the diagnostics report when updates resume. |
| The Refresh button raises an error | It was pressed less than a minute ago, or requests are paused. The message states the remaining time. |
| A changed goal is not shown | Goals are read at most every 6 hours. Press **Refresh**. |

## Privacy

- The password is used only during sign-in and is not stored.
- The sign-in name is the config entry title. Home Assistant's own log messages about a config entry include the title, so review logs before posting them publicly. The integration's log messages and diagnostics do not include it.
- Data flows directly between MyFitnessPal and your Home Assistant instance. This project operates no server, proxy or cloud service.
- `myfitnesspal/subscribe` delivers the day's diary, goals, water and exercise to any authenticated Home Assistant user, the same users who can read the sensors. `myfitnesspal/accounts`, which exposes sign-in names, is restricted to administrators.
- The integration reads the food diary, nutrient goals, water and the exercise diary including partner calorie adjustments. It does not read weight or multi-day reports.

## Development

Tests use synthetic data and make no network requests.

```console
pip install -r requirements_test.txt    # Python 3.14 or later
python -c "import json, subprocess, sys; subprocess.check_call([sys.executable, '-m', 'pip', 'install', *json.load(open('custom_components/myfitnesspal/manifest.json'))['requirements']])"
python -m pytest
npm ci
npm run test:card                       # card tests (jsdom), in tests/card/
pip install ruff==0.16.6
ruff check custom_components/myfitnesspal scripts
python scripts/check_release_version.py
npx --yes eslint@10.8.1 custom_components/myfitnesspal/frontend/*.js
node --check custom_components/myfitnesspal/frontend/ha-myfitnesspal-card.js
```

Run the commands from the repository root. The second command installs `mfp-api` from the pin in `manifest.json`, as CI does.

The tests must also pass on the minimum supported Home Assistant: in a separate Python 3.13 environment, install `requirements_test_min.txt` instead of `requirements_test.txt` and run `python -m pytest`. CI runs both.

The version is defined once, in `manifest.json`. `scripts/check_release_version.py` fails if any `.py`, `.js` or `.json` file of the integration repeats it. The card derives its version from the URL it is loaded from.

## Credits and license

Based on [HA-MyFitnessPal](https://github.com/Jocke1970/HA-MyFitnessPal) by Joachim Eriksson (Jocke1970), from its 0.4.0 release, and developed independently since.

Built on [`mfp-api`](https://github.com/Rift-Walker/mfp-api) by Rift-Walker, an MIT-licensed client for MyFitnessPal's mobile API that provides authentication and requests. The integration pins it to a single commit in `manifest.json`.

Released under the MIT License. See [`LICENSE`](LICENSE).
