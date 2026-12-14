"""Constants for the MyFitnessPal integration."""

from datetime import time, timedelta

DOMAIN = "myfitnesspal"

CONF_DOMAIN_USER_ID = "domain_user_id"
CONF_REFRESH_TOKEN = "refresh_token"

# Options. The interval is in minutes; 15 is the fastest it is ever polled.
CONF_UPDATE_INTERVAL = "update_interval"
CONF_SLOWER_OVERNIGHT = "slower_overnight"

UPDATE_INTERVAL_CHOICES = (15, 30, 60)
DEFAULT_UPDATE_MINUTES = 15
DEFAULT_SLOWER_OVERNIGHT = True

DEFAULT_UPDATE_INTERVAL = timedelta(minutes=DEFAULT_UPDATE_MINUTES)

# Between these local times, with the option on, updates are hourly.
OVERNIGHT_START = time(0, 0)
OVERNIGHT_END = time(6, 0)
OVERNIGHT_INTERVAL = timedelta(minutes=60)

# At this local time each day one refresh is requested, so yesterday's totals
# stop showing as today's.
MIDNIGHT_REFRESH_AT = time(0, 0, 30)

# A manual refresh is allowed this often at most.
MANUAL_REFRESH_MIN_GAP = timedelta(seconds=60)
