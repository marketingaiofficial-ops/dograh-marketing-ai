"""GST tax invoice rendering (fork, add-only).

Invoices are stored as numbers and snapshots of seller and buyer at the
moment of issue, so a later change of address never rewrites an old
invoice. This module turns one into a printable HTML page (the browser's
"Save as PDF" gives the PDF).
"""

from __future__ import annotations

from html import escape

from api.services.yvos.billing import rupees

_STATE_NAMES = {
    "01": "Jammu and Kashmir",
    "02": "Himachal Pradesh",
    "03": "Punjab",
    "04": "Chandigarh",
    "05": "Uttarakhand",
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "10": "Bihar",
    "11": "Sikkim",
    "12": "Arunachal Pradesh",
    "13": "Nagaland",
    "14": "Manipur",
    "15": "Mizoram",
    "16": "Tripura",
    "17": "Meghalaya",
    "18": "Assam",
    "19": "West Bengal",
    "20": "Jharkhand",
    "21": "Odisha",
    "22": "Chhattisgarh",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "26": "Dadra and Nagar Haveli and Daman and Diu",
    "27": "Maharashtra",
    "29": "Karnataka",
    "30": "Goa",
    "31": "Lakshadweep",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "34": "Puducherry",
    "35": "Andaman and Nicobar Islands",
    "36": "Telangana",
    "37": "Andhra Pradesh",
    "38": "Ladakh",
}


def state_name(code: str | None) -> str:
    if not code:
        return ""
    return f"{_STATE_NAMES.get(code, '')} ({code})".strip()


def invoice_to_dict(inv) -> dict:
    return {
        "id": inv.id,
        "number": inv.number,
        "issued_at": inv.issued_at,
        "taxable_paise": inv.taxable_paise,
        "cgst_paise": inv.cgst_paise,
        "sgst_paise": inv.sgst_paise,
        "igst_paise": inv.igst_paise,
        "total_paise": inv.total_paise,
        "buyer": inv.buyer or {},
        "seller": inv.seller or {},
    }


def render_invoice_html(inv) -> str:
    seller = inv.seller or {}
    buyer = inv.buyer or {}
    e = lambda v: escape(str(v or ""))  # noqa: E731
    date = inv.issued_at.strftime("%d %b %Y") if inv.issued_at else ""
    lines_html = "".join(
        f"<tr><td>{e(line.get('description'))}</td><td>{e(line.get('sac'))}</td>"
        f"<td class='r'>{e(line.get('quantity', 1))}</td>"
        f"<td class='r'>{rupees(line.get('amount_paise'))}</td></tr>"
        for line in (inv.lines or [])
    )
    tax_rows = ""
    if inv.igst_paise:
        tax_rows += f"<tr><td colspan='3'>IGST</td><td class='r'>{rupees(inv.igst_paise)}</td></tr>"
    else:
        tax_rows += f"<tr><td colspan='3'>CGST</td><td class='r'>{rupees(inv.cgst_paise)}</td></tr>"
        tax_rows += f"<tr><td colspan='3'>SGST</td><td class='r'>{rupees(inv.sgst_paise)}</td></tr>"
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Invoice {e(inv.number)}</title>
<style>
body{{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#111;max-width:760px;margin:32px auto;padding:0 24px}}
h1{{font-size:20px;margin:0 0 4px}} .muted{{color:#555;font-size:13px}}
.grid{{display:flex;gap:32px;margin:24px 0}} .grid div{{flex:1;font-size:13px;line-height:1.5}}
table{{width:100%;border-collapse:collapse;font-size:13px}} th,td{{border-bottom:1px solid #ddd;padding:8px 6px;text-align:left}}
.r{{text-align:right}} .total td{{font-weight:600;border-top:2px solid #111}}
@media print{{button{{display:none}}}}
</style></head><body>
<button onclick="window.print()" style="float:right">Download PDF</button>
<h1>Tax invoice</h1>
<div class="muted">Invoice no. {e(inv.number)} &middot; Date {e(date)}</div>
<div class="grid">
<div><b>From</b><br>{e(seller.get("name"))}<br>{e(seller.get("address"))}<br>
GSTIN: {e(seller.get("gstin")) or "-"}<br>State: {e(state_name(seller.get("state_code")))}<br>{e(seller.get("email"))}</div>
<div><b>Billed to</b><br>{e(buyer.get("name")) or "Workspace " + e(buyer.get("organization_id"))}<br>{e(buyer.get("address"))}<br>
GSTIN: {e(buyer.get("gstin")) or "Unregistered"}<br>Place of supply: {e(state_name(buyer.get("state_code") or seller.get("state_code")))}<br>{e(buyer.get("email"))}</div>
</div>
<table><thead><tr><th>Description</th><th>SAC</th><th class="r">Qty</th><th class="r">Amount</th></tr></thead>
<tbody>{lines_html}
<tr><td colspan="3">Taxable value</td><td class="r">{rupees(inv.taxable_paise)}</td></tr>
{tax_rows}
<tr class="total"><td colspan="3">Total</td><td class="r">{rupees(inv.total_paise)}</td></tr>
</tbody></table>
<p class="muted">This is a computer-generated invoice.</p>
</body></html>"""
