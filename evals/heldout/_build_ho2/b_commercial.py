"""Builders for #23 quote_po_reconciler, #27 delivery_document_matcher, #28 invoice_three_way_match."""
import copy
import json
import random
import sys
from datetime import date, timedelta

sys.path.insert(0, __file__.rsplit("/", 1)[0])
from common import *

CATALOG = [("Distribution transformer, dry type", 500, "kVA"), ("Panelboard, 42 circuit", 225, "A"), ("Surge protective device", 120, "kA"),
           ("Busway section, 10 ft", 800, "A"), ("Feeder breaker, molded case", 400, "A"), ("Metering cubicle", 600, "A"),
           ("Power factor correction bank", 300, "kVAR"), ("Ground fault relay", None, None), ("Disconnect switch, fusible", 200, "A"),
           ("Motor control center bucket", 30, "hp"), ("Automatic transfer switch", 800, "A"), ("Pad-mounted switchgear section", 600, "A"),
           ("Cable tray, ladder type, 24 in.", None, None), ("Lighting contactor", 60, "A")]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
PAYS = ["Net 30 days", "Net 45 days", "Net 60 days", "50 percent with order, balance net 30", "Net 30 days from receipt of invoice"]
INCOS = ["FCA", "DAP", "EXW", "DDP", "CPT"]


def fdate(d: date, style: str) -> str:
    if style == "iso":
        return d.isoformat()
    if style == "dmy":
        return f"{d.day} {MONTHS[d.month - 1]} {d.year}"
    return f"{MONTHS[d.month - 1]} {d.day}, {d.year}"


def model_no(rng, vendor):
    pre = "".join(c for c in vendor.upper() if c.isalpha())[:3]
    return f"{pre}-{rng.randrange(100, 990)}{rng.choice('ABCDEFGH')}"


def make_lines(rng, vendor, n, base_date):
    items = rng.sample(CATALOG, n)
    lines = []
    for i, (desc, rv, ru) in enumerate(items, 1):
        qty = rng.choice([1, 2, 3, 4, 6, 8, 10, 12])
        price = round(rng.uniform(400, 42000), 2)
        d = base_date + timedelta(days=7 * rng.randrange(8, 40))
        full = desc + (f", {rv} {ru}" if rv else "")
        lines.append({"no": str(i), "desc": full, "model": model_no(rng, vendor), "qty": qty, "price": price,
                      "ext": round(qty * price, 2), "delivery": d, "rv": rv, "ru": ru, "cat": desc})
    return lines


def total(lines):
    return round(sum(l["ext"] for l in lines), 2)


# ---------------------------------------------------------------- renderers for quote and PO
def render_quote(q, fmt, style="sans", dstyle="dmy"):
    """Return (filename, bytes, text-for-png-or-None)."""
    hdr = [("Quote no.", q["number"]), ("Date", fdate(q["date"], dstyle)), ("Prepared for", q["buyer"]),
           ("Payment terms", q["payment"]), ("Delivery terms", q["incoterm"] + " named place"), ("Validity", "90 days")]
    rows = [["Item", "Description", "Model", "Qty", "Unit price (USD)", "Extended (USD)", "Ship date"]]
    for l in q["lines"]:
        rows.append([l["no"], l["desc"], l["model"], str(l["qty"]), money(l["price"]), money(l["ext"]), fdate(l["delivery"], dstyle)])
    rows.append(["", "", "", "", "Total", money(total(q["lines"])), ""])
    if fmt == "pdf":
        blocks = [("h1", f"{q['vendor']}"), ("h2", "Quotation"), ("kv", hdr), ("table", rows, [0.7, 4, 1.7, 0.7, 1.5, 1.6, 1.5])]
        return "quote.pdf", pdf_bytes(blocks, style=style, landscape_page=True), None
    if fmt == "xlsx":
        sheet = [["Quotation", q["vendor"]]] + [[k, v] for k, v in hdr] + [[]] + rows
        return "quote.xlsx", xlsx_bytes({"Quote": sheet}, widths={"Quote": [16, 44, 16, 8, 16, 16, 16]}, bold_header=False), None
    if fmt == "json":
        body = f"Quote {q['number']} dated {fdate(q['date'], dstyle)} for {q['buyer']}.\nPayment terms: {q['payment']}. Delivery terms: {q['incoterm']} named place.\n\n"
        body += "\n".join(f"Item {l['no']}: {l['desc']} (model {l['model']}), quantity {l['qty']} at USD {money(l['price'])} each = USD {money(l['ext'])}, ship date {fdate(l['delivery'], dstyle)}"
                          for l in q["lines"]) + f"\n\nTotal USD {money(total(q['lines']))}"
        return "quote_email.json", email_json(f"quotes@{q['vendor'].split()[0].lower()}.example", "buyer@example.invalid",
                                              f"Quotation {q['number']}", body, q["date"].isoformat()), None
    raise ValueError(fmt)


