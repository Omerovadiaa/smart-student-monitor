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
GEMINI_MODELS = ["gemini-flash-latest", "gemini-flash-lite-latest", "gemini-2.5-flash"]


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def save_state(state):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2, sort_keys=True)


def load_accounts():
    accounts = []
    with open(ACCOUNTS_FILE, encoding="utf-8") as f:
        for line in f:
            name = line.strip().lstrip("@")
            if name and not name.startswith("#"):
                accounts.append(name)
    return accounts


def http_json(url, data=None, headers=None):
    body = None
    if data is not None:
        body = json.dumps(data).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers=headers or {})
    if body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8")), None
    except urllib.error.HTTPError as e:
        try:
            return None, json.loads(e.read().decode("utf-8"))
        except Exception:
            return None, {"error": {"message": str(e)}}
    except Exception as e:
        return None, {"error": {"message": str(e)}}


def send_telegram(text, button_url=None):
    payload = {
        "chat_id": TG_CHAT,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if button_url:
        payload["reply_markup"] = {
            "inline_keyboard": [[{"text": "📲 פתח את הפוסט באינסטגרם", "url": button_url}]]
        }
    url = f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage"
    result, err = http_json(url, data=payload)
    if err:
        print("Telegram error:", err)
    return err is None


def fetch_posts(username):
    fields = (
        f"business_discovery.username({username})"
        "{username,name,media.limit(5){id,caption,timestamp,permalink}}"
    )
    query = urllib.parse.urlencode({"fields": fields, "access_token": META_TOKEN})
    url = f"https://graph.facebook.com/{GRAPH_VERSION}/{IG_USER_ID}?{query}"
    return http_json(url)


def suggest_comments(account_name, caption):
    if not GEMINI_KEY:
        return None
    prompt = (
        "אתה מנהל את עמוד האינסטגרם של 'סטודנט חכם', אפליקציה לסטודנטים בישראל.\n"
        f"החשבון '{account_name}' (מוסד אקדמי או אגודת סטודנטים) העלה עכשיו את הפוסט הבא:\n\n"
        f"\"\"\"{caption[:1500]}\"\"\"\n\n"
        "כתוב 2 הצעות לתגובה קצרה בעברית שתפורסם מהעמוד של סטודנט חכם:\n"
        "1. תגובה חמה וטבעית שמתייחסת ספציפית לתוכן הפוסט, בלי שום פרסום.\n"
        "2. תגובה חמה שמתייחסת לפוסט ומזכירה את סטודנט חכם בעדינות ובטבעיות, בלי לבקש להוריד.\n"
        "כל תגובה עד 15 מילים, לכל היותר 2 אימוג'ים, בלי האשטגים, בגוף ראשון רבים.\n"
        "החזר רק את שתי התגובות, כל אחת בשורה נפרדת, בלי מספור ובלי הסברים."
    )
    payload = {
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.9, "maxOutputTokens": 2048},
    }
    for model in GEMINI_MODELS:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        result, err = http_json(url, data=payload, headers={"x-goog-api-key": GEMINI_KEY})
        if err:
            print(f"Gemini error ({model}):", err)
            continue
        try:
            parts = result["candidates"][0]["content"]["parts"]
            text = "\n".join(p.get("text", "") for p in parts if not p.get("thought"))
        except (KeyError, IndexError, TypeError):
            continue
        lines = [l.strip().lstrip("-•*0123456789.) ").strip() for l in text.splitlines()]
        lines = [l for l in lines if l]
        if lines:
            return lines[:2]
    return None


def is_recent(timestamp):
    try:
        posted = datetime.strptime(timestamp, "%Y-%m-%dT%H:%M:%S%z")
    except (ValueError, TypeError):
        return True
    return datetime.now(timezone.utc) - posted < timedelta(hours=MAX_AGE_HOURS)


def notify_post(username, account_name, post):
    caption = post.get("caption") or ""
    short_caption = caption[:250] + ("…" if len(caption) > 250 else "")
    suggestions = suggest_comments(account_name, caption) if caption else None

    msg = f"📸 <b>פוסט חדש מ-{html.escape(account_name)}</b> (@{html.escape(username)})\n\n"
    if short_caption:
        msg += f"<i>{html.escape(short_caption)}</i>\n\n"
    if suggestions:
        for i, s in enumerate(suggestions, 1):
            msg += f"💬 הצעה {i} (לחיצה מעתיקה):\n<code>{html.escape(s)}</code>\n\n"
    else:
        msg += "💬 לא הצלחתי לנסח הצעה הפעם, אפשר לכתוב תגובה חופשית.\n\n"
    return send_telegram(msg.strip(), button_url=post.get("permalink"))


def main():
    state = load_state()
    seen = state.setdefault("seen", {})
    reported = state.setdefault("reported_errors", {})
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    accounts = load_accounts()
    if not accounts:
        return
    start = state.get("next_index", 0) % len(accounts)
    batch = (accounts[start:] + accounts[:start])[:BATCH_SIZE]
    checked = 0

    for username in batch:
        result, err = fetch_posts(username)
        checked += 1

        if err:
            error = err.get("error", {})
            code = error.get("code")
            message = error.get("message", "")
            print(f"Error for {username}: {code} {message}")

            if code == 190:
                if state.get("token_alert_date") != today:
                    send_telegram(
                        "⚠️ <b>המפתח של Meta פג תוקף או לא תקין.</b>\n"
                        "צריך ליצור מפתח חדש ולעדכן אותו ב-GitHub (META_TOKEN)."
                    )
                    state["token_alert_date"] = today
                break

            if code in (4, 17, 32, 613):
                print("Rate limit reached, stopping this run.")
                checked -= 1
                break

            if reported.get(username) != today:
                send_telegram(
                    f"⚠️ לא הצלחתי לבדוק את @{html.escape(username)}.\n"
                    "ייתכן שהשם שגוי או שזה לא חשבון עסקי/יוצר.\n"
                    f"<code>{html.escape(message[:200])}</code>"
                )
                reported[username] = today
            continue

        reported.pop(username, None)
        discovery = result.get("business_discovery", {})
        account_name = discovery.get("name") or username
        posts = discovery.get("media", {}).get("data", [])
        post_ids = [p["id"] for p in posts if "id" in p]

        if username not in seen:
            seen[username] = post_ids
            print(f"First check for {username}: saved {len(post_ids)} existing posts.")
            continue

        known = set(seen[username])
        new_posts = [p for p in posts if p.get("id") not in known]
        for post in reversed(new_posts):
            if is_recent(post.get("timestamp")):
                print(f"New post from {username}: {post.get('permalink')}")
                notify_post(username, account_name, post)
            known.add(post["id"])

        seen[username] = list(dict.fromkeys(post_ids + seen[username]))[:30]
        time.sleep(1)

    state["next_index"] = (start + checked) % len(accounts)
    save_state(state)


if __name__ == "__main__":
    main()
