import os
import json
import logging
from flask import Flask, request, jsonify, render_template_string
from dotenv import load_dotenv
from mpesa.client import MpesaClient
from models import db, Transaction

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)s  %(message)s"
)
logger = logging.getLogger(__name__)

app = Flask(__name__)

# ── Database config ──────────────────────────────────────────
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///transactions.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

db.init_app(app)

# Create tables on first run
with app.app_context():
    db.create_all()

# ── M-Pesa client ─────────────────────────────────────────────
mpesa = MpesaClient()


# ── ROUTES ────────────────────────────────────────────────────

@app.route("/pay", methods=["POST"])
def pay():
    body = request.get_json(force=True)

    phone       = body.get("phone", "").strip()
    amount      = body.get("amount")
    reference   = body.get("reference", "Payment")
    description = body.get("description", "M-Pesa Payment")

    if not phone or not amount:
        return jsonify({"error": "phone and amount are required"}), 400

    if not phone.startswith("254") or len(phone) != 12:
        return jsonify({"error": "Phone must be in format 2547XXXXXXXX"}), 400

    try:
        amount = int(amount)
    except ValueError:
        return jsonify({"error": "amount must be a number"}), 400

    try:
        result = mpesa.stk_push(
            phone=phone,
            amount=amount,
            reference=reference,
            description=description,
        )
    except Exception as exc:
        logger.exception("STK Push failed")
        return jsonify({"error": str(exc)}), 500

    # Save to database
    checkout_id  = result.get("CheckoutRequestID")
    merchant_id  = result.get("MerchantRequestID")

    if checkout_id:
        txn = Transaction(
            checkout_request_id = checkout_id,
            merchant_request_id = merchant_id,
            phone               = phone,
            amount              = amount,
            reference           = reference,
            description         = description,
            status              = "pending",
        )
        db.session.add(txn)
        db.session.commit()
        logger.info("Transaction saved: %s", checkout_id)

    return jsonify(result), 200


@app.route("/mpesa/callback", methods=["POST"])
def mpesa_callback():
    data = request.get_json(force=True)
    logger.info("Callback received:\n%s", json.dumps(data, indent=2))

    try:
        stk         = data["Body"]["stkCallback"]
        checkout_id = stk["CheckoutRequestID"]
        result_code = stk["ResultCode"]
        result_desc = stk["ResultDesc"]

        # Find the transaction in DB
        txn = Transaction.query.filter_by(
            checkout_request_id=checkout_id
        ).first()

        if txn:
            txn.result_code = result_code
            txn.result_desc = result_desc
            txn.status      = "success" if result_code == 0 else "failed"

            if result_code == 0:
                items = stk.get("CallbackMetadata", {}).get("Item", [])
                meta  = {item["Name"]: item.get("Value") for item in items}
                txn.receipt_number = meta.get("MpesaReceiptNumber")
                logger.info("✅ Payment success! Receipt: %s", txn.receipt_number)
            else:
                logger.warning("❌ Payment failed: %s", result_desc)

            db.session.commit()

    except (KeyError, TypeError) as exc:
        logger.error("Could not parse callback: %s", exc)

    return jsonify({"ResultCode": 0, "ResultDesc": "Accepted"}), 200


@app.route("/status/<checkout_id>", methods=["GET"])
def check_status(checkout_id):
    txn = Transaction.query.filter_by(
        checkout_request_id=checkout_id
    ).first()

    if not txn:
        return jsonify({"error": "Transaction not found"}), 404

    return jsonify(txn.to_dict()), 200


@app.route("/transactions", methods=["GET"])
def list_transactions():
    """Return all transactions — newest first."""
    txns = Transaction.query.order_by(Transaction.created_at.desc()).all()
    return jsonify([t.to_dict() for t in txns]), 200


