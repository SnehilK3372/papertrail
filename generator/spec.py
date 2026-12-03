"""Single source of truth for the synthetic world.

Every CSV, PDF and ground-truth JSON in data/ is generated from this file, so the test set always has
correct labels. All companies, people, GSTINs and bank accounts are fictional.

Line tuple for POs: (description, hsn_sac, uom, qty, unit_price, gst_rate, receipt)
  receipt = "grn"    -> must be received on a goods receipt note before it can be billed (3-way match)
            "period" -> service billed per period; period must be present and not billed before
            "none"   -> no receipt needed (e.g. warranty billed up front)
"""
from decimal import Decimal as D

BUYER = {
    "name": "Kestrel Home Pvt. Ltd.",
    "pan": "AAKCK4821M",
    "state_code": "29",
    "address": "41, 100 Feet Road, Indiranagar, Bengaluru 560038, Karnataka",
}

# ---------------------------------------------------------------- vendors
# style: how this vendor's invoices look (template + labels + number/date formats)
VENDORS = [
    {
        "id": "V001", "legal_name": "Apex Office Supplies Pvt. Ltd.",
        "aliases": ["Apex Office Supplies", "Apex Supplies"],
        "pan": "AAFCA3721Q", "state_code": "29", "category": "goods", "status": "approved",
        "address": "12, KH Road, Shanti Nagar, Bengaluru 560027, Karnataka",
        "phone": "+91 80 4123 7788", "email": "accounts@apexoffice.example",
        "bank_name": "HDFC Bank", "bank_account": "50200012344417", "ifsc": "HDFC0001234",
        "payment_terms_days": 30,
        "style": {"template": "corporate", "accent": "#1f4e79", "numbers": "indian", "date_fmt": "%d-%b-%Y",
                  "label_no": "Invoice No.", "label_date": "Invoice Date", "label_po": "PO Reference",
                  "font": "DM Sans"},
    },
    {
        "id": "V002", "legal_name": "Nimbus IT Solutions LLP",
        "aliases": ["Nimbus IT", "Nimbus IT Solutions"],
        "pan": "AAJFN5521K", "state_code": "27", "category": "goods", "status": "approved",
        "address": "Office 402, Baner Road, Pune 411045, Maharashtra",
        "phone": "+91 20 6712 3344", "email": "billing@nimbusit.example",
        "bank_name": "ICICI Bank", "bank_account": "002105004521", "ifsc": "ICIC0000021",
        "payment_terms_days": 30,
        "style": {"template": "corporate", "accent": "#6b3fa0", "numbers": "western", "date_fmt": "%d/%m/%Y",
                  "label_no": "Inv #", "label_date": "Date", "label_po": "Your PO",
                  "font": "Fira Sans"},
    },
    {
        "id": "V003", "legal_name": "BrightClean Facility Services Pvt. Ltd.",
        "aliases": ["BrightClean", "Bright Clean Facility Services"],
        "pan": "AADCB7612H", "state_code": "29", "category": "services", "status": "approved",
        "address": "88, 5th Main, HSR Layout, Bengaluru 560102, Karnataka",
        "phone": "+91 80 4950 1122", "email": "finance@brightclean.example",
        "bank_name": "Kotak Mahindra Bank", "bank_account": "4611290087", "ifsc": "KKBK0008061",
        "payment_terms_days": 15,
        "style": {"template": "services", "accent": "#0f766e", "numbers": "indian", "date_fmt": "%d %B %Y",
                  "font": "Fira Sans"},
    },
    {
        "id": "V004", "legal_name": "Ergoform Furniture Pvt. Ltd.",
        "aliases": ["Ergoform", "Ergoform Furniture"],
        "pan": "AACCE2287L", "state_code": "33", "category": "goods", "status": "approved",
        "address": "Plot 7, SIDCO Industrial Estate, Ambattur, Chennai 600098, Tamil Nadu",
        "phone": "+91 44 2625 8890", "email": "accounts@ergoform.example",
        "bank_name": "State Bank of India", "bank_account": "38291004476", "ifsc": "SBIN0001766",
        "payment_terms_days": 45,
        "style": {"template": "tally", "numbers": "indian", "date_fmt": "%d-%b-%y", "font": "DejaVu Sans"},
    },
    {
        "id": "V005", "legal_name": "Sri Lakshmi Packaging",
        "aliases": ["Sri Lakshmi Packaging", "Lakshmi Packaging"],
        "pan": "ABRPL4410N", "state_code": "29", "category": "goods", "status": "approved",
        "address": "No. 23, 2nd Cross, Peenya Industrial Area, Bengaluru 560058, Karnataka",
        "phone": "+91 98450 33127", "email": "srilakshmipack@example.com",
        "bank_name": "Canara Bank", "bank_account": "0412201004589", "ifsc": "CNRB0000412",
        "payment_terms_days": 15,
        "style": {"template": "smallshop", "numbers": "indian", "date_fmt": "%d/%m/%Y"},
    },
    {
        "id": "V006", "legal_name": "Zenith Print House Pvt. Ltd.",
        "aliases": ["Zenith Print House"],
        "pan": "AAKCZ8890B", "state_code": "07", "category": "goods", "status": "blocked",
        "address": "B-14, Okhla Phase II, New Delhi 110020",
        "phone": "+91 11 4055 7712", "email": "accounts@zenithprint.example",
        "bank_name": "Punjab National Bank", "bank_account": "1873002100045521", "ifsc": "PUNB0187300",
        "payment_terms_days": 30,
        "style": {"template": "corporate", "accent": "#444444", "numbers": "indian", "date_fmt": "%d-%b-%Y",
                  "label_no": "Invoice No.", "label_date": "Invoice Date", "label_po": "PO Reference",
                  "font": "DM Sans"},
    },
]

