"""All decisions that are plain rules. No AI and no Streamlit in this file."""
import calendar
import re
from datetime import date, timedelta

CYCLES = ["weekly", "monthly", "annual"]
REMIND_DEFAULT, REMIND_MIN, REMIND_MAX = 3, 1, 14
BIG_CHARGE = 100.0  # the app never says "Keep" on its own for a charge this big

MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if name}
MONTHS.update({name.lower(): i for i, name in enumerate(calendar.month_abbr) if name})
MONTHS["sept"] = 9
_M = "|".join(sorted(MONTHS, key=len, reverse=True))
DATE_PATTERNS = [
    re.compile(r"\b(?P<y>20\d\d)-(?P<m>\d{1,2})-(?P<d>\d{1,2})\b"),
    re.compile(rf"\b(?P<mon>{_M})\.?\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?,?\s+(?P<y>20\d\d)\b", re.I),
    re.compile(rf"\b(?P<d>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<mon>{_M})\.?,?\s+(?P<y>20\d\d)\b", re.I),
    re.compile(r"\b(?P<m>\d{1,2})/(?P<d>\d{1,2})/(?P<y>20\d\d)\b"),  # US order
]
MONEY = re.compile(r"(?:US\$|\$)\s?(\d{1,3}(?:,\d{3})+|\d+)(\.\d{1,2})?")
NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
                "six": 6, "seven": 7, "fourteen": 14, "thirty": 30}


def clamp_remind(days):
    try:
        days = int(days)
    except (TypeError, ValueError):
        return REMIND_DEFAULT
    return max(REMIND_MIN, min(REMIND_MAX, days))


def find_dates(text):
    """Every full date (with a year) in the text. A date without a year is ignored on purpose."""
    found = []
    for pattern in DATE_PATTERNS:
        for hit in pattern.finditer(text or ""):
            g = hit.groupdict()
            month = MONTHS[g["mon"].lower()] if g.get("mon") else int(g["m"])
            try:
                value = date(int(g["y"]), month, int(g["d"]))
            except ValueError:
                continue
            if value not in found:
                found.append(value)
    return found


def find_prices(text):
    out = []
    for hit in MONEY.finditer(text or ""):
        value = float(hit.group(1).replace(",", "") + (hit.group(2) or ""))
        if value not in out:
            out.append(value)
    return out


def find_trial_length(text):
    """('days', 7) or ('months', 1) from words like '7-day', 'two weeks', '1 month'."""
    words = "|".join(NUMBER_WORDS)
    hit = re.search(rf"\b(\d{{1,3}}|{words})[\s-]*(day|week|month)s?\b", text or "", re.I)
    if not hit:
        return None
    raw = hit.group(1).lower()
    count = int(raw) if raw.isdigit() else NUMBER_WORDS[raw]
    unit = hit.group(2).lower()
    if unit == "week":
        return ("days", count * 7)
    return ("days", count) if unit == "day" else ("months", count)


def add_months(day, months):
    year, month = divmod(day.month - 1 + months, 12)
    year, month = day.year + year, month + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def trial_end(start, length):
    unit, count = length
    return start + timedelta(days=count) if unit == "days" else add_months(start, count)


def next_renewal(first, cycle, after):
    """First renewal date later than 'after', counted from the original date."""
    current, step = first, 0
    while current <= after:
        step += 1
        if cycle == "weekly":
            current = first + timedelta(weeks=step)
        else:
            current = add_months(first, step * (1 if cycle == "monthly" else 12))
    return current


def effective_charge_date(sub, today):
    """After a charge the user agreed to keep has passed, move on to the next one only."""
    first = date.fromisoformat(sub["charge_date"])
    if not sub.get("kept_on"):
        return first
    kept = date.fromisoformat(sub["kept_on"])
    return kept if today <= kept else next_renewal(first, sub["cycle"], kept)


