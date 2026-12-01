import json
import os
import time
import html
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timezone, timedelta

GRAPH_VERSION = "v27.0"


def clean_env(name):
    # Removes spaces, line breaks and invisible direction marks
    # that sometimes sneak in when copying keys on a phone.
    value = os.environ.get(name, "")
    return "".join(ch for ch in value if ch.isascii() and ch.isprintable() and not ch.isspace())


IG_USER_ID = clean_env("IG_USER_ID")
META_TOKEN = clean_env("META_TOKEN")
TG_TOKEN = clean_env("TELEGRAM_TOKEN")
TG_CHAT = clean_env("TELEGRAM_CHAT_ID")
GEMINI_KEY = clean_env("GEMINI_API_KEY")

STATE_FILE = "state.json"
ACCOUNTS_FILE = "accounts.txt"
MAX_AGE_HOURS = 24
BATCH_SIZE = 30  # accounts checked per run (Meta allows ~200 checks per hour)
GEMINI_MODELS =
