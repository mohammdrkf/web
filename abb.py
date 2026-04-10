import os
import sqlite3
import io
import base64
import qrcode
from flask import Flask, render_template_string, request, redirect, url_for, session, jsonify, make_response
from datetime import datetime

app = Flask(__name__)
app.secret_key = os.environ.get("SESSION_SECRET", "nashmi-secret-2024")

DB_PATH = os.path.join(os.path.dirname(__file__), "nashmi.db")

# ─── DATABASE ────────────────────────────────────────────────────
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            role TEXT NOT NULL,
            pin TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS menu_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            price REAL NOT NULL,
            category TEXT NOT NULL,
            available INTEGER DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS days (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            started_at TEXT,
            closed_at TEXT,
            status TEXT DEFAULT 'open'
        );
        CREATE TABLE IF NOT EXISTS orders (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            day_id INTEGER,
            total REAL DEFAULT 0,
            payment TEXT DEFAULT 'نقدي',
            status TEXT DEFAULT 'pending',
            source TEXT DEFAULT 'staff',
            employee TEXT,
            note TEXT,
            created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS order_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER,
            item_name TEXT,
            price REAL,
            qty INTEGER DEFAULT 1,
            note TEXT
        );
        CREATE TABLE IF NOT EXISTS expenses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            day_id INTEGER,
            amount REAL,
            reason TEXT,
            employee TEXT,
            created_at TEXT
        );
    """)

    # Seed users if empty
    if c.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0:
        c.executemany("INSERT INTO users (name, role, pin) VALUES (?,?,?)", [
            ("المالك", "admin", "1234"),
            ("عمر", "employee", "1997"),
            ("ناصر", "employee", "0000"),
        ])

    conn.commit()
    conn.close()

def current_day():
    conn = get_db()
    day = conn.execute("SELECT * FROM days WHERE status='open' ORDER BY id DESC LIMIT 1").fetchone()
    conn.close()
    return day

def now_str():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")

# ─── BASE TEMPLATE ────────────────────────────────────────────────
BASE_HTML = """<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1">
<title>☕ Nashmi Café</title>
<link href="https://fonts.googleapis.com/css2?family=Cairo:wght@400;600;700;900&display=swap" rel="stylesheet">
<style>
  :root {
    --bg: #0f0804; --surface: #1c110a; --surface2: #2a1a10;
    --accent: #c8860a; --accent2: #f0a830; --cream: #f5e2b8;
    --text: #e8d5b0; --text2: #b89870; --muted: #6a5040;
    --green: #3d9970; --red: #c0392b; --blue: #2980b9;
    --border: #3a2416; --radius: 12px;
  }
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body { background: var(--bg); color: var(--text); font-family: 'Cairo', sans-serif; min-height: 100vh; font-size: 15px; }
  a { color: inherit; text-decoration: none; }

  .topbar { background: var(--surface); border-bottom: 1px solid var(--border); padding: 12px 16px; display: flex; justify-content: space-between; align-items: center; position: sticky; top: 0; z-index: 50; }
  .topbar-title { font-size: 18px; font-weight: 900; color: var(--accent2); }
  .topbar-sub { font-size: 12px; color: var(--text2); }
  .topbar-right { display: flex; align-items: center; gap: 10px; }

  .page { padding: 16px; max-width: 480px; margin: 0 auto; }
  .page-wide { padding: 16px; }

  .card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 16px; margin-bottom: 14px; }
  .card-title { font-size: 14px; font-weight: 700; color: var(--text2); margin-bottom: 12px; }

  .btn { display: inline-flex; align-items: center; justify-content: center; gap: 6px; padding: 12px 20px; border-radius: 10px; border: none; font-family: 'Cairo', sans-serif; font-size: 15px; font-weight: 700; cursor: pointer; transition: all 0.15s; width: 100%; text-align: center; }
  .btn-primary { background: var(--accent); color: #000; }
  .btn-primary:hover { background: var(--accent2); }
  .btn-primary:disabled { opacity: 0.4; cursor: not-allowed; }
  .btn-green { background: var(--green); color: #fff; }
  .btn-green:hover { background: #4caf82; }
  .btn-red { background: var(--red); color: #fff; }
  .btn-outline { background: none; border: 1px solid var(--border); color: var(--text2); }
  .btn-outline:hover { border-color: var(--accent); color: var(--accent); }
  .btn-sm { padding: 7px 14px; font-size: 13px; width: auto; }

  .input { background: var(--surface2); border: 1px solid var(--border); color: var(--text); padding: 12px 14px; border-radius: 10px; font-size: 15px; font-family: 'Cairo', sans-serif; outline: none; width: 100%; text-align: right; }
  .input:focus { border-color: var(--accent); }
  .select { background: var(--surface2); border: 1px solid var(--border); color: var(--text); padding: 12px 14px; border-radius: 10px; font-size: 15px; font-family: 'Cairo', sans-serif; outline: none; width: 100%; text-align: right; }
  .label { font-size: 12px; color: var(--text2); font-weight: 700; margin-bottom: 6px; display: block; }

  .form-group { margin-bottom: 12px; }
  .form-row { display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }

  .badge { display: inline-flex; align-items: center; justify-content: center; background: var(--accent); color: #000; border-radius: 20px; padding: 2px 10px; font-size: 12px; font-weight: 700; min-width: 24px; }
  .badge-green { background: var(--green); color: #fff; }
  .badge-red { background: var(--red); color: #fff; }

  .nav-tabs { display: flex; background: var(--surface); border-bottom: 1px solid var(--border); overflow-x: auto; gap: 0; }
  .nav-tab { flex: 1; min-width: 80px; padding: 12px 8px; text-align: center; font-size: 13px; font-weight: 700; color: var(--text2); border: none; background: none; cursor: pointer; font-family: 'Cairo', sans-serif; border-bottom: 2px solid transparent; }
  .nav-tab.active { color: var(--accent2); border-bottom-color: var(--accent2); }

  .list-item { display: flex; align-items: center; justify-content: space-between; padding: 14px 0; border-bottom: 1px solid var(--border); gap: 12px; }
  .list-item:last-child { border-bottom: none; }

  .stat-row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-bottom: 14px; }
  .stat { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); padding: 14px; text-align: center; }
  .stat-val { font-size: 22px; font-weight: 900; color: var(--accent2); }
  .stat-label { font-size: 11px; color: var(--text2); margin-top: 4px; }

  .alert { padding: 12px 16px; border-radius: 10px; font-size: 13px; margin-bottom: 14px; }
  .alert-warn { background: #c8860a22; border: 1px solid var(--accent); color: var(--accent2); }
  .alert-success { background: #3d997022; border: 1px solid var(--green); color: var(--green); }
  .alert-err { background: #c0392b22; border: 1px solid var(--red); color: var(--red); }

  .cat-title { font-size: 13px; font-weight: 700; color: var(--text2); padding: 10px 0 6px; border-bottom: 1px solid var(--border); margin-bottom: 8px; }

  .pin-wrap { display: flex; flex-direction: column; align-items: center; }
  .pin-display { background: var(--surface2); border: 1px solid var(--border); border-radius: 10px; padding: 14px; text-align: center; font-size: 28px; letter-spacing: 12px; color: var(--accent2); min-width: 200px; margin-bottom: 14px; height: 60px; }
  .pin-grid { display: grid; grid-template-columns: repeat(3, 72px); gap: 10px; }
  .pin-key { background: var(--surface2); border: 1px solid var(--border); color: var(--text); font-size: 20px; padding: 16px; border-radius: 10px; cursor: pointer; transition: all 0.1s; font-family: 'Cairo', sans-serif; font-weight: 700; }
  .pin-key:hover, .pin-key:active { background: var(--surface); border-color: var(--accent); }
  .pin-key.confirm { background: var(--accent); color: #000; }
  .pin-key.del { color: var(--text2); }

  .menu-item-card { background: var(--surface2); border: 1px solid var(--border); border-radius: 10px; padding: 14px; display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; }
  .menu-item-name { font-weight: 700; font-size: 15px; }
  .menu-item-price { font-size: 14px; color: var(--accent2); font-weight: 700; margin-top: 2px; }
  .menu-item-cat { font-size: 11px; color: var(--text2); margin-top: 2px; }

  .order-card { background: var(--surface); border: 1px solid var(--border); border-radius: var(--radius); overflow: hidden; margin-bottom: 14px; }
  .order-card-head { padding: 12px 16px; border-bottom: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; }
  .order-card-body { padding: 12px 16px; }
  .order-card-foot { padding: 12px 16px; border-top: 1px solid var(--border); display: flex; justify-content: space-between; align-items: center; }

  .day-banner { background: var(--green); color: #fff; padding: 10px 16px; text-align: center; font-size: 13px; font-weight: 700; }
  .day-banner-warn { background: var(--red); }

  @media (min-width: 600px) {
    .page { padding: 24px; }
    .form-row-3 { grid-template-columns: 1fr 1fr 1fr; }
  }
</style>
</head>
<body>
{% block body %}{% endblock %}
<script>
function setPIN(val) {
  const d = document.getElementById('pinDisplay');
  const h = document.getElementById('pinHidden');
  if (!d || !h) return;
  let p = h.value;
  if (val === 'DEL') { p = p.slice(0,-1); }
  else if (p.length < 4) { p += val; }
  h.value = p;
  d.textContent = '●'.repeat(p.length).padEnd(4, '○');
  if (p.length === 4) {
    document.getElementById('userIdField').value = document.getElementById('userSelect').value;
    setTimeout(() => document.getElementById('pinForm').submit(), 200);
  }
}
function addToCart(name, price) {
  let cart = JSON.parse(localStorage.getItem('cart') || '[]');
  const ex = cart.find(i => i.name === name);
  if (ex) { ex.qty++; }
  else { cart.push({name, price, qty: 1}); }
  localStorage.setItem('cart', JSON.stringify(cart));
  renderCart();
}
function removeFromCart(name) {
  let cart = JSON.parse(localStorage.getItem('cart') || '[]');
  cart = cart.filter(i => i.name !== name);
  localStorage.setItem('cart', JSON.stringify(cart));
  renderCart();
}
function renderCart() {
  const cart = JSON.parse(localStorage.getItem('cart') || '[]');
  const el = document.getElementById('cartItems');
  const totalEl = document.getElementById('cartTotal');
  const countEl = document.getElementById('cartCount');
  const emptyEl = document.getElementById('cartEmpty');
  const submitEl = document.getElementById('submitOrder');
  if (!el) return;
  const total = cart.reduce((s, i) => s + i.price * i.qty, 0);
  if (countEl) countEl.textContent = cart.reduce((s,i)=>s+i.qty,0) || '';
  if (totalEl) totalEl.textContent = total.toFixed(2) + ' ر.س';
  if (emptyEl) emptyEl.style.display = cart.length ? 'none' : 'block';
  if (submitEl) submitEl.disabled = cart.length === 0;
  el.innerHTML = cart.map(i => `
    <div class="list-item">
      <button onclick="removeFromCart('${i.name.replace(/'/g,"\\'")}'); return false;" style="background:none;border:none;color:var(--red);font-size:18px;cursor:pointer;">×</button>
      <div style="flex:1"><div style="font-weight:700">${i.name}</div><div style="font-size:12px;color:var(--text2)">${i.price.toFixed(2)} ر.س × ${i.qty}</div></div>
      <div style="font-weight:700;color:var(--accent2)">${(i.price*i.qty).toFixed(2)} ر.س</div>
    </div>`).join('');
}
function submitOrder() {
  const cart = JSON.parse(localStorage.getItem('cart') || '[]');
  if (!cart.length) return;
  const pay = document.getElementById('payMethod');
  const note = document.getElementById('orderNote');
  fetch('/pos/submit', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({
      items: cart,
      payment: pay ? pay.value : 'نقدي',
      note: note ? note.value : '',
      source: 'staff'
    })
  }).then(r => r.json()).then(d => {
    if (d.ok) {
      localStorage.removeItem('cart');
      renderCart();
      const msg = document.getElementById('orderMsg');
      if (msg) { msg.style.display='block'; setTimeout(()=>msg.style.display='none', 3000); }
    }
  });
}
function submitCustomerOrder() {
  const cart = JSON.parse(localStorage.getItem('customerCart') || '[]');
  if (!cart.length) return;
  const note = document.getElementById('customerNote');
  const btn = document.getElementById('customerSubmitBtn');
  if(btn) btn.disabled = true;
  fetch('/customer/submit', {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({
      items: cart,
      note: note ? note.value : '',
    })
  }).then(r => r.json()).then(d => {
    if (d.ok) {
      localStorage.removeItem('customerCart');
      document.getElementById('customerCartSection').style.display = 'none';
      document.getElementById('customerSuccessMsg').style.display = 'block';
    } else {
      alert(d.error || 'حدث خطأ');
      if(btn) btn.disabled = false;
    }
  });
}
function addToCustomerCart(name, price) {
  let cart = JSON.parse(localStorage.getItem('customerCart') || '[]');
  const ex = cart.find(i => i.name === name);
  if (ex) { ex.qty++; }
  else { cart.push({name, price, qty: 1}); }
  localStorage.setItem('customerCart', JSON.stringify(cart));
  renderCustomerCart();
}
function removeFromCustomerCart(name) {
  let cart = JSON.parse(localStorage.getItem('customerCart') || '[]');
  cart = cart.filter(i => i.name !== name);
  localStorage.setItem('customerCart', JSON.stringify(cart));
  renderCustomerCart();
}
function renderCustomerCart() {
  const cart = JSON.parse(localStorage.getItem('customerCart') || '[]');
  const el = document.getElementById('customerCartItems');
  const totalEl = document.getElementById('customerCartTotal');
  const countEl = document.getElementById('customerCartCount');
  const emptyEl = document.getElementById('customerCartEmpty');
  const submitEl = document.getElementById('customerSubmitBtn');
  const section = document.getElementById('customerCartSection');
  if (!el) return;
  const total = cart.reduce((s, i) => s + i.price * i.qty, 0);
  if (countEl) countEl.textContent = cart.reduce((s,i)=>s+i.qty,0) || '';
  if (totalEl) totalEl.textContent = total.toFixed(2) + ' ر.س';
  if (emptyEl) emptyEl.style.display = cart.length ? 'none' : 'block';
  if (submitEl) submitEl.disabled = cart.length === 0;
  if (section) section.style.display = cart.length ? 'block' : 'none';
  el.innerHTML = cart.map(i => `
    <div class="list-item">
      <button onclick="removeFromCustomerCart('${i.name.replace(/'/g,"\\'")}'); return false;" style="background:none;border:none;color:var(--red);font-size:18px;cursor:pointer;">×</button>
      <div style="flex:1"><div style="font-weight:700">${i.name}</div><div style="font-size:12px;color:var(--text2)">${i.price.toFixed(2)} ر.س × ${i.qty}</div></div>
      <div style="font-weight:700;color:var(--accent2)">${(i.price*i.qty).toFixed(2)} ر.س</div>
    </div>`).join('');
}
window.addEventListener('DOMContentLoaded', () => { renderCart(); renderCustomerCart(); });
</script>
</body>
</html>
"""

CATEGORIES = {
    "hot_coffee": "☕ قهوة ساخنة",
    "cold_coffee": "🧊 قهوة باردة",
    "hot_drinks": "🫖 مشروبات ساخنة",
    "cold_drinks": "🍹 مشروبات باردة",
    "snacks": "🍽️ وجبات خفيفة",
}

# ─── HELPERS ─────────────────────────────────────────────────────
def render(template, **kwargs):
    full = BASE_HTML.replace("{% block body %}{% endblock %}", template)
    kwargs.setdefault("categories", CATEGORIES)
    return render_template_string(full, **kwargs)

def login_required(fn):
    from functools import wraps
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if "user_id" not in session:
            return redirect("/")
        return fn(*args, **kwargs)
    return wrapper

def admin_required(fn):
    from functools import wraps
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if session.get("user_role") != "admin":
            return redirect("/pos")
        return fn(*args, **kwargs)
    return wrapper

# ─── LOGIN ────────────────────────────────────────────────────────
LOGIN_HTML = """
<div style="min-height:100vh;display:flex;flex-direction:column;align-items:center;justify-content:center;padding:24px;">
  <div style="width:100%;max-width:340px;">
    <div style="text-align:center;margin-bottom:28px;">
      <div style="font-size:40px;margin-bottom:8px;">☕</div>
      <div style="font-size:28px;font-weight:900;color:var(--accent2);">Nashmi Café</div>
      <div style="font-size:13px;color:var(--text2);margin-top:4px;">نظام إدارة المقهى</div>
    </div>

    {% if error %}<div class="alert alert-err">{{ error }}</div>{% endif %}

    <div class="card">
      <div class="form-group">
        <label class="label">اختر الحساب</label>
        <select class="select" id="userSelect" onchange="document.getElementById('pinHidden').value='';document.getElementById('pinDisplay').textContent='○○○○';">
          {% for u in users %}<option value="{{ u['id'] }}">{{ u['name'] }} ({{ 'مدير' if u['role']=='admin' else 'موظف' }})</option>{% endfor %}
        </select>
      </div>

      <div class="form-group">
        <label class="label">أدخل الرمز السري</label>
        <form id="pinForm" method="POST" action="/login">
          <input type="hidden" name="user_id" id="userIdField">
          <input type="hidden" name="pin" id="pinHidden" value="">
          <div class="pin-display" id="pinDisplay">○○○○</div>
          <div class="pin-grid" style="margin:0 auto;">
            {% for k in ['1','2','3','4','5','6','7','8','9','DEL','0','✓'] %}
            <button type="button" class="pin-key {% if k=='✓' %}confirm{% elif k=='DEL' %}del{% endif %}" onclick="setPIN('{{ k }}')">{{ k }}</button>
            {% endfor %}
          </div>
        </form>
      </div>
    </div>
    <div style="text-align:center;font-size:11px;color:var(--muted);margin-top:10px;">مدير: 1234 · موظف: 0000 / 1111</div>
  </div>
</div>
<script>
document.getElementById('pinForm').addEventListener('submit', function() {
  document.getElementById('userIdField').value = document.getElementById('userSelect').value;
});
</script>
"""

@app.route("/")
def index():
    if "user_id" in session:
        return redirect("/pos")
    conn = get_db()
    users = conn.execute("SELECT * FROM users").fetchall()
    conn.close()
    error = request.args.get("error", "")
    return render(LOGIN_HTML, users=users, error=error)

@app.route("/login", methods=["POST"])
def login():
    uid = request.form.get("user_id")
    pin = request.form.get("pin")
    conn = get_db()
    user = conn.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    conn.close()
    if user and user["pin"] == pin:
        session["user_id"] = user["id"]
        session["user_name"] = user["name"]
        session["user_role"] = user["role"]
        return redirect("/pos")
    return redirect("/?error=رمز خاطئ، حاول مجدداً")

@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")

# ─── POS ─────────────────────────────────────────────────────────
POS_HTML = """
{% if not day %}
<div class="day-banner day-banner-warn">⚠️ اليوم لم يبدأ بعد. اطلب من المدير بدء اليوم.</div>
{% endif %}

<div class="topbar">
  <div>
    <div class="topbar-title">☕ Nashmi Café</div>
    <div class="topbar-sub">{{ user_name }} · {{ 'مدير' if user_role=='admin' else 'موظف' }}</div>
  </div>
  <div class="topbar-right">
    {% if user_role == 'admin' %}<a href="/admin" class="btn btn-outline btn-sm">⚙️ إدارة</a>{% endif %}
    <a href="/logout" class="btn btn-outline btn-sm">خروج</a>
  </div>
</div>

<div class="nav-tabs" id="mainTabs">
  <button class="nav-tab active" onclick="switchTab('menu', this)">📋 القائمة</button>
  <button class="nav-tab" onclick="switchTab('cart', this)">🛒 الطلب <span id="cartCount" class="badge" style="margin-right:4px;font-size:10px;"></span></button>
  <button class="nav-tab" onclick="switchTab('queue', this)">⏳ الطابور</button>
</div>

<!-- MENU TAB -->
<div id="tab-menu" class="page-wide" style="padding:16px;max-width:600px;margin:0 auto;">
  {% if not items %}
  <div class="card" style="text-align:center;color:var(--muted);padding:40px;">
    <div style="font-size:36px;margin-bottom:10px;">📭</div>
    <div>القائمة فارغة. أضف أصنافاً من <a href="/admin" style="color:var(--accent2);">الإدارة</a>.</div>
  </div>
  {% endif %}
  {% for cat_key, cat_label in categories.items() %}
    {% set cat_items = items | selectattr('category','equalto',cat_key) | list %}
    {% if cat_items %}
    <div class="cat-title">{{ cat_label }}</div>
    {% for item in cat_items %}
    <div class="menu-item-card">
      <div>
        <div class="menu-item-name">{{ item['name'] }}</div>
        <div class="menu-item-price">{{ "%.2f"|format(item['price']) }} ر.س</div>
      </div>
      <button class="btn btn-primary btn-sm" onclick="addToCart('{{ item['name']|replace("'", "\\'") }}', {{ item['price'] }})">+ إضافة</button>
    </div>
    {% endfor %}
    {% endif %}
  {% endfor %}
</div>

<!-- CART TAB -->
<div id="tab-cart" class="page" style="display:none;">
  <div class="card">
    <div class="card-title">🛒 الطلب الحالي</div>
    <div id="cartEmpty" style="text-align:center;color:var(--muted);padding:24px;font-size:13px;">لم تضف أي صنف بعد</div>
    <div id="cartItems"></div>
    <div class="list-item" style="border-top:1px solid var(--border);padding-top:14px;margin-top:4px;">
      <span style="font-weight:700;font-size:16px;">الإجمالي</span>
      <span id="cartTotal" style="font-weight:900;font-size:18px;color:var(--accent2);">0.00 ر.س</span>
    </div>
  </div>

  <div class="card">
    <div class="form-group">
      <label class="label">طريقة الدفع</label>
      <select class="select" id="payMethod">
        <option>نقدي</option>
        <option>بطاقة</option>
        <option>دفع إلكتروني</option>
      </select>
    </div>
    <div class="form-group">
      <label class="label">ملاحظة (اختياري)</label>
      <input class="input" id="orderNote" placeholder="مثال: بدون سكر...">
    </div>
  </div>

  <div id="orderMsg" class="alert alert-success" style="display:none;">✅ تم تسجيل الطلب!</div>

  <button class="btn btn-primary" id="submitOrder" onclick="submitOrder()" {% if not day %}disabled{% endif %}>
    {% if day %}✅ تأكيد الطلب{% else %}⚠️ اليوم لم يبدأ{% endif %}
  </button>
  <button class="btn btn-outline" style="margin-top:10px;" onclick="localStorage.removeItem('cart');renderCart();">🗑️ مسح الطلب</button>
</div>

<!-- QUEUE TAB -->
<div id="tab-queue" class="page" style="display:none;">
  <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:14px;">
    <div style="font-size:16px;font-weight:700;">طابور الطلبات</div>
    <button class="btn btn-outline btn-sm" onclick="location.reload()">🔄 تحديث</button>
  </div>
  {% if orders %}
    {% for o in orders %}
    <div class="order-card" style="{% if o['status']=='pending' %}border-right:3px solid var(--accent){% else %}opacity:0.6;border-right:3px solid var(--green){% endif %}">
      <div class="order-card-head">
        <div>
          <span style="font-family:monospace;color:var(--accent2);font-weight:700;">#{{ o['id'] }}</span>
          <span style="font-size:11px;color:var(--text2);margin-right:8px;">{{ o['created_at'][-8:-3] }}</span>
          {% if o['source']=='customer' %}<span class="badge" style="font-size:10px;background:var(--blue);color:#fff;">زبون</span>{% endif %}
        </div>
        <span class="badge {% if o['status']=='pending' %}{% else %}badge-green{% endif %}">
          {{ 'قيد التنفيذ' if o['status']=='pending' else 'مكتمل' }}
        </span>
      </div>
      <div class="order-card-body">
        {% for it in o['items'] %}
        <div style="display:flex;justify-content:space-between;font-size:13px;margin-bottom:4px;">
          <span style="color:var(--text2);">{{ "%.2f"|format(it['price']*it['qty']) }} ر.س</span>
          <span>{{ it['qty'] }}× {{ it['item_name'] }}</span>
        </div>
        {% endfor %}
        {% if o['note'] %}<div style="font-size:12px;color:var(--text2);margin-top:6px;">📝 {{ o['note'] }}</div>{% endif %}
      </div>
      <div class="order-card-foot">
        <span style="font-weight:700;color:var(--accent2);">{{ "%.2f"|format(o['total']) }} ر.س · {{ o['payment'] }}</span>
        {% if o['status']=='pending' %}
        <form method="POST" action="/pos/done/{{ o['id'] }}" style="margin:0;">
          <button class="btn btn-green btn-sm" type="submit">✓ تم</button>
        </form>
        {% endif %}
      </div>
    </div>
    {% endfor %}
  {% else %}
  <div class="card" style="text-align:center;color:var(--muted);padding:30px;">لا توجد طلبات اليوم</div>
  {% endif %}
</div>

<script>
function switchTab(name, btn) {
  document.querySelectorAll('[id^="tab-"]').forEach(el => el.style.display = 'none');
  document.querySelectorAll('.nav-tab').forEach(el => el.classList.remove('active'));
  document.getElementById('tab-' + name).style.display = 'block';
  btn.classList.add('active');
  renderCart();
}
</script>
"""

@app.route("/pos")
@login_required
def pos():
    conn = get_db()
    items = conn.execute("SELECT * FROM menu_items WHERE available=1 ORDER BY category, name").fetchall()
    day = current_day()
    orders = []
    if day:
        raw = conn.execute("SELECT * FROM orders WHERE day_id=? ORDER BY id DESC", (day["id"],)).fetchall()
        for o in raw:
            its = conn.execute("SELECT * FROM order_items WHERE order_id=?", (o["id"],)).fetchall()
            orders.append({**dict(o), "items": [dict(i) for i in its]})
    conn.close()
    return render(POS_HTML,
        items=items, day=day, orders=orders,
        user_name=session["user_name"],
        user_role=session["user_role"])

@app.route("/pos/submit", methods=["POST"])
@login_required
def pos_submit():
    data = request.json
    day = current_day()
    if not day:
        return jsonify({"ok": False, "error": "اليوم لم يبدأ بعد"})
    items = data.get("items", [])
    if not items:
        return jsonify({"ok": False, "error": "لا يوجد أصناف"})
    total = sum(i["price"] * i["qty"] for i in items)
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO orders (day_id, total, payment, status, source, employee, note, created_at) VALUES (?,?,?,?,?,?,?,?)",
        (day["id"], total, data.get("payment","نقدي"), "pending", data.get("source","staff"),
         session.get("user_name",""), data.get("note",""), now_str()))
    oid = cur.lastrowid
    for it in items:
        conn.execute("INSERT INTO order_items (order_id, item_name, price, qty, note) VALUES (?,?,?,?,?)",
                     (oid, it["name"], it["price"], it["qty"], it.get("note","")))
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "order_id": oid})

@app.route("/pos/done/<int:oid>", methods=["POST"])
@login_required
def pos_done(oid):
    conn = get_db()
    conn.execute("UPDATE orders SET status='completed' WHERE id=?", (oid,))
    conn.commit()
    conn.close()
    return redirect("/pos")

# ─── CUSTOMER QR PAGE ─────────────────────────────────────────────
CUSTOMER_HTML = """
<div style="background:var(--surface);padding:14px 16px;text-align:center;border-bottom:1px solid var(--border);">
  <div style="font-size:22px;font-weight:900;color:var(--accent2);">☕ Nashmi Café</div>
  <div style="font-size:12px;color:var(--text2);">اختر ما تحب وأرسل طلبك</div>
</div>

<div id="customerSuccessMsg" style="display:none;text-align:center;padding:60px 20px;">
  <div style="font-size:60px;">✅</div>
  <div style="font-size:20px;font-weight:900;color:var(--green);margin:14px 0;">تم استلام طلبك!</div>
  <div style="color:var(--text2);">سيكون جاهزاً بإذن الله قريباً</div>
  <button class="btn btn-outline" style="margin-top:20px;width:auto;padding:10px 24px;" onclick="localStorage.removeItem('customerCart');location.reload();">🔄 طلب جديد</button>
</div>

<div id="customerMenuSection">
{% if not open %}
<div class="page" style="text-align:center;padding:60px 20px;">
  <div style="font-size:50px;">⏸️</div>
  <div style="font-size:16px;font-weight:700;margin:14px 0;">المقهى مغلق الآن</div>
  <div style="color:var(--text2);">الطلبات غير متاحة في الوقت الحالي</div>
</div>
{% else %}
<div style="padding:12px 16px;max-width:480px;margin:0 auto;">
  {% if not items %}
  <div class="card" style="text-align:center;color:var(--muted);padding:40px;">القائمة غير متاحة حالياً</div>
  {% endif %}
  {% for cat_key, cat_label in categories.items() %}
    {% set cat_items = items | selectattr('category','equalto',cat_key) | list %}
    {% if cat_items %}
    <div class="cat-title">{{ cat_label }}</div>
    {% for item in cat_items %}
    <div class="menu-item-card">
      <div>
        <div class="menu-item-name">{{ item['name'] }}</div>
        <div class="menu-item-price">{{ "%.2f"|format(item['price']) }} ر.س</div>
      </div>
      <button class="btn btn-primary btn-sm" onclick="addToCustomerCart('{{ item['name']|replace("'", "\\'") }}', {{ item['price'] }})">+ إضافة</button>
    </div>
    {% endfor %}
    {% endif %}
  {% endfor %}
</div>
{% endif %}
</div>

<!-- CART SECTION -->
<div id="customerCartSection" style="display:none;position:fixed;bottom:0;left:0;right:0;background:var(--surface);border-top:1px solid var(--border);padding:14px 16px;max-width:480px;margin:0 auto;">
  <div style="font-weight:700;margin-bottom:8px;">🛒 طلبك <span id="customerCartCount" class="badge"></span></div>
  <div id="customerCartItems"></div>
  <div style="display:flex;justify-content:space-between;align-items:center;margin:10px 0;">
    <span style="font-weight:700;font-size:16px;">الإجمالي</span>
    <span id="customerCartTotal" style="font-weight:900;color:var(--accent2);font-size:18px;">0.00 ر.س</span>
  </div>
  <input class="input" id="customerNote" placeholder="ملاحظة مثلاً: بدون سكر" style="margin-bottom:10px;">
  <button class="btn btn-primary" id="customerSubmitBtn" onclick="submitCustomerOrder()">✅ أرسل الطلب</button>
</div>
<div style="height:200px;"></div>
"""

@app.route("/customer")
def customer():
    day = current_day()
    conn = get_db()
    items = conn.execute("SELECT * FROM menu_items WHERE available=1 ORDER BY category, name").fetchall()
    conn.close()
    return render(CUSTOMER_HTML, items=items, open=bool(day))

@app.route("/customer/submit", methods=["POST"])
def customer_submit():
    data = request.json
    day = current_day()
    if not day:
        return jsonify({"ok": False, "error": "المقهى مغلق"})
    items = data.get("items", [])
    if not items:
        return jsonify({"ok": False, "error": "لا يوجد أصناف"})
    total = sum(i["price"] * i["qty"] for i in items)
    conn = get_db()
    cur = conn.execute(
        "INSERT INTO orders (day_id, total, payment, status, source, employee, note, created_at) VALUES (?,?,?,?,?,?,?,?)",
        (day["id"], total, "نقدي", "pending", "customer", "زبون", data.get("note",""), now_str()))
    oid = cur.lastrowid
    for it in items:
        conn.execute("INSERT INTO order_items (order_id, item_name, price, qty, note) VALUES (?,?,?,?,?)",
                     (oid, it["name"], it["price"], it["qty"], ""))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

# ─── ADMIN ────────────────────────────────────────────────────────
ADMIN_HTML = """
<div class="topbar">
  <div>
    <div class="topbar-title">⚙️ الإدارة</div>
    <div class="topbar-sub">{{ user_name }} · مدير</div>
  </div>
  <div class="topbar-right">
    <a href="/pos" class="btn btn-outline btn-sm">🛒 POS</a>
    <a href="/logout" class="btn btn-outline btn-sm">خروج</a>
  </div>
</div>

<div class="nav-tabs">
  <button class="nav-tab active" onclick="switchAdminTab('day', this)">📅 اليوم</button>
  <button class="nav-tab" onclick="switchAdminTab('menu', this)">📋 القائمة</button>
  <button class="nav-tab" onclick="switchAdminTab('expenses', this)">💸 مصاريف</button>
  <button class="nav-tab" onclick="switchAdminTab('qr', this)">📱 QR</button>
  <button class="nav-tab" onclick="switchAdminTab('report', this)">📊 تقرير</button>
</div>

<!-- DAY TAB -->
<div id="atab-day" class="page">
  {% if day %}
  <div class="alert alert-success">✅ اليوم مفتوح منذ {{ day['started_at'][11:16] }}</div>
  <div class="stat-row">
    <div class="stat"><div class="stat-val">{{ orders|length }}</div><div class="stat-label">الطلبات</div></div>
    <div class="stat"><div class="stat-val">{{ "%.0f"|format(total_sales) }} ر.س</div><div class="stat-label">المبيعات</div></div>
  </div>
  <form method="POST" action="/admin/day/close">
    <button class="btn btn-red" type="submit" onclick="return confirm('هل تريد إغلاق اليوم؟')">🔒 إغلاق اليوم</button>
  </form>
  {% else %}
  <div class="alert alert-warn">⚠️ اليوم لم يبدأ بعد. اضغط لبدء اليوم.</div>
  <form method="POST" action="/admin/day/start">
    <button class="btn btn-primary" type="submit" style="font-size:18px;padding:16px;">🌅 بدء اليوم</button>
  </form>
  {% endif %}

  {% if prev_days %}
  <div class="card" style="margin-top:20px;">
    <div class="card-title">أيام سابقة</div>
    {% for d in prev_days %}
    <div class="list-item">
      <span style="font-size:12px;color:var(--text2);">{{ d['started_at'][:10] }}</span>
      <span style="font-weight:700;color:var(--accent2);">{{ "%.2f"|format(d['sales'] or 0) }} ر.س</span>
    </div>
    {% endfor %}
  </div>
  {% endif %}
</div>

<!-- MENU TAB -->
<div id="atab-menu" class="page" style="display:none;">
  <div class="card">
    <div class="card-title">➕ إضافة صنف جديد</div>
    <form method="POST" action="/admin/menu/add">
      <div class="form-group">
        <label class="label">اسم الصنف</label>
        <input class="input" name="name" placeholder="مثال: قهوة تركية" required>
      </div>
      <div class="form-row">
        <div class="form-group">
          <label class="label">السعر (ر.س)</label>
          <input class="input" name="price" type="number" step="0.5" min="0" placeholder="0.00" required>
        </div>
        <div class="form-group">
          <label class="label">الفئة</label>
          <select class="select" name="category">
            {% for k,v in categories.items() %}<option value="{{ k }}">{{ v }}</option>{% endfor %}
          </select>
        </div>
      </div>
      <button class="btn btn-primary" type="submit">+ إضافة</button>
    </form>
  </div>

  {% if msg %}<div class="alert alert-success">{{ msg }}</div>{% endif %}

  <div class="card">
    <div class="card-title">الأصناف الحالية ({{ items|length }})</div>
    {% if not items %}
    <div style="text-align:center;color:var(--muted);padding:20px;">القائمة فارغة</div>
    {% endif %}
    {% for cat_key, cat_label in categories.items() %}
      {% set cat_items = items | selectattr('category','equalto',cat_key) | list %}
      {% if cat_items %}
      <div class="cat-title">{{ cat_label }}</div>
      {% for item in cat_items %}
      <div class="list-item">
        <div>
          <div style="font-weight:700;">{{ item['name'] }}</div>
          <div style="font-size:13px;color:var(--accent2);">{{ "%.2f"|format(item['price']) }} ر.س</div>
        </div>
        <form method="POST" action="/admin/menu/delete/{{ item['id'] }}" style="margin:0;">
          <button class="btn btn-red btn-sm" type="submit" onclick="return confirm('حذف {{ item['name'] }}؟')">🗑️</button>
        </form>
      </div>
      {% endfor %}
      {% endif %}
    {% endfor %}
  </div>
</div>

<!-- EXPENSES TAB -->
<div id="atab-expenses" class="page" style="display:none;">
  <div class="card">
    <div class="card-title">➕ تسجيل مصروف</div>
    <form method="POST" action="/admin/expenses/add">
      <div class="form-row">
        <div class="form-group">
          <label class="label">المبلغ (ر.س)</label>
          <input class="input" name="amount" type="number" step="0.5" min="0" placeholder="0.00" required>
        </div>
        <div class="form-group">
          <label class="label">السبب</label>
          <input class="input" name="reason" placeholder="مثال: حبوب قهوة" required>
        </div>
      </div>
      <button class="btn btn-primary" type="submit">+ تسجيل</button>
    </form>
  </div>

  <div class="card">
    <div class="card-title">المصاريف ({{ expenses|length }})</div>
    {% for ex in expenses %}
    <div class="list-item">
      <div>
        <div style="font-weight:700;">{{ ex['reason'] }}</div>
        <div style="font-size:11px;color:var(--text2);">{{ ex['employee'] }} · {{ ex['created_at'][11:16] }}</div>
      </div>
      <div style="color:var(--red);font-weight:700;">−{{ "%.2f"|format(ex['amount']) }} ر.س</div>
    </div>
    {% endfor %}
    {% if not expenses %}<div style="text-align:center;color:var(--muted);padding:16px;">لا توجد مصاريف</div>{% endif %}
  </div>
</div>

<!-- QR TAB -->
<div id="atab-qr" class="page" style="display:none;text-align:center;">
  <div class="card" style="text-align:center;">
    <div class="card-title">📱 QR Code للزبائن</div>
    <p style="color:var(--text2);font-size:13px;margin-bottom:16px;">اطبع هذا وضعه على الطاولات. الزبون يمسحه ويطلب مباشرة.</p>
    <img src="/admin/qr/image" alt="QR Code" style="width:220px;height:220px;border-radius:12px;">
    <div style="margin-top:14px;font-size:12px;color:var(--muted);">{{ customer_url }}</div>
    <a href="{{ customer_url }}" target="_blank" class="btn btn-outline btn-sm" style="margin-top:12px;width:auto;display:inline-flex;">🔗 افتح صفحة الزبون</a>
  </div>
</div>

<!-- REPORT TAB -->
<div id="atab-report" class="page" style="display:none;">
  <div class="stat-row">
    <div class="stat"><div class="stat-val stat-accent" style="color:var(--accent2);">{{ "%.2f"|format(total_sales) }}</div><div class="stat-label">المبيعات (ر.س)</div></div>
    <div class="stat"><div class="stat-val" style="color:var(--red);">{{ "%.2f"|format(total_expenses) }}</div><div class="stat-label">المصاريف (ر.س)</div></div>
  </div>
  <div class="stat-row">
    <div class="stat"><div class="stat-val" style="color:{% if net >= 0 %}var(--green){% else %}var(--red){% endif %};">{{ "%.2f"|format(net) }}</div><div class="stat-label">صافي الربح (ر.س)</div></div>
    <div class="stat"><div class="stat-val">{{ orders|length }}</div><div class="stat-label">إجمالي الطلبات</div></div>
  </div>
  <div class="card">
    <div class="card-title">الطلبات المكتملة</div>
    {% for o in orders %}
    <div class="list-item">
      <div>
        <div style="font-weight:700;font-family:monospace;color:var(--accent2);">#{{ o['id'] }}</div>
        <div style="font-size:11px;color:var(--text2);">{{ o['payment'] }} · {{ o['employee'] }} · {{ o['created_at'][11:16] }}</div>
      </div>
      <div style="font-weight:700;color:var(--accent2);">{{ "%.2f"|format(o['total']) }} ر.س</div>
    </div>
    {% endfor %}
    {% if not orders %}<div style="text-align:center;color:var(--muted);padding:16px;">لا توجد طلبات</div>{% endif %}
  </div>
</div>

<script>
function switchAdminTab(name, btn) {
  document.querySelectorAll('[id^="atab-"]').forEach(el => el.style.display = 'none');
  document.querySelectorAll('.nav-tab').forEach(el => el.classList.remove('active'));
  document.getElementById('atab-' + name).style.display = 'block';
  btn.classList.add('active');
}
</script>
"""

@app.route("/admin")
@login_required
@admin_required
def admin():
    conn = get_db()
    day = current_day()
    items = conn.execute("SELECT * FROM menu_items ORDER BY category, name").fetchall()
    expenses = []
    orders = []
    total_sales = 0
    total_expenses = 0
    if day:
        raw = conn.execute("SELECT * FROM orders WHERE day_id=? ORDER BY id DESC", (day["id"],)).fetchall()
        for o in raw:
            its = conn.execute("SELECT * FROM order_items WHERE order_id=?", (o["id"],)).fetchall()
            orders.append({**dict(o), "items": [dict(i) for i in its]})
        total_sales = sum(o["total"] for o in orders)
        expenses_raw = conn.execute("SELECT * FROM expenses WHERE day_id=? ORDER BY id DESC", (day["id"],)).fetchall()
        expenses = [dict(e) for e in expenses_raw]
        total_expenses = sum(e["amount"] for e in expenses)

    prev_raw = conn.execute("""
        SELECT d.id, d.started_at, SUM(o.total) as sales
        FROM days d LEFT JOIN orders o ON o.day_id=d.id
        WHERE d.status='closed' GROUP BY d.id ORDER BY d.id DESC LIMIT 7
    """).fetchall()
    prev_days = [dict(r) for r in prev_raw]

    conn.close()

    host = request.host_url.rstrip("/")
    customer_url = f"{host}/customer"
    msg = request.args.get("msg", "")
    return render(ADMIN_HTML,
        day=day, items=items, orders=orders, expenses=expenses,
        total_sales=total_sales, total_expenses=total_expenses,
        net=total_sales - total_expenses,
        prev_days=prev_days, customer_url=customer_url,
        user_name=session["user_name"], msg=msg)

@app.route("/admin/day/start", methods=["POST"])
@login_required
@admin_required
def day_start():
    conn = get_db()
    conn.execute("INSERT INTO days (started_at, status) VALUES (?, 'open')", (now_str(),))
    conn.commit()
    conn.close()
    return redirect("/admin")

@app.route("/admin/day/close", methods=["POST"])
@login_required
@admin_required
def day_close():
    day = current_day()
    if day:
        conn = get_db()
        conn.execute("UPDATE days SET status='closed', closed_at=? WHERE id=?", (now_str(), day["id"]))
        conn.commit()
        conn.close()
    return redirect("/admin")

@app.route("/admin/menu/add", methods=["POST"])
@login_required
@admin_required
def menu_add():
    name = request.form.get("name", "").strip()
    price = float(request.form.get("price", 0))
    category = request.form.get("category", "hot_coffee")
    if name and price > 0:
        conn = get_db()
        conn.execute("INSERT INTO menu_items (name, price, category) VALUES (?,?,?)", (name, price, category))
        conn.commit()
        conn.close()
    return redirect("/admin?msg=تم إضافة الصنف#atab-menu")

@app.route("/admin/menu/delete/<int:item_id>", methods=["POST"])
@login_required
@admin_required
def menu_delete(item_id):
    conn = get_db()
    conn.execute("DELETE FROM menu_items WHERE id=?", (item_id,))
    conn.commit()
    conn.close()
    return redirect("/admin#atab-menu")

@app.route("/admin/expenses/add", methods=["POST"])
@login_required
@admin_required
def expense_add():
    day = current_day()
    if not day:
        return redirect("/admin")
    amount = float(request.form.get("amount", 0))
    reason = request.form.get("reason", "").strip()
    if amount > 0 and reason:
        conn = get_db()
        conn.execute("INSERT INTO expenses (day_id, amount, reason, employee, created_at) VALUES (?,?,?,?,?)",
                     (day["id"], amount, reason, session["user_name"], now_str()))
        conn.commit()
        conn.close()
    return redirect("/admin")

@app.route("/admin/qr/image")
@login_required
def qr_image():
    host = request.host_url.rstrip("/")
    url = f"{host}/customer"
    img = qrcode.make(url)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    buf.seek(0)
    resp = make_response(buf.read())
    resp.headers["Content-Type"] = "image/png"
    return resp

# ─── RUN ─────────────────────────────────────────────────────────
if __name__ == "__main__":
    init_db()
    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port, debug=False)


    if __name__ == "__main__":
    init_db()
    app.run(host="0.0.0.0", port=5000)