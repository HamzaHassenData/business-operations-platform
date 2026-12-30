"""Order and inventory tracker for a single warehouse."""

import csv
import io
import os
import random
import secrets
from datetime import datetime, timedelta, timezone

from flask import Flask, abort, flash, redirect, render_template, request, session
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import CheckConstraint, func, select, update
from sqlalchemy.orm import joinedload

app = Flask(__name__)
app.config.update(
    SQLALCHEMY_DATABASE_URI=os.getenv("DATABASE_URL", "sqlite:///ops.db"),
    SECRET_KEY=os.getenv("SECRET_KEY") or secrets.token_hex(32),
    SESSION_COOKIE_SAMESITE="Lax",
    MAX_CONTENT_LENGTH=16384,
)
db = SQLAlchemy(app)
states = ("Pending", "Packed", "Shipped", "Cancelled")


def today():
    return datetime.now(timezone.utc).date()


class Product(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(60), unique=True, nullable=False)
    price = db.Column(db.Integer, nullable=False)  # USD cents
    available = db.Column(db.Integer, nullable=False)
    threshold = db.Column(db.Integer, nullable=False, default=15)
    __table_args__ = (CheckConstraint("available >= 0 AND price > 0"),)


class Order(db.Model):
    __tablename__ = "orders"
    id = db.Column(db.Integer, primary_key=True)
    customer = db.Column(db.String(60), nullable=False)
    product_id = db.Column(db.ForeignKey("product.id"), nullable=False)
    product = db.relationship(Product)
    units = db.Column(db.Integer, nullable=False)
    total = db.Column(db.Integer, nullable=False)
    status = db.Column(db.String(12), nullable=False, default="Pending")
    placed = db.Column(db.Date, default=today, nullable=False, index=True)
    __table_args__ = (
        CheckConstraint("units > 0 AND total > 0"),
        CheckConstraint("status IN ('Pending','Packed','Shipped','Cancelled')"),
    )


@app.cli.command("init")
def init():
    """Create tables and seed a fresh demo once."""
    db.create_all()
    if db.session.scalar(select(Product.id).limit(1)):
        return
    rng = random.Random(27)
    products = []
    for name, price, stock in [
        ("Desk lamp", 6400, 8),
        ("Monitor arm", 8900, 39),
        ("USB-C dock", 12900, 12),
        ("Desk mat", 2900, 78),
        ("Laptop stand", 4900, 6),
        ("Wireless mouse", 3999, 57),
        ("Cable tray", 2400, 42),
        ("Keyboard", 9900, 33),
    ]:
        products.append(Product(name=name, price=price, available=stock))
    db.session.add_all(products)
    companies = [
        "Birch & Co.",
        "Oakline Studio",
        "Fieldwork",
        "Cedar Labs",
        "Orbit Office",
        "Bluebird Design",
        "West Row",
        "Atlas Studio",
    ]
    # Opening inventory is a snapshot after these historical reservations.
    for days in reversed(range(30)):
        for _ in range(rng.randint(3, 12)):
            product = rng.choice(products)
            qty = rng.randint(1, 8)
            status = (
                rng.choice(states[:2])
                if days < 2
                else rng.choices(states[2:], [9, 1])[0]
            )
            db.session.add(
                Order(
                    product=product,
                    customer=rng.choice(companies),
                    placed=today() - timedelta(days=days),
                    status=status,
                    units=qty,
                    total=qty * product.price,
                )
            )
    db.session.commit()


@app.template_filter("usd")
def usd(cents):
    return f"${cents/100:,.2f}"


@app.before_request
def guard():
    if request.method == "POST":
        if not session.get("token") or session["token"] != request.form.get("token"):
            abort(400)
    elif request.endpoint == "page":
        session.setdefault("token", secrets.token_hex(24))


@app.get("/health")
def health():
    db.session.execute(select(Product.id).limit(1))
    return {"status": "ok"}