# ---------------------------------------------------------------- purchase orders
R18 = D("18")
POS = [
    # --- history (seed) POs
    {"po_no": "PO-2026-1031", "vendor_id": "V001", "po_date": "2026-08-14", "po_type": "goods", "lines": [
        ("Spiral notebook A5, 200 pages", "4820", "Nos", 200, D("65.00"), R18, "grn"),
        ("Ball pens blue, box of 50", "9608", "Box", 20, D("240.00"), R18, "grn"),
        ("Stapler, heavy duty", "8472", "Nos", 15, D("420.00"), R18, "grn")]},
    {"po_no": "PO-2026-1022", "vendor_id": "V002", "po_date": "2026-08-05", "po_type": "goods", "lines": [
        ("Laser printer, mono, duplex", "8443", "Nos", 2, D("18500.00"), R18, "grn"),
        ("Network switch, 24-port gigabit", "8517", "Nos", 1, D("14200.00"), R18, "grn")]},
    {"po_no": "PO-2026-1027", "vendor_id": "V002", "po_date": "2026-09-10", "po_type": "goods", "lines": [
        ("Wireless access point, Wi-Fi 6", "8517", "Nos", 4, D("9800.00"), R18, "grn")]},
    {"po_no": "PO-2026-1069", "vendor_id": "V005", "po_date": "2026-09-02", "po_type": "goods", "lines": [
        ("Corrugated box 3-ply 12x10x8 in", "4819", "Nos", 1500, D("18.00"), R18, "grn")]},
    {"po_no": "PO-2026-1008", "vendor_id": "V004", "po_date": "2026-08-18", "po_type": "goods", "lines": [
        ("Visitor chair, cantilever", "9401", "Nos", 20, D("3200.00"), R18, "grn")]},
    {"po_no": "PO-2026-0930", "vendor_id": "V003", "po_date": "2026-08-01", "po_type": "services",
     "note": "Blanket PO: housekeeping, 12 months from Aug 2026", "lines": [
        ("Housekeeping services - Kestrel HQ (monthly)", "9985", "Month", 12, D("100000.00"), R18, "period")]},
    # --- demo corpus POs
    {"po_no": "PO-2026-1050", "vendor_id": "V001", "po_date": "2026-10-28", "po_type": "goods", "lines": [
        ("A4 copier paper 75 GSM, ream of 500", "4802", "Ream", 100, D("285.00"), R18, "grn"),
        ("Laser toner cartridge, black", "8443", "Nos", 10, D("3200.00"), R18, "grn"),
        ("Whiteboard markers, box of 10", "9608", "Box", 20, D("180.00"), R18, "grn")]},
    {"po_no": "PO-2026-1055", "vendor_id": "V002", "po_date": "2026-10-30", "po_type": "goods", "lines": [
        ('Laptop 14" (i5, 16 GB RAM, 512 GB SSD)', "8471", "Nos", 2, D("65000.00"), R18, "grn"),
        ("Wireless keyboard and mouse combo", "8471", "Nos", 2, D("1800.00"), R18, "grn")]},
    {"po_no": "PO-2026-1042", "vendor_id": "V004", "po_date": "2026-10-12", "po_type": "goods", "lines": [
        ("Ergonomic mesh chair, high-back, black", "9401", "Nos", 100, D("6500.00"), R18, "grn"),
        ("Installation and assembly", "9987", "Job", 1, D("25000.00"), R18, "grn"),
        ("3-year on-site warranty", "9987", "Job", 1, D("40000.00"), R18, "none")]},
    {"po_no": "PO-2026-1077", "vendor_id": "V005", "po_date": "2026-10-14", "po_type": "goods", "lines": [
        ("3-ply corrugated box 18x12x12 in", "4819", "Nos", 2000, D("24.00"), R18, "grn"),
        ("BOPP packing tape 48 mm", "3919", "Rolls", 200, D("38.00"), R18, "grn"),
        ("Bubble wrap roll 1 m x 100 m", "3920", "Rolls", 50, D("410.00"), R18, "grn")]},
    {"po_no": "PO-2026-1081", "vendor_id": "V005", "po_date": "2026-11-02", "po_type": "goods", "lines": [
        ("Stretch film roll 500 mm", "3920", "Rolls", 40, D("950.00"), R18, "grn"),
        ("Printed shipping labels, roll of 1000", "4821", "Rolls", 100, D("120.00"), R18, "grn")]},
    {"po_no": "PO-2026-1063", "vendor_id": "V001", "po_date": "2026-10-20", "po_type": "goods", "lines": [
        ("Monitor arm, single, gas spring", "8473", "Nos", 40, D("2150.00"), R18, "grn"),
        ("Ergonomic footrest", "9403", "Nos", 40, D("1450.00"), R18, "grn")]},
    {"po_no": "PO-2026-1059", "vendor_id": "V002", "po_date": "2026-10-25", "po_type": "goods", "lines": [
        ('24" IPS monitor, full HD', "8528", "Nos", 6, D("11400.00"), R18, "grn")]},
    {"po_no": "PO-2026-1068", "vendor_id": "V001", "po_date": "2026-10-22", "po_type": "goods", "lines": [
        ("Chair mat, polycarbonate", "3918", "Nos", 50, D("1250.00"), R18, "grn")]},
]