HTML = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>M-Pesa STK Push</title>
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    background: #0a0f1e;
    color: #e2e8f0;
    min-height: 100vh;
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 2rem;
    gap: 2rem;
  }
  .card {
    background: #111827;
    border: 1px solid #1f2d45;
    border-radius: 16px;
    padding: 2.5rem;
    width: 100%;
    max-width: 460px;
  }
  .top { display: flex; align-items: center; gap: 0.75rem; margin-bottom: 0.25rem; }
  .logo { font-size: 2rem; }
  h1 { font-size: 1.4rem; font-weight: 700; color: #fff; }
  h2 { font-size: 1rem; font-weight: 700; color: #fff; margin-bottom: 1rem; }
  .sub { font-size: 0.85rem; color: #64748b; margin-bottom: 2rem; }
  label {
    display: block;
    font-size: 0.78rem;
    font-weight: 600;
    color: #94a3b8;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    margin-bottom: 0.4rem;
    margin-top: 1.2rem;
  }
  input {
    width: 100%;
    padding: 0.75rem 1rem;
    background: #0d1424;
    border: 1px solid #1f2d45;
    border-radius: 8px;
    color: #e2e8f0;
    font-size: 0.95rem;
    outline: none;
    transition: border-color 0.2s;
  }
  input:focus { border-color: #00c878; }
  button {
    width: 100%;
    margin-top: 2rem;
    padding: 0.9rem;
    background: linear-gradient(135deg, #00c878, #00a060);
    border: none;
    border-radius: 10px;
    color: #fff;
    font-size: 1rem;
    font-weight: 700;
    cursor: pointer;
    transition: opacity 0.2s;
  }
  button:hover { opacity: 0.88; }
  button:disabled { opacity: 0.4; cursor: not-allowed; }
  .status-box {
    display: none;
    margin-top: 1.5rem;
    padding: 1.2rem;
    border-radius: 10px;
    background: #0d1424;
    border: 1px solid #1f2d45;
    text-align: center;
  }
  .status-icon  { font-size: 2rem; margin-bottom: 0.5rem; }
  .status-title { font-weight: 700; font-size: 1rem; color: #fff; margin-bottom: 0.25rem; }
  .status-desc  { font-size: 0.82rem; color: #64748b; }
  .status-meta  { margin-top: 0.5rem; font-size: 0.8rem; color: #94a3b8; }
  table { width: 100%; border-collapse: collapse; font-size: 0.82rem; }
  th {
    text-align: left;
    padding: 0.5rem 0.75rem;
    color: #64748b;
    font-weight: 600;
    text-transform: uppercase;
    font-size: 0.72rem;
    letter-spacing: 0.05em;
    border-bottom: 1px solid #1f2d45;
  }
  td { padding: 0.6rem 0.75rem; border-bottom: 1px solid #1a2333; color: #e2e8f0; }
  tr:last-child td { border-bottom: none; }
  .badge {
    display: inline-block;
    padding: 0.15rem 0.5rem;
    border-radius: 999px;
    font-size: 0.7rem;
    font-weight: 700;
  }
  .badge.success  { background: #14532d; color: #4ade80; }
  .badge.failed   { background: #450a0a; color: #f87171; }
  .badge.pending  { background: #1e3a5f; color: #60a5fa; }
  .refresh-btn {
    width: auto;
    padding: 0.4rem 1rem;
    font-size: 0.8rem;
    margin-top: 0;
    margin-bottom: 1rem;
    background: #1f2d45;
  }
</style>
</head>
<body>

<div class="card">
  <div class="top">
    <div class="logo">📱</div>
    <h1>M-Pesa STK Push</h1>
  </div>
  <p class="sub">Daraja API — Sandbox</p>

  <label>Phone Number</label>
  <input id="phone" type="tel" placeholder="2547XXXXXXXX" value="254708374149" />

  <label>Amount (KES)</label>
  <input id="amount" type="number" value="1" min="1" />

  <label>Account Reference</label>
  <input id="reference" type="text" value="INV-001" />

  <label>Description</label>
  <input id="desc" type="text" value="Test Payment" />

  <button id="btn" onclick="sendPush()">Send STK Push</button>

  <div class="status-box" id="status-box">
    <div class="status-icon"  id="status-icon"></div>
    <div class="status-title" id="status-title"></div>
    <div class="status-desc"  id="status-desc"></div>
    <div class="status-meta"  id="status-meta"></div>
  </div>
</div>

<div class="card">
  <h2>Transaction History</h2>
  <button class="refresh-btn" onclick="loadTransactions()">↻ Refresh</button>
  <table>
    <thead>
      <tr>
        <th>Phone</th>
        <th>Amount</th>
        <th>Reference</th>
        <th>Status</th>
        <th>Receipt</th>
      </tr>
    </thead>
    <tbody id="txn-table">
      <tr><td colspan="5" style="color:#64748b;">Loading…</td></tr>
    </tbody>
  </table>
</div>

<script>
function showStatus(icon, title, desc, meta, color) {
  const box = document.getElementById('status-box');
  box.style.display = 'block';
  box.style.borderColor = color || '#1f2d45';
  document.getElementById('status-icon').textContent  = icon;
  document.getElementById('status-title').textContent = title;
  document.getElementById('status-desc').textContent  = desc;
  document.getElementById('status-meta').textContent  = meta || '';
}

async function sendPush() {
  const btn = document.getElementById('btn');
  document.getElementById('status-box').style.display = 'none';

  const payload = {
    phone:       document.getElementById('phone').value.trim(),
    amount:      parseInt(document.getElementById('amount').value),
    reference:   document.getElementById('reference').value.trim(),
    description: document.getElementById('desc').value.trim(),
  };

  btn.disabled = true;
  btn.textContent = 'Sending…';

  try {
    const res  = await fetch('/pay', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json();

    if (data.CheckoutRequestID) {
      showStatus('📲', 'Prompt sent!', 'Check your phone and enter your M-Pesa PIN.', 'Waiting for response…', '#00c878');
      pollStatus(data.CheckoutRequestID);
    } else {
      showStatus('❌', 'Request failed', data.error || 'Something went wrong.', '', '#ef4444');
      btn.textContent = 'Send STK Push';
      btn.disabled = false;
    }
  } catch (err) {
    showStatus('❌', 'Network error', err.message, '', '#ef4444');
    btn.textContent = 'Send STK Push';
    btn.disabled = false;
  }
}

async function pollStatus(id) {
  const btn = document.getElementById('btn');
  let attempts = 0;

  const interval = setInterval(async () => {
    attempts++;
    try {
      const res  = await fetch(`/status/${id}`);
      const data = await res.json();

      if (data.status === 'success') {
        showStatus('', 'Payment confirmed!', `KES ${data.amount} received.`, data.receipt_number ? `Receipt: ${data.receipt_number}` : '', '#00c878');
        btn.textContent = 'Send STK Push';
        btn.disabled = false;
        loadTransactions();
        clearInterval(interval);
      } else if (data.status === 'failed') {
        showStatus('❌', 'Payment failed', data.result_desc || 'Customer did not complete payment.', '', '#ef4444');
        btn.textContent = 'Send STK Push';
        btn.disabled = false;
        loadTransactions();
        clearInterval(interval);
      }
    } catch (e) {}

    if (attempts >= 10) {
      showStatus('⏱️', 'Timed out', 'No response received.', '', '#f59e0b');
      btn.textContent = 'Send STK Push';
      btn.disabled = false;
      clearInterval(interval);
    }
  }, 3000);
}

async function loadTransactions() {
  const tbody = document.getElementById('txn-table');
  try {
    const res  = await fetch('/transactions');
    const data = await res.json();

    if (!data.length) {
      tbody.innerHTML = '<tr><td colspan="5" style="color:#64748b;">No transactions yet.</td></tr>';
      return;
    }

    tbody.innerHTML = data.map(t => `
      <tr>
        <td>${t.phone}</td>
        <td>KES ${t.amount}</td>
        <td>${t.reference}</td>
        <td><span class="badge ${t.status}">${t.status}</span></td>
        <td>${t.receipt_number || '—'}</td>
      </tr>
    `).join('');
  } catch (e) {
    tbody.innerHTML = '<tr><td colspan="5" style="color:#f87171;">Failed to load.</td></tr>';
  }
}

// Load transactions on page open
loadTransactions();
</script>
</body>
</html>
"""

@app.route("/", methods=["GET"])
def index():
    return render_template_string(HTML)


if __name__ == "__main__":
    app.run(debug=True, port=5000)