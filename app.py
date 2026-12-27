import os
import sys
from datetime import datetime, date
from flask import Flask, render_template, request, jsonify
from flask_sqlalchemy import SQLAlchemy

# Handle paths properly for both local/Windows PyInstaller .exe and Render
if getattr(sys, 'frozen', False):
    template_folder = os.path.join(sys._MEIPASS, 'templates')
    base_dir = os.path.dirname(sys.executable)
else:
    template_folder = 'templates'
    base_dir = os.path.abspath(os.path.dirname(__file__))

app = Flask(__name__, template_folder=template_folder)

# Use Neon/PostgreSQL on Render, or fallback to local SQLite on PC
db_url = os.environ.get('DATABASE_URL')
if db_url and db_url.startswith('postgres://'):
    db_url = db_url.replace('postgres://', 'postgresql://', 1)

app.config['SQLALCHEMY_DATABASE_URI'] = db_url or ('sqlite:///' + os.path.join(base_dir, 'salon.db'))
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SQLALCHEMY_ENGINE_OPTIONS'] = {'pool_pre_ping': True}

db = SQLAlchemy(app)

# --- DATABASE MODELS ---
class Service(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    category = db.Column(db.String(50), nullable=False)  # Hair, Skin, Nails, Makeup
    price = db.Column(db.Float, nullable=False)
    duration_mins = db.Column(db.Integer, default=30)

class Client(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20), unique=True, nullable=False)
    visits = db.Column(db.Integer, default=1)
    total_spent = db.Column(db.Float, default=0.0)

class InventoryItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    brand = db.Column(db.String(50), default='General')
    stock = db.Column(db.Integer, default=0)
    min_stock = db.Column(db.Integer, default=5)

