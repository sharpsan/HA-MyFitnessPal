# Changelog

## Unreleased

This project now continues separately from the original HA-MyFitnessPal, starting from its 0.4.0 release. Documentation and issue links point to `sharpsan/HA-MyFitnessPal`; HACS users add that URL as the custom repository.

### Breaking changes

- **Home Assistant 2025.3.0 or newer is required.** HACS refuses older installations. Update Home Assistant first.
- **The goal attributes hold nutrient goals only.** `goals`, `base_goals` and `remaining` (on the Nutrition diary sensor) no longer contain MyFitnessPal's goal settings (`assign_exercise_energy`, the `exercise_*_percentage` fields, `meal_goals`), which used to leak in as if they were nutrients. If a template or automation read those keys from these attributes, it will find nothing; they still drive the exercise adjustment.
- **Exercise percentages are read as whole percents** (1 means 1 %, not 100 %). A percentage that is missing, not a number, negative or above 100 leaves that macro's goal unadjusted. Adjusted macro goals can differ from before if MyFitnessPal sends a small percentage. `assign_exercise_energy` of "off" means off, blank text is unknown, any other text means on, and anything else is unknown. The words 0.4.0 also treated as off (`"0"`, `"false"`, `"no"`, `"none"`, `"disabled"`) now count as on, so if MyFitnessPal sends one of them, the goals are now adjusted by exercise.
- **A day with nothing logged reads zero, not unknown**, with the whole goal remaining: every nutrient sensor reads zero, and so does any other nutrient that has a goal. Automations that tested for `unknown` on an empty day need to test for zero (or for the Nutrition diary sensor being 0).
- **An exercise entry with no calories** (other than a strength entry, which MyFitnessPal sends without them) makes the day's exercise calories and the goal adjustment unknown, where it counted as zero before.
- **Energy is read in calories or kilojoules** (converted). Any other energy unit is treated as unknown instead of being shown as calories.
- **The Water sensor is unavailable, not unknown,** when its reading fails and no recent value is kept. Change any automation that tests for `unknown` to also handle `unavailable`.
- **Sensors keep their last value from the same day for up to an hour when a read fails, then become unavailable.** The goals are the exception: after a failed goals read the goals on hand are used for up to 12 hours (against today's date), so the goal sensors stay available that long. Before, a failed diary read made every sensor unavailable at once. Each kind of data is now independent: a failed goals or water read no longer fails the diary.
- **Updates are hourly from 00:00 to 06:00 by default.** The new option "Update hourly from 00:00 to 06:00" is on after you upgrade. Turn it off in the integration's options to keep updating at the usual interval all night.
- **Food and exercise come from one request,** so they succeed or fail together: when the diary read fails, the nutrition and exercise sensors keep their last values for up to an hour and then become unavailable together.
- **A goal for a weekday that MyFitnessPal sends as null** now falls back to the default goal for that nutrient instead of overriding it with nothing.
- **The history no longer holds the `entries` attribute** of the Nutrition diary sensor or the `entries` and `calorie_adjustments` attributes of the Exercise diary sensor. They are still on the sensors for templates and automations. For a dashboard, use the data feed instead.
- **The card needs no entity IDs and follows your Home Assistant language** (unless `language` is set). `nutrition_entity` and `exercise_entity` are ignored, so existing cards keep working; you can remove them. A custom card that reads the sensors' attributes can keep doing so, but should move to the data feed.
- **The card's separate loader file is gone.** If you added `ha-myfitnesspal-loader.js` as a dashboard resource by hand, remove that resource: the integration loads the card itself, at an address that changes whenever the card does.
- **The card is listed as "MyFitnessPal" in the card picker**, where it was "HA-MyFitnessPal Card".
- **Sign-in dialog messages changed.** The "MyFitnessPal did not return a refresh token" error is gone (that case now reads as "cannot connect"), and a new message says MyFitnessPal is limiting sign-ins. Nothing to do unless you built on the message keys.

### Added

- **Several accounts.** Add the integration again and sign in with another MyFitnessPal account; the "only one account" limit is gone. Each account has its own device, sensors, options, Refresh button and diagnostics, and makes its own requests. The first account keeps the device name `MyFitnessPal` (so its entity IDs stay as they were); further accounts are `MyFitnessPal 2`, `MyFitnessPal 3` and so on, by their place among the accounts, never by the name they signed in with.
- **Options.** Minutes between updates (15, 30 or 60; 15 is the default and the fastest) and, on by default, hourly updates from 00:00 to 06:00 in Home Assistant's time zone, with the first daytime update at 06:00 or within one interval after it. Changing them does not reload the integration or make a request; they apply from the next scheduled update.
- **Midnight refresh.** One update is requested at 00:00:30 local time each day, so yesterday's totals stop showing as today's. It follows the usual waits.
- **A Refresh button** that reads the diary, the water and the goals at once. It works once a minute at most and makes no request during a wait; it stays available when the last update failed. Pressing it too soon, or during a wait, shows an error that says how many seconds to wait, or the clock time updates resume (both in English only).
- **Calorie goal and Calories remaining sensors** (the remaining amount is negative when over the goal), and disabled-by-default goal and remaining sensors for carbohydrates, protein and fat. They read data already fetched and add no requests.
- **A `goal_adjustment` attribute** on the nutrient sensors and the Nutrition diary sensor: `applied` when exercise energy is added to the goals, `off` when MyFitnessPal's setting is off, and `unknown` when the setting can't be read or the day's exercise energy is unknown (the goals are then the base goals). On the nutrient sensors it is left out when that nutrient has no goal; on the Nutrition diary and Calorie goal sensors it is present and empty when there are no goals.
- **A diagnostics download** with versions, options, how each read went and the shape of the data (counts and key names), and no tokens, names, diary dates or values, so it is safe to attach to a bug report.
- **A data feed** over Home Assistant's websocket API (`myfitnesspal/accounts` and `myfitnesspal/subscribe`) that sends the day's meals, totals, goals, water and exercise now and after every update. Subscribing makes no request to MyFitnessPal. Listing the accounts needs an administrator; subscribing is open to any signed-in user, who then sees the day's diary. Card authors should check the feed's `version` and `ok`.
- **Card: a visual editor** (account, language, and which sections to show in what order) and a `sections` setting that picks and orders the card's sections: `calories`, `macros`, `nutrients`, `details`, `diary` and `training`. `show_training` and `show_nutrition_details` still work. A list of only sections they switch off shows the usual sections minus those.
- **Card: an `entry_id` setting** that picks the account when several are set up.
- **Card: the 12/24-hour setting.** Workout start times and the times in the notice follow Home Assistant's 12/24-hour setting; with no choice made, the card's language decides.
- **Card: a line above the day when its data is old or missing:** that the integration is not asking MyFitnessPal until a given time, that it is showing the diary, goals or water from an earlier time, or that there is nothing from MyFitnessPal for some of them. It shows nothing when all is well.
- **Card: messages** while loading, when the integration or an account is missing, when several accounts are set up and none is chosen, and when there is no data. It says so when the diary or exercise data is unknown instead of showing an empty list or zero workouts, says "No data from MyFitnessPal right now." when the integration's latest update failed entirely, and says "This card is older than the integration. Reload the page." when the feed is of a version it does not know. When the feed can't be reached it tries again every 30 seconds without asking MyFitnessPal for anything.
- **Card: theme colors.** Bar colors can be changed with `--mfp-calories-color`, `--mfp-carbs-color`, `--mfp-fat-color` and `--mfp-protein-color`.
- **Card: sections-view sizing.** The card uses the full width and is as tall as its content, and links to its documentation from the card picker.

### Changed

- **Fewer requests.** The food and exercise diaries are read in one request. The goals are read at start and then at most every six hours (the Refresh button reads them at once, and a failed read is tried again after an hour), so a normal update is two requests (diary and water). A goal changed in MyFitnessPal can take up to six hours to appear; the Refresh button reads it at once.
- **MyFitnessPal gets at most one update a minute** (an update is two or three requests back to back, plus a sign-in renewal about hourly) and one update runs at a time, whatever asks for it (the schedule, the Refresh button, the midnight refresh or an `update_entity` service call). The first update of a new day is the one exception. If the last update failed entirely, another one within the minute fails too without asking, instead of showing older data as current. A clock that is set back does not stall updates: the minute counts as over.
- **After a "too many requests" or "forbidden" answer** nothing is asked for at least an hour, and as long as MyFitnessPal asks, up to a day. It pauses every account, not only the one that got it. From the water host it pauses only the water reading, for every account, and a refusal from that host alone no longer asks for a new sign-in.
- **When nothing answers,** wait 14 minutes before asking again, even while Home Assistant retries the setup every minute or so. This stays with the account.
- **A reload no longer asks again.** Reloading the integration, or enabling a disabled sensor (which makes Home Assistant reload it), makes no request within a minute of the last update and shows what was read before (unless that update failed entirely: then nothing old is shown and the setup is retried); later it reads the diary and water but not the goals while they are less than six hours old, and its first read signs in again (two extra requests to the sign-in server). A reload waits for an update that is under way. A failed goals read, a wait after "too many requests" or an outage, and a refused sign-in carry over a reload too. Restarting Home Assistant starts fresh: everything is read once and a wait that was in force is forgotten.
- **A refused sign-in** stops all requests for that account until you have signed in again; other accounts carry on. A refusal of the goals read alone, after a diary read that worked, is not a refused sign-in: it counts as a failed goals read, with no sign-in prompt.
- **A network failure while the sign-in is being renewed** ends that update's reads, since each would only repeat the renewal. A read that fails with a valid sign-in does not stop the others.
- **A goals read that fails, or a water read that is refused or unusable,** is tried again after an hour, not on every update.
- **An outage no longer asks you to sign in again.** Only a refused token or refused credentials start reauthentication; outages, timeouts and server errors are retried at the next update.
- **The sign-in form** says it cannot connect for an outage instead of reporting wrong credentials, and has its own message when MyFitnessPal is limiting sign-ins. The "signed in again" and "already set up" dialogs now have text, in English and Swedish, and so does the one shown when you add an account that Home Assistant is already waiting for you to sign in to again. When it cannot connect, a line in Home Assistant's log says what went wrong, without your name or password.
- **Adding an account under a name that is already set up** is turned away before MyFitnessPal is asked anything. Before, it signed in first and only then noticed.
- **The MyFitnessPal device is shown as a service** rather than a hardware device. Its identity is unchanged, so entities and automations keep working.
- **An adjusted goal no longer goes below zero.**
- **Card: it updates in place** instead of redrawing on every click and update, so keyboard focus, scroll position and text selection stay where they were and the icon no longer reloads. The expand and collapse buttons say whether they are expanded, and the progress bars are described to screen readers with their name, value and goal.
- **Card: text sizes, text colors, dividers and the error color follow the Home Assistant theme,** and buttons show a focus outline in the theme's primary color.
- **Card: units and time.** Water is shown in US fluid ounces when Home Assistant uses US units, and workout start times in Home Assistant's time zone instead of the browser's (a start time with no time zone is shown as written), and a wait that has already ended is no longer announced.
- **Card: wording.** "1 workout" and "1 value" in the singular, a remaining amount that rounds to 0 no longer reads "over", a meal whose foods have no calories shows a dash instead of "0 kcal", meals with no name are listed under "Other" (other meal names appear after the usual ones in the order MyFitnessPal gives them), and the Swedish card says "pass" and "Kvällssnacks" where English words had slipped in.
- **Internal:** the version is written in one place, the manifest, and a renewed sign-in token is saved after every update, including failed ones. The HTTP clients are closed when setup fails.

### Fixed

- While the water wait that every account shares is on, every account's water reports "throttled", whatever its own last water failure was.
- Entities created on an English Home Assistant had no names: only a Swedish text was shipped, and Home Assistant loads a custom integration's texts by language. A new `translations/en.json` gives them their names. Entities created before keep their existing IDs and can be renamed by hand.
- A very large `Retry-After` from MyFitnessPal no longer causes an error: the wait is a day at most (and an hour at least, as before).
- An exercise duration that is not a real length of time (not a number, infinite, negative, true or false) is now unknown, adds nothing to the exercise minutes and can no longer make the Exercise duration sensor or the data feed unusable.
- A card that cannot be set up (for example its file can't be served) no longer stops the integration from loading; one error is logged and the sensors work as usual.
- A day with nothing logged no longer reads unknown for nutrients that have a goal but no sensor of their own: they read zero with the whole goal remaining.
- An old card is no longer kept by the browser after an update: the card's address changes with it.
- The goals no longer wait an hour when their read was only skipped, because an earlier read in the same update had already failed or was told to slow down: they are asked again by the next update that asks MyFitnessPal at all, and so is a goals request from the Refresh button.
- Reloading the integration while an update is running or just about to start is safe: the reload waits, and no update starts behind it. An unload that does not go through leaves the integration working.
- Signing in again while an update is running keeps the new sign-in: the update no longer overwrites it with an older one, and a refusal met with the old sign-in is not held against the new one.
- The card clears an old error or an old day at once when Home Assistant reconnects, instead of leaving it on screen until the next data arrives.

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
