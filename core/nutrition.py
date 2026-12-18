"""Read-only product nutrition references as supplied by the clinical dietitian.

All values refer to 100 g of DRY powder, never to 100 ml of prepared milk.
No treatment, dosing, or daily intake target is calculated here.
"""
from decimal import Decimal, ROUND_HALF_UP
import re

PRODUCTS = (
    {
        "name": "Frisolac AC",
        "kcal_per_100g": Decimal("503"),
        "carbs_per_100g": Decimal("56.2"),
        "scoop_g": Decimal("4.33"),
    },
    {
        "name": "Super Soluble Maxijul",
        "kcal_per_100g": Decimal("380"),
        "carbs_per_100g": Decimal("95"),
        "scoop_g": Decimal("5"),
    },
)


def nutrition_reference_products():
    """Product data plus simple per-scoop arithmetic, not a feeding prescription."""
    result = []
    for product in PRODUCTS:
        item = dict(product)
        item["kcal_per_scoop"] = (
            product["kcal_per_100g"] * product["scoop_g"] / 100
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        item["carbs_per_scoop"] = (
            product["carbs_per_100g"] * product["scoop_g"] / 100
        ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        result.append(item)
    return result


def normalize_product_labels(value):
    """Fix display typos only; never change quantities or feeding intervals."""
    value = str(value or "")
    value = re.sub(r"\bFrysolac\b", "Frisolac", value, flags=re.IGNORECASE)
    value = re.sub(r"\bδιατροφολόγος\b", "κλινική διαιτολόγος", value, flags=re.IGNORECASE)
    value = re.sub(r"\bδιατροφολόγου\b", "κλινικής διαιτολόγου", value, flags=re.IGNORECASE)
    value = re.sub(r"\bδιατροφολόγο\b", "κλινική διαιτολόγο", value, flags=re.IGNORECASE)
    return value


# Previous confirmed dilution (5 formula scoops + 5 g Maxijul, about 175 ml)
# and current dilution (6 formula scoops + 5 g Maxijul, about 205 ml).
# Other preparations require their final prepared volume to be recorded.
KNOWN_PREPARATIONS_ML = {
    (Decimal("6"), Decimal("1")): Decimal("205"),
    (Decimal("5"), Decimal("1")): Decimal("175"),
}


def _quantity_in_scoops(value, scoop_size_g, *, empty_is_zero=False):
    """Safely interpret historic meal strings; never guess from unknown text."""
    text = str(value or "").strip().lower().replace(",", ".")
    if not text:
        return Decimal("0") if empty_is_zero else None
    if text in {"0", "0.0", "χωρίς", "none", "no"}:
        return Decimal("0")

    # A grams-only supplement entry (e.g. '5 g') is not five scoops.
    grams_match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:g|gr|γραμμάρια)", text)
    if grams_match:
        return Decimal(grams_match.group(1)) / scoop_size_g

    match = re.search(r"(?<!\w)(\d+(?:\.\d+)?)(?!\w)", text)
    if not match:
        return None
    quantity = Decimal(match.group(1))
    return quantity if Decimal("0") <= quantity <= Decimal("30") else None


def _milk_nutrition(meal):
    """Unrounded milk nutrients; a zero recorded intake needs no recipe."""
    raw = meal.consumed_ml
    if raw is None:
        return None
    consumed = Decimal(str(raw))
    if not consumed.is_finite() or consumed < 0:
        return None
    if consumed == 0:
        return (Decimal("0"), Decimal("0"), Decimal("0"), None)
    formula_scoops = _quantity_in_scoops(getattr(meal, "formula", ""), PRODUCTS[0]["scoop_g"])
    maxijul_scoops = _quantity_in_scoops(getattr(meal, "supplement", ""), PRODUCTS[1]["scoop_g"], empty_is_zero=True)
    if formula_scoops is None or maxijul_scoops is None or formula_scoops <= 0:
        return None
    volume = getattr(meal, "prepared_volume_ml", None)
    if volume is None:
        volume = KNOWN_PREPARATIONS_ML.get((formula_scoops, maxijul_scoops))
    if volume is None:
        return None
    volume = Decimal(str(volume))
    if not volume.is_finite() or volume <= 0:
        return None
    formula_g = formula_scoops * PRODUCTS[0]["scoop_g"]
    maxijul_g = maxijul_scoops * PRODUCTS[1]["scoop_g"]
    portion = consumed / volume
    return (
        formula_g * PRODUCTS[0]["kcal_per_100g"] / 100 * portion,
        maxijul_g * PRODUCTS[1]["kcal_per_100g"] / 100 * portion,
        (formula_g * PRODUCTS[0]["carbs_per_100g"] + maxijul_g * PRODUCTS[1]["carbs_per_100g"]) / 100 * portion,
        volume,
    )


def _solid_nutrition(meal, nutrient, upper):
    """Return known nutrient sum and whether any solid entry is unknown."""
    total = Decimal("0")
    complete = True
    known = False
    foods = getattr(meal, "solid_foods", []) or []
    for item in foods:
        try:
            grams = Decimal(str(item["grams"]))
            if not grams.is_finite() or grams < 0:
                raise ValueError("Invalid grams")
            if grams == 0:
                known = True
                continue
            per_100 = Decimal(str(item[nutrient]))
            if not per_100.is_finite() or not 0 <= per_100 <= upper:
                raise ValueError("Invalid nutrient")
            total += grams * per_100 / 100
            known = True
        except (KeyError, TypeError, ValueError, ArithmeticError):
            complete = False
    return total, complete, known


def _one_decimal(value):
    return value.quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)


