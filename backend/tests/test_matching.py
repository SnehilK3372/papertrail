from decimal import Decimal as D

from app.matching.bundles import find_subsets
from app.matching.lines import assign, price_closeness
from app.models import NormLine
from app.store.master import POLine


def nl(idx, desc, qty, price, hsn=None):
    return NormLine(idx=idx, description=desc, hsn=hsn, qty=D(qty), unit_price=D(price), amount=D(qty) * D(price),
                    rate=D(18), period=None)


def pl(no, desc, qty, price, hsn=None, receipt="grn"):
    return POLine(po_no="PO-T", line_no=no, description=desc, hsn=hsn, uom="Nos", qty=D(qty), unit_price=D(price),
                  rate=D(18), receipt=receipt)


PO_LINES = [pl(1, "Ergonomic mesh chair, high-back, black", 100, "6500", "9401"),
            pl(2, "Installation and assembly", 1, "25000", "9987"),
            pl(3, "3-year on-site warranty", 1, "40000", "9987", "none")]


def test_subset_sum_unique_solution():
    items = [(1, D("260000")), (2, D("25000")), (3, D("40000"))]
    assert find_subsets(items, D("285000"), D("1")) == [[1, 2]]


def test_subset_sum_ambiguous_returns_two():
    items = [(1, D("100")), (2, D("100")), (3, D("50"))]
    assert len(find_subsets(items, D("100"), D("0"))) == 2


def test_subset_sum_no_solution():
    assert find_subsets([(1, D("100")), (2, D("250"))], D("175"), D("1")) == []


def test_hungarian_matches_out_of_order_lines():
    inv = [nl(0, "Installation & assembly", 1, "25000", "9987"), nl(1, "Mesh chair, ergonomic, high back (black)", 60, "6500", "9401")]
    pairs, un_inv, _ = assign(inv, PO_LINES, 0.45)
    assert {(p["inv_idx"], p["po_line"]) for p in pairs} == {(0, 2), (1, 1)}
    assert un_inv == []


def test_bundled_line_is_not_forced_onto_a_single_line():
    inv = [nl(0, "Balance supply of 40 chairs with installation, as per PO", 1, "285000", "9401")]
    pairs, un_inv, _ = assign(inv, PO_LINES, 0.45)
    assert pairs == [] and un_inv == [0]   # goes to the bundle solver instead


def test_same_item_with_big_price_change_still_matches():
    """A real price hike must be matched (and then flagged by PO-04), not treated as a different item."""
    inv = [nl(0, "Ergonomic mesh chair, high-back, black", 10, "8500", "9401")]
    pairs, _, _ = assign(inv, PO_LINES, 0.45)
    assert pairs and pairs[0]["po_line"] == 1


def test_price_closeness_scale():
    assert price_closeness(D("100"), D("100")) == 1.0
    assert price_closeness(D("110"), D("100")) == 0.5
    assert price_closeness(D("130"), D("100")) == 0.0
