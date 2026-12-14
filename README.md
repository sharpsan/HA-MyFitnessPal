# HA-MyFitnessPal

Read-only Home Assistant integration for MyFitnessPal, providing today's nutrition diary, macros, nutrient goals and exercise data via MyFitnessPal's native mobile API.

> [!IMPORTANT]
> This is an unofficial, experimental integration. It is not affiliated with or endorsed by MyFitnessPal. The underlying mobile API is not officially published and may change without notice.

## Features

- Read-only access to today's MyFitnessPal food diary.
- Daily totals for calories, carbohydrates, protein, fat, fiber and sugar.
- Optional secondary nutrient sensors without additional API traffic.
- Read-only daily water intake in milliliters.
- Read-only exercise diary with separate exercise totals and partner calorie-adjustment metadata.
- Preserves the distinction between a nutrient that is explicitly `0` and a nutrient that MyFitnessPal did not provide.
- Reads MyFitnessPal nutrient goals and exposes goal, remaining amount and percentage of goal when available.
- Applies MyFitnessPal exercise calories and partner calorie adjustments to the effective daily calorie/macro goals using MyFitnessPal's own exercise-energy allocation settings.
- Preserves the selected unadjusted goal bundle separately as `base_goals` for diagnostics.
- Exposes a normalized nutrition diary sensor with individual food entries, serving information, nutrients, totals, goals and water intake.
- Normalizes cardio and strength exercise entries without counting Garmin Connect calorie-adjustment entries as workouts.
- Bundles a first-party Lovelace dashboard card.
- Polls every 15 minutes by default; the interval and a slower overnight schedule are options (see [Options](#options)).
- A Refresh button that reads the diary and goals on demand.
- English base strings and a complete Swedish Home Assistant translation.
- Password is used only during initial login or reauthentication and is not stored by the integration.
- Refresh-token authentication is used for subsequent updates.
- No food, weight, exercise, water or goal write methods are called.

## Sensors

Documentation uses the English entity names below. Home Assistant displays translated names when a supported translation is available, and entity IDs can differ between installations.

The integration enables these sensors by default:

- Calories
- Carbohydrates
- Protein
- Fat
- Fiber
- Sugar
- Calorie goal (the effective goal for today, with `base_goal`, `goal_adjustment`, `goal_source` and `date` as attributes)
- Calories remaining (negative when over the goal)
- Water
- Nutrition diary
- Exercise calories
- Exercise duration
- Exercise diary

The following secondary nutrient sensors are created but disabled by default. Enable the ones you want from the MyFitnessPal device/entity page in Home Assistant:

- Saturated fat
- Polyunsaturated fat
- Monounsaturated fat
- Trans fat
- Cholesterol
- Sodium
- Potassium
- Added sugars
- Carbohydrates goal and Carbohydrates remaining
- Protein goal and Protein remaining
- Fat goal and Fat remaining

The goal and remaining sensors make the same numbers the nutrient sensors carry as attributes usable in dashboards, automations and history. A goal sensor is unavailable when the goals could not be read, and unknown when MyFitnessPal has no goal for that nutrient. A remaining sensor is also unavailable when the diary could not be read.

These secondary sensors reuse the diary data already fetched by the coordinator and therefore add no extra MyFitnessPal API requests. If MyFitnessPal does not provide a particular nutrient for the foods logged that day, the corresponding sensor remains unknown rather than pretending the value is zero. A day with nothing logged yet reads as zero.

The **Nutrition diary** sensor exposes today's normalized food entries as attributes, including meal, food name, brand, servings, serving size and nutrients. It also exposes daily totals, unadjusted `base_goals`, effective `goals`, `remaining`, `goal_adjustment_calories`, `goal_adjustment` and `water_ml`.

The goal attributes hold nutrient goals only. `goal_adjustment` says how the effective goals were reached: `applied` (MyFitnessPal's exercise-energy setting is on and the day's exercise energy is known), `off` (the setting is off, so the goals are the base goals) or `unknown` (the setting can't be read, or the exercise energy for the day is unknown; the goals are then the base goals). The nutrient sensors carry the same `goal_adjustment` attribute next to their goal attributes. It is left out when there are no goals.

When MyFitnessPal is configured to add exercise energy back to the daily budget, the effective calorie target includes both real exercise calories and partner calorie-adjustment entries. Macro goals are adjusted with MyFitnessPal's `exercise_carbohydrates_percentage`, `exercise_fat_percentage` and `exercise_protein_percentage` settings rather than a hard-coded macro ratio. This means a negative Garmin Connect calorie adjustment can reduce the effective daily calorie and macro targets even when a real workout was also logged.

The **Exercise diary** sensor exposes today's normalized real exercise entries separately from MyFitnessPal partner calorie adjustments. Its state is the number of real exercise entries, not the number of raw `exercise_entry` objects returned by MyFitnessPal. Garmin Connect calorie-adjustment entries are therefore preserved as metadata but excluded from exercise count, duration and the dedicated real-exercise calorie total. The combined exercise/partner value used for effective goal calculation is exposed separately as `goal_adjustment_calories`.

Cardio entries can include duration, calories, start time, METS and optional heart-rate values. Tested strength entries include sets, reps per set, total reps and weight. Strength weight is normalized internally to kilograms while the raw MyFitnessPal value/unit is preserved in the diary metadata. In the tested account MyFitnessPal returned strength weight in pounds even though the app was configured metrically.

The `entries` attribute of the Nutrition diary sensor and the `entries` and `calorie_adjustments` attributes of the Exercise diary sensor are still available for templates and automations, but they are not stored in history (they are large and change on every update). Cards and other dashboards should use the [data feed](#data-feed) instead of reading them.

Exercise entries arrive in the same request as the food diary, so they add no MyFitnessPal traffic. If that request fails, the nutrition and exercise entities keep their last values from the same day for up to an hour and then become unavailable instead of reporting false zero values.

## Data feed

For people building their own cards, the integration offers today's data over Home Assistant's websocket API. Subscribing makes no request to MyFitnessPal: it sends what the integration already holds, and again after each update. Both commands are open to any signed-in user.

- `{"type": "myfitnesspal/accounts"}` answers `{"accounts": [{"entry_id": "...", "title": "..."}]}` for each loaded account, sorted by title.
- `{"type": "myfitnesspal/subscribe", "entry_id": "..."}` answers with a result and then sends one `event` message at once and another after every update, until you unsubscribe (`unsubscribe_events`) or the connection closes. `entry_id` can be left out when exactly one account is loaded. An unknown or not loaded `entry_id`, or none loaded, gives the error `not_found`; with several loaded and no `entry_id` the error is `ambiguous`.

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

- `date` is null, and `sources`, `totals`, `goals`, `base_goals` and `remaining` are empty, when the integration holds no data. `ok` is true when the latest update worked and there is data.
- `waiting_until` is the time updates resume when they are all waiting (after MyFitnessPal asked for fewer requests or did not answer), otherwise null.
- Each source says whether its latest read worked (`ok`), whether the value shown is an older one kept from the same day (`stale`), what went wrong (`error`) and when the value was read (`updated`).
- When the account is unloaded (for example while the integration reloads), one event with `ok` false and no data is sent. The subscription stays, and events carry on when the account is loaded again.
- `has_diary` is true when there is a diary to show, fresh or kept. When it is false, `meals` is empty.
- `meals` are in the order they first appear in the diary. `entries` are the same entries the Nutrition diary sensor has in its `entries` attribute. `calories` is the sum of the meal's energy, null when no entry has an energy value. A meal without a name has the name `""`.
- `exercise` is null when the exercise data is unknown. Otherwise it holds the real exercise entries, the partner calorie adjustments, and the totals of calories and minutes (null when unknown).

## More than one account

To follow another MyFitnessPal account, add the integration again (**Settings → Devices & services → Add integration → MyFitnessPal**) and sign in with that account. Adding an account that is already set up is refused.

- Each account has its own device, sensors, options, Refresh button and diagnostics. The first account you set up keeps the device name `MyFitnessPal`, so its entity IDs do not change; the device of every further account is named `MyFitnessPal` followed by the account's name, and its entity IDs follow from that.
- Each account makes its own requests, so two accounts double the traffic to MyFitnessPal, three triple it, and so on. Each also keeps its own once-a-minute limit and its own 14-minute wait when nothing answers.
- A "too many requests" answer pauses every account, since it is about where the requests come from: none of them asks again until the wait is over, they show the values they hold and say they are waiting, and the Refresh buttons refuse. When only the water read is told to slow down, only water waits, for every account.
- A refused sign-in belongs to one account: only it asks you to sign in again, and the others carry on.
- The card shows one account; with several set up, choose it with `entry_id` or in the card's editor (the IDs are listed by the `myfitnesspal/accounts` command of the [data feed](#data-feed)).

## Options

Open the integration in **Settings → Devices & services**, then **Configure**.

- **Minutes between updates**: 15, 30 or 60. The default is 15, which is also the shortest scheduled interval (the Refresh button and the midnight refresh come on top, and nothing asks MyFitnessPal more than once a minute); a hand-edited value outside these three is ignored in favor of 15.
- **Update hourly from 00:00 to 06:00**: on by default. Between midnight and 06:00 in Home Assistant's time zone, updates happen once an hour instead of at the interval above. The first daytime update comes at 06:00 or within one interval after it, not up to an hour later. If the interval is already 60 minutes this changes nothing.

Changing an option does not reload the integration and does not ask MyFitnessPal anything: the new values apply from the next scheduled update.

Shortly after midnight (00:00:30, Home Assistant's time zone) one update is requested, so yesterday's totals stop showing as today's. It follows the same waits as any other update.

## Refresh button

The **Refresh** button reads the diary, the water and the goals now, which is the quickest way to see a change you just made in MyFitnessPal, including a changed goal. It can be used once a minute at most; pressing sooner shows an error and asks MyFitnessPal nothing. While the integration is waiting after MyFitnessPal asked it to slow down, or after it didn't answer, the button shows an error saying when updates resume and asks nothing. The button stays available when the last update failed.

## Languages

Home Assistant integration strings use English as the base language. A complete Swedish translation is included in `custom_components/myfitnesspal/translations/sv.json`. Other Home Assistant locales fall back to English.

The bundled Lovelace card includes its own English and Swedish UI strings. Set `language: en` or `language: sv` explicitly if desired; otherwise Swedish Home Assistant installations use Swedish and other locales fall back to English.

## Lovelace dashboard

The repository includes a read-only first-party Lovelace card inspired by the information hierarchy in the MyFitnessPal app while remaining Home Assistant-native.

### First-party HA-MyFitnessPal card

Starting with 0.4.0, the integration bundles its own Lovelace Web Component. The integration serves and loads the JavaScript automatically, so the first-party card does not require `custom:button-card` or a manually added Lovelace resource.

As of `0.4.0`, the first-party card contains the complete dashboard flow:

- Calories with consumed amount, effective daily goal and remaining/over amount
- progress bars that use a striped overflow segment when calories or macros exceed the effective goal
- subtle MyFitnessPal branding using the bundled `icon.png`
- Carbohydrates, Fat and Protein with exercise-adjusted daily targets and individual progress bars
- compact Water / Fiber / Sugar row
- dynamic Nutrition details that only show secondary nutrients MyFitnessPal actually supplied
- Nutrition details collapsed by default, with a compact summary showing how many secondary nutrient values are available
- collapsed meal rows showing meal name and calories
- click-to-expand food details for each meal
- working **See all / Se alla** and **Hide all / Dölj alla** controls
- collapsed cardio and strength workout rows
- click-to-expand exercise details
- strength summaries with sets, reps and weight
- weight display following Home Assistant's configured mass unit
- missing optional heart-rate values remain hidden instead of being shown as false zero values

The card gets its data from the integration's [data feed](#data-feed), so it needs no entity IDs and works the same whatever language Home Assistant was set up in. The minimal configuration is:

```yaml
type: custom:ha-myfitnesspal-card
```

You can also set the card up in the visual editor: choose the account and language, and pick and reorder the sections. `show_training` and `show_nutrition_details` are set in YAML only. All options are optional:

| Option | Meaning |
| --- | --- |
| `entry_id` | Which MyFitnessPal account to show. Needed only when more than one account is set up; the card then says so until you choose one. The IDs are listed by the `myfitnesspal/accounts` command of the [data feed](#data-feed). |
| `language` | `en` or `sv`. By default the card follows your Home Assistant language. |
| `sections` | The sections to show, in order, from `calories`, `macros`, `nutrients` (water, fiber and sugar), `details` (nutrition details), `diary` and `training`. Unknown names are ignored, a name repeated counts once, and an empty list shows everything in the usual order. Default: all, in that order. |
| `show_training` | `false` hides the exercise section. Default `true`. |
| `show_nutrition_details` | `false` hides the secondary nutrient section. Default `true`. |

Example:

```yaml
type: custom:ha-myfitnesspal-card
language: en
show_training: true
show_nutrition_details: true
sections: [calories, diary, macros]
```

Earlier versions asked for `nutrition_entity` and `exercise_entity`. They are no longer needed and are ignored, so existing dashboards keep working without changes.

The card shows a short message instead of the day while it waits for data, when the integration is not set up or no account is loaded, when several accounts are set up and none is chosen, and when the integration holds no data. If the diary or the exercise data is unknown, that section says so instead of showing an empty list. When the feed cannot be reached, the card tries again every 30 seconds; that never asks MyFitnessPal for anything.

When the data is old or missing, for example during a wait after a failed update, the card adds one line above the day saying so; there is no line when everything is up to date.

The card takes its text sizes, text colors, dividers, background and corner radius from your Home Assistant theme. The colors of the progress bars are the card's own; change them in a theme or with card-mod by setting these custom properties:

| Property | Default | Used for |
| --- | --- | --- |
| `--mfp-calories-color` | `#18bdf2` | Calories bar |
| `--mfp-carbs-color` | `#00c9bd` | Carbohydrates bar |
| `--mfp-fat-color` | `#cc62df` | Fat bar |
| `--mfp-protein-color` | `#ffac18` | Protein bar |

`show_nutrition_details: false` hides the dynamic secondary nutrient section entirely. When enabled, the section is present but starts collapsed for a more compact overview.

See [`examples/lovelace-ha-myfitnesspal-card.yaml`](examples/lovelace-ha-myfitnesspal-card.yaml) for the first-party card example.

### First-party card screenshots

| Swedish | English |
| --- | --- |
| <img src="examples/ha-myfitnesspal_se.png" alt="HA-MyFitnessPal first-party card in Swedish" width="420"> | <img src="examples/ha-myfitnesspal_en.png" alt="HA-MyFitnessPal first-party card in English" width="420"> |

## Installation

Requires Home Assistant 2025.3.0 or newer.

### HACS

1. Open **HACS → Integrations**.
2. If HA-MyFitnessPal is not already available, open the HACS menu and add `https://github.com/sharpsan/HA-MyFitnessPal` as a **Custom repository** with category **Integration**.
3. Search for **HA-MyFitnessPal** and install it.
4. Restart Home Assistant.
5. Open **Settings → Devices & services → Add integration** and search for **MyFitnessPal**.
6. Enter your MyFitnessPal email/username and password.

For prerelease testing, use the HACS redownload/version selector and choose the requested prerelease tag.

### Manual installation

1. Copy `custom_components/myfitnesspal` from this repository to:

   ```text
   /config/custom_components/myfitnesspal
   ```

2. Restart Home Assistant.
3. Open **Settings → Devices & services → Add integration**.
4. Search for **MyFitnessPal**.
5. Enter your MyFitnessPal email/username and password.

The password is used for the initial authentication exchange only and is not saved in the Home Assistant config entry. The integration stores the returned refresh token and MyFitnessPal domain user ID so it can renew access without repeatedly using your password.

## Read-only design

This project intentionally treats MyFitnessPal as the place where nutrition and exercise data is entered and Home Assistant as a read-only consumer.

The integration currently reads:

- food diary entries
- nutrient totals
- nutrient goals
- water intake
- exercise diary entries
- partner calorie-adjustment metadata returned with the exercise diary

The pinned upstream client can also read weight measurements, but HA-MyFitnessPal does not poll that endpoint. Multi-day reports are intentionally treated carefully because the upstream helper performs one diary request per day rather than using a server-side report endpoint.

See [`docs/read-only-api-scope.md`](docs/read-only-api-scope.md) for the current API map and design notes.

It does **not** expose Home Assistant services or entities for writing data back to MyFitnessPal.

## Dependency

This integration uses [`Rift-Walker/mfp-api`](https://github.com/Rift-Walker/mfp-api), pinned to commit:

```text
89b61eb5bee9062e62ccc98101b1c5527e5c0775
```

Pinning the dependency keeps the Home Assistant integration on a known, tested API-client revision until an update is deliberately made.

## Credits

Based on [HA-MyFitnessPal](https://github.com/Jocke1970/HA-MyFitnessPal) by Joachim Eriksson, from its 0.4.0 release. This project is developed separately from it.

A major credit goes to **Nathan Walker / Rift-Walker**, creator of [`mfp-api`](https://github.com/Rift-Walker/mfp-api).

`mfp-api` provides the authentication and native MyFitnessPal mobile-API client that makes this Home Assistant integration possible. The upstream project reverse-engineered the API used by the official MyFitnessPal mobile app and documents the relevant REST endpoints and authentication flow.

`mfp-api` is distributed under the MIT License. See the [upstream license](https://github.com/Rift-Walker/mfp-api/blob/main/LICENSE) for details.

## Privacy and security

- Your MyFitnessPal password is not persisted by this integration.
- Home Assistant stores the refresh token in the config entry, like other integration credentials/tokens.
- Nutrition and exercise data is fetched directly from MyFitnessPal by your Home Assistant instance.
- This project does not run a proxy, relay or external cloud service of its own.

## Development workflow

- `main` tracks the current tested/stable version.
- `dev` is used for active development and prerelease verification before promotion to `main`.
- Pushes to development are checked with Python/Ruff, frontend syntax/ESLint, Hassfest/HACS validation, CodeQL and release-version sanity checks.
- Tests live in `tests/`: `python -m pytest` (see `requirements_test.txt`; they use invented data and never contact MyFitnessPal) and `npm ci` then `npm run test:card` for the card (a jsdom rig in `tests/card/`).
- Releases are made by hand from a commit whose checks have passed; no workflow publishes or moves a branch.

## Current status

Current stable version on `main`: **0.4.0**

Current development version on `dev`: **0.4.0**

Version 0.4.0 is the current stable release. It adds read-only exercise diary support, MyFitnessPal-compatible exercise-adjusted goals, the bundled first-party Lovelace card, event-loop-safe initialization of the MyFitnessPal HTTP clients, and refreshed English-first documentation with Swedish translation support.

This integration uses an unofficial MyFitnessPal API, so upstream API changes may require future maintenance even after 0.4.0 is released.

## Troubleshooting

Download diagnostics from the integration's page (**Settings → Devices & services → MyFitnessPal → ⋮ → Download diagnostics**) to attach to a bug report. It shows versions, options, how each read went and the shape of the data (counts and key names), with no tokens, names, diary dates or values (it does show when the integration last updated).

## License

HA-MyFitnessPal is released under the MIT License. See [`LICENSE`](LICENSE).
