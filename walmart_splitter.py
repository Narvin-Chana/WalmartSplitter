#!/usr/bin/env python3
"""
Walmart Order Splitter
Run: python walmart_splitter.py
Then open http://<your-pi-ip>:5000 from any device on the network.
"""

from flask import Flask, request, jsonify
import re

app = Flask(__name__)

# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

def parse_walmart_order(text):
    lines = [l.strip() for l in text.splitlines() if l.strip()]

    price_re = re.compile(r'^\$\s*([\d,]+\.\d{2})$')
    qty_re = re.compile(r'^Qty\s+(\d+)$', re.IGNORECASE)
    
    taxes = 0.0
    tip = 0.0

    # ---- 1. Extract Summary (Taxes & Tip) ----
    for i, line in enumerate(lines):
        low = line.lower()
        # Look for "Taxes $0.88" or "Driver Tip $7.25"
        tax_m = re.search(r'taxes?\s+\$\s*([\d,]+\.\d{2})', low)
        if tax_m:
            taxes = float(tax_m.group(1).replace(',', ''))
        
        tip_m = re.search(r'driver tip\s+\$\s*([\d,]+\.\d{2})', low)
        if tip_m:
            tip = float(tip_m.group(1).replace(',', ''))

    # ---- 2. Extract Items ----
    SKIP_RE = re.compile(
        r'^(add|write a review|return eligible|weight.adjusted|shopped|'
        r'want to see|view|substitution|delivery from store|'
        r'reorder all|we.d love|give feedback|can we help|help$|'
        r'track, manage|free shipping|accessibility|pricing|'
        r'product recalls|manage cookie|about us|careers|terms of use|'
        r'charity|sustainability|about our ads|flyers|store flyer|'
        r'gift cards|store finder|services|delivery pass|'
        r'advertise|digital services|sell on|be in the know|'
        r'send me up|email address|subscribe|personal information|'
        r'privacy|delete account|back to top|walmart|was \$)',
        re.IGNORECASE
    )

    qty_positions = [(i, int(qty_re.match(l).group(1))) for i, l in enumerate(lines) if qty_re.match(l)]
    items = []

    for k, (qty_idx, qty) in enumerate(qty_positions):
        # Scan backward for the name
        name_parts = []
        for j in range(qty_idx - 1, max(qty_idx - 10, -1), -1):
            l = lines[j]
            if SKIP_RE.match(l) or price_re.match(l) or qty_re.match(l):
                break
            if re.match(r'^(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d', l):
                break
            name_parts.insert(0, l)
        
        name = ' '.join(name_parts).strip()

        # Scan forward for the price
        # Strategy: The first valid price after "Qty" that isn't a "Was" price or "Savings"
        end_idx = qty_positions[k+1][0] if k+1 < len(qty_positions) else len(lines)
        final_price = None
        
        for j in range(qty_idx + 1, end_idx):
            l = lines[j]
            # If we see "Discount price $5.97", grab it and stop
            disc_m = re.search(r'discount price\s+\$\s*([\d,]+\.\d{2})', l, re.IGNORECASE)
            if disc_m:
                final_price = float(disc_m.group(1).replace(',', ''))
                break
            
            # Otherwise, grab the first bare price ($X.XX) we see
            m = price_re.match(l)
            if m:
                final_price = float(m.group(1).replace(',', ''))
                break
            
            # Stop if we hit the summary section
            if re.match(r'^(subtotal|total|address|payment method)\b', l, re.IGNORECASE):
                break

        if name and final_price is not None:
            items.append({"name": name, "price": final_price, "qty": qty})

    return {"items": items, "taxes": round(taxes, 2), "tip": round(tip, 2)}

# ---------------------------------------------------------------------------
# HTML + JS frontend
# ---------------------------------------------------------------------------

HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Order Splitter</title>
<style>
  *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
  body { font-family: system-ui, -apple-system, sans-serif; background: #f5f5f4; color: #1c1c1a; min-height: 100vh; padding: 1.5rem 1rem; max-width: 780px; margin: 0 auto; }
  h1 { font-size: 1.2rem; font-weight: 600; margin-bottom: 1.25rem; }
  .card { background: white; border-radius: 12px; border: 1px solid #e5e5e0; padding: 1.25rem; margin-bottom: 1rem; }
  .lbl { display: block; font-size: 0.72rem; font-weight: 600; color: #aaa; margin-bottom: 6px; text-transform: uppercase; letter-spacing: 0.05em; }
  textarea { width: 100%; min-height: 130px; font-family: monospace; font-size: 0.8rem; border: 1px solid #d4d4cc; border-radius: 8px; padding: 10px 12px; resize: vertical; background: #fafaf8; color: #1c1c1a; outline: none; }
  textarea:focus { border-color: #888; }
  input[type=text] { border: 1px solid #d4d4cc; border-radius: 8px; padding: 7px 10px; font-size: 0.9rem; width: 110px; outline: none; background: #fafaf8; color: #1c1c1a; }
  input[type=text]:focus { border-color: #888; }
  button { border: 1px solid #d4d4cc; border-radius: 8px; padding: 7px 16px; font-size: 0.85rem; cursor: pointer; background: white; color: #1c1c1a; font-weight: 500; }
  button:hover { background: #f0f0ee; }
  button.primary { background: #1c1c1a; color: white; border-color: #1c1c1a; }
  button.primary:hover { background: #333; }
  .rm-row { display: flex; gap: 8px; align-items: flex-end; flex-wrap: wrap; }
  .rm-col { display: flex; flex-direction: column; gap: 3px; }
  .rm-col .lbl { font-size: 0.7rem; color: #bbb; }

  .tbl { width: 100%; border-collapse: collapse; font-size: 0.85rem; table-layout: fixed; }
  .tbl th { text-align: left; font-size: 0.7rem; font-weight: 600; color: #bbb; text-transform: uppercase; letter-spacing: 0.04em; padding: 0 8px 8px 0; border-bottom: 1px solid #eee; }
  .tbl th.r, .tbl td.r { text-align: right; }
  .tbl tr.item-row td { padding: 9px 8px 9px 0; border-bottom: 1px solid #f5f5f4; vertical-align: middle; }
  .tbl tr.item-row:last-child td { border-bottom: none; }
  .col-name  { width: 38%; }
  .col-price { width: 10%; }
  .col-tags  { width: 40%; }
  .col-each  { width: 12%; }
  .item-qty { font-size: 0.72rem; color: #bbb; margin-top: 2px; }
  .tags { display: flex; gap: 4px; flex-wrap: wrap; }
  .tag { font-size: 0.75rem; padding: 3px 9px; border-radius: 20px; cursor: pointer; border: 1px solid #ddd; color: #666; background: white; user-select: none; white-space: nowrap; }
  .tag.active { background: #e8f0fe; color: #1a56cc; border-color: #93b4f0; font-weight: 600; }
  .per-person { font-size: 0.8rem; color: #aaa; white-space: nowrap; }

  .summary-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(130px, 1fr)); gap: 10px; }
  .s-card { background: #f5f5f4; border-radius: 10px; padding: 12px 14px; }
  .s-name { font-size: 0.72rem; color: #999; margin-bottom: 4px; }
  .s-amount { font-size: 1.4rem; font-weight: 600; }
  .s-breakdown { font-size: 0.72rem; color: #aaa; margin-top: 4px; line-height: 1.6; }

  .actions { display: flex; gap: 8px; margin-top: 0.75rem; flex-wrap: wrap; align-items: center; }
  #error { color: #c0392b; font-size: 0.82rem; margin-top: 6px; min-height: 1em; }
  .notice { font-size: 0.8rem; color: #7a5c00; background: #fffbe6; border: 1px solid #ffe88a; border-radius: 8px; padding: 8px 12px; margin-bottom: 0.85rem; }
</style>
</head>
<body>
<h1>Walmart Order Splitter</h1>

<div class="card">
  <span class="lbl">Roommates</span>
  <div class="rm-row" id="rm-row">
    <div class="rm-col"><span class="lbl">Name 1</span><input type="text" class="rm-input" value="Roommate 1"></div>
    <div class="rm-col"><span class="lbl">Name 2</span><input type="text" class="rm-input" value="Roommate 2"></div>
    <div class="rm-col"><span class="lbl">Name 3</span><input type="text" class="rm-input" value="Roommate 3"></div>
    <button onclick="addRoommate()" style="align-self:flex-end">+ Add</button>
  </div>
</div>

<div class="card">
  <span class="lbl">Paste Walmart order page text</span>
  <textarea id="order-text" placeholder="On the Walmart order page: Ctrl+A to select all, Ctrl+C to copy, then paste here."></textarea>
  <div id="error"></div>
  <div class="actions">
    <button class="primary" onclick="parseOrder()">Parse order</button>
    <button onclick="clearAll()">Clear</button>
  </div>
</div>

<div class="card" id="items-card" style="display:none">
  <div id="tip-notice" class="notice" style="display:none"></div>
  <span class="lbl">Click names to toggle who pays for each item</span>
  <table class="tbl">
    <thead><tr>
      <th class="col-name">Item</th>
      <th class="col-price r">Price</th>
      <th class="col-tags">Paying</th>
      <th class="col-each r">Each</th>
    </tr></thead>
    <tbody id="tbl-body"></tbody>
  </table>
</div>

<div class="card" id="summary-card" style="display:none">
  <span class="lbl">Summary</span>
  <div class="summary-grid" id="summary-grid"></div>
  <div class="actions">
    <button onclick="copyCSV()">Copy as CSV</button>
  </div>
</div>
<script>
let items = [];
let taxes = 0;
let tip   = 0;

function getRoommates() {
  return [...document.querySelectorAll('.rm-input')].map(i => i.value.trim()).filter(Boolean);
}

function addRoommate() {
  const row = document.getElementById('rm-row');
  const btn = row.querySelector('button');
  const n = row.querySelectorAll('.rm-col').length + 1;
  const div = document.createElement('div');
  div.className = 'rm-col';
  div.innerHTML = `<span class="lbl">Name ${n}</span><input type="text" class="rm-input" value="Roommate ${n}">`;
  row.insertBefore(div, btn);
  
  // When adding a roommate, we add them to the 'payers' set of all existing items
  const newName = `Roommate ${n}`;
  items.forEach(item => item.payers.add(newName));
  render();
}

async function parseOrder() {
  const text = document.getElementById('order-text').value.trim();
  const err = document.getElementById('error');
  err.textContent = '';
  if (!text) { err.textContent = 'Paste your order text first.'; return; }

  const resp = await fetch('/parse', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({text})
  });
  const data = await resp.json();
  
  taxes = data.taxes || 0;
  tip   = data.tip   || 0;
  const rm = getRoommates();

  // Initialize items with all current roommates as payers
  items = data.items.map(it => ({
    ...it,
    payers: new Set(rm) 
  }));
  render();
}

function togglePayer(itemIdx, name) {
  const item = items[itemIdx];
  if (item.payers.has(name)) {
    // Prevent unchecking everyone (at least one person must pay)
    if (item.payers.size > 1) {
      item.payers.delete(name);
    }
  } else {
    item.payers.add(name);
  }
  render();
}

const fmt = v => '$' + v.toFixed(2);

function render() {
  const rm = getRoommates();
  const n  = rm.length;
  const itemsCard = document.getElementById('items-card');
  const summaryCard = document.getElementById('summary-card');
  
  if (!items.length) {
    itemsCard.style.display = 'none';
    summaryCard.style.display = 'none';
    return;
  }
  
  itemsCard.style.display = '';
  summaryCard.style.display = '';

  // 1. Render Table Rows
  const tbody = document.getElementById('tbl-body');
  tbody.innerHTML = items.map((item, i) => {
    const activePayers = rm.filter(name => item.payers.has(name));
    const each = activePayers.length > 0 ? item.price / activePayers.length : 0;
    
    const tags = rm.map(name => {
      const isActive = item.payers.has(name);
      const cls = isActive ? 'tag active' : 'tag';
      // Use a helper to handle the click properly
      return `<span class="${cls}" onclick="togglePayer(${i}, '${name.replace(/'/g, "\\'")}')">${name}</span>`;
    }).join('');

    const qtyNote = item.qty > 1 ? `<div class="item-qty">×${item.qty} total</div>` : '';
    
    return `<tr class="item-row">
      <td><div>${item.name}</div>${qtyNote}</td>
      <td class="r">${fmt(item.price)}</td>
      <td><div class="tags">${tags}</div></td>
      <td class="r"><span class="per-person">${fmt(each)}</span></td>
    </tr>`;
  }).join('');

  // 2. Calculate Totals
  const totals = Object.fromEntries(rm.map(name => [name, 0]));
  const itemSubs = Object.fromEntries(rm.map(name => [name, 0]));
  const sharedExtra = n > 0 ? (taxes + tip) / n : 0;

  items.forEach(item => {
    const activePayers = rm.filter(name => item.payers.has(name));
    if (activePayers.length > 0) {
      const each = item.price / activePayers.length;
      activePayers.forEach(name => {
        itemSubs[name] += each;
        totals[name] += each;
      });
    }
  });

  rm.forEach(name => { totals[name] += sharedExtra; });

  // 3. Render Summary Grid
  const extraParts = [];
  if (tip > 0) extraParts.push(`tip`);
  if (taxes > 0) extraParts.push(`tax`);

  document.getElementById('summary-grid').innerHTML = rm.map(name => {
    const breakdown = extraParts.length > 0
      ? `items ${fmt(itemSubs[name])}<br>+ ${extraParts.join('/')} share ${fmt(sharedExtra)}`
      : '';
    return `<div class="s-card">
      <div class="s-name">${name} owes</div>
      <div class="s-amount">${fmt(totals[name])}</div>
      <div class="s-breakdown">${breakdown}</div>
    </div>`;
  }).join('');

  // 4. Update Notice
  const notice = document.getElementById('tip-notice');
  if (taxes > 0 || tip > 0) {
    notice.style.display = '';
    notice.textContent = `Fees: Tax (${fmt(taxes)}) and Tip (${fmt(tip)}) are split equally.`;
  } else {
    notice.style.display = 'none';
  }
}

function clearAll() {
  items = []; taxes = 0; tip = 0;
  document.getElementById('order-text').value = '';
  render();
}

// Ensure re-rendering if names change
document.addEventListener('input', e => {
  if (e.target.classList.contains('rm-input')) render();
});
</script>
</body>
</html>
"""

# ---------------------------------------------------------------------------
# Flask routes
# ---------------------------------------------------------------------------

@app.route('/')
def index():
    return HTML

@app.route('/parse', methods=['POST'])
def parse():
    data = request.get_json()
    if not data or 'text' not in data:
        return jsonify({"error": "No text provided"}), 400
    result = parse_walmart_order(data['text'])
    return jsonify(result)


if __name__ == '__main__':
    print("Walmart Order Splitter running.")
    print("Local:   http://localhost:5000")
    print("Network: http://<your-pi-ip>:5000\n")
    app.run(host='0.0.0.0', port=5000, debug=False)
