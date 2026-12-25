# E-Commerce End-to-End Batch ETL Data Pipeline

> **Author:** Nikhil Patil  
> **Project Type:** Foundational Data Engineering Portfolio Project

My first end-to-end Data Engineering project demonstrating a clean, modular batch ETL pipeline built with **Python, Pandas, Pandera, SQLAlchemy, and MySQL 8.0**. It extracts e-commerce data from either a **public REST API (FakeStore API)** or **local CSV files**, cleans and validates records with a **reject table**, and loads a **star schema data warehouse** using **idempotent upserts**.

Runs **locally on Windows without Docker** (using your installed MySQL 8.0 + Windows Task Scheduler), and also includes **optional Docker + cron** configuration when you are ready to containerize it.

## Architecture

```mermaid
flowchart LR
    A["Public REST API (FakeStore)<br/>or Local CSV Files"] --> B["Extract<br/>(src/extract.py)<br/>Retries + Raw Archive"]
    B --> C["Transform & Validate<br/>(src/transform.py)<br/>Pandas + Pandera"]
    C -->|Valid Records| D["Load (Upsert)<br/>(src/load.py)<br/>MySQL Star Schema"]
    C -->|Bad Records| E["rejected_records<br/>(Audit Table)"]
    D --> F["Analytics SQL<br/>(sql/02_analytics.sql)<br/>CTEs & Window Functions"]
    B & C & D --> G["etl_run_log & logs/etl.log"]
```

## Star Schema

- `dim_date` — Calendar attributes (`date_key`, `year_num`, `quarter_num`, `month_name`, `is_weekend`)
- `dim_product` — Product catalog (`product_id`, `title`, `category`, `unit_price`, ratings)
- `dim_customer` — Customer profiles (`customer_id`, `username`, `full_name`, `email`, `city`)
- `fact_sales` — Order-line grain (`(order_id, product_id)` primary key, `quantity`, `unit_price`, `line_total`)
- `rejected_records` — Quarantine table storing invalid/duplicate records with reason + JSON payload
- `etl_run_log` — Run-level metadata (`SUCCESS`/`FAILED`, extracted/loaded/rejected counts, timestamps)

## Project Structure

```text
DE_Project/
├── .github/workflows/ci.yml   # GitHub Actions CI (ruff + pytest + dry-run)
├── data/raw/                  # Sample dirty CSVs (for offline testing & QA demos)
├── docker/                    # Optional cron schedule & entrypoint script
├── docs/                      # Place MySQL Workbench screenshots here
├── logs/                      # Rotating log files (auto-created)
├── scripts/run_etl.ps1        # Windows Task Scheduler helper script
├── sql/
│   ├── 01_schema.sql          # MySQL star schema + reject & audit tables
│   └── 02_analytics.sql       # Analytical queries (CTEs, window functions)
├── src/
│   ├── config.py              # .env settings loader
│   ├── extract.py             # REST API & CSV extractors
│   ├── load.py                # MySQL idempotent upserts & run logging
│   ├── logger.py              # Console + rotating file logger
│   ├── pipeline.py            # CLI entrypoint
│   └── transform.py           # Cleaning, validation, deduplication & star schema
├── tests/                     # pytest unit tests
├── .env.example
├── docker-compose.yml         # Optional Docker + MySQL + cron stack
├── Dockerfile                 # Optional container image
├── pyproject.toml             # pytest & ruff configuration
└── requirements.txt
```

## Local Setup (Without Docker — Windows + MySQL 8.0)

### 1. Install dependencies
```powershell
pip install -r requirements.txt
```

### 2. Configure environment
Copy `.env.example` to `.env` and set your local MySQL 8.0 password:
```powershell
Copy-Item .env.example .env
```

### 3. Dry-run test (no MySQL required)
```powershell
python -m src.pipeline --source csv --dry-run
```

### 4. Initialize MySQL star schema & run ETL
Make sure your local **MySQL Server 8.0** service is running, then:
```powershell
# Load sample CSVs (includes dirty records to demonstrate rejected_records)
python -m src.pipeline --source csv --init-db

# Re-run to verify idempotency (row counts in fact_sales & dims do not duplicate)
python -m src.pipeline --source csv

# Or pull live data from FakeStore REST API
python -m src.pipeline --source api
```

### 5. Run Analytical SQL
Open [sql/02_analytics.sql](sql/02_analytics.sql) in **MySQL Workbench** and execute the queries for:
- Monthly revenue, MoM growth % (`LAG`), and running totals (`SUM() OVER`)
- Top-selling products ranked per category (`DENSE_RANK`)
- Customer lifetime value & quartile segmentation (`RANK`, `NTILE`)
- Weekend vs weekday revenue breakdown
- ETL run health and rejection reason summary

### 6. Schedule Locally (Windows Task Scheduler)
Create a Basic Task in **Task Scheduler** pointing to:
- **Program:** `powershell.exe`
- **Arguments:** `-ExecutionPolicy Bypass -File "C:\Users\adinm\Desktop\DE_Project\scripts\run_etl.ps1" -Source api`

## Testing & Linting

```powershell
pytest --cov=src --cov-report=term-missing
ruff check src tests
```

GitHub Actions (`.github/workflows/ci.yml`) automatically runs linting, tests (with an 80% coverage gate), and a CSV dry-run on every push.

## Screenshots

Save screenshots inside [`docs/`](docs/README.md) (`workbench_analytics.png` and `etl_run_log.png`) and uncomment the lines below:

<!--
![MySQL Workbench Analytical Query Results](docs/workbench_analytics.png)
![ETL Run Log and Rejected Records](docs/etl_run_log.png)
-->

## Optional: Run With Docker + Cron

Once **WSL 2** and **Docker Desktop** are installed:
```powershell
Copy-Item .env.example .env
docker compose up --build -d
docker compose logs -f etl
```
The container runs an initial batch load and then triggers daily runs via `cron` (`docker/crontab`).

## Author

**Nikhil Patil**  
Aspiring Data Engineer — E-Commerce Batch ETL Pipeline (Python • Pandas • MySQL • Docker)
