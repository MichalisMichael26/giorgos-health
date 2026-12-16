"""Reference nutrition for logging only, not a medical dosing or safety table.

Packaged cereals: local product listings; other values are approximate generic
food composition references. Prepared foods vary by cut, variety and cooking.
Carbohydrate is the source's declared total, not a glucose equivalent.
"""
# Sources: https://www.alphamega.com.cy/en/groceries/baby/baby-food/baby-dry-food/hipp-organic-baby-cereal-100-rice-without-milk-from-4-months-200-g
# https://www.alphamega.com.cy/en/groceries/baby/baby-food/baby-dry-food/hipp-organic-baby-cereal-100-oat-200-g
# https://fdc.nal.usda.gov/ (generic food composition, representative preparations).
def _item(kcal, carbs, source="Ενδεικτική τιμή USDA, ανά 100 g"):
    return {"kcal": kcal, "carbs": carbs, "source": source}


SOLID_NUTRIENTS = {
    "rice_cereal": _item(379, 85.1, "Δημοσιευμένη ετικέτα HiPP 100% ρύζι"),
    "oat_cereal": _item(411, 71.2, "Δημοσιευμένη ετικέτα HiPP 100% βρώμη"),
    "potato": _item(86, 20.0),
    "red_lentils": _item(116, 20.1, "Ενδεικτική τιμή βρασμένης φακής"),
    "chickpeas": _item(164, 27.4),
    "beans": _item(139, 25.1, "Ενδεικτική τιμή βρασμένων λευκών φασολιών"),
    "zucchini": _item(15, 2.7),
    "broccoli": _item(35, 7.2),
    "cauliflower": _item(23, 4.1),
    "spinach": _item(23, 3.8),
    "green_beans": _item(35, 7.9),
    "celery": _item(18, 4.0),
    "cucumber": _item(12, 2.2),
    "chicken": _item(165, 0, "Ενδεικτική τιμή μαγειρεμένου στήθους"),
    "turkey": _item(147, 0, "Ενδεικτική τιμή μαγειρεμένου στήθους"),
    "beef": _item(250, 0, "Ενδεικτική τιμή μαγειρεμένου μοσχαριού, εξαρτάται από την κοπή"),
    "lamb": _item(258, 0, "Ενδεικτική τιμή μαγειρεμένου αρνιού, εξαρτάται από την κοπή"),
    "white_fish": _item(105, 0, "Ενδεικτική τιμή μαγειρεμένου μπακαλιάρου"),
    "egg": _item(155, 1.1, "Ενδεικτική τιμή ολόκληρου βρασμένου αυγού"),
    "olive_oil": _item(884, 0),
}
