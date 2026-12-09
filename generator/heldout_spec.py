"""Held-out invoices: four vendors and four layouts the built-in reader was never developed against.

The demo corpus (spec.py) uses four layouts, and the offline reader's label lists were written while looking
at them. These twelve invoices use different, realistic wording: "Invoice #", "Ref:", "Dt.", "Document No.",
"P.O.#", "Customer PO", "Net Payable", "Amount due", labels above values, and the PO quoted inside a sentence.
They exist only to measure reading accuracy on unseen layouts (eval/run_heldout.py), not decisions, so they
have no POs or goods receipts in the master data.

Rule for this file: do not tune the reader against it. If the reader changes because of what this set shows,
add a fresh held-out set and report both numbers.

All companies, GSTINs and bank accounts are fictional.
"""
from decimal import Decimal as D

VENDORS = [
    {
        "id": "H01", "legal_name": "Ledgerline Software Services Pvt. Ltd.",
        "pan": "AAFCL6623R", "state_code": "29",
        "address": "5th Floor, Prestige Tech Park, Outer Ring Road, Bengaluru 560103, Karnataka",
        "phone": "+91 80 4718 2200", "email": "billing@ledgerline.example",
        "bank_name": "Axis Bank", "bank_account": "917020045566123", "ifsc": "UTIB0000123",
        "payment_terms_days": 30,
        "style": {"template": "books", "numbers": "western", "date_fmt": "%d/%m/%Y"},
    },
    {
        "id": "H02", "legal_name": "Raghav and Sons Civil Contractors",
        "pan": "AAJFR8812D", "state_code": "29",
        "address": "No. 7, 3rd Cross, Jayanagar 4th Block, Bengaluru 560011",
        "phone": "+91 98860 41275", "email": "raghavsons@example.com",
        "bank_name": "Bank of Baroda", "bank_account": "27390200001456", "ifsc": "BARB0JAYANA",
        "payment_terms_days": 15,
        "style": {"template": "letterhead", "numbers": "indian", "date_fmt": "%d.%m.%Y"},
    },
    {
        "id": "H03", "legal_name": "Northwind Lab Instruments Pvt. Ltd.",
        "pan": "AACCN4471P", "state_code": "24",
        "address": "Unit 14, GIDC Estate, Vatva, Ahmedabad 382445, Gujarat",
        "phone": "+91 79 2583 1190", "email": "accounts@northwindlab.example",
        "bank_name": "Yes Bank", "bank_account": "001263400005712", "ifsc": "YESB0000012",
        "payment_terms_days": 45,
        "style": {"template": "stacked", "accent": "#0b4f6c", "numbers": "indian", "date_fmt": "%d %b %Y"},
    },
    {
        "id": "H04", "legal_name": "Pixelgrain Studio LLP",
        "pan": "AAPFP3398K", "state_code": "27",
        "address": "201, Kamala Mills Compound, Lower Parel, Mumbai 400013, Maharashtra",
        "phone": "+91 22 6634 7781", "email": "hello@pixelgrain.example",
        "bank_name": "IDFC FIRST Bank", "bank_account": "10045678231", "ifsc": "IDFB0040101",
        "payment_terms_days": 15,
        "style": {"template": "freelance", "accent": "#c2410c", "numbers": "western", "date_fmt": "%b %d, %Y"},
    },
]