# ---------------------------------------------------------------- goods receipts
GRNS = [
    {"grn_no": "GRN-2026-0501", "po_no": "PO-2026-1031", "grn_date": "2026-08-20", "lines": [(1, 200), (2, 20), (3, 15)]},
    {"grn_no": "GRN-2026-0498", "po_no": "PO-2026-1022", "grn_date": "2026-08-16", "lines": [(1, 2), (2, 1)]},
    {"grn_no": "GRN-2026-0521", "po_no": "PO-2026-1027", "grn_date": "2026-09-22", "lines": [(1, 4)]},
    {"grn_no": "GRN-2026-0517", "po_no": "PO-2026-1069", "grn_date": "2026-09-10", "lines": [(1, 1000)]},
    {"grn_no": "GRN-2026-0509", "po_no": "PO-2026-1008", "grn_date": "2026-08-27", "lines": [(1, 20)]},
    {"grn_no": "GRN-2026-0570", "po_no": "PO-2026-1050", "grn_date": "2026-11-05", "lines": [(1, 100), (2, 10), (3, 20)]},
    {"grn_no": "GRN-2026-0574", "po_no": "PO-2026-1055", "grn_date": "2026-11-10", "lines": [(1, 2), (2, 2)]},
    {"grn_no": "GRN-2026-0551", "po_no": "PO-2026-1042", "grn_date": "2026-10-28", "lines": [(1, 60)]},
    {"grn_no": "GRN-2026-0562", "po_no": "PO-2026-1042", "grn_date": "2026-11-08", "lines": [(1, 40), (2, 1)]},
    {"grn_no": "GRN-2026-0566", "po_no": "PO-2026-1077", "grn_date": "2026-11-03", "lines": [(1, 1000), (2, 100), (3, 20)]},
    {"grn_no": "GRN-2026-0568", "po_no": "PO-2026-1063", "grn_date": "2026-11-04", "lines": [(1, 40), (2, 40)]},
    {"grn_no": "GRN-2026-0569", "po_no": "PO-2026-1059", "grn_date": "2026-11-04", "lines": [(1, 6)]},
    {"grn_no": "GRN-2026-0571", "po_no": "PO-2026-1068", "grn_date": "2026-11-06", "lines": [(1, 40)]},
]

