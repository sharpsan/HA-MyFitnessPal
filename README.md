# HA-MyFitnessPal

MyFitnessPal for Home Assistant. It shows today's food diary, calories and macros, nutrient goals, water and exercise as sensors, and comes with a Lovelace card that puts them on a dashboard.

Three things to know first:

- **It is read-only.** It never writes to MyFitnessPal: no food, exercise, water, weight or goal is ever logged, changed or deleted from Home Assistant.
- **It is unofficial.** It signs in with your MyFitnessPal username and password through an unofficial client library ([`mfp-api`](https://github.com/Rift-Walker/mfp-api)) that talks to the same interface as the MyFitnessPal mobile app. It is not affiliated with or endorsed by MyFitnessPal, and it could stop working if MyFitnessPal changes that interface.
- **It needs Home Assistant 2025.3.0 or newer.** HACS refuses to install it on older versions.

Contents: [Install](#install) · [Set up](#set-up) · [What you get](#what-you-get) · [The card](#first-party-ha-myfitnesspal-card) · [Options](#options) · [How often MyFitnessPal is asked](#how-often-myfitnesspal-is-asked) · [More than one account](#more-than-one-account) · [Data feed for card authors](#data-feed-for-card-authors) · [Troubleshooting](#troubleshooting) · [Privacy and limits](#privacy-and-limits) · [Development](#development) · [Credits and license](#credits-and-license)

## Install

### HACS

1. Open HACS, open its menu and choose **Custom repositories**.
2. Add `https://github.com/sharpsan/HA-MyFitnessPal` with the type **Integration**.
3. Find **HA-MyFitnessPal** in HACS and download it.
4. Restart Home Assistant.

If you installed the original HA-MyFitnessPal through HACS, remove that repository from HACS first (your account, entities and their history stay), then add this one. Both install into the same folder, so only one of them can be in HACS at a time.

### Manually

Copy the `custom_components/myfitnesspal` folder of this repository to `/config/custom_components/myfitnesspal`, then restart Home Assistant.

## Set up

1. Open **Settings → Devices & services → Add integration** and search for **MyFitnessPal**.
2. Enter your MyFitnessPal email or username and your password.

The password is used for that sign-in only and is not stored. Home Assistant keeps your username, MyFitnessPal's user ID for the account and a refresh token in the integration's config entry, like other integrations keep their tokens. The refresh token is what the integration uses from then on.

If MyFitnessPal later refuses the token, Home Assistant asks you to sign in again (see [Troubleshooting](#troubleshooting)). You have to use the same account.

The integration adds one device, named `MyFitnessPal`, with all the entities below (a second account's device is named `MyFitnessPal 2`; see [More than one account](#more-than-one-account)). Entity names follow your Home Assistant language at the time they were created, so entity IDs can differ from one installation to the next. This page uses the English names.

## What you get

### Sensors

| Entity | What it is | Unit | Enabled by default |
| --- | --- | --- | --- |
| Calories | Calories eaten today | kcal | Yes |
| Carbohydrates | Carbohydrates eaten today | g | Yes |
| Protein | Protein eaten today | g | Yes |
| Fat | Fat eaten today | g | Yes |
| Fiber | Fiber eaten today | g | Yes |
| Sugar | Sugar eaten today | g | Yes |
| Calorie goal | Today's calorie goal, with exercise added if MyFitnessPal is set to do that | kcal | Yes |
| Calories remaining | Calorie goal minus calories eaten; negative when over | kcal | Yes |
| Water | Water logged today | mL | Yes |
| Nutrition diary | Number of food entries today, with the entries and totals as attributes | none | Yes |
| Exercise calories | Calories burned in today's exercise entries, not counting partner calorie adjustments | kcal | Yes |
| Exercise duration | Minutes of today's exercise entries that have a duration | min | Yes |
| Exercise diary | Number of today's exercise entries, with the entries as attributes | none | Yes |
| Saturated fat, Polyunsaturated fat, Monounsaturated fat, Trans fat, Added sugars | Eaten today | g | No |
| Cholesterol, Sodium, Potassium | Eaten today | mg | No |
| Carbohydrates goal, Protein goal, Fat goal | Today's goal for that nutrient | g | No |
| Carbohydrates remaining, Protein remaining, Fat remaining | Goal minus eaten; negative when over | g | No |

Enable the ones that start disabled from the device's page in **Settings → Devices & services**. They read data that is already fetched, so they add no requests to MyFitnessPal.

There is also a **Refresh** button; see [Options](#options).

### When a sensor has no value

- A nutrient MyFitnessPal did not report for the foods you logged is **unknown**, not zero. An explicit zero stays zero.
- A day with nothing logged yet reads **zero** on every nutrient sensor and on any other nutrient that has a goal, with the whole goal remaining.
- A goal sensor is **unknown** when MyFitnessPal has no goal for that nutrient and **unavailable** when there are no goals on hand: they have not been read yet, or the last good read is more than 12 hours old. A remaining sensor is also unavailable when the diary has no value.
- When the diary or water read fails, the sensors that depend on it keep their last value from the same day for up to an hour, then become **unavailable**. They never show a made-up zero. The diary read carries food and exercise together, so they fail together.
- When the goals read fails, the goals on hand are used for up to 12 hours (read against today's date, so a weekday goal still follows the calendar), so the goal sensors stay available that long. Then they become unavailable.
- The Water sensor is unavailable when the water read fails and no recent value is kept.

### Goals

MyFitnessPal can add exercise calories back to your daily budget. When it is set to, the integration does the same: the effective goal is MyFitnessPal's base goal plus your real exercise calories and partner calorie adjustments (a negative adjustment, for example from Garmin Connect, lowers it). Carbohydrate, fat and protein goals are adjusted with MyFitnessPal's own exercise percentages. An adjusted goal never goes below zero. A goal that is set for a weekday applies on that weekday.

The `goal_adjustment` attribute says how the goals were reached:

| Value | Meaning |
| --- | --- |
| `applied` | MyFitnessPal's exercise-energy setting is on and the day's exercise energy is known. |
| `off` | The setting is off; the goals are the base goals. |
| `unknown` | The setting can't be read, or the day's exercise energy is unknown; the goals are the base goals. |

Energy is read in calories or kilojoules (converted); any other unit is treated as unknown.

### Attributes

| Entity | Attributes |
| --- | --- |
| Nutrient sensors (Calories, Protein and so on) | `date`, `goal_source`, and when known `base_goal`, `goal`, `goal_adjustment`, `remaining` and `percent_of_goal` (`goal_adjustment` is left out when that nutrient has no goal) |
| Calorie goal | `date`, `base_goal`, `goal_adjustment`, `goal_source` (`base_goal` and `goal_adjustment` are empty when there are no goals) |
| Other goal and remaining sensors, Water, Exercise calories, Exercise duration | `date` |
| Nutrition diary | `date`, `entries`, `totals`, `base_goals`, `goals`, `goal_source`, `goal_adjustment_calories`, `goal_adjustment`, `remaining`, `water_ml` (`goal_adjustment` is empty when there are no goals) |
| Exercise diary | `date`, `entries`, `calorie_adjustments`, `exercise_calories`, `exercise_duration_minutes`, `goal_adjustment_calories` |

- `goal_source` is `default`, `daily` (a goal set for that weekday) or `unavailable`.
- `goals`, `base_goals` and `remaining` hold nutrient goals only, keyed by nutrient (`energy`, `carbohydrates`, `protein`, `fat`, and others when MyFitnessPal supplies them).
- `goal_adjustment_calories` is the sum of real exercise calories and partner calorie adjustments that goes into the effective goals.
- The `entries` attribute of the Nutrition diary sensor, and the `entries` and `calorie_adjustments` attributes of the Exercise diary sensor, can be used in templates and automations but are **not stored in history**: they are large and change on every update. Dashboards should use the [data feed](#data-feed-for-card-authors) instead.
- Exercise entries are split into real exercise and partner calorie adjustments. Cardio entries can carry duration, calories, start time, METS and heart rate; strength entries carry sets, reps, total reps and weight. Weight is normalized to kilograms, and the raw value and unit from MyFitnessPal are kept alongside. See [`docs/read-only-api-scope.md`](docs/read-only-api-scope.md).

## First-party HA-MyFitnessPal card

The integration serves and loads its own Lovelace card. You do not add a dashboard resource and you do not need `custom:button-card`. The card is read-only and gets its data from the integration's [data feed](#data-feed-for-card-authors), so it needs no entity IDs.

Add it from the dashboard editor (**Add card → MyFitnessPal**) or in YAML. The smallest configuration is:

```yaml
type: custom:ha-myfitnesspal-card
```

It shows calories (eaten, goal, remaining or over), carbohydrate, fat and protein bars against the effective goals, water, fiber and sugar, a collapsed section of the other nutrients MyFitnessPal reported, the food diary by meal and the day's workouts. Meals and workouts expand to show their details, with **See all** and **Hide all** controls. A bar that goes over its goal gets a striped overflow segment. Strength weight follows Home Assistant's mass unit, water is shown in US fluid ounces when Home Assistant uses US units, and workout start times and the times in its notice use Home Assistant's time zone and follow its 12/24-hour setting (with no choice made, the card's language decides).

The card also has a visual editor, where you choose the account and language and pick and reorder the sections. `show_training` and `show_nutrition_details` can only be set in YAML. All options are optional.

| Option | Meaning |
| --- | --- |
| `entry_id` | Which MyFitnessPal account to show. Needed only when more than one account is set up; until you choose one the card says so. The IDs are listed by the `myfitnesspal/accounts` command of the [data feed](#data-feed-for-card-authors), and the visual editor offers them. |
| `language` | `en` or `sv`. By default the card follows your Home Assistant language: Swedish for Swedish, English for everything else. |
| `sections` | The sections to show, in order, from `calories`, `macros`, `nutrients` (water, fiber and sugar), `details` (the other nutrients), `diary` and `training`. Unknown names are ignored, a repeated name counts once, and an empty list shows everything in the usual order. A list of only sections that `show_training` or `show_nutrition_details` switch off shows the usual sections minus those. Default: all, in that order. |
| `show_training` | `false` hides the exercise section. Default `true`. |
| `show_nutrition_details` | `false` hides the section of other nutrients. Default `true`. |

```yaml
type: custom:ha-myfitnesspal-card
language: en
sections: [calories, diary, macros]
show_training: true
show_nutrition_details: true
```

See also [`examples/lovelace-ha-myfitnesspal-card.yaml`](examples/lovelace-ha-myfitnesspal-card.yaml). `nutrition_entity` and `exercise_entity` from earlier versions are no longer needed; they are ignored if still present.

### What the card says when something is off

- It shows a short message instead of the day while it waits for data, when the integration is not set up or no account is loaded, when several accounts are set up and none is chosen, and when the integration holds no data.
- If the diary or the exercise data is unknown, that section says so instead of showing an empty list or zero workouts.
- When the data is old or missing, for example while updates wait after a failed update, one line above the day says so: that MyFitnessPal is not being asked until a given time, that the diary, goals or water shown are from an earlier time, or that there is nothing from MyFitnessPal for some of them. When all is well there is no line.
- When the integration's latest update failed entirely (the same moment the sensors become unavailable), the card says "No data from MyFitnessPal right now." instead of showing the old day.
- When the feed is of a version the card does not know, the card says "This card is older than the integration. Reload the page."
- When the feed cannot be reached, the card tries again every 30 seconds. That never asks MyFitnessPal for anything.

### Theme and colors

The card takes its text sizes, text colors, dividers, background, corner radius and focus outline from your Home Assistant theme. The progress bar colors are the card's own; change them in a theme or with card-mod by setting these custom properties:

| Property | Default | Used for |
| --- | --- | --- |
| `--mfp-calories-color` | `#18bdf2` | Calories bar |
| `--mfp-carbs-color` | `#00c9bd` | Carbohydrates bar |
| `--mfp-fat-color` | `#cc62df` | Fat bar |
| `--mfp-protein-color` | `#ffac18` | Protein bar |

### Screenshots

The screenshots were taken with version 0.4.0; the card has changed in small ways since.

| Swedish | English |
| --- | --- |
| <img src="examples/ha-myfitnesspal_se.png" alt="HA-MyFitnessPal card in Swedish" width="420"> | <img src="examples/ha-myfitnesspal_en.png" alt="HA-MyFitnessPal card in English" width="420"> |

## Options

Open **Settings → Devices & services → MyFitnessPal** and choose **Configure**.

| Option | Meaning |
| --- | --- |
| Minutes between updates | 15, 30 or 60. Default 15, which is also the fastest the integration ever updates on its own. Any other stored value is ignored in favor of 15. |
| Update hourly from 00:00 to 06:00 | On by default. From midnight to 06:00 in Home Assistant's time zone, updates are hourly instead of at the interval above; the first daytime update comes at 06:00 or within one interval after it. With 60 minutes selected this changes nothing. |

Changing an option does not reload the integration and does not ask MyFitnessPal anything. The new values apply from the next scheduled update.

Two more updates come on top of the schedule:

- **Midnight refresh.** One update is requested at 00:00:30 (Home Assistant's time zone), so yesterday's totals stop showing as today's.
- **Refresh button.** It reads the diary, the water and the goals now. It is the quickest way to see something you just changed in MyFitnessPal, a changed goal included. It works once a minute at most; pressing it sooner shows an error that says how many seconds to wait, and asks nothing. While updates are waiting (see below) it shows an error with the clock time they resume, and asks nothing. Both messages are in English only. It stays available when the last update failed.

Both follow the same waits and limits as any other update.

## How often MyFitnessPal is asked

MyFitnessPal is reached through your own account, so the integration is built to ask little and to ask less when anything goes wrong.

- **A normal update makes two requests:** one for the diary (food and exercise together) and one for water, back to back.
- **Goals** are read when Home Assistant starts (or the account is first set up) and then at most every six hours, which adds a third request to those updates. There are two exceptions: the **Refresh** button reads them at once, and a failed read is tried again after an hour (goals that were skipped because an earlier read of the same update failed were never asked, so they are asked again at the next update). A goal you change in MyFitnessPal can take up to six hours to show, unless you press **Refresh**. Reloading the integration does not read them early.
- **Signing in** is renewed about once an hour, which adds requests to MyFitnessPal's sign-in server.
- **At most one update a minute** per account (an update is the two or three requests above, made back to back), and one update at a time, whatever asks: the schedule, the Refresh button, the midnight refresh or an `update_entity` service call. The first update of a new day is the one exception.
- **A reload asks for nothing extra within a minute.** Reloading the integration, or enabling a disabled sensor (which makes Home Assistant reload it), makes no request within a minute of the last update and shows what was read before, unless that update failed entirely: then nothing old is shown and the setup is retried. Later it reads only what is due, which leaves out the goals while they are less than six hours old, but the first read signs in again, which is two extra requests to MyFitnessPal's sign-in server. A reload also waits for an update that is under way. It also keeps what limits requests: a failed goals read waits out its hour, a wait after "too many requests" or an outage carries on, and a refused sign-in is not tried again with the same token.
- **Restarting Home Assistant starts fresh.** None of this is saved to disk: after a restart the integration signs in and reads everything once, and a wait that was in force is forgotten.

When something goes wrong:

| What happened | What the integration does |
| --- | --- |
| MyFitnessPal answers "too many requests" or "forbidden" | Asks nothing for at least an hour, and as long as MyFitnessPal says, up to a day. This holds for every account. Sensors keep their last values from the same day for up to an hour (the goals for up to 12), then become unavailable until the wait ends. When only the water read is told this, only water waits. |
| Nothing answers (an outage) | Waits 14 minutes before asking again, even if Home Assistant retries the setup in between. Only that account waits. |
| MyFitnessPal refuses the sign-in | Asks nothing more until you have signed in again. Home Assistant shows a sign-in prompt. This is what a refused diary read means. A refused goals read after a diary read that worked is not a refused sign-in: it counts as a failed goals read (below), with no sign-in prompt. |
| Only the water read is refused or unusable | Water is tried again after an hour. A refusal from the water read alone does not ask you to sign in again. |
| The goals read fails | Tried again after an hour, not on every update. Goals that were due but not asked, because the diary read before them failed, are asked again by the next update that asks MyFitnessPal at all. The goals on hand are used for up to 12 hours meanwhile. |
| The network fails while the sign-in is being renewed | The rest of that update's reads are skipped, since each would only repeat the renewal. A read that fails while the sign-in is still good does not skip the others. |
| An update fails entirely | The sensors become unavailable, and old data is never shown as current. Another update within the minute fails too, without asking MyFitnessPal. |

An outage, a timeout or a server error never asks you to sign in again; it is retried at the next update. If Home Assistant's clock is set back, the minute counts as over, so updates do not stall.

For which requests are made and which are deliberately left out, see [`docs/read-only-api-scope.md`](docs/read-only-api-scope.md).

## More than one account

To follow another MyFitnessPal account, add the integration again (**Settings → Devices & services → Add integration → MyFitnessPal**) and sign in with that account. Adding an account that is already set up is refused.

- Each account has its own device, sensors, options, Refresh button and diagnostics. The first account keeps the device name `MyFitnessPal`, so its entity IDs do not change. Every further device is numbered by the account's place among the integration's accounts: `MyFitnessPal 2`, `MyFitnessPal 3` and so on, and its entity IDs follow from that. The name you signed in with is never used in a device name or an entity ID, because every user of your Home Assistant can see those.
- Each account makes its own requests, so two accounts double the traffic to MyFitnessPal. Each has its own one-update-a-minute limit and its own 14-minute wait after an outage.
- "Too many requests" pauses every account, since it is about where the requests come from. None of them asks again until the wait is over; they show the values they hold and say they are waiting, and the Refresh buttons refuse.
- A refused sign-in belongs to one account: only it asks you to sign in again.
- The card shows one account. With several set up, choose it with `entry_id` or in the card's editor.

## Data feed for card authors

If you build your own card, the integration offers today's data over Home Assistant's websocket API. Subscribing makes no request to MyFitnessPal: it sends what the integration already holds, once straight away and again after each update. `myfitnesspal/subscribe` is open to any signed-in user and carries the day's diary, so see [Privacy and limits](#privacy-and-limits). `myfitnesspal/accounts` needs an administrator.

- `{"type": "myfitnesspal/accounts"}` answers `{"accounts": [{"entry_id": "...", "title": "..."}]}` for each loaded account, sorted by title. The title is the name the account signed in with, which is why only an administrator may ask; anyone else gets the error `unauthorized`.
- `{"type": "myfitnesspal/subscribe", "entry_id": "..."}` answers with a result, then sends one `event` message at once and another after every update, until you unsubscribe or the connection closes. `entry_id` can be left out when exactly one account is loaded. An unknown or not loaded `entry_id`, or no loaded account, gives the error `not_found`; with several loaded and no `entry_id` the error is `ambiguous`.

From a card, with the `hass` object:

```javascript
const unsubscribe = await hass.connection.subscribeMessage(
  (day) => console.log(day.totals, day.goals),
  { type: "myfitnesspal/subscribe" }
);
```

Each event holds exactly these fields:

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

- `date` is null, and `sources`, `totals`, `goals`, `base_goals` and `remaining` are empty, when the integration holds no data. `ok` is true when the latest update worked and there is data; when it is false the integration's latest update failed entirely, the same moment its sensors become unavailable, and what the event still holds is not current. Check `version` (now 1) and `ok` before using the rest: a card that does not know the `version` should not guess.
- `waiting_until` is the time updates resume when they are all waiting (after MyFitnessPal asked for fewer requests or did not answer), otherwise null.
- Each source (`diary`, `goals`, `water`) says whether its latest read worked (`ok`), whether the value shown is an older one kept from the same day (`stale`), what went wrong (`error`) and when the value was read (`updated`).
- When the account is unloaded, for example while the integration reloads, one event with `ok` false and no data is sent. The subscription stays, and events carry on when the account is loaded again; within a minute of the last request that first event is the day read before the reload.
- `has_diary` is true when there is a diary to show, fresh or kept. When it is false, `meals` is empty.
- `meals` are in the order they first appear in the diary. `entries` are the same entries the Nutrition diary sensor has in its `entries` attribute. `calories` is the sum of the meal's energy, null when no entry has an energy value. A meal without a name has the name `""`.
- `exercise` is null when the exercise data is unknown. Otherwise it holds the real exercise entries, the partner calorie adjustments, and the totals of calories (null when unknown) and minutes (0 when no entry has a usable duration, never null).

## Troubleshooting

**Download diagnostics** to attach to a bug report: **Settings → Devices & services → MyFitnessPal → ⋮ → Download diagnostics**. The file shows versions, options, how each read went, whether updates are waiting and the shape of the data (counts and key names). It contains no tokens, names, diary dates or values; it does show when the integration last updated.

| Symptom | What it means |
| --- | --- |
| Home Assistant asks you to sign in again | MyFitnessPal refused the stored token or credentials. Sign in again with the same account; a different account is rejected. Nothing is asked of MyFitnessPal until you do. |
| "Could not connect to MyFitnessPal" while signing in | MyFitnessPal could not be reached, or its sign-in answered with something other than a plain yes or no (this can include an extra step the integration cannot complete, such as a consent page). Home Assistant's log has a "Signing in to MyFitnessPal failed" line saying which. Check that you can sign in on MyFitnessPal's own site or app, then try again later. |
| "This MyFitnessPal account is already configured" | The name you typed, or the account behind it, is already set up. When the name matches, MyFitnessPal is not asked at all. To sign in again, use the sign-in request Home Assistant shows for that account. |
| "MyFitnessPal is limiting sign-ins right now" | Try again later. |
| Sensors are unavailable | A read failed and no value from the last hour is kept (for the goals, from the last 12 hours), or updates are waiting after "too many requests". The Refresh button, the card and the diagnostics say when updates resume. |
| The Refresh button shows an error | It was used less than a minute ago (the message says how many seconds to wait), or updates are waiting (the message gives the time they resume). Both messages are in English only. |
| A changed goal does not show | Goals are read at most every six hours. Press **Refresh**. |
| The card says it is waiting, or that values are from an earlier time | See [What the card says when something is off](#what-the-card-says-when-something-is-off). |

## Privacy and limits

- Your password is used only while you sign in and is not stored.
- The name you signed in with is the account's title in Home Assistant, and Home Assistant's own log lines about an account quote that title. Look through a log before you post it anywhere public. The integration's own log lines and its diagnostics never contain it.
- Your data goes straight from MyFitnessPal to your Home Assistant. This project runs no server, proxy or cloud service of its own.
- Inside Home Assistant, the data feed carries the day's food diary, goals, water and exercise to any signed-in user who subscribes, administrator or not, the same people who can see the sensors. The list of accounts, which shows the names they signed in with, is for administrators only. Device names and entity IDs never contain that name.
- The integration reads: the food diary, nutrient totals, nutrient goals, water and the exercise diary with partner calorie adjustments. It does not read weight or multi-day reports and has no service or entity for writing anything back.
- It relies on an unofficial interface that can change without notice, so it may need updating or may stop working.

## Development

Tests use invented data and never contact MyFitnessPal.

```console
pip install -r requirements_test.txt    # Python 3.14 or newer
python -c "import json, subprocess, sys; subprocess.check_call([sys.executable, '-m', 'pip', 'install', *json.load(open('custom_components/myfitnesspal/manifest.json'))['requirements']])"
python -m pytest
npm ci
npm run test:card                       # the card, in a jsdom rig under tests/card/
pip install ruff==0.16.6
ruff check custom_components/myfitnesspal scripts
python scripts/check_release_version.py
npx --yes eslint@10.8.1 custom_components/myfitnesspal/frontend/*.js
node --check custom_components/myfitnesspal/frontend/ha-myfitnesspal-card.js
```

The second command installs `mfp-api`, which the integration needs and `requirements_test.txt` leaves to the manifest, the same way the project's checks on GitHub do. Run them from the repository's root.

The tests also have to pass on the oldest supported Home Assistant: in a separate Python 3.13 environment, install `requirements_test_min.txt` in place of `requirements_test.txt` and run the same `pytest` command. The checks on GitHub run both.

The version is written once, in `manifest.json`; `scripts/check_release_version.py` fails if the integration's `.py`, `.js` or `.json` files repeat it. The card takes its version from the address it is loaded from.

## Credits and license

Based on [HA-MyFitnessPal](https://github.com/Jocke1970/HA-MyFitnessPal) by Joachim Eriksson (Jocke1970), from its 0.4.0 release. This project is developed separately from it.

The integration is built on [`mfp-api`](https://github.com/Rift-Walker/mfp-api) by Rift-Walker, an MIT-licensed client for MyFitnessPal's mobile interface that provides the sign-in and the requests. The integration pins it to one commit, set in `manifest.json`, so an update is always deliberate.

Released under the MIT License. See [`LICENSE`](LICENSE).