@app.get("/", defaults={"view": "Overview"})
@app.get("/<view>")
def page(view):
    if view not in ("Overview", "Orders", "Inventory", "orders.csv"):
        abort(404)
    status = request.args.get("status", "")
    if status and status not in states:
        abort(400)
    orders = select(Order).options(joinedload(Order.product)).order_by(Order.id.desc())
    if status:
        orders = orders.where(Order.status == status)
    if view == "orders.csv":
        stream = io.StringIO()
        writer = csv.writer(stream)
        writer.writerow(
            ["order_id", "date_utc", "customer", "product", "units", "usd", "status"]
        )
        for o in db.session.scalars(orders):
            name = o.customer
            if name.lstrip().startswith(("=", "-", "+", "@")):
                name = "'" + name
            writer.writerow(
                [
                    o.id,
                    o.placed,
                    name,
                    o.product.name,
                    o.units,
                    f"{o.total/100:.2f}",
                    o.status,
                ]
            )
        return app.response_class(
            stream.getvalue(),
            mimetype="text/csv",
            headers={"Content-Disposition": "attachment; filename=orders.csv"},
        )
    items = db.session.scalars(select(Product).order_by(Product.available)).all()
    low = [p for p in items if p.available <= p.threshold]
    recent = db.paginate(orders, per_page=5 if view == "Overview" else 15)
    start = today() - timedelta(days=13)
    daily = dict(
        db.session.execute(
            select(Order.placed, func.sum(Order.total))
            .where(Order.placed >= start, Order.status != "Cancelled")
            .group_by(Order.placed)
        ).all()
    )
    dates = [start + timedelta(days=i) for i in range(14)]
    values = [daily.get(day, 0) for day in dates]
    counts = dict(
        db.session.execute(
            select(Order.status, func.count()).group_by(Order.status)
        ).all()
    )
    return render_template(
        "index.html",
        **dict(
            view=view,
            recent=recent,
            items=items,
            low=low,
            states=states,
            status=status,
            dates=dates,
            values=values,
            counts=counts,
            peak=max(values) or 1,
            token=session["token"],
        ),
    )


def quantity():
    qty = request.form.get("units", type=int)
    if not qty or not 1 <= qty <= 1000:
        abort(400)
    return qty


@app.post("/create")
def create():
    name = request.form.get("customer", "").strip()
    if not 1 <= len(name) <= 60 or not name.isprintable():
        abort(400)
    qty = quantity()
    # Reserve stock in one conditional statement, even with simultaneous orders.
    price = db.session.scalar(
        update(Product)
        .where(
            Product.id == request.form.get("product", type=int),
            Product.available >= qty,
        )
        .values(available=Product.available - qty)
        .returning(Product.price)
    )
    if price is None:
        db.session.rollback()
        flash("Insufficient stock. Check inventory and try again.")
    else:
        db.session.add(
            Order(
                customer=name,
                product_id=int(request.form["product"]),
                units=qty,
                total=qty * price,
            )
        )
        db.session.commit()
        flash("Order created and stock reserved.")
    return redirect("/Orders")


@app.post("/orders/<int:key>/<action>")
def change(key, action):
    allowed = {
        "Packed": ["Pending"],
        "Shipped": ["Packed"],
        "Cancelled": ["Pending", "Packed"],
    }
    if action not in allowed:
        abort(400)
    row = db.session.execute(
        update(Order)
        .where(Order.id == key, Order.status.in_(allowed[action]))
        .values(status=action)
        .returning(Order.product_id, Order.units)
    ).first()
    if row is None:
        abort(409)
    if action == "Cancelled":
        db.session.execute(
            update(Product)
            .where(Product.id == row.product_id)
            .values(available=Product.available + row.units)
        )
    db.session.commit()
    flash(f"Order #{key} updated to {action}.")
    return redirect("/Orders")


@app.post("/receive/<int:key>")
def receive(key):
    qty = quantity()
    if not db.session.execute(
        update(Product)
        .where(Product.id == key)
        .values(available=Product.available + qty)
    ).rowcount:
        abort(404)
    db.session.commit()
    flash(f"Received {qty} units.")
    return redirect("/Inventory")
