"""Module 2 - Unit calculation and input validation."""
import re

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
MAX_UNITS = 100000


def _num(value, label):
    try:
        n = float(str(value).strip())
    except (TypeError, ValueError):
        raise ValueError(f"{label} must be a number.")
    if n != n or n in (float("inf"), float("-inf")):
        raise ValueError(f"{label} must be a valid number.")
    if n < 0:
        raise ValueError(f"{label} cannot be negative.")
    return n


def calculate_units(prev_reading, curr_reading):
    """Unit Delta = current reading - previous reading."""
    prev = _num(prev_reading, "Previous reading")
    curr = _num(curr_reading, "Current reading")
    if curr < prev:
        raise ValueError("Current reading cannot be less than the previous reading.")
    return round(curr - prev, 2)


def validate_entry(form):
    """Validate the Add/Edit form.  Returns a clean dict or raises ValueError."""
    month = (form.get("month") or "").strip()
    if not MONTH_RE.match(month):
        raise ValueError("Select a valid month.")
    mode = form.get("entry_mode", "METER")
    if mode not in ("METER", "DIRECT"):
        raise ValueError("Invalid entry mode.")

    prev = curr = None
    if mode == "METER":
        prev = _num(form.get("prev_reading"), "Previous reading")
        curr = _num(form.get("curr_reading"), "Current reading")
        units = calculate_units(prev, curr)
    else:
        units = round(_num(form.get("units"), "Units consumed"), 2)

    if units > MAX_UNITS:
        raise ValueError(f"Units consumed look unrealistic (> {MAX_UNITS}). Please re-check.")
    notes = (form.get("notes") or "").strip()[:200]
    return {"month": month, "mode": mode, "prev": prev, "curr": curr, "units": units, "notes": notes}