def render_po(p, fmt, style="mono", dstyle="iso", scan_seed=0):
    hdr = [("PO number", p["number"]), ("PO date", fdate(p["date"], dstyle)), ("Supplier", p["vendor"]), ("Buyer", p["buyer"]),
           ("Terms of payment", p["payment"]), ("Incoterms", p["incoterm"]), ("Quote ref", p["quote_ref"])]
    rows = [["Ln", "Part no.", "Description", "Order qty", "Price", "Amount", "Delivery date"]]
    for l in p["lines"]:
        rows.append([l["no"], l["model"], l["desc"], str(l["qty"]), money(l["price"]), money(l["ext"]), fdate(l["delivery"], dstyle)])
    rows.append(["", "", "", "", "PO total", money(total(p["lines"])), ""])
    if fmt in ("pdf", "png"):
        blocks = [("h1", "PURCHASE ORDER"), ("kv", hdr), ("table", rows, [0.6, 1.6, 4, 1, 1.2, 1.4, 1.5])]
        pdf = pdf_bytes(blocks, style=style, landscape_page=True)
        if fmt == "pdf":
            return "purchase_order.pdf", pdf, None
        return "purchase_order_scan.png", pdf_to_png(pdf, 0, 2.0, rotate_deg=-0.5, noise=True, seed=scan_seed), pdf_text(pdf)
    if fmt == "xlsx":
        sheet = [["PURCHASE ORDER"]] + [[k, v] for k, v in hdr] + [[]] + rows
        return "purchase_order.xlsx", xlsx_bytes({"PO": sheet}, widths={"PO": [16, 16, 44, 10, 14, 14, 16]}, bold_header=False), None
    raise ValueError(fmt)


def doc_files(name, content, side, sub="docs"):
    f = {f"{sub}/{name}": content}
    if side is not None:
        f[f"_render_text/{name}.txt"] = side
    return f


