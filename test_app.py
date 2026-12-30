"""Integration tests use a disposable database only."""

import os
import pytest

os.environ["DATABASE_URL"] = os.getenv("TEST_DATABASE_URL", "sqlite://")
from app import app, db, Product, Order


@pytest.fixture
def client():
    app.config["TESTING"] = True
    with app.app_context():
        db.create_all()
        db.session.add(Product(name="Stand", price=1299, available=4))
        db.session.commit()
        with app.test_client() as c:
            assert c.get("/").status_code == 200
            with c.session_transaction() as session:
                c.token = session["token"]
            yield c
        db.session.remove()
        db.drop_all()


def post(client, path, **fields):
    return client.post(path, data=dict(token=client.token, **fields))


def order(client, units=3, customer="Store"):
    return post(client, "/create", product=1, customer=customer, units=units)


def stock():
    db.session.expire_all()
    return db.session.get(Product, 1).available


def test_ship(client):
    assert order(client).status_code == 302
    assert stock() == 1
    assert db.session.get(Order, 1).total == 3897
    assert post(client, "/orders/1/Shipped").status_code == 409
    assert post(client, "/orders/1/Packed").status_code == 302
    assert post(client, "/orders/1/Shipped").status_code == 302
    assert post(client, "/orders/1/Cancelled").status_code == 409
    assert stock() == 1


def test_cancel_once(client):
    order(client)
    assert post(client, "/orders/1/Cancelled").status_code == 302
    assert post(client, "/orders/1/Cancelled").status_code == 409
    assert stock() == 4
    assert b"$0.00" in client.get("/").data


def test_shortage_and_receive(client):
    order(client, 5)
    assert stock() == 4 and db.session.scalar(db.select(Order)) is None
    post(client, "/receive/1", units=2)
    order(client, 5)
    assert stock() == 1


@pytest.mark.parametrize("units", [0, -1, "wrong", 1001])
def test_quantity(client, units):
    assert order(client, units).status_code == 400
    assert stock() == 4


def test_csrf(client):
    assert client.post("/receive/1", data={"units": 2}).status_code == 400


def test_export(client):
    order(client, customer="=test")
    assert b"'=test" in client.get("/orders.csv").data
    assert b"=test" not in client.get("/orders.csv?status=Packed").data
    for endpoint in ("/Inventory", "/Orders", "/health"):
        assert client.get(endpoint).status_code == 200


def test_demo(client):
    runner = app.test_cli_runner()
    db.session.delete(db.session.get(Product, 1))
    db.session.commit()
    for _ in range(2):
        assert runner.invoke(args=["init"]).exit_code == 0
    assert len(db.session.scalars(db.select(Product)).all()) == 8
    assert client.get("/").status_code == 200