# ---------------------------------------------------------------- invoices
# Invoice line: (description, hsn_sac, qty, uom, unit_price_as_printed[, service_period])
# For tax-inclusive invoices unit_price_as_printed already includes GST.
# expected: decision before any human action; human: the action the eval applies afterwards.

SEED = [
    {"id": "S01_apex_aug", "vendor_id": "V001", "number": "AOS/2627/0412", "date": "2026-08-22",
     "po_ref": "PO-2026-1031", "lines": [
        ("Spiral notebook A5, 200 pages", "4820", 200, "Nos", D("65.00")),
        ("Ball pens blue, box of 50", "9608", 20, "Box", D("240.00")),
        ("Stapler, heavy duty", "8472", 15, "Nos", D("420.00"))],
     "expected": {"decision": "APPROVED", "po": "PO-2026-1031"}},
    {"id": "S02_nimbus_aug", "vendor_id": "V002", "number": "NIM/26-27/118", "date": "2026-08-20",
     "po_ref": "2026/1022", "lines": [
        ("Laser printer, mono, duplex", "8443", 2, "Nos", D("18500.00")),
        ("Network switch, 24-port gigabit", "8517", 1, "Nos", D("14200.00"))],
     "expected": {"decision": "APPROVED", "po": "PO-2026-1022"}},
    {"id": "S03_lakshmi_sep", "vendor_id": "V005", "number": "186", "date": "2026-09-12",
     "po_ref": "PO 1069", "incl_tax": True, "scan": {"angle": -1.4, "seed": 3}, "lines": [
        ("Corrugated Box 3 Ply 12x10x8", "4819", 1000, "Nos", D("21.24"))],
     "expected": {"decision": "APPROVED", "po": "PO-2026-1069"}},
    {"id": "S04_brightclean_aug", "vendor_id": "V003", "number": "INV/26-27/0058", "date": "2026-08-31",
     "po_ref": "PO-2026-0930", "period": "Aug 2026", "lines": [
        ("Housekeeping services - Kestrel HQ", "9985", 1, "Month", D("100000.00"), "Aug 2026")],
     "expected": {"decision": "APPROVED", "po": "PO-2026-0930"}},
    {"id": "S05_brightclean_sep", "vendor_id": "V003", "number": "INV/26-27/0071", "date": "2026-09-30",
     "po_ref": "PO-2026-0930", "period": "Sep 2026", "lines": [
        ("Housekeeping services - Kestrel HQ", "9985", 1, "Month", D("100000.00"), "Sep 2026")],
     "expected": {"decision": "APPROVED", "po": "PO-2026-0930"}},
    {"id": "S06_brightclean_oct", "vendor_id": "V003", "number": "INV/26-27/0087", "date": "2026-10-31",
     "po_ref": "PO-2026-0930", "period": "Oct 2026", "lines": [
        ("Housekeeping services - Kestrel HQ", "9985", 1, "Month", D("100000.00"), "Oct 2026")],
     "expected": {"decision": "APPROVED", "po": "PO-2026-0930"}},
    {"id": "S07_ergoform_aug", "vendor_id": "V004", "number": "ERG/2627/031", "date": "2026-08-29",
     "po_ref": "PO-2026-1008", "lines": [
        ("Visitor chair, cantilever", "9401", 20, "Nos", D("3200.00"))],
     "expected": {"decision": "APPROVED", "po": "PO-2026-1008"}},
    {"id": "S08_nimbus_sep", "vendor_id": "V002", "number": "NIM/26-27/139", "date": "2026-09-25",
     "po_ref": "2026/1027", "lines": [
        ("Wireless access point, Wi-Fi 6", "8517", 4, "Nos", D("10250.00"))],
     "expected": {"decision": "NEEDS_REVIEW", "primary": "PO-04", "po": "PO-2026-1027"}},
]

