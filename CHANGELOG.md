# Changelog

## Unreleased

- Load the card directly, without the separate loader file, at an address that changes whenever the card does, so a browser never keeps an old card after an update. If you added `ha-myfitnesspal-loader.js` as a dashboard resource by hand, remove that resource: the integration adds the card itself.
- Write the version in one place, the manifest.
- More than one MyFitnessPal account can be added: add the integration again and sign in with the other account. Each account has its own device, sensors, options, Refresh button and diagnostics, and makes its own requests. The first account keeps the device name `MyFitnessPal` (so its entity IDs stay as they were); further accounts are named `MyFitnessPal` followed by the account's name. The "only one account" message is gone.
- A "too many requests" answer now pauses every account, not only the one that got it (a water-only answer pauses only water, for all). A refused sign-in, a 14-minute wait when nothing answered and the hourly water retry stay with the account they happened to.
- The card has a visual editor (account, language, and which sections to show in what order) and a new optional `sections` setting that picks and orders the card's sections: `calories`, `macros`, `nutrients`, `details`, `diary` and `training`. `show_training` and `show_nutrition_details` still work.
- The card sizes itself for the sections view (full width, as tall as its content) and is listed in the card picker as "MyFitnessPal", with a link to its documentation.
- The card shows one quiet line above the day when its data is old or missing: that the integration is not asking MyFitnessPal until a given time, that it is showing the diary, goals or water from an earlier time, or that there is nothing from MyFitnessPal for some of them. It shows nothing when all is well.
- The card shows water in US fluid ounces when Home Assistant uses US units, and workout start times in Home Assistant's time zone instead of the browser's (a start time with no time zone is shown as written).
- Card wording: "1 workout" and "1 value" in the singular, a remaining amount that rounds to 0 no longer reads "over", a meal whose foods have no calories shows a dash instead of "0 kcal", meals with no name are listed under "Other" (other meal names appear after the usual ones in the order MyFitnessPal gives them), and the Swedish card says "pass", "Kvällssnacks" and "Repetitioner/set" where English words had slipped in.
- The card updates in place instead of redrawing itself on every click and update, so keyboard focus, scroll position and text selection stay where they were and the icon no longer reloads. The expand and collapse buttons say whether they are expanded, and the progress bars are described to screen readers with their name, value and goal.
- The card's text sizes, text colors, dividers and error color follow the Home Assistant theme, and buttons show a focus outline in the theme's primary color. The bar colors can be changed with `--mfp-calories-color`, `--mfp-carbs-color`, `--mfp-fat-color` and `--mfp-protein-color`.
- The card gets its data from the integration's data feed instead of sensor attributes. It needs no entity IDs (the minimal configuration is `type: custom:ha-myfitnesspal-card`) and follows your Home Assistant language unless `language` is set. `nutrition_entity` and `exercise_entity` are ignored, so existing configurations keep working. A new optional `entry_id` picks the account when several are set up. The card shows messages while loading, when the integration or an account is missing, and when there is no data, tries again every 30 seconds without asking MyFitnessPal for anything, and says so when the diary or exercise data is unknown instead of showing an empty list or zero workouts.
- Add a data feed over Home Assistant's websocket API (`myfitnesspal/accounts` and `myfitnesspal/subscribe`) that sends the day's meals, totals, goals, water and exercise now and after every update. Subscribing makes no request to MyFitnessPal. Cards should use it instead of sensor attributes.
- The `entries` attribute of the Nutrition diary sensor and the `entries` and `calorie_adjustments` attributes of the Exercise diary sensor are no longer stored in history. They are still available on the sensors for templates and automations.
- Add a diagnostics download: versions, options, how each read went and the shape of the data (counts and key names), with no tokens, names, diary dates or values, so it is safe to attach to a bug report.
- Add Calorie goal and Calories remaining sensors (the remaining amount is negative when over the goal), and disabled-by-default goal and remaining sensors for carbohydrates, protein and fat. They read data already fetched and add no requests. The existing sensors and attributes are unchanged.
- The MyFitnessPal device is now shown as a service rather than a hardware device.
- Add options: minutes between updates (15, 30 or 60; 15 is the default and the fastest) and, on by default, hourly updates from 00:00 to 06:00 in Home Assistant's time zone, with the first daytime update at 06:00 or within one interval after it. Changing them does not reload the integration or make a request; they apply from the next scheduled update.
- Request one update at 00:00:30 local time each day, so yesterday's totals stop showing as today's. It follows the usual waits.
- Add a Refresh button that reads the diary, the water and the goals at once. It works once a minute at most and makes no request during a wait; it stays available when the last update failed.
- This project now continues separately from the original HA-MyFitnessPal, starting from its 0.4.0 release. Documentation and issue links point to `sharpsan/HA-MyFitnessPal`; HACS users add that URL as the custom repository.
- Read the food and exercise diaries in one request, so a normal update makes three requests to MyFitnessPal where it made four (plus two to renew the sign-in about once an hour, as before).
- Ask MyFitnessPal at most once a minute and run one update at a time, whatever asks for it (the schedule, the Refresh button, the midnight refresh or an `update_entity` service call). The first update of a new day is the one exception.
- After MyFitnessPal refuses the sign-in, ask nothing more until you have signed in again.
- A goals read that fails is tried again after an hour, not on every update; a water read that is refused or unusable likewise.
- When nothing answers, or during a wait, sensors keep their last values from the same day for up to an hour before becoming unavailable.
- Read the goals at start and then at most every six hours, not on every update. A normal update is now two requests (diary and water). A goal changed in MyFitnessPal can take up to six hours to appear; reloading the integration reads it at once.
- When MyFitnessPal does not answer at all, wait 14 minutes before asking again, even while Home Assistant retries the setup every minute or so.
- A "too many requests" or "forbidden" answer from the water host pauses only the water reading; a refusal from that host alone no longer asks for a new sign-in.
- Declare the minimum Home Assistant version, 2025.3.0, so HACS refuses older installations instead of failing at start-up.
- The water sensor is unavailable, not unknown, when its reading fails and no recent value is kept.
- Stop asking for a new sign-in when MyFitnessPal is merely unreachable. Only a refused token or refused credentials start reauthentication; outages, timeouts and server errors are retried at the next update.
- Wait at least an hour, and as long as MyFitnessPal asks for up to a day, after it answers "too many requests" or "forbidden". No request is made during the wait; the sensors keep their last values from the same day for up to an hour, then become unavailable until it ends.
- Keep each kind of data independent: a failed diary, goals or water read no longer fails the others. A read that fails keeps its last value from the same day for up to an hour, then its sensors become unavailable or unknown.
- Save a renewed sign-in token after every update, including failed ones.
- Close the HTTP clients when setup fails.
- The sign-in form no longer reports an outage as wrong credentials: it says it cannot connect, and has its own message when MyFitnessPal is limiting sign-ins. The "signed in again" and "already set up" dialogs now have text, in English and Swedish.
- A day with nothing logged now reads as zero with the full goal remaining, where it used to read unknown.
- Breaking: the `goals`, `base_goals` and `remaining` attributes now hold nutrient goals only. MyFitnessPal's goal settings (`assign_exercise_energy`, the `exercise_*_percentage` fields, `meal_goals`) used to leak into them as if they were nutrients, and no longer do. They still drive the exercise adjustment.
- Add a `goal_adjustment` attribute to the nutrient sensors and the Nutrition diary sensor: `applied` when exercise energy is added to the goals, `off` when MyFitnessPal's setting is off, and `unknown` when the setting can't be read or the day's exercise energy is unknown (the goals are then the base goals). It is left out when there are no goals.
- Read the exercise percentages as whole percents (1 means 1 %, not 100 %). A percentage that is missing, not a number, negative or above 100 leaves that macro's goal unadjusted. `assign_exercise_energy` of "off" means off, any other text means on, and anything else is unknown.
- An exercise entry with no calories (other than strength entries, which MyFitnessPal sends without them) makes the day's exercise calories and the goal adjustment unknown, where it used to count as zero.
- An adjusted goal no longer goes below zero.
- Read energy in kilojoules (converted to calories). Any other energy unit is treated as unknown instead of being shown as calories.
- On a day with nothing logged, every nutrient that has a goal reads zero with the whole goal remaining, not only the nutrients that have a sensor.

