"""JSON schema the LLM must fill. Hand-written (no $refs) so every provider accepts it."""

S = {"type": ["string", "null"]}
N = {"type": ["number", "null"]}

LINE_ITEM = {
    "type": "object",
    "properties": {
        "description": {"type": "string"},
        "hsn_sac": S, "quantity": N, "unit": S, "unit_price": N, "amount": N,
        "tax_rate_pct": N, "service_period": S,
    },
    "required": ["description", "quantity", "unit_price", "amount"],
}

EXTRACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "doc_type": {"type": "string",
                     "enum": ["invoice", "credit_note", "proforma", "quotation", "statement", "other"]},
        "vendor_name": S, "vendor_gstin": S, "buyer_gstin": S,
        "invoice_number": S, "invoice_date": S, "due_date": S,
        "po_reference_raw": S, "currency": {"type": "string"},
        "amounts_include_tax": {"type": "boolean"},
        "service_period": S,
        "line_items": {"type": "array", "items": LINE_ITEM},
        "subtotal": N, "cgst": N, "sgst": N, "igst": N, "total": N,
        "bank_account_number": S, "bank_ifsc": S, "notes": S,
        "evidence": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"field": {"type": "string"}, "quote": {"type": "string"}, "page": {"type": "integer"}},
                "required": ["field", "quote"],
            },
        },
    },
    "required": ["doc_type", "invoice_number", "invoice_date", "po_reference_raw", "amounts_include_tax",
                 "line_items", "total", "evidence"],
}
