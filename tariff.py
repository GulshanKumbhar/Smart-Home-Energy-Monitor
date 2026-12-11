"""Module 3 - Electricity Bill Estimation (slab-based tariff).

A tariff is a list of slabs.  Each slab is a tuple (lower, upper, rate):
    lower : units already consumed before this slab starts
    upper : last unit that belongs to this slab (None = no limit)
    rate  : price per unit (Rs) inside this slab

Example: (0, 100, 4.71), (100, 300, 10.29), (300, None, 14.55)
A consumption of 250 units = 100 x 4.71 + 150 x 10.29.
"""


def slab_breakdown(units, slabs):
    """Return a list of dicts describing how many units fall in each slab."""
    units = max(float(units), 0.0)
    rows = []
    for lower, upper, rate in slabs:
        top = units if upper is None else min(units, upper)
        used = max(top - lower, 0.0)
        label = f"{int(lower) + 1}+" if upper is None else f"{int(lower) + 1} - {int(upper)}"
        rows.append({
            "label": label,
            "lower": lower,
            "upper": upper,
            "rate": rate,
            "units": round(used, 2),
            "amount": round(used * rate, 2),
        })
    return rows


def estimate_bill(units, slabs, fixed_charge=0.0, duty_percent=0.0):
    """Estimate a monthly bill.

    Returns a dict with energy_charge, fixed_charge, duty, total and the
    per-slab breakdown.  Duty is charged on (energy + fixed).
    """
    rows = slab_breakdown(units, slabs)
    energy = round(sum(r["amount"] for r in rows), 2)
    fixed = round(float(fixed_charge), 2) if units > 0 else 0.0
    duty = round((energy + fixed) * float(duty_percent) / 100.0, 2)
    return {
        "units": round(float(units), 2),
        "energy_charge": energy,
        "fixed_charge": fixed,
        "duty": duty,
        "total": round(energy + fixed + duty, 2),
        "slabs": rows,
    }


def next_slab_info(units, slabs):
    """How many units remain before the consumer enters a costlier slab."""
    for i, (lower, upper, rate) in enumerate(slabs):
        if upper is not None and units <= upper:
            if i + 1 < len(slabs):
                return {
                    "remaining": round(upper - units, 2),
                    "limit": upper,
                    "next_rate": slabs[i + 1][2],
                    "current_rate": rate,
                }
            return None
    return None


def validate_slabs(uppers, rates):
    """Validate slab form input.  Returns (slabs, error_message)."""
    if not rates:
        return None, "At least one slab is required."
    slabs, lower = [], 0.0
    for i, (u, r) in enumerate(zip(uppers, rates)):
        last = i == len(rates) - 1
        try:
            rate = float(r)
        except (TypeError, ValueError):
            return None, f"Slab {i + 1}: rate must be a number."
        if rate < 0:
            return None, f"Slab {i + 1}: rate cannot be negative."
        if last:
            upper = None
        else:
            try:
                upper = float(u)
            except (TypeError, ValueError):
                return None, f"Slab {i + 1}: enter the upper unit limit."
            if upper <= lower:
                return None, f"Slab {i + 1}: upper limit must be greater than {lower:g}."
        slabs.append((lower, upper, rate))
        if upper is not None:
            lower = upper
    return slabs, None