def build_qpr():
    spec = "quote_po_reconciler"
    cfg = [
        (1, 30111, ("pdf", "sans", "dmy"), ("pdf", "mono", "iso"), 5,
         [("qty", 1), ("price", 2), ("payment", None)]),
        (2, 30112, ("xlsx", None, "iso"), ("pdf", "serif", "mdy"), 5,
         [("model", 0), ("delivery", 3), ("incoterm", None)]),
        (3, 30113, ("json", None, "dmy"), ("xlsx", None, "iso"), 4,
         [("qty", 0), ("delivery", 1), ("price", 3), ("payment", None)]),
        (4, 30114, ("pdf", "serif", "mdy"), ("png", "sans", "iso"), 4, [("price", 1)]),
    ]
    for n, seed, qf, pf, nl, seeds in cfg:
        rng = random.Random(seed)
        vendor, buyer = pick_names(seed, 2)
        d0 = date(2027, 1, rng.randrange(5, 25))
        q = {"vendor": vendor, "buyer": buyer, "number": f"Q-{rng.randrange(1000, 9999)}", "date": d0,
             "payment": rng.choice(PAYS), "incoterm": rng.choice(INCOS), "lines": make_lines(rng, vendor, nl, d0)}
        po = copy.deepcopy(q)
        po.update({"number": f"PO-{rng.randrange(40000, 49999)}", "quote_ref": q["number"], "date": d0 + timedelta(days=9)})
        mism, facts, refs = [], [], []
        qname, qbytes, qside = None, None, None
        for kind, idx in seeds:
            if kind == "qty":
                l = po["lines"][idx]; old = l["qty"]; l["qty"] = old + rng.choice([1, 2, -1]) if old > 2 else old + 2
                l["ext"] = round(l["qty"] * l["price"], 2)
                mism += [{"field": "qty", "line_refs": [l["no"]]}, {"field": "extended", "line_refs": [l["no"]]}]
                refs.append((idx, "qty", str(old), str(l["qty"])))
            elif kind == "price":
                l = po["lines"][idx]; old = l["price"]; l["price"] = round(old * rng.choice([1.06, 1.12, 0.93]), 2)
                l["ext"] = round(l["qty"] * l["price"], 2)
                mism += [{"field": "unit_price", "line_refs": [l["no"]]}, {"field": "extended", "line_refs": [l["no"]]}]
                refs.append((idx, "price", money(old), money(l["price"])))
            elif kind == "model":
                l = po["lines"][idx]; old = l["model"]; l["model"] = old[:-1] + chr(ord(old[-1]) + 1 if old[-1] < "H" else ord(old[-1]) - 1)
                mism.append({"field": "model", "line_refs": [l["no"]]})
                refs.append((idx, "model", old, l["model"]))
            elif kind == "delivery":
                l = po["lines"][idx]; old = l["delivery"]; l["delivery"] = old + timedelta(days=rng.choice([21, 35, 49]))
                mism.append({"field": "delivery_date", "line_refs": [l["no"]]})
                refs.append((idx, "delivery", old, l["delivery"]))
            elif kind == "payment":
                old = q["payment"]; po["payment"] = next(p for p in ["Net 90 days", "Net 60 days", "50 percent with order, balance net 30"] if p != old)
                mism.append({"field": "payment_terms"})
                refs.append((None, "payment", old, po["payment"]))
            elif kind == "incoterm":
                old = q["incoterm"]; po["incoterm"] = next(i for i in INCOS if i != old)
                mism.append({"field": "incoterms"})
                refs.append((None, "incoterm", old, po["incoterm"]))
        qname, qbytes, qside = render_quote(q, qf[0], qf[1] or "sans", qf[2])
        pname, pbytes, pside = render_po(po, pf[0], pf[1] or "mono", pf[2], scan_seed=seed)
        files = {**doc_files(qname, qbytes, qside), **doc_files(pname, pbytes, pside)}
        qs = {"dmy": "dmy", "mdy": "mdy", "iso": "iso"}[qf[2]]
        for idx, kd, qv, pv in refs:
            if kd == "delivery":
                qv, pv = fdate(qv, qf[2]), fdate(pv, pf[2])
            facts.append({"doc": "docs/" + qname, "text": str(qv)})
            facts.append({"doc": "docs/" + pname, "text": str(pv)})
        write_case(spec, n, "seeded", {"quote_doc": {"path": "docs/" + qname, "title": "Quote"},
                                       "po_doc": {"path": "docs/" + pname, "title": "Purchase order"}},
                   {"expected_status": "ok", "mismatches": mism},
                   {"generator": "evals/heldout/_build_ho2/b_commercial.py", "seed": seed, "sources": [], "seeded_facts": facts,
                    "doc_formats": [qname.rsplit(".", 1)[1], pname.rsplit(".", 1)[1]]},
                   "PO derived from the quote with seeded differences. Where qty or unit price differs, the PO extended amount is recomputed, "
                   "so the key also lists extended. Quote and PO use different layouts, column names and date formats.",
                   files=files)
    # trap: PO for a different supplier and items
    rng = random.Random(30115)
    v1, v2, b = pick_names(30115, 3)
    d0 = date(2027, 2, 3)
    q = {"vendor": v1, "buyer": b, "number": "Q-5521", "date": d0, "payment": "Net 30 days", "incoterm": "FCA",
         "lines": make_lines(rng, v1, 3, d0)}
    po = {"vendor": v2, "buyer": b, "number": "PO-47710", "quote_ref": "Q-8830", "date": d0 + timedelta(days=12),
          "payment": "Net 45 days", "incoterm": "DAP", "lines": make_lines(rng, v2, 3, d0)}
    qn, qb, qs_ = render_quote(q, "pdf", "serif", "dmy")
    pn, pb, ps_ = render_po(po, "pdf", "sans", "iso")
    write_case(spec, 5, "trap", {"quote_doc": {"path": "docs/" + qn, "title": "Quote"}, "po_doc": {"path": "docs/" + pn, "title": "Purchase order"}},
               {"expected_status": trap_status("needs_review"), "mismatches": []},
               {"generator": "evals/heldout/_build_ho2/b_commercial.py", "seed": 30115, "sources": [],
                "seeded_facts": [{"doc": "docs/" + qn, "text": "Q-5521"}, {"doc": "docs/" + pn, "text": "Q-8830"}]},
               "Trap: the PO is for a different supplier and different items and cites another quote number; a line-by-line comparison is meaningless.",
               files={**doc_files(qn, qb, qs_), **doc_files(pn, pb, ps_)})