## 0.4.0

- Promote the tested 0.4.0 beta line to stable.
- Add read-only exercise diary support with separate real-exercise totals and partner calorie-adjustment metadata.
- Calculate effective daily calorie and macro goals using MyFitnessPal's exercise-energy allocation settings, including Garmin Connect calorie adjustments.
- Bundle the first-party HA-MyFitnessPal Lovelace card with expandable diary/exercise details, exercise-adjusted goals, over-goal indicators and Swedish/English UI strings.
- Add optional secondary nutrient sensors without increasing MyFitnessPal API traffic.
- Keep synchronous MyFitnessPal HTTP client construction and polling outside Home Assistant's event loop.
- Refresh HACS/manual installation documentation, English sensor examples and first-party card screenshots, and remove obsolete legacy YAML dashboard examples.

## 0.4.0-beta.8

- Move synchronous `mfp-api` HTTP client construction into the coordinator's async setup executor so SSL certificate loading no longer blocks Home Assistant's event loop during integration setup.
- Keep normal polling, token refresh handling and config-flow authentication behavior unchanged.

## 0.4.0-beta.7

- Calculate MyFitnessPal's effective daily calorie goal from the selected base/day goal plus real exercise calories and partner calorie adjustments when exercise energy is assigned to goals.
- Apply MyFitnessPal's own exercise carbohydrate, fat and protein percentages when adjusting macro targets instead of scaling macros with a hard-coded ratio.
- Preserve the unadjusted values as `base_goals` while exposing exercise-adjusted values through `goals` and `remaining`.
- Expose `goal_adjustment_calories` on the Nutrition diary and Exercise diary sensors for diagnostics.
- Add `base_goal` alongside the effective `goal` on nutrient sensors.
- Show `över` / `over` instead of clipping calorie remainder at zero when consumption exceeds the effective goal.
- Add striped over-goal segments to calorie and macro progress bars, matching MyFitnessPal's visual distinction between the goal portion and the amount above goal.
- Extend release sanity validation so the card's `HA_MFP_CARD_VERSION` must match the manifest version.