# Line tuple: (description, hsn_sac, qty, uom, unit_price[, service_period])
INVOICES = [
    # --- layout A: accounting software
    {"id": "H01_books_licence", "vendor_id": "H01", "number": "INV-000214", "date": "2026-11-03",
     "po_ref": "PO-2026-1101", "lines": [
         ("Annual licence - Ledgerline Cloud, 25 seats", "997331", 25, "Nos", D("4800.00")),
         ("Onboarding workshop (1 day)", "998393", 1, "Job", D("18000.00"))]},
    {"id": "H02_books_seats", "vendor_id": "H01", "number": "INV-000229", "date": "2026-11-18",
     "po_ref": "PO-2026-1114", "lines": [
         ("Additional seats - Ledgerline Cloud", "997331", 5, "Nos", D("4800.00"))]},
    {"id": "H03_books_support_scan", "vendor_id": "H01", "number": "INV-000241", "date": "2026-12-01",
     "po_ref": None, "period": "Dec 2026", "scan": {"angle": 1.2, "seed": 11}, "lines": [
         ("Priority support plan, Dec 2026", "998316", 1, "Month", D("12500.00"), "Dec 2026")]},
    # --- layout B: contractor letterhead
    {"id": "H04_letter_waterproofing", "vendor_id": "H02", "number": "RSC/26-27/044", "date": "2026-11-07",
     "po_ref": "4500012877", "lines": [
         ("Repair of terrace waterproofing, 1,200 sq ft", "995472", 1200, "Sqft", D("85.00")),
         ("Removal of debris", "995472", 1, "Lot", D("6500.00"))]},
    {"id": "H05_letter_painting_incl", "vendor_id": "H02", "number": "RSC/26-27/051", "date": "2026-11-21",
     "po_ref": "4500012903", "incl_tax": True, "lines": [
         ("Painting of reception area, two coats", "995473", 1, "Job", D("47200.00"))]},
    {"id": "H06_letter_plumbing_scan", "vendor_id": "H02", "number": "RSC/26-27/058", "date": "2026-12-02",
     "po_ref": "4500012877", "scan": {"angle": -2.0, "seed": 12, "shadow": True}, "lines": [
         ("Plumbing repairs, 3rd floor washrooms", "995465", 1, "Job", D("22000.00")),
         ("Replacement of CP fittings", "995465", 8, "Nos", D("1450.00"))]},
    # --- layout C: modern grid, labels above values
    {"id": "H07_grid_instruments", "vendor_id": "H03", "number": "NLI/2026/0912", "date": "2026-11-10",
     "po_ref": "PO-2026-1120", "lines": [
         ("Digital pH meter, benchtop", "9027", 3, "Nos", D("14250.00")),
         ("Calibration buffer kit", "3822", 6, "Nos", D("1180.00")),
         ("Magnetic stirrer with hot plate", "8419", 2, "Nos", D("9600.00"))]},
    {"id": "H08_grid_amc", "vendor_id": "H03", "number": "NLI/2026/0947", "date": "2026-11-24",
     "po_ref": "PO-2026-1131", "period": "Nov 2026", "lines": [
         ("Annual maintenance contract - instruments, Nov 2026", "998719", 1, "Month", D("8500.00"), "Nov 2026")]},
    {"id": "H09_grid_meter_scan", "vendor_id": "H03", "number": "NLI/2026/0981", "date": "2026-12-04",
     "po_ref": "PO-2026-1120", "scan": {"angle": 0.8, "seed": 13}, "lines": [
         ("Digital pH meter, benchtop", "9027", 1, "Nos", D("14250.00"))]},
    # --- layout D: web invoicing tool, US-style dates
    {"id": "H10_agency_shoot", "vendor_id": "H04", "number": "PG-1043", "date": "2026-11-12",
     "po_ref": "PO-2026-1125", "period": "Nov 2026", "lines": [
         ("Product photography - catalogue shoot", "998386", 16, "Hrs", D("3500.00"), "Nov 2026"),
         ("Retouching and colour correction", "998386", 40, "Hrs", D("900.00"), "Nov 2026")]},
    {"id": "H11_agency_social", "vendor_id": "H04", "number": "PG-1051", "date": "2026-11-27",
     "po_ref": None, "note": "Advance of Rs. 20,000 received on 02/11/2026 is not adjusted in this invoice.",
     "lines": [
         ("Social media creatives, 12 posts", "998361", 12, "Nos", D("2750.00"))]},
    {"id": "H12_agency_reel_scan", "vendor_id": "H04", "number": "PG-1060", "date": "2026-12-05",
     "po_ref": "PO-2026-1125", "period": "Dec 2026", "scan": {"angle": -1.6, "seed": 14}, "lines": [
         ("Video edit - 60 s product reel", "998386", 10, "Hrs", D("4200.00"), "Dec 2026")]},
]
