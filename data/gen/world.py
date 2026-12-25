"""The invented world: one buyer and twelve vendors. Never add real people or companies."""
from dataclasses import dataclass

from finlens.validate.gstin import make_gstin

BUYER = "Demo Traders Pvt Ltd, Kochi, Kerala"
BUYER_STATE = "32"


@dataclass(frozen=True)
class Vendor:
    name: str
    state: str
    gstin: str
    prefix: str
    contact_person: str
    phone: str
    email: str
    pan: str  # the contact person's own PAN, not the company's
    upi: str
    bank_account: str
    ifsc: str
    other_contact: dict  # who signs the held-out documents, so their values are unseen in training
    catalog: tuple  # (item, price in rupees); prices stay within 3x of each other


_ROWS = [
    ("Blue Kite Stationery", "32", "BKS", "Asha Varkey",
     (("A4 paper ream", 260), ("Gel pens box", 180), ("Notebook set", 220))),
    ("Coir Lane Furnishings", "32", "CLF", "Rahul Menon",
     (("Office chair", 3500), ("Side table", 2400), ("Bookshelf", 4200))),
    ("Monsoon Cloud Services", "29", "MCS", "Neha Rao",
     (("Cloud hosting", 8000), ("Extra storage", 3000), ("Support plan", 5000))),
    ("Pepper Route Catering", "32", "PRC", "Joseph Kurian",
     (("Team lunch", 220), ("Snack box", 120), ("Workshop catering", 250))),
    ("Lantern Print Works", "32", "LPW", "Fathima Noor",
     (("Brochure pack", 120), ("Poster set", 180), ("Visiting cards", 150))),
    ("Teak Harbour Logistics", "33", "THL", "Karthik Selvam",
     (("Local delivery", 900), ("Warehouse slot", 2000), ("Packing service", 1100))),
    ("Silver Palm Electricals", "32", "SPE", "Deepa Pillai",
     (("LED panel", 850), ("Extension board", 450), ("Ceiling fan", 1300))),
    ("Cardamom Hill Cleaning", "32", "CHC", "Manoj Das",
     (("Deep cleaning", 3000), ("Window cleaning", 1500), ("Pest control", 2200))),
    ("Paper Boat Software", "27", "PBS", "Sneha Kulkarni",
     (("Licence seat", 1800), ("Training session", 4500), ("Setup fee", 3200))),
    ("Laterite Security Systems", "32", "LSS", "Vinod Nair",
     (("CCTV camera", 2600), ("Door sensor", 1100), ("Service visit", 1500))),
    ("Banyan Courtyard Events", "07", "BCE", "Priya Sethi",
     (("Stage setup", 9000), ("Sound system", 7000), ("Lighting", 5000))),
    ("River Stone Hardware", "32", "RSH", "Anil Thomas",
     (("Paint bucket", 1600), ("Tool kit", 2100), ("Door handle", 700))),
]


_OTHER_PEOPLE = ["Lekha Iyer", "Tom Chacko", "Farah Ali", "Nikhil Shenoy", "Divya Raj", "Suresh Babu",
                 "Meera Joshi", "Arun Prakash", "Reshma Beevi", "Hari Warrier", "Kavya Bhat", "Sam George"]


def _vendor(n: int, name: str, state: str, prefix: str, person: str, catalog: tuple) -> Vendor:
    slug = name.lower().replace(" ", "")
    other = _OTHER_PEOPLE[n - 1]
    first = other.split()[0].lower()
    return Vendor(
        name=name, state=state, gstin=make_gstin(state, f"ZZZC{prefix[0]}{n:04d}Z"), prefix=prefix,
        contact_person=person, phone=f"+91 90000 {n:05d}", email=f"accounts@{slug}.example.com",
        pan=f"ZZZPA{n:04d}Q", upi=f"{slug}@okdemo", bank_account=f"000111{(n * 76543 + 12345) % 10**6:06d}",
        ifsc=f"ZZZZ0{n:06d}", catalog=catalog,
        other_contact={"contact_person": other, "vendor_phone": f"+91 90000 {n + 500:05d}",
                       "vendor_email": f"{first}@{slug}.example.com", "contact_pan": f"ZZZPA{n + 500:04d}R",
                       "upi": f"{first}{n}@okdemo"})


VENDORS = [_vendor(n, *row) for n, row in enumerate(_ROWS, 1)]
