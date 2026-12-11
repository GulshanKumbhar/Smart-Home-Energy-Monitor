"""Module 4 - Consumption analysis: comparison, alerts and saving tips."""


def analyse(records, threshold_percent=25.0):
    """Annotate chronologically sorted records with comparison data and alerts.

    Rules (all rule-based, no machine learning):
      HIGH   : units exceed the average of the previous (up to) 3 months
               by more than `threshold_percent`.  Needs at least 2 earlier
               months, otherwise the "average" is just last month.
      RISING : units rose by more than `threshold_percent` over last month
               (but not already HIGH).
      DROP   : units fell by more than `threshold_percent` over last month.
      NORMAL : otherwise.
    """
    out = []
    for i, rec in enumerate(records):
        item = dict(rec)
        prev = records[i - 1] if i > 0 else None
        window = records[max(0, i - 3):i]

        item["prev_units"] = prev["units"] if prev else None
        item["change_units"] = None
        item["change_pct"] = None
        item["bill_change"] = None
        if prev:
            item["change_units"] = round(rec["units"] - prev["units"], 2)
            if prev["units"] > 0:
                item["change_pct"] = round((rec["units"] - prev["units"]) / prev["units"] * 100, 1)
            if "bill" in rec and "bill" in prev:
                item["bill_change"] = round(rec["bill"] - prev["bill"], 2)

        item["avg_prev"] = None
        item["status"] = "NORMAL"
        if len(window) >= 2:
            avg = sum(r["units"] for r in window) / len(window)
            item["avg_prev"] = round(avg, 2)
            if avg > 0 and rec["units"] > avg * (1 + threshold_percent / 100):
                item["status"] = "HIGH"
        if item["status"] != "HIGH" and item["change_pct"] is not None:
            if item["change_pct"] > threshold_percent:
                item["status"] = "RISING"
            elif item["change_pct"] < -threshold_percent:
                item["status"] = "DROP"
        out.append(item)
    return out


def alert_message(item, threshold_percent):
    """Human-readable alert text for an analysed record (or None)."""
    if item["status"] == "HIGH":
        return (f"Consumption of {item['units']:g} units is more than "
                f"{threshold_percent:g}% above your recent average of {item['avg_prev']:g} units.")
    if item["status"] == "RISING":
        return (f"Consumption rose {item['change_pct']:g}% compared with the previous month "
                f"({item['prev_units']:g} -> {item['units']:g} units).")
    return None


def compare_months(a, b):
    """Compare two analysed/billed records (a = earlier, b = later)."""
    def diff(x, y):
        d = round(y - x, 2)
        pct = round(d / x * 100, 1) if x else None
        return d, pct
    u_d, u_p = diff(a["units"], b["units"])
    b_d, b_p = diff(a["bill"], b["bill"])
    return {"units_diff": u_d, "units_pct": u_p, "bill_diff": b_d, "bill_pct": b_p}


def suggestions(latest, history, slab_hint=None, threshold_percent=25.0):
    """Basic rule-based electricity saving suggestions."""
    tips = []
    if latest is None:
        return ["Add your first monthly record to receive personalised suggestions."]

    if latest["status"] == "HIGH":
        tips.append("Usage is well above your recent average. Check for appliances left on, "
                    "a faulty fridge/geyser, or a recent change in occupancy.")
    if latest["status"] == "RISING":
        tips.append("Usage is rising month over month. Review which appliances were used more this month.")
    if len(history) >= 3 and all(history[-i]["units"] > history[-i - 1]["units"] for i in (1, 2)):
        tips.append("Consumption has increased for three months in a row. Consider an appliance audit.")
    if slab_hint and slab_hint["remaining"] <= max(20, slab_hint["limit"] * 0.1):
        tips.append(f"You are only {slab_hint['remaining']:g} units below the {slab_hint['limit']:g}-unit slab limit. "
                    f"Units beyond it cost Rs {slab_hint['next_rate']:g}/unit instead of "
                    f"Rs {slab_hint['current_rate']:g}/unit - small savings here reduce your bill noticeably.")
    if latest["units"] > 300:
        tips.append("Heavy usage: set the air conditioner to 24-26 C and use a timer or inverter model.")
    if latest["units"] > 150:
        tips.append("Switch off water heaters/geysers when not needed; use a timer.")
    tips.append("Replace old bulbs with LED lighting (saves up to ~70% on lighting).")
    tips.append("Unplug chargers and switch off appliances at the plug instead of leaving them on standby.")
    tips.append("Prefer BEE 4-5 star rated appliances when replacing refrigerators, ACs and fans.")
    return tips
