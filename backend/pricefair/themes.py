"""Bill themes: which kind of bill this is. A theme sets the look of the app and which items a line leans toward."""

from __future__ import annotations

from collections import Counter

from .textnorm import contains_term, norm, words

THEMES = ("food", "grocery", "bike", "car", "fuel", "travel", "hotel", "health", "electronics", "appliance", "home",
          "build", "utility", "fashion", "beauty", "jewellery", "furniture", "education", "event", "fun", "pets",
          "farm", "courier", "office", "rent")
_THEME_OF_KEY = {"vehicle.two_wheeler": "bike", "vehicle.car": "car", "vehicle.buy": "car", "personal.salon": "beauty",
                 "personal.tailoring": "fashion", "personal.laundry": "fashion", "home.tiling": "build"}

# Words in a bill's heading (shop name, form fields) that say what kind of bill it is.
HEADER_WORDS: dict[str, tuple[str, ...]] = {
    "food": ("restaurant", "cafe", "café", "dhaba", "bistro", "kitchen", "biryani", "pizzeria", "bakery", "sweets", "diner",
             "bar", "grill", "eatery", "canteen", "table no", "covers", "waiter", "steward", "kot", "dine in", "zomato",
             "swiggy", "restaurante", "ristorante", "रेस्टोरेंट", "ढाबा", "होटल एंड रेस्टोरेंट", "مطعم"),
    "grocery": ("supermarket", "kirana", "general store", "provision store", "grocery", "mart", "hypermarket", "bazaar",
                "dmart", "walmart", "tesco", "lidl", "aldi", "carrefour", "supermercado", "किराना"),
    "bike": ("two wheeler", "bike point", "motorcycles", "hero motocorp", "tvs motor", "royal enfield", "bajaj auto"),
    "car": ("car care", "car service", "maruti suzuki", "hyundai", "tata motors", "auto workshop", "odometer"),
    "fuel": ("petroleum", "filling station", "fuel station", "petrol pump", "indian oil", "bharat petroleum", "hpcl",
             "nozzle", "shell", "gas station"),
    "travel": ("airlines", "airways", "railway", "irctc", "travels", "cabs", "pnr", "boarding", "indigo", "e ticket", "taxi"),
    "hotel": ("check in", "check out", "room no", "lodge", "resort", "guest house", "hotel", "inn", "no of nights", "hostel"),
    "health": ("hospital", "clinic", "pharmacy", "medical store", "medicals", "chemist", "diagnostics", "pathology", "patient",
               "dr", "nursing home", "laboratory", "batch no", "farmacia", "अस्पताल", "मेडिकल", "صيدلية"),
    "electronics": ("mobiles", "electronics", "computers", "imei", "croma", "vijay sales", "reliance digital"),
    "utility": ("electricity board", "consumer no", "meter no", "meter reading", "units consumed", "broadband", "discom",
                "water board", "sanctioned load", "बिजली"),
    "fashion": ("garments", "textiles", "boutique", "fashion", "apparel", "tailors", "sarees", "footwear", "dry cleaners"),
    "beauty": ("salon", "saloon", "parlour", "parlor", "spa", "barber", "beauty"),
    "jewellery": ("jewellers", "jewelers", "jewellery", "hallmark", "net wt", "gross wt", "carat"),
    "furniture": ("furniture", "furnishings", "interiors"),
    "education": ("school", "college", "university", "academy", "tuition", "coaching", "student", "institute", "roll no", "books"),
    "event": ("events", "caterers", "decorators", "photography", "studio", "banquet"),
    "fun": ("cinema", "cinemas", "multiplex", "gym", "fitness", "theatre", "amusement"),
    "pets": ("veterinary", "pet shop", "pet clinic", "vet"),
    "farm": ("fertilizers", "krishi", "seeds", "agro", "tractors", "खाद भंडार"),
    "courier": ("courier", "logistics", "consignment", "awb", "transport", "cargo", "consignee"),
    "office": ("advocate", "chartered accountant", "notary", "consultants", "insurance", "bank", "policy no"),
    "build": ("hardware store", "building material", "cement", "steel traders", "constructions", "contractor", "tiles"),
    "home": ("plumbing", "electricals", "pest control", "packers and movers", "home services"),
    "appliance": ("air conditioning", "refrigeration", "appliances", "service centre lg", "whirlpool", "voltas"),
    "rent": ("rent receipt", "landlord", "tenant", "lease"),
}


def theme_of(category: str, subcategory: str) -> str:
    return _THEME_OF_KEY.get(f"{category}.{subcategory}", category if category in THEMES else "home")


def header_votes(rows: list[str]) -> Counter[str]:
    votes: Counter[str] = Counter()
    for row in rows:
        text = norm(row)
        row_words = words(text)
        for theme, terms in HEADER_WORDS.items():
            if contains_term(text, row_words, terms):
                votes[theme] += 1.5
    return votes
