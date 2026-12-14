# Read-only MyFitnessPal API scope

HA-MyFitnessPal intentionally uses MyFitnessPal as the source of truth and exposes data to Home Assistant without writing anything back.

The integration currently depends on [`Rift-Walker/mfp-api`](https://github.com/Rift-Walker/mfp-api), pinned to a known revision. The upstream client exposes several read surfaces that are useful for Home Assistant features.

## Implemented

All requests go through one module, `custom_components/myfitnesspal/client.py`. No other module imports the upstream client, and that module contains no write call.

Everything below is per account: each configured account has its own client, its own sign-in and its own updates, so the number of requests is multiplied by the number of accounts. The one thing shared is the wait after "too many requests", described below.

A normal update, by default every 15 minutes (the options allow 30 or 60, and hourly from 00:00 to 06:00), makes two requests: one diary read (food and exercise together) and one water read. The goals are read at start and then at most every six hours, which adds a third request to those updates. Two exceptions: the Refresh button reads them at once, and a failed read is tried again after an hour. Goals that were due but never asked, because an earlier read of the same update failed or was told to slow down, are not a failed read: they are asked again at the next update.

Signing in costs requests too. The access token lasts about an hour, so at start-up and roughly once an hour the first read is preceded by two requests to the sign-in server (a client token and a token renewal). A read answered with 401 is retried once after a renewal; there is no other retry.

Two things add an update to the schedule, both through the coordinator's normal refresh request and so subject to the waits below: one at 00:00:30 local time each day, and the Refresh button, which also reads the goals and works once a minute at most. Neither makes a request while a wait is on.

When things go wrong the integration asks less, not more:

- After "too many requests" or "forbidden" from the diary or goals, nothing is asked for at least an hour, and as long as MyFitnessPal says, up to a day. This wait is shared: when any account is told to slow down, no account asks until it is over (it is kept in `hass.data` under the shared keys `coordinator.SHARED_WAIT` and `coordinator.SHARED_WATER_WAIT`). From the water host, only water waits, again for every account.
- When nothing answers at all for an account, nothing is asked for that account for the next 14 minutes, however often Home Assistant retries the setup. This wait is not shared.
- Nothing makes more than one update a minute per account (an update is the two or three requests described above, made back to back), and only one update runs at a time per account. The first update of a new day is the one exception. If the last update failed entirely, another one within the minute fails without asking, and a reload within the minute does not bring older data back as current. A clock set back does not stall this: the minute then counts as over.
- Reloading the integration (which Home Assistant also does when a disabled sensor is enabled) adds no request. Per account, the integration keeps in memory when MyFitnessPal was last asked, the goals on hand, when and how the goals read last failed, a refused token, the values it holds and the last day read. A new coordinator picks them up, so within a minute of the last update a reload asks nothing (if that update failed entirely, setup is retried instead), later it leaves out the goals while they are less than six hours old and its first read signs in again (two extra requests to the sign-in server), and a reload after a refused sign-in with the same token asks nothing. Removing an account deletes what was kept for it. This is in memory only: after a restart of Home Assistant everything is read once and a wait that was in force is forgotten.
- After a refused sign-in nothing is asked for that account until the user has signed in again; other accounts are not affected. A refusal of the goals read alone, in an update whose diary read worked, is not a refused sign-in: it is a failed goals read.
- A failed goals read (one that was asked), or a refused or unusable water read, is tried again after an hour (per account). After a failed goals read the goals on hand are used for up to 12 hours.
- When a read fails for lack of a network while the sign-in on hand has run out (it has to be renewed first), the rest of that update's reads are skipped, because each would only repeat the failed renewal. A read that fails while the sign-in is still good does not skip the others.
- Unloading the integration stops further updates from starting and waits for one that is under way, so the renewed sign-in is saved first. If the unload does not go through, updates carry on. An update never replaces a sign-in made after its client was created, and a refusal is held against the token its own client used.

### Food diary

`GET /v2/diary` with `types=food_entry,exercise_entry`, the same path and fields the upstream client's `get_food_diary` and `get_exercise_diary` use, combined into one request.

Used for:

- individual food entries
- meal names
- serving information
- per-entry nutrient contents
- today's aggregated nutrient totals

One diary request is made per coordinator update. It also carries the exercise diary.

### Nutrient goals

`GET /v2/nutrient-goals`, as the upstream client's `get_goals` does.

Used for:

- calorie goal
- macro goals
- other nutrient goals when MyFitnessPal supplies them
- remaining values and percentage of goal
- MyFitnessPal exercise-energy allocation settings used to calculate effective daily calorie and macro targets

One goals request is made at start and then at most every six hours. A per-weekday goal is still picked by the current date on every update, from the record on hand.

HA-MyFitnessPal preserves both the selected unadjusted goal bundle (`base_goals`) and the exercise-adjusted daily values (`goals`). When MyFitnessPal is configured to assign exercise energy to the daily budget, real exercise calories and partner calorie-adjustment entries can change the effective daily goal. Macro targets are adjusted with MyFitnessPal's own exercise carbohydrate, fat and protein percentages (whole percents: 1 means 1 %) rather than a hard-coded ratio. An adjusted goal is never below zero.

A goal object holds nutrient goals and settings side by side. Only the nutrient goals reach `goals`, `base_goals` and `remaining`; the settings (`assign_exercise_energy`, the `exercise_*_percentage` fields, `meal_goals`) are used for the adjustment only. The `goal_adjustment` attribute reports `applied`, `off` or `unknown`; with an unknown setting, or unknown exercise energy for the day, the goals are published as the base goals.

Energy values are read in calories or kilojoules (converted); any other unit is treated as unknown.

### Water intake

`MfpClient.get_water(date)`

Used for today's water intake in milliliters. This read uses MyFitnessPal's website JSON endpoint rather than the REST v2 host. The integration treats water as optional/fail-soft so a water-specific failure does not prevent food diary updates.

One water request is made per coordinator update.

### Exercise diary

Exercise entries arrive in the same diary request as the food entries; there is no separate exercise request.

Live testing confirmed three distinct kinds of exercise data:

- normal cardio entries with duration, calories, start time and METS
- strength entries with set/repetition/weight data but no duration, start time or calories in the tested entries
- MyFitnessPal partner calorie-adjustment entries, including Garmin Connect metadata

A calorie adjustment is still returned as `type: exercise_entry`, so it must not be counted as exercise. The reliable discriminator in the tested payload is:

```python
entry.get("is_calorie_adjustment") is True
```

The implementation also checks the nested exercise flag as a defensive fallback. Garmin Connect adjustment payloads are preserved separately from real exercise entries and can contain metadata such as steps, projected calorie burn, partner exercise calories and partner name.

The nested `exercise.deleted` field is not used as a diary-entry filter. Tested valid diary entries, including a built-in MyFitnessPal exercise and the Garmin calorie adjustment, were returned with `exercise.deleted: true`.

Home Assistant representation:

- Exercise calories sensor, excluding partner calorie adjustments
- Exercise duration sensor, summing only real entries that provide a usable duration (a finite number that is not negative; anything else is unknown)
- Exercise diary sensor whose state is the number of real exercise entries and whose attributes contain normalized exercise entries plus separate calorie-adjustment metadata
- `goal_adjustment_calories` metadata exposing the combined real-exercise/partner value used for effective-goal calculation; it, and the exercise calories total, are unknown when a cardio entry or calorie adjustment has no usable energy (a strength entry with no energy counts as zero)

Food and exercise succeed or fail together. If the diary read fails, the nutrition and exercise entities keep their last values from the same day for up to an hour and then become unavailable rather than reporting false zero values.

#### Strength-entry normalization

An explicit asymmetric live test entered **4 Set / 7 Reps / 12 kg** in the MyFitnessPal UI and returned:

- `sets: 4`
- `reps_per_set: 7`
- `quantity: 28`
- `weight_per_set: {unit: pounds, value: 26.4555}`

This confirms the direct field mapping used by the integration:

- MyFitnessPal UI `Set` -> API `sets`
- MyFitnessPal UI `Reps` -> API `reps_per_set`
- API `quantity` -> total repetitions (`sets * reps_per_set` in the tested data)
- MyFitnessPal UI `Vikt` -> API `weight_per_set`

`weight_per_set` was returned as pounds even though the MyFitnessPal UI was being used metrically. The 12 kg test entry returned approximately 26.4555 lb. Therefore HA-MyFitnessPal does not infer the display unit from country/locale and does not assume that the raw API unit matches the user's MyFitnessPal presentation.

Unit policy for exercise weights:

1. Read and respect the raw unit supplied by MyFitnessPal.
2. Normalize the internal value to SI, using kilograms for weight.
3. Preserve the original raw value and raw unit in normalized diary metadata for diagnostics.
4. Let Home Assistant's configured unit system control user-facing presentation where applicable rather than deriving units from country codes.

Conceptually:

```yaml
weight_kg: 12.0
raw_weight:
  value: 26.4555
  unit: pounds
```

No MyFitnessPal exercise write methods are called.

## Available in the pinned client, not polled by HA-MyFitnessPal

### Weight measurements

`MfpClient.get_measurements(measurement_type="Weight", ...)`

The upstream client can read weight measurements. HA-MyFitnessPal deliberately does not poll that endpoint in the current integration.

If weight support is ever added, a likely Home Assistant representation would be a latest-weight sensor with measurement date metadata. Historical import should only be considered if there is a clear need.

### Multi-day nutrition reports

`MfpClient.get_report(start_date, end_date)`

There is no dedicated server-side report endpoint. The upstream helper performs one food-diary request per day and aggregates the results client-side. Because that can multiply API traffic quickly, HA-MyFitnessPal does not call it from the normal coordinator update.

Any future history feature should use a separate, lower-frequency update path or local Home Assistant statistics rather than repeatedly re-fetching long date ranges.

## Nutrient fields available without extra API traffic

The normal food diary can contain more nutrients than the default six sensors. HA-MyFitnessPal normalizes every numeric nutrient returned by MyFitnessPal into the Nutrition diary `totals` attribute.

Optional disabled-by-default sensors expose common secondary values when present:

- saturated fat
- polyunsaturated fat
- monounsaturated fat
- trans fat
- cholesterol
- sodium
- potassium
- added sugars

These sensors do **not** add API requests; they reuse the diary data already fetched by the coordinator.

## Event-loop safety

The upstream client is synchronous and creates `httpx` clients that may perform blocking SSL certificate loading during construction. HA-MyFitnessPal creates the MyFitnessPal authentication/client objects in Home Assistant's executor during coordinator setup, and normal polling also runs through the executor. This keeps synchronous HTTP-client setup and API calls outside Home Assistant's event loop.

## Intentionally not implemented

HA-MyFitnessPal does not call the write methods exposed by the upstream client, including food logging, deletion, exercise logging, measurements, water updates or goal updates.