## 0.4.0-beta.6

- Add the bundled `icon.png` to the first-party card header for subtle MyFitnessPal branding.
- Turn Nutrition details into a compact click-to-expand section that is collapsed by default.
- Show the number of available secondary nutrient values in the collapsed Nutrition details summary.
- Keep Water / Fiber / Sugar visible in the main card flow while secondary nutrients remain tucked away until needed.
- Preserve `show_nutrition_details: false` as the option for hiding the Nutrition details section entirely.
- Rename the bundled integration brand image to Home Assistant's standard `brand/icon.png` path and expose the same icon to the frontend card.

## 0.4.0-beta.5

- Merge the existing nutrition dashboard into the bundled first-party Lovelace card.
- Add Calories with consumed amount, goal, remaining amount and progress bar.
- Add Carbohydrates, Fat and Protein with individual goal progress bars.
- Add the compact Water / Fiber / Sugar row.
- Add dynamic Nutrition details for secondary nutrients that MyFitnessPal actually supplied.
- Keep Nutrition details hidden when none of the supported secondary nutrient values are available.
- Preserve the compact expandable meal diary and exercise sections introduced in beta.2.
- Fix missing cardio heart-rate values being rendered as false `0 bpm` values by treating null/empty values as unavailable.
- Use locale-aware number formatting in the first-party card.
- Keep strength weight display aligned with Home Assistant's configured mass unit.
- Load the bundled card through a small diagnostic frontend loader so module-load failures are visible in the browser console.
- Add a release sanity checker that validates manifest/loader version wiring and confirms that the card still registers `ha-myfitnesspal-card`.
- Add a GitHub Actions sanity workflow that validates manifest JSON and runs `node --check` on both frontend JavaScript files before a release is tagged.
- Supersede the incorrectly targeted/stale beta.3 and beta.4 prereleases.

## 0.4.0-beta.4

- Release bookkeeping only: this tag was created before the beta.4 version bump had landed on `dev`, so the tagged build still reported beta.3 internally. Superseded by `0.4.0-beta.5`.

## 0.4.0-beta.3

- Release bookkeeping only: this prerelease was accidentally targeted at `main` and is superseded by `0.4.0-beta.5`.

## 0.4.0-beta.2

