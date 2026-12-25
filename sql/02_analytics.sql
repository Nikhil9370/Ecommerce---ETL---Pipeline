-- =====================================================================
-- Analytical Queries on the E-Commerce Star Schema (MySQL 8.0)
-- Demonstrates: CTEs, Window Functions, Aggregations, Data Quality Audit
-- =====================================================================

USE ecommerce_dw;

-- 1. Monthly Revenue, Order Count, and Month-over-Month (MoM) Growth %
WITH monthly_revenue AS (
    SELECT
        d.year_num,
        d.month_num,
        d.month_name,
        COUNT(DISTINCT f.order_id) AS total_orders,
        SUM(f.quantity)            AS units_sold,
        ROUND(SUM(f.line_total), 2) AS revenue
    FROM fact_sales f
    JOIN dim_date d ON f.date_key = d.date_key
    GROUP BY d.year_num, d.month_num, d.month_name
)
SELECT
    year_num,
    month_num,
    month_name,
    total_orders,
    units_sold,
    revenue,
    LAG(revenue) OVER (ORDER BY year_num, month_num) AS prev_month_revenue,
    ROUND(
        100.0 * (revenue - LAG(revenue) OVER (ORDER BY year_num, month_num))
        / NULLIF(LAG(revenue) OVER (ORDER BY year_num, month_num), 0),
        2
    ) AS mom_growth_pct,
    ROUND(SUM(revenue) OVER (ORDER BY year_num, month_num), 2) AS running_total_revenue
FROM monthly_revenue
ORDER BY year_num, month_num;

-- 2. Top-Selling Products Ranked Within Each Category (DENSE_RANK)
WITH product_sales AS (
    SELECT
        p.category,
        p.product_id,
        p.title,
        SUM(f.quantity)             AS units_sold,
        ROUND(SUM(f.line_total), 2) AS revenue
    FROM fact_sales f
    JOIN dim_product p ON f.product_id = p.product_id
    GROUP BY p.category, p.product_id, p.title
)
SELECT
    category,
    product_id,
    title,
    units_sold,
    revenue,
    DENSE_RANK() OVER (PARTITION BY category ORDER BY revenue DESC) AS rank_in_category,
    ROUND(
        100.0 * revenue / NULLIF(SUM(revenue) OVER (PARTITION BY category), 0),
        2
    ) AS pct_of_category_revenue
FROM product_sales
ORDER BY category, rank_in_category;

-- 3. Customer Lifetime Value (CLV) & Quartile Segmentation (NTILE)
WITH customer_metrics AS (
    SELECT
        c.customer_id,
        c.full_name,
        c.city,
        COUNT(DISTINCT f.order_id)  AS total_orders,
        SUM(f.quantity)             AS total_items,
        ROUND(SUM(f.line_total), 2) AS lifetime_spend,
        MAX(d.full_date)            AS last_order_date
    FROM fact_sales f
    JOIN dim_customer c ON f.customer_id = c.customer_id
    JOIN dim_date d     ON f.date_key = d.date_key
    GROUP BY c.customer_id, c.full_name, c.city
)
SELECT
    customer_id,
    full_name,
    city,
    total_orders,
    total_items,
    lifetime_spend,
    ROUND(lifetime_spend / NULLIF(total_orders, 0), 2) AS avg_order_value,
    last_order_date,
    RANK() OVER (ORDER BY lifetime_spend DESC) AS spend_rank,
    NTILE(4) OVER (ORDER BY lifetime_spend DESC) AS value_quartile
FROM customer_metrics
ORDER BY spend_rank;

-- 4. Weekend vs Weekday Revenue Comparison
SELECT
    CASE WHEN d.is_weekend THEN 'Weekend' ELSE 'Weekday' END AS day_type,
    COUNT(DISTINCT f.order_id)  AS total_orders,
    SUM(f.quantity)             AS units_sold,
    ROUND(SUM(f.line_total), 2) AS total_revenue,
    ROUND(SUM(f.line_total) / NULLIF(COUNT(DISTINCT f.order_id), 0), 2) AS avg_order_value
FROM fact_sales f
JOIN dim_date d ON f.date_key = d.date_key
GROUP BY day_type;

-- 5. Pipeline Health & Data Quality Rejection Summary
SELECT
    r.run_id,
    r.source_mode,
    r.status,
    r.rows_extracted,
    r.rows_loaded,
    r.rows_rejected,
    ROUND(100.0 * r.rows_rejected / NULLIF(r.rows_extracted, 0), 2) AS reject_rate_pct,
    r.started_at,
    r.finished_at
FROM etl_run_log r
ORDER BY r.started_at DESC
LIMIT 10;

SELECT
    entity_name,
    reason,
    COUNT(*) AS rejected_count
FROM rejected_records
GROUP BY entity_name, reason
ORDER BY rejected_count DESC;