def urgency(sub, today, remind_days):
    """Returns (level, days left to cancel). Cancel-by is one day before the charge."""
    if sub["status"] != "active":
        return ("CLOSED", None)
    charge = effective_charge_date(sub, today)
    days_left = (charge - timedelta(days=1) - today).days
    if sub.get("kept_on") == charge.isoformat() and charge >= today:
        return ("KEEPING", days_left)
    if charge < today:
        return ("CHECK STATEMENT", days_left)
    if days_left <= 0:
        return ("CANCEL NOW", days_left)
    if days_left <= clamp_remind(remind_days):
        return ("DUE SOON", days_left)
    return ("OK", days_left)


def monthly_cost(price, cycle):
    return price * {"weekly": 52 / 12, "monthly": 1, "annual": 1 / 12}[cycle]


def suggest(price, cycle, uses_last_30, essential):
    """Keep / Cancel / You decide. Advice only: it never changes a reminder."""
    if uses_last_30 is None:
        return ("YOU DECIDE", "I don't know how often you use it.")
    if uses_last_30 == 0:
        if essential:
            return ("YOU DECIDE", "Marked essential, but not used in the last 30 days.")
        return ("CANCEL", "Not used in the last 30 days.")
    per_use = monthly_cost(price, cycle) / uses_last_30
    if price >= BIG_CHARGE:
        return ("YOU DECIDE", f"${price:,.2f} in one charge is too big to wave through "
                              f"(about ${per_use:.2f} per use).")
    if essential or per_use <= 2:
        return ("KEEP", f"About ${per_use:.2f} per use.")
    if per_use >= 5:
        return ("CANCEL", f"About ${per_use:.2f} per use.")
    return ("YOU DECIDE", f"About ${per_use:.2f} per use, which is borderline.")


def normalize_name(name):
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def is_duplicate(name, subs):
    key = normalize_name(name)
    return any(s["status"] == "active" and normalize_name(s["name"]) == key for s in subs)


def validate_new(name, price, cycle, charge, subs, today):
    """Reasons the record may NOT be saved."""
    problems = []
    if not normalize_name(name):
        problems.append("Enter the service name.")
    if price is None or price <= 0:
        problems.append("Enter the price you will be charged (more than $0).")
    if cycle not in CYCLES:
        problems.append("Choose weekly, monthly or annual.")
    if charge is None:
        problems.append("Enter the charge date. I will not guess it.")
    elif charge < today:
        problems.append("That charge date has already passed. Check your statement.")
    if normalize_name(name) and is_duplicate(name, subs):
        problems.append("You are already tracking this service.")
    return problems


def _ics_text(value):
    return (str(value).replace("\\", "\\\\").replace(";", "\\;")
            .replace(",", "\\,").replace("\r", " ").replace("\n", " "))


def build_ics(sub, today, remind_days):
    """Calendar file with two all-day reminders: early warning and last day to cancel."""
    charge = effective_charge_date(sub, today)
    cancel_by = charge - timedelta(days=1)
    early = cancel_by - timedelta(days=clamp_remind(remind_days))
    name = _ics_text(sub["name"])
    days = []
    for when, title in [(early, f"Decide soon: {name}"), (cancel_by, f"LAST DAY to cancel {name}")]:
        when = max(when, today)
        if when not in [d for d, _ in days]:
            days.append((when, title))
        else:
            days[-1] = (when, title)
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//SubWatch//EN"]
    for i, (when, title) in enumerate(days):
        lines += ["BEGIN:VEVENT",
                  f"UID:{sub['id']}-{charge.isoformat()}-{i}@subwatch",
                  f"DTSTAMP:{today:%Y%m%d}T000000Z",
                  f"DTSTART;VALUE=DATE:{when:%Y%m%d}",
                  f"DTEND;VALUE=DATE:{when + timedelta(days=1):%Y%m%d}",
                  f"SUMMARY:{title}",
                  f"DESCRIPTION:Charge of ${sub['price']:.2f} on {charge.isoformat()}.",
                  "BEGIN:VALARM", "ACTION:DISPLAY", f"DESCRIPTION:{title}",
                  "TRIGGER:PT9H", "END:VALARM", "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