CORPUS = [
    {"id": "01_happy_apex", "vendor_id": "V001", "number": "AOS/2627/0583", "date": "2026-11-06",
     "po_ref": "PO-2026-1050", "lines": [
        ("A4 copier paper 75 GSM, ream of 500", "4802", 100, "Ream", D("285.00")),
        ("Laser toner cartridge, black", "8443", 10, "Nos", D("3200.00")),
        ("Whiteboard markers, box of 10", "9608", 20, "Box", D("180.00"))],
     "scenario": "Clean digital PDF, explicit PO, intra-state (CGST+SGST)",
     "expected": {"decision": "APPROVED", "po": "PO-2026-1050"}},
    {"id": "02_happy_nimbus", "vendor_id": "V002", "number": "NIM/26-27/171", "date": "2026-11-11",
     "po_ref": "2026/1055", "lines": [
        ('Laptop 14" (i5, 16 GB RAM, 512 GB SSD)', "8471", 2, "Nos", D("65520.00")),
        ("Wireless keyboard and mouse combo", "8471", 2, "Nos", D("1800.00"))],
     "scenario": "Inter-state (IGST), laptop priced 0.8% above PO - inside the auto tolerance",
     "expected": {"decision": "APPROVED", "po": "PO-2026-1055"}},
    {"id": "03_brightclean_nov", "vendor_id": "V003", "number": "INV/26-27/0102", "date": "2026-11-30",
     "po_ref": "PO-2026-0930", "period": "Nov 2026", "lines": [
        ("Housekeeping services - Kestrel HQ", "9985", 1, "Month", D("100000.00"), "Nov 2026")],
     "scenario": "Monthly service, same amount as October - recurring, not a duplicate",
     "expected": {"decision": "APPROVED", "po": "PO-2026-0930"}},
    {"id": "04_ergoform_a", "vendor_id": "V004", "number": "ERG/2627/112", "date": "2026-10-29",
     "po_ref": "PO-2026-1042", "lines": [
        ("Ergonomic mesh chair, high-back, black", "9401", 60, "Nos", D("6500.00"))],
     "scenario": "EC1 part A: 60 of 100 chairs",
     "expected": {"decision": "APPROVED", "po": "PO-2026-1042"}},
    {"id": "05_ergoform_b", "vendor_id": "V004", "number": "ERG/2627/127", "date": "2026-11-10",
     "po_ref": "PO-2026-1042", "lines": [
        ("Balance supply of 40 chairs with installation, as per PO", "9401", 1, "Lot", D("285000.00"))],
     "scenario": "EC1 part B: one bundled line = remaining chairs + installation (subset-sum)",
     "expected": {"decision": "APPROVED", "po": "PO-2026-1042"}},
    {"id": "06_ergoform_c", "vendor_id": "V004", "number": "ERG/2627/133", "date": "2026-11-18",
     "po_ref": "PO-2026-1042", "lines": [
        ("Ergonomic mesh chair, high-back, black", "9401", 15, "Nos", D("6500.00"))],
     "scenario": "EC1 part C: 15 more chairs - beyond the PO and beyond what was received",
     "expected": {"decision": "REJECTED", "primary": "PO-05", "po": "PO-2026-1042"}},
    {"id": "07_lakshmi_scan", "vendor_id": "V005", "number": "214", "date": "2026-11-04",
     "po_ref": None, "incl_tax": True, "scan": {"angle": 2.6, "seed": 7, "shadow": True},
     "note": "Goods supplied as per your order dt. 14/10/2026", "lines": [
        ("Corrugated Box 3 Ply 18x12x12", "4819", 1000, "Nos", D("28.32")),
        ("BOPP Tape 48mm", "3919", 100, "Rolls", D("44.84")),
        ("Bubble Wrap Roll 1m x 100m", "3920", 20, "Rolls", D("483.80"))],
     "scenario": "EC2: phone scan, prices include GST, no PO number - PO must be inferred",
     "expected": {"decision": "NEEDS_REVIEW", "primary": "PO-01", "po": "PO-2026-1077"},
     "human": {"action": "confirm-po", "po": "PO-2026-1077", "then": "APPROVED"}},
    {"id": "08_brightclean_oct_resend", "vendor_id": "V003", "number": "INV-87", "date": "2026-11-14",
     "po_ref": "PO-2026-0930", "period": "Oct 2026", "lines": [
        ("Housekeeping services - Kestrel HQ", "9985", 1, "Month", D("100000.00"), "Oct 2026")],
     "scenario": "EC3: October invoice re-sent with a new number format and date",
     "expected": {"decision": "REJECTED", "primary": "DUP-02", "po": "PO-2026-0930"}},
    {"id": "09_apex_newbank", "vendor_id": "V001", "number": "AOS/2627/0601", "date": "2026-11-12",
     "po_ref": "PO-2026-1063",
     "bank": {"bank_name": "Axis Bank", "bank_account": "921020045529921", "ifsc": "UTIB0003391"},
     "note": "Please note our NEW bank account details below for this and all future payments.",
     "lines": [
        ("Monitor arm, single, gas spring", "8473", 40, "Nos", D("2150.00")),
        ("Ergonomic footrest", "9403", 40, "Nos", D("1450.00"))],
     "scenario": "EC4: perfect PO + GRN match, but bank account differs from vendor master",
     "expected": {"decision": "ON_HOLD", "primary": "RSK-01", "po": "PO-2026-1063"}},
    {"id": "10_nimbus_no_number", "vendor_id": "V002", "number": None, "date": "2026-11-07",
     "po_ref": "2026/1059", "lines": [
        ('24" IPS monitor, full HD', "8528", 6, "Nos", D("11400.00"))],
     "scenario": "No invoice number on the document",
     "expected": {"decision": "ON_HOLD", "primary": "DOC-01", "po": "PO-2026-1059"}},
    {"id": "11_apex_short_receipt", "vendor_id": "V001", "number": "AOS/2627/0596", "date": "2026-11-09",
     "po_ref": "PO-2026-1068", "lines": [
        ("Chair mat, polycarbonate", "3918", 50, "Nos", D("1250.00"))],
     "scenario": "Billed 50, only 40 received",
     "expected": {"decision": "ON_HOLD", "primary": "GRN-01", "po": "PO-2026-1068"}},
    {"id": "12_ergoform_quotation", "vendor_id": "V004", "number": "ERG/Q/2627/044", "date": "2026-11-20",
     "doc_type": "quotation", "po_ref": None, "lines": [
        ("Conference table, 12-seater", "9403", 1, "Nos", D("84000.00")),
        ("Conference chair, mid-back", "9401", 12, "Nos", D("7200.00"))],
     "scenario": "A quotation sent instead of an invoice",
     "expected": {"decision": "REJECTED", "primary": "DOC-02", "po": None}},
]
