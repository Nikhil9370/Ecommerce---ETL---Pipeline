-- =====================================================================
-- E-Commerce Star Schema Warehouse (MySQL 8.0)
-- =====================================================================

CREATE DATABASE IF NOT EXISTS ecommerce_dw
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE ecommerce_dw;

-- ---------------------------------------------------------------------
-- Dimension: Date
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_date (
    date_key      INT          NOT NULL,  -- YYYYMMDD
    full_date     DATE         NOT NULL,
    year_num      SMALLINT     NOT NULL,
    quarter_num   TINYINT      NOT NULL,
    month_num     TINYINT      NOT NULL,
    month_name    VARCHAR(15)  NOT NULL,
    week_num      TINYINT      NOT NULL,
    day_of_month  TINYINT      NOT NULL,
    day_of_week   TINYINT      NOT NULL,  -- 1=Monday .. 7=Sunday
    day_name      VARCHAR(15)  NOT NULL,
    is_weekend    BOOLEAN      NOT NULL,
    PRIMARY KEY (date_key),
    UNIQUE KEY uq_dim_date_full_date (full_date)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Dimension: Product
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_product (
    product_id    INT            NOT NULL,
    title         VARCHAR(255)   NOT NULL,
    category      VARCHAR(100)   NOT NULL,
    unit_price    DECIMAL(12, 2) NOT NULL,
    rating_rate   DECIMAL(4, 2)  NULL,
    rating_count  INT            NULL,
    updated_at    TIMESTAMP      NOT NULL DEFAULT CURRENT_TIMESTAMP
                                 ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (product_id),
    KEY idx_dim_product_category (category)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Dimension: Customer
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS dim_customer (
    customer_id   INT            NOT NULL,
    username      VARCHAR(100)   NOT NULL,
    full_name     VARCHAR(150)   NOT NULL,
    email         VARCHAR(180)   NOT NULL,
    city          VARCHAR(100)   NOT NULL,
    zipcode       VARCHAR(30)    NULL,
    updated_at    TIMESTAMP      NOT NULL DEFAULT CURRENT_TIMESTAMP
                                 ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (customer_id),
    UNIQUE KEY uq_dim_customer_email (email)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Fact: Sales (one row per order_id + product_id grain)
-- Natural composite key guarantees idempotent upserts on re-runs.
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS fact_sales (
    order_id      INT            NOT NULL,
    product_id    INT            NOT NULL,
    customer_id   INT            NOT NULL,
    date_key      INT            NOT NULL,
    quantity      INT            NOT NULL,
    unit_price    DECIMAL(12, 2) NOT NULL,
    line_total    DECIMAL(14, 2) NOT NULL,
    source_name   VARCHAR(20)    NOT NULL,
    loaded_at     TIMESTAMP      NOT NULL DEFAULT CURRENT_TIMESTAMP
                                 ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (order_id, product_id),
    KEY idx_fact_sales_date (date_key),
    KEY idx_fact_sales_customer (customer_id),
    KEY idx_fact_sales_product (product_id),
    CONSTRAINT fk_fact_sales_date
        FOREIGN KEY (date_key) REFERENCES dim_date (date_key),
    CONSTRAINT fk_fact_sales_product
        FOREIGN KEY (product_id) REFERENCES dim_product (product_id),
    CONSTRAINT fk_fact_sales_customer
        FOREIGN KEY (customer_id) REFERENCES dim_customer (customer_id)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Data Quality: Rejected Records Table
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS rejected_records (
    reject_id     BIGINT         NOT NULL AUTO_INCREMENT,
    run_id        VARCHAR(36)    NOT NULL,
    entity_name   VARCHAR(50)    NOT NULL,  -- products | customers | orders
    record_key    VARCHAR(100)   NULL,
    reason        VARCHAR(255)   NOT NULL,
    raw_payload   JSON           NOT NULL,
    rejected_at   TIMESTAMP      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (reject_id),
    KEY idx_rejected_run (run_id),
    KEY idx_rejected_entity (entity_name)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- Pipeline Audit / Run Metadata Table
-- ---------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS etl_run_log (
    run_id          VARCHAR(36)   NOT NULL,
    source_mode     VARCHAR(20)   NOT NULL,
    status          VARCHAR(20)   NOT NULL,  -- SUCCESS | FAILED
    rows_extracted  INT           NOT NULL DEFAULT 0,
    rows_loaded     INT           NOT NULL DEFAULT 0,
    rows_rejected   INT           NOT NULL DEFAULT 0,
    started_at      DATETIME      NOT NULL,
    finished_at     DATETIME      NULL,
    error_message   TEXT          NULL,
    PRIMARY KEY (run_id)
) ENGINE=InnoDB;