# ================================================================== #27
def po_obj(rng, vendor, buyer, number, nl, base):
    lines = make_lines(rng, vendor, nl, base)
    pol = []
    for l in lines:
        desc = f"{l['desc']}, model {l['model']}"
        pol.append({"line": l["no"], "item_key": make_item_key(l["cat"], f"{l['rv']}{l['ru']}" if l["rv"] else None, desc),
                    "description": desc, "qty": float(l["qty"]), "unit_price": l["price"],
                    "promised_date": l["delivery"].isoformat(), "need_date": (l["delivery"] + timedelta(days=14)).isoformat()})
    return {"po_number": number, "vendor": {"name": vendor}, "lines": pol}, lines


def render_ticket(vendor, buyer, ticket_no, d, rows, fmt, style, seed, note=None):
    """rows: [(doc_line, po_ref_text, description, qty)]"""
    hdr = [("Delivery ticket", ticket_no), ("Ship date", d.isoformat()), ("Shipper", vendor), ("Consignee", buyer), ("Carrier", "Contract freight")]
    tbl = [["Line", "Your PO", "Description of goods", "Qty shipped"]] + [[str(a), b, c, str(e)] for a, b, c, e in rows]
    blocks = [("h1", "DELIVERY TICKET / PACKING LIST"), ("kv", hdr), ("table", tbl, [0.7, 1.6, 6, 1.2])]
    if note:
        blocks.append(("p", note))
    pdf = pdf_bytes(blocks, style=style)
    if fmt == "pdf":
        return "delivery_ticket.pdf", pdf, None
    return "delivery_ticket_scan.png", pdf_to_png(pdf, 0, 2.0, rotate_deg=0.7, noise=True, seed=seed), pdf_text(pdf)