def estimate_meal_energy(meal):
    """Estimate energy from the recorded milk volume and consumed solids once."""
    missing = {"kcal": None, "carbs_g": None, "solid_kcal": None,
               "frisolac_kcal": None, "maxijul_kcal": None,
               "prepared_volume_ml": None, "reason": "incomplete"}
    if meal.status == "missed":
        return missing
    milk = _milk_nutrition(meal)
    if milk is None:
        return missing
    frisolac, maxijul, carbs, volume = milk
    solid, solid_complete, _ = _solid_nutrition(meal, "kcal", 900)
    solid_carbs, carbs_complete, _ = _solid_nutrition(meal, "carbs", 100)
    if not solid_complete or not carbs_complete:
        return missing
    return {
        "kcal": _one_decimal(frisolac + maxijul + solid),
        "carbs_g": _one_decimal(carbs + solid_carbs),
        "solid_kcal": _one_decimal(solid),
        "frisolac_kcal": _one_decimal(frisolac),
        "maxijul_kcal": _one_decimal(maxijul),
        "prepared_volume_ml": volume,
        "reason": "estimated",
    }


def chart_calorie_summary(meals):
    """Plot documented components even when other components are missing.

    Incomplete bars must always be visibly identified as partial, never
    displayed as a complete daily intake. No historical records are modified.
    """
    totals = {"frisolac": Decimal("0"), "maxijul": Decimal("0"), "solid": Decimal("0")}
    available = dict.fromkeys(totals, False)
    incomplete = False
    for meal in meals:
        if meal.status == "missed":
            continue
        foods = getattr(meal, "solid_foods", []) or []
        if meal.consumed_ml is None and not foods:
            continue
        milk = _milk_nutrition(meal)
        if milk is None:
            incomplete = True
        else:
            totals["frisolac"] += milk[0]
            totals["maxijul"] += milk[1]
            available["frisolac"] = available["maxijul"] = True
        solid, solid_complete, solid_known = _solid_nutrition(meal, "kcal", 900)
        totals["solid"] += solid
        available["solid"] |= solid_known or (milk is not None and not foods)
        incomplete |= not solid_complete
    return {
        "known_kcal": float(_one_decimal(sum(totals.values()))) if any(available.values()) else None,
        **{"known_" + name + "_kcal": float(_one_decimal(value)) if available[name] else None
           for name, value in totals.items()},
        "chart_incomplete": incomplete,
    }


def summarize_meal_energy(meals):
    """Do not present a partial computed sum as the complete daily intake."""
    total_kcal = Decimal("0")
    total_carbs = Decimal("0")
    total_solid_kcal = Decimal("0")
    counted_ml = 0
    missing_ml = 0
    count = 0
    missing_count = 0
    for meal in meals:
        if meal.status == "missed" or meal.consumed_ml is None:
            continue
        value = estimate_meal_energy(meal)
        if value["kcal"] is None:
            missing_count += 1
            missing_ml += meal.consumed_ml
            continue
        total_kcal += value["kcal"]
        total_solid_kcal += value["solid_kcal"]
        total_carbs += value["carbs_g"]
        counted_ml += meal.consumed_ml
        count += 1
    return {
        "kcal": total_kcal.quantize(Decimal("0.1")),
        "solid_kcal": total_solid_kcal.quantize(Decimal("0.1")),
        "milk_kcal": (total_kcal - total_solid_kcal).quantize(Decimal("0.1")),
        "carbs_g": total_carbs.quantize(Decimal("0.1")),
        "counted_ml": counted_ml,
        "missing_ml": missing_ml,
        "count": count,
        "missing_count": missing_count,
        "complete": missing_count == 0 and count > 0,
        "has_data": count > 0,
    }

def daily_energy_summaries(meals):
    """Group meal-energy estimates by date, retaining incomplete-day status.

    Strict totals are retained for existing consumers; chart-specific values
    separately expose known components and explicit incomplete status.
    """
    from collections import defaultdict

    by_date = defaultdict(list)
    for meal in meals:
        by_date[meal.date].append(meal)
    return {
        day: {**summarize_meal_energy(day_meals), **chart_calorie_summary(day_meals)}
        for day, day_meals in by_date.items()
    }

