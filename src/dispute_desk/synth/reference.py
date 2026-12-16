"""Made-up names and merchants for the synthetic bank. No real people or merchants."""

from __future__ import annotations

# (first names, last names, arabic-name map or None, share of customers, chance they prefer Arabic)
NAME_POOLS = {
    "emirati": (["Ahmed", "Mariam", "Khalid", "Fatima", "Saeed", "Aisha", "Hamdan", "Noura", "Rashid", "Shamma",
                 "Sultan", "Hessa", "Obaid", "Latifa"],
                ["Al Mazrouei", "Al Ketbi", "Al Suwaidi", "Al Shamsi", "Al Nuaimi", "Al Falasi", "Al Hammadi",
                 "Al Zaabi"], 0.22, 0.6),
    "levant_egypt": (["Omar", "Lina", "Karim", "Rania", "Youssef", "Dina", "Tarek", "Salma", "Hani", "Maya"],
                     ["Haddad", "Khoury", "Mansour", "Saleh", "Nasser", "Farouk", "Aziz", "Darwish"], 0.18, 0.45),
    "south_asia": (["Rahul", "Priya", "Imran", "Ayesha", "Vikram", "Sneha", "Faisal", "Anjali", "Arjun", "Zainab",
                    "Rohan", "Sana"],
                   ["Sharma", "Iyer", "Qureshi", "Khan", "Menon", "Patel", "Siddiqui", "Nair", "Rao", "Malik"],
                   0.32, 0.0),
    "philippines": (["Maria", "Jose", "Angelica", "Mark", "Kristine", "Paolo", "Joy", "Carlo"],
                    ["Santos", "Reyes", "Cruz", "Bautista", "Garcia", "Mendoza", "Villanueva"], 0.12, 0.0),
    "western": (["James", "Emma", "Oliver", "Sophie", "Daniel", "Hannah", "Lucas", "Chloe"],
                ["Walker", "Bennett", "Hughes", "Fischer", "Laurent", "Moretti", "Clarke"], 0.16, 0.0),
}

ARABIC_FIRST = {"Ahmed": "أحمد", "Mariam": "مريم", "Khalid": "خالد", "Fatima": "فاطمة", "Saeed": "سعيد",
                "Aisha": "عائشة", "Hamdan": "حمدان", "Noura": "نورة", "Rashid": "راشد", "Shamma": "شما",
                "Sultan": "سلطان", "Hessa": "حصة", "Obaid": "عبيد", "Latifa": "لطيفة", "Omar": "عمر", "Lina": "لينا",
                "Karim": "كريم", "Rania": "رانيا", "Youssef": "يوسف", "Dina": "دينا", "Tarek": "طارق",
                "Salma": "سلمى", "Hani": "هاني", "Maya": "مايا"}
ARABIC_LAST = {"Al Mazrouei": "المزروعي", "Al Ketbi": "الكتبي", "Al Suwaidi": "السويدي", "Al Shamsi": "الشامسي",
               "Al Nuaimi": "النعيمي", "Al Falasi": "الفلاسي", "Al Hammadi": "الحمادي", "Al Zaabi": "الزعابي",
               "Haddad": "حداد", "Khoury": "خوري", "Mansour": "منصور", "Saleh": "صالح", "Nasser": "ناصر",
               "Farouk": "فاروق", "Aziz": "عزيز", "Darwish": "درويش"}

EMIRATES = ["Dubai", "Dubai", "Dubai", "Abu Dhabi", "Abu Dhabi", "Sharjah", "Ajman", "Ras Al Khaimah"]