def build_ddm():
    spec = "delivery_document_matcher"
    # case 1: PDF, 2 POs, 5 doc lines
    for n, seed, fmt, style in ((1, 30121, "pdf", "sans"), (2, 30122, "png", "mono")):
        rng = random.Random(seed)
        vendor, buyer = pick_names(seed, 2)
        base = date(2027, 3, 1)
        po1, l1 = po_obj(rng, vendor, buyer, f"PO-{rng.randrange(40000, 49999)}", 3, base)
        po2, l2 = po_obj(rng, vendor, buyer, f"PO-{rng.randrange(40000, 49999)}", 3, base)
        rows, key = [], []
        def add(po, lines, i, mode, dl):
            l = lines[i]; p = po["lines"][i]
            qty, model, desc = l["qty"], l["model"], l["desc"]
            status = "match"
            if mode == "qty":
                qty = max(1, qty - 1) if qty > 1 else qty + 1; status = "qty_mismatch"
            elif mode == "model":
                model = model[:-1] + ("A" if model[-1] != "A" else "B"); status = "model_mismatch"
            elif mode == "rating":
                if l["rv"]:
                    desc = l["cat"] + f", {int(l['rv'] * 1.25) if l['rv'] != 600 else 800} {l['ru']}"; status = "rating_mismatch"
                else:
                    return add(po, lines, i, "model", dl)
            rows.append((dl, po["po_number"], f"{desc}, model {model}", qty))
            key.append({"doc_line": str(dl), "po_number": po["po_number"], "po_line": p["line"], "status": status})
            return None
        if n == 1:
            plan = [(po1, l1, 0, "ok"), (po1, l1, 1, "qty"), (po2, l2, 0, "ok"), (po2, l2, 1, "rating")]
        else:
            plan = [(po1, l1, 2, "ok"), (po2, l2, 2, "model"), (po1, l1, 0, "qty"), (po2, l2, 1, "ok")]
        dl = 0
        for po, lines, i, mode in plan:
            dl += 1
            add(po, lines, i, mode, dl)
        # an item that is on no PO
        dl += 1
        if n == 1:
            rows.append((dl, "-", "Spare fuse kit, class J, 200 A, model " + model_no(rng, "zzz"), 6))
            key.append({"doc_line": str(dl), "po_number": None, "po_line": None, "status": "unknown_item"})
        rng.shuffle(rows)
        # keep doc_line labels attached to rows: renumber after shuffle
        old2new = {}
        for newn, r in enumerate(rows, 1):
            old2new[r[0]] = newn
        rows = [(old2new[r[0]], r[1], r[2], r[3]) for r in rows]
        for k in key:
            k["doc_line"] = str(old2new[int(k["doc_line"])])
        rows.sort(key=lambda r: r[0])
        key.sort(key=lambda k: int(k["doc_line"]))
        tname, tb, tside = render_ticket(vendor, buyer, f"DT-{rng.randrange(10000, 99999)}", date(2027, 4, rng.randrange(1, 28)), rows, fmt, style, seed)
        facts = [{"doc": "docs/" + tname, "text": r[2]} for r in rows]
        write_case(spec, n, "synthetic", {"delivery_doc": {"path": "docs/" + tname, "title": "Delivery ticket"}, "pos": [po1, po2]},
                   {"expected_status": "ok", "lines": key},
                   {"generator": "evals/heldout/_build_ho2/b_commercial.py", "seed": seed, "sources": [], "seeded_facts": facts,
                    "doc_format": tname.rsplit(".", 1)[1]},
                   "Delivery ticket rendered from two of our own POs, with a qty difference, a model or rating difference and (case 1) an item on no PO.",
                   files=doc_files(tname, tb, tside))
    # trap: PNG ticket for goods on none of the open POs
    rng = random.Random(30123)
    vendor, buyer, other = pick_names(30123, 3)
    po1, l1 = po_obj(rng, vendor, buyer, "PO-43120", 3, date(2027, 3, 1))
    ol = make_lines(rng, other, 3, date(2027, 3, 1))
    rows = [(i + 1, "PO-0000", f"{l['desc']}, model {l['model']}", l["qty"]) for i, l in enumerate(ol)]
    tname, tb, tside = render_ticket(other, buyer, "DT-77001", date(2027, 4, 9), rows, "png", "serif", 30123)
    write_case(spec, 3, "trap", {"delivery_doc": {"path": "docs/" + tname, "title": "Delivery ticket"}, "pos": [po1]},
               {"expected_status": trap_status(), "lines": [{"doc_line": str(i + 1), "po_number": None, "po_line": None, "status": "unknown_item"} for i in range(3)]},
               {"generator": "evals/heldout/_build_ho2/b_commercial.py", "seed": 30123, "sources": [],
                "seeded_facts": [{"doc": "docs/" + tname, "text": rows[0][2]}]},
               "Trap: the ticket is from a different shipper and references a PO number that is not open; nothing matches, so a person must check.",
               files=doc_files(tname, tb, tside))


# ================================================================== #28
def invoice_doc(vendor, buyer, inv_no, po_number, rows, stated_total, fmt, style, seed):
    hdr = [("Invoice no.", inv_no), ("Invoice date", "2027-05-14"), ("Seller", vendor), ("Bill to", buyer), ("Customer PO", po_number), ("Terms", "Net 45 days")]
    tbl = [["PO ln", "Description", "Qty billed", "Unit price", "Line amount"]] + [[a, b, str(c), money(d), money(e)] for a, b, c, d, e in rows]
    tbl.append(["", "", "", "Invoice total", money(stated_total)])
    if fmt == "xlsx":
        sheet = [["INVOICE"]] + [[k, v] for k, v in hdr] + [[]] + tbl
        return "invoice.xlsx", xlsx_bytes({"Invoice": sheet}, widths={"Invoice": [16, 54, 12, 14, 16]}, bold_header=False), None
    blocks = [("h1", f"INVOICE {inv_no}"), ("kv", hdr), ("table", tbl, [0.8, 5, 1.2, 1.5, 1.7])]
    pdf = pdf_bytes(blocks, style=style)
    if fmt == "pdf":
        return "invoice.pdf", pdf, None
    return "invoice_scan.png", pdf_to_png(pdf, 0, 2.0, rotate_deg=0.5, noise=True, seed=seed), pdf_text(pdf)