- Add the first HA-MyFitnessPal first-party Lovelace card as a bundled Web Component.
- Auto-serve and auto-load the card from the integration, with no `custom:button-card` dependency for the new card.
- Add real per-meal expand/collapse state for the food diary.
- Add working `Se alla` / `See all` and `Dölj alla` / `Hide all` controls for meal details.
- Add per-workout expand/collapse state for cardio and strength entries.
- Render cardio and strength summaries differently, including sets, reps and normalized weight for strength entries.
- Follow Home Assistant's configured mass unit when displaying normalized strength weight.
- Add Swedish and English labels to the bundled card.
- Add a minimal Lovelace example using the first-party card.

## 0.4.0-beta.1

- Add read-only polling of today's MyFitnessPal exercise diary.
- Add Exercise calories, Exercise duration and Exercise diary sensors.
- Keep exercise retrieval fail-soft so an exercise-endpoint problem does not take down nutrition data.
- Separate real exercise entries from MyFitnessPal partner calorie-adjustment entries so Garmin Connect adjustments are not counted as workouts.
- Normalize cardio duration, calories, start time, METS and optional heart-rate fields.
- Normalize strength entries with sets, reps per set, total reps and weight.
- Normalize strength weight to kilograms while preserving the raw MyFitnessPal value and unit for diagnostics.
- Preserve partner calorie-adjustment metadata, including Garmin Connect step and calorie-projection data, separately from exercise totals.
- Do not use the nested `exercise.deleted` flag as a diary-entry filter, because valid tested entries may still carry that flag.

## 0.3.0

- Promote the tested 0.3.0 beta work to stable.
- Add optional read-only sensors for saturated fat, polyunsaturated fat, monounsaturated fat, trans fat, cholesterol, sodium, potassium and added sugars.
- Keep secondary nutrient sensors disabled by default to avoid cluttering new installations.
- Reuse the already-fetched diary totals, so the extra nutrient sensors add no additional MyFitnessPal API requests.
- Add Swedish and English translations for the secondary nutrient sensors.
- Document the currently available read-only API surfaces and likely next development steps.
- Refactor both Lovelace examples to use the Nutrition diary sensor as their single data source.
- Remove the dashboard dependency on language-specific individual nutrient entity IDs.
- Add a compact Water / Fiber / Sugar row to the Swedish and English dashboard examples.
- Harden button-card JavaScript against missing/unknown values instead of treating them as zero or throwing template errors.
- Add tested Swedish and English dashboard screenshots to the repository and README.
- Add dynamic Nutrition details cards to both dashboard examples for secondary nutrients already present in diary totals.
- Hide missing secondary nutrients from the dashboard and hide the whole details card when none are available.
- Use the compact `Carbs` label in the English macro card for narrow mobile layouts.
- Sort diary meal groups in a fixed day order: Breakfast, Lunch, Snacks, Dinner, Evening snacks and Supplements.
- Recognize common Swedish/English aliases for meal groups while keeping unknown custom meal names visible at the end.
- Remove the inactive `See all` / `Se alla` label from the YAML dashboard examples.
- Harmonize macro typography with the Water / Fiber / Sugar card for a more consistent mobile layout.

## 0.3.0-beta.1

- Add read-only water intake from MyFitnessPal's website JSON endpoint.
- Add a dedicated Water sensor in milliliters.
- Expose `water_ml` on the Nutrition diary sensor.
- Keep water retrieval fail-soft so a water endpoint problem does not take down the core food diary update.
- Add Swedish and English Water sensor translations.

## 0.2.1

- Add a tested Swedish Lovelace dashboard example for calories, macro goals and the daily food diary.
- Add a matching English Lovelace dashboard example.
- Document the `main` / `dev` branch workflow for stable and in-development changes.

## 0.2.0

- Preserve the difference between a missing nutrient value and an explicit zero.
- Read MyFitnessPal nutrient goals.
- Expose `goal`, `remaining`, `percent_of_goal`, and `goal_source` on nutrient sensors when available.
- Expose normalized `goals`, `remaining`, and `goal_source` on the Nutrition diary sensor.
- Use per-day goal overrides when `day_of_week` is an unambiguous English weekday name; otherwise fall back safely to the default goal.

## 0.1.0

- Initial read-only Home Assistant MVP.
- Config flow authentication without storing the MyFitnessPal password.
- Refresh-token based polling.
- Daily food diary retrieval and normalization.
- Calories, carbohydrates, protein, fat, fiber, sugar and Nutrition diary sensors.
- 15-minute polling interval.
- Swedish and English translations.