# merchant_id, brand name, statement descriptor, mcc, category, country, currency, channel, recurring
MERCHANTS = [
    ("M001", "Oasis Grocers", "OASIS GROCERS JLT", "5411", "grocery", "AE", "AED", "in_store", 0),
    ("M002", "Saffron Table", "SAFFRON TABLE DXB", "5812", "restaurant", "AE", "AED", "in_store", 0),
    ("M003", "Desert Fuel", "DESERT FUEL STN 114", "5541", "fuel", "AE", "AED", "in_store", 0),
    ("M004", "Zenith Pharmacy", "ZENITH PHARM MARINA", "5912", "pharmacy", "AE", "AED", "in_store", 0),
    ("M005", "QuickBite", "QUICKBITE*ORDER", "5814", "food_delivery", "AE", "AED", "online", 0),
    ("M006", "Nimbus Electronics", "NIMBUS*ELEC ONLINE", "5732", "electronics", "AE", "AED", "online", 0),
    ("M007", "Velvet Fashion House", "VELVET FH MALL", "5651", "fashion", "AE", "AED", "both", 0),
    ("M008", "Atlas Furniture", "ATLAS FURN WEBSTORE", "5712", "furniture", "AE", "AED", "online", 0),
    ("M009", "Marina Fitness Club", "MFC MEMBERSHIP", "7997", "fitness", "AE", "AED", "online", 1),
    ("M010", "Pixelstream Plus", "PIXELSTRM*PLUS", "4899", "streaming", "US", "USD", "online", 1),
    ("M011", "GameVault", "GAMEVAULT CREDITS", "5816", "gaming", "US", "USD", "online", 0),
    ("M012", "CloudBox Storage", "CLOUDBOX*SUBSCR", "4816", "software", "IE", "EUR", "online", 1),
    ("M013", "SkyRoute Travel", "SKYROUTE TRVL", "4722", "travel", "AE", "AED", "online", 0),
    ("M014", "Harbor Hotels London", "HARBOR HTL LDN", "7011", "hotel", "GB", "GBP", "in_store", 0),
    ("M015", "Bazaar Global", "BAZAARGLB*US", "5999", "marketplace", "US", "USD", "online", 0),
    ("M016", "EuroTech Store", "EUROTECH*DE", "5732", "electronics", "DE", "EUR", "online", 0),
    ("M017", "Riyadh Outlet Mall", "RYD OUTLET MALL", "5311", "department_store", "SA", "SAR", "in_store", 0),
    ("M018", "Mumbai Spice Imports", "MSI ONLINE IN", "5499", "food_specialty", "IN", "INR", "online", 0),
    ("M019", "Istanbul Leather Co", "IST LEATHER CO", "5948", "fashion", "TR", "TRY", "both", 0),
    ("M020", "FlashGift Cards", "FLASHGIFT*CARDS", "5815", "gift_cards", "GB", "GBP", "online", 0),
    ("M021", "CoinNest Invest", "COINNEST*TOPUP", "6051", "investment", "CY", "EUR", "online", 0),
    ("M022", "Network ATM", "NETWORK ATM DEIRA", "6011", "atm", "AE", "AED", "in_store", 0),
    ("M023", "Palm Cinema", "PALM CINEMA DXB", "7832", "entertainment", "AE", "AED", "both", 0),
    ("M024", "Dune Taxi", "DUNETAXI*RIDE", "4121", "transport", "AE", "AED", "online", 0),
    ("M025", "Cairo Crafts Online", "CAIROCRAFTS EG", "5970", "crafts", "EG", "EGP", "online", 0),
    ("M026", "Manila Home Remit Shop", "MHR SHOP PH", "5999", "marketplace", "PH", "PHP", "online", 0),
    ("M027", "Learnly Academy", "LEARNLY*COURSE", "8299", "education", "US", "USD", "online", 1),
    ("M028", "Bluefin Seafood", "BLUEFIN SEAFOOD", "5812", "restaurant", "AE", "AED", "in_store", 0),
]

# typical purchase size (min, max) in the merchant's currency
AMOUNT_RANGES = {
    "grocery": (25, 650), "restaurant": (40, 900), "fuel": (60, 320), "pharmacy": (15, 450),
    "food_delivery": (25, 220), "electronics": (150, 6500), "fashion": (90, 2400), "furniture": (400, 9000),
    "fitness": (199, 499), "streaming": (8, 25), "gaming": (5, 120), "software": (3, 20), "travel": (450, 7800),
    "hotel": (120, 900), "marketplace": (12, 600), "department_store": (80, 1600), "food_specialty": (900, 12000),
    "gift_cards": (25, 300), "investment": (100, 4000), "atm": (100, 2000), "entertainment": (35, 260),
    "transport": (12, 140), "crafts": (400, 6000), "education": (20, 400),
}

# where online fraud tends to originate in the synthetic world (any country can)
FOREIGN_IP = ["GB", "US", "NL", "TR", "BR", "RO", "VN", "NG", "UA", "ID"]