class Bill(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    client_name = db.Column(db.String(100), nullable=False)
    client_phone = db.Column(db.String(20), nullable=False)
    stylist = db.Column(db.String(50), nullable=False)
    services_summary = db.Column(db.Text, nullable=False)
    subtotal = db.Column(db.Float, nullable=False)
    gst_amount = db.Column(db.Float, default=0.0)
    total_amount = db.Column(db.Float, nullable=False)
    payment_mode = db.Column(db.String(20), default='UPI')
    created_at = db.Column(db.DateTime, default=datetime.now)

# --- AUTO-SEED STARTER DATA ---
def seed_data():
    if Service.query.count() == 0:
        starter_services = [
            Service(name="Haircut & Styling", category="Hair", price=500, duration_mins=45),
            Service(name="Hair Spa", category="Hair", price=1200, duration_mins=60),
            Service(name="Root Touch-Up", category="Hair", price=1500, duration_mins=60),
            Service(name="Cleanup & Glow Facial", category="Skin", price=1000, duration_mins=45),
            Service(name="Eyebrow Threading", category="Skin", price=80, duration_mins=10),
            Service(name="Manicure & Pedicure", category="Nails", price=900, duration_mins=50),
            Service(name="Party Makeup", category="Makeup", price=2500, duration_mins=90),
        ]
        db.session.add_all(starter_services)

    if InventoryItem.query.count() == 0:
        starter_stock = [
            InventoryItem(name="Smoothening Shampoo 1L", brand="L'Oreal", stock=10, min_stock=3),
            InventoryItem(name="Hair Serum 100ml", brand="Matrix", stock=8, min_stock=3),
            InventoryItem(name="Facial Kit (Gold)", brand="VLCC", stock=4, min_stock=5),
            InventoryItem(name="Hair Color Tube #4", brand="Majirel", stock=12, min_stock=4),
        ]
        db.session.add_all(starter_stock)
    db.session.commit()

# --- FRONTEND ROUTE ---
@app.route('/')
def index():
    return render_template('index.html')

# --- API ENDPOINTS ---
@app.route('/api/services', methods=['GET', 'POST'])
def handle_services():
    if request.method == 'POST':
        data = request.json
        new_svc = Service(
            name=data['name'],
            category=data['category'],
            price=float(data['price']),
            duration_mins=int(data.get('duration_mins', 30))
        )
        db.session.add(new_svc)
        db.session.commit()
        return jsonify({"message": "Service added"}), 201

    services = Service.query.all()
    return jsonify([{
        "id": s.id, "name": s.name, "category": s.category,
        "price": s.price, "duration_mins": s.duration_mins
    } for s in services])

@app.route('/api/bills', methods=['GET', 'POST'])
def handle_bills():
    if request.method == 'POST':
        data = request.json
        subtotal = float(data['subtotal'])
        apply_gst = data.get('apply_gst', False)
        gst = round(subtotal * 0.18, 2) if apply_gst else 0.0
        total = round(subtotal + gst, 2)

        # Update or create client record
        phone = data['client_phone'].strip()
        client = Client.query.filter_by(phone=phone).first()
        if client:
            client.visits += 1
            client.total_spent += total
        else:
            client = Client(name=data['client_name'], phone=phone, visits=1, total_spent=total)
            db.session.add(client)

        bill = Bill(
            client_name=data['client_name'],
            client_phone=phone,
            stylist=data['stylist'],
            services_summary=data['services_summary'],
            subtotal=subtotal,
            gst_amount=gst,
            total_amount=total,
            payment_mode=data.get('payment_mode', 'UPI')
        )
        db.session.add(bill)
        db.session.commit()
        return jsonify({"message": "Bill saved", "bill_id": bill.id, "total": total}), 201

    bills = Bill.query.order_by(Bill.created_at.desc()).limit(30).all()
    return jsonify([{
        "id": b.id, "client_name": b.client_name, "client_phone": b.client_phone,
        "stylist": b.stylist, "services_summary": b.services_summary,
        "total_amount": b.total_amount, "payment_mode": b.payment_mode,
        "date": b.created_at.strftime("%d-%m-%Y %I:%M %p")
    } for b in bills])

@app.route('/api/inventory', methods=['GET', 'POST'])
def handle_inventory():
    if request.method == 'POST':
        data = request.json
        item = InventoryItem(
            name=data['name'], brand=data.get('brand', 'General'),
            stock=int(data['stock']), min_stock=int(data.get('min_stock', 5))
        )
        db.session.add(item)
        db.session.commit()
        return jsonify({"message": "Product added"}), 201

    items = InventoryItem.query.all()
    return jsonify([{
        "id": i.id, "name": i.name, "brand": i.brand,
        "stock": i.stock, "min_stock": i.min_stock,
        "low_stock": i.stock <= i.min_stock
    } for i in items])

@app.route('/api/inventory/<int:item_id>', methods=['PUT'])
def update_stock(item_id):
    item = InventoryItem.query.get_or_404(item_id)
    change = int(request.json.get('change', 0))
    item.stock = max(0, item.stock + change)
    db.session.commit()
    return jsonify({"id": item.id, "stock": item.stock})

@app.route('/api/clients', methods=['GET'])
def get_clients():
    clients = Client.query.order_by(Client.total_spent.desc()).all()
    return jsonify([{
        "id": c.id, "name": c.name, "phone": c.phone,
        "visits": c.visits, "total_spent": c.total_spent
    } for c in clients])

@app.route('/api/summary', methods=['GET'])
def get_summary():
    today_start = datetime.combine(date.today(), datetime.min.time())
    today_bills = Bill.query.filter(Bill.created_at >= today_start).all()
    today_revenue = sum(b.total_amount for b in today_bills)
    low_stock_count = InventoryItem.query.filter(InventoryItem.stock <= InventoryItem.min_stock).count()
    return jsonify({
        "today_revenue": round(today_revenue, 2),
        "today_bills": len(today_bills),
        "total_clients": Client.query.count(),
        "low_stock_count": low_stock_count
    })

# Initialize database tables and starter services on startup (for Render & local)
with app.app_context():
    db.create_all()
    seed_data()

if __name__ == '__main__':
    print("Salon POS running at http://127.0.0.1:5000")
    app.run(host='0.0.0.0', port=5000, debug=False)
