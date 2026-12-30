# Stockroom | Business Operations Platform

A small office-supply distributor needs to know what customers ordered, which shipments are waiting, and what to reorder. Stockroom brings those decisions into one Flask app. Built by **Hamza Hassen** using Python, SQLAlchemy, PostgreSQL and Docker Compose.

![Dashboard showing order value, fulfillment queues, the reorder list and recent orders](docs/dashboard.png)

## Try it with Docker

With Python 3 and Docker Compose installed, run these commands in this directory.

```sh
python setup_demo.py
docker compose up --build
```

Open [localhost:8000](http://localhost:8000). The setup script creates a local .env once. Keep it private. PostgreSQL persists in a Docker volume. Stop with `docker compose down`. This single-operator demo binds to localhost and has no user accounts. Use fictional data only.

## Walk through a sale

1. Open **Inventory** and note the six laptop stands in the sample inventory.
2. Create an order for two stands. Available stock drops to four. The order starts in Pending.
3. Pack the order and then ship it, or cancel it before shipment. A cancellation restores the two stands exactly once.
4. Receive more units on the inventory page. When available stock exceeds 15, the product leaves the reorder list.
5. Filter **Orders** by status and export the matching rows to CSV for analysis.

## What the dashboard measures

The 14-day total sums non-cancelled order value by UTC order date. It includes the current day and zero-fills dates without sales. An order can still be pending or packed, so this measure differs from cash collected. Pending and packed counts cover the entire queue. A product enters the reorder list when available units are at or below its threshold.

The sample contains 224 fictional orders over 30 days. Ten are open, representing $2,228.81. In the initial snapshot three products are low. These are demo figures, not customer outcomes. Run [the SQL checks](docs/metrics.sql) to independently calculate the metrics in PostgreSQL.

## Design

Each order references one catalog item. Prices and order totals use integer cents. The available-stock count already excludes reserved units. The app reserves inventory using a conditional UPDATE and inserts the order in the same transaction. A second request can only reserve remaining stock. A state transition checks the previous status in SQL. Cancellation credits inventory only when that update succeeds.

The catalog is fixed. Historical demo stock is an opening snapshot. The app does not handle multi-item baskets, payments or returns. A shared deployment would need authentication, roles, an audit trail and a migration plan.

## Run without Docker

Use Python 3.12 in a virtual environment. SQLite 3.35 or newer supports the RETURNING statements.

```sh
python -m pip install -r requirements.txt pytest
python -m flask --app app init
python -m flask --app app run
```

Open [localhost:5000](http://localhost:5000). The local SQLite database lives in instance/. Set DATABASE_URL to a postgresql+psycopg connection string to switch engines. Set a persistent SECRET_KEY for sessions across restarts.

## Tests

Run `python -m pytest -q`. Tests default to in-memory SQLite. Only set TEST_DATABASE_URL to a disposable database because the suite drops its test tables. The GitHub Actions workflow also runs against PostgreSQL 16 and checks the Docker health endpoint.