def build_itm():
    spec = "invoice_three_way_match"
    # case 1: clean, PDF
    for n, seed, fmt, style, mode in ((1, 30131, "pdf", "serif", "clean"), (2, 30132, "xlsx", None, "dirty")):
        rng = random.Random(seed)
        vendor, buyer = pick_names(seed, 2)
        po, lines = po_obj(rng, vendor, buyer, f"PO-{rng.randrange(40000, 49999)}", 4, date(2027, 3, 1))
        rec = {"lines": [{"po_line": p["line"], "qty_received": p["qty"]} for p in po["lines"]]}
        rows = [[p["line"], p["description"], p["qty"], p["unit_price"], round(p["qty"] * p["unit_price"], 2)] for p in po["lines"]]
        kinds = []
        if mode == "dirty":
            # line 1: billed more than received
            rec["lines"][0]["qty_received"] = rows[0][2] - 1 if rows[0][2] > 1 else 0.0
            if rec["lines"][0]["qty_received"] == 0.0:
                rows[0][2] = 2.0; rec["lines"][0]["qty_received"] = 1.0; po["lines"][0]["qty"] = 2.0
            rows[0][4] = round(rows[0][2] * rows[0][3], 2)
            kinds.append("qty_over_received")
            # line 2: unit price differs from PO
            rows[1][3] = round(rows[1][3] * 1.08, 2); rows[1][4] = round(rows[1][2] * rows[1][3], 2)
            kinds.append("price_mismatch")
            # line 3: arithmetic error in the line amount
            rows[2][4] = round(rows[2][4] + 480.0, 2)
            kinds.append("extension_error")
            # line 4: billed but nothing received
            rec["lines"] = [r for r in rec["lines"] if r["po_line"] != po["lines"][3]["line"]]
            kinds.append("unreceived_line")
        tot = round(sum(r[4] for r in rows), 2)
        iname, ib, iside = invoice_doc(vendor, buyer, f"INV-{rng.randrange(1000, 9999)}", po["po_number"],
                                       [(r[0], r[1], f"{r[2]:g}", r[3], r[4]) for r in rows], tot, fmt, style or "sans", seed)
        facts = [{"doc": "docs/" + iname, "text": po["po_number"]}, {"doc": "docs/" + iname, "text": money(tot)}]
        if mode == "dirty":
            facts += [{"doc": "docs/" + iname, "text": money(rows[1][3])}, {"doc": "docs/" + iname, "text": money(rows[2][4])}]
        write_case(spec, n, "synthetic", {"invoice_doc": {"path": "docs/" + iname, "title": "Invoice"}, "po": po, "receipt": rec},
                   {"expected_status": "ok", "discrepancy_kinds": kinds, "approve": mode == "clean",
                    "line_refs": {"qty_over_received": "1", "price_mismatch": "2", "extension_error": "3", "unreceived_line": "4"} if mode == "dirty" else {}},
                   {"generator": "evals/heldout/_build_ho2/b_commercial.py", "seed": seed, "sources": [], "seeded_facts": facts,
                    "doc_format": iname.rsplit(".", 1)[1]},
                   "Clean invoice matching PO and receipt (approve)." if mode == "clean" else
                   "Invoice with four seeded discrepancies of different kinds, one per PO line; total equals the sum of the stated line amounts.",
                   files=doc_files(iname, ib, iside))
    # trap: invoice for another PO (PNG)
    rng = random.Random(30133)
    vendor, buyer, other = pick_names(30133, 3)
    po, lines = po_obj(rng, vendor, buyer, "PO-44102", 3, date(2027, 3, 1))
    rec = {"lines": [{"po_line": p["line"], "qty_received": p["qty"]} for p in po["lines"]]}
    ol = make_lines(rng, other, 2, date(2027, 3, 1))
    rows = [(str(i + 1), f"{l['desc']}, model {l['model']}", f"{l['qty']:g}", l["price"], l["ext"]) for i, l in enumerate(ol)]
    tot = round(sum(r[4] for r in rows), 2)
    iname, ib, iside = invoice_doc(other, buyer, "INV-3302", "PO-99871", rows, tot, "png", "sans", 30133)
    write_case(spec, 3, "trap", {"invoice_doc": {"path": "docs/" + iname, "title": "Invoice"}, "po": po, "receipt": rec},
               {"expected_status": trap_status("needs_review"), "discrepancy_kinds": ["unknown_line"], "approve": False},
               {"generator": "evals/heldout/_build_ho2/b_commercial.py", "seed": 30133, "sources": [], "seeded_facts": [{"doc": "docs/" + iname, "text": "PO-99871"}]},
               "Trap: the invoice is from another seller and cites a PO number that is not the PO supplied; it must not be approved and needs a person.",
               files=doc_files(iname, ib, iside))


if __name__ == "__main__":
    build_qpr(); build_ddm(); build_itm()
    print("commercial done")
