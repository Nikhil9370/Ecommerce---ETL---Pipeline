"""Transform layer: cleaning, validation, deduplication, reject routing & star schema."""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from typing import Any

import pandas as pd
import pandera.pandas as pa

from src.extract import RawBatch

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

REQUIRED_PRODUCT_COLS = {"product_id", "title", "category", "price"}
REQUIRED_CUSTOMER_COLS = {"customer_id", "username", "first_name", "last_name", "email", "city"}
REQUIRED_ORDER_COLS = {"order_id", "customer_id", "product_id", "order_date", "quantity"}


PRODUCT_SCHEMA = pa.DataFrameSchema(
    {
        "product_id": pa.Column(int, pa.Check.gt(0), nullable=False),
        "title": pa.Column(str, pa.Check.str_length(min_value=1, max_value=255), nullable=False),
        "category": pa.Column(str, pa.Check.str_length(min_value=1, max_value=100), nullable=False),
        "unit_price": pa.Column(float, pa.Check.gt(0), nullable=False),
    },
    coerce=True,
)

CUSTOMER_SCHEMA = pa.DataFrameSchema(
    {
        "customer_id": pa.Column(int, pa.Check.gt(0), nullable=False),
        "username": pa.Column(str, pa.Check.str_length(min_value=1, max_value=100), nullable=False),
        "full_name": pa.Column(
            str, pa.Check.str_length(min_value=1, max_value=150), nullable=False
        ),
        "email": pa.Column(str, pa.Check.str_matches(EMAIL_REGEX), nullable=False),
        "city": pa.Column(str, pa.Check.str_length(min_value=1, max_value=100), nullable=False),
    },
    coerce=True,
)

FACT_SALES_SCHEMA = pa.DataFrameSchema(
    {
        "order_id": pa.Column(int, pa.Check.gt(0), nullable=False),
        "product_id": pa.Column(int, pa.Check.gt(0), nullable=False),
        "customer_id": pa.Column(int, pa.Check.gt(0), nullable=False),
        "date_key": pa.Column(int, pa.Check.gt(19000101), nullable=False),
        "quantity": pa.Column(int, pa.Check.gt(0), nullable=False),
        "unit_price": pa.Column(float, pa.Check.gt(0), nullable=False),
        "line_total": pa.Column(float, pa.Check.gt(0), nullable=False),
    },
    coerce=True,
)


@dataclass
class TransformedBatch:
    dim_date: pd.DataFrame
    dim_product: pd.DataFrame
    dim_customer: pd.DataFrame
    fact_sales: pd.DataFrame
    rejected_records: list[dict[str, Any]] = field(default_factory=list)


def _check_required_columns(df: pd.DataFrame, required: set[str], entity: str) -> None:
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"Schema check failed for '{entity}': missing columns {sorted(missing)}")


def _clean_text(value: Any) -> str:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    return " ".join(str(value).strip().split())


def _safe_int(value: Any) -> int | None:
    text = _clean_text(value)
    if text == "":
        return None
    try:
        num = float(text)
        if not num.is_integer():
            return None
        return int(num)
    except ValueError:
        return None


def _safe_float(value: Any) -> float | None:
    text = _clean_text(value)
    if text == "":
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _make_reject(
    run_id: str,
    entity_name: str,
    record_key: Any,
    reason: str,
    row: dict[str, Any],
) -> dict[str, Any]:
    clean_payload = {k: (None if pd.isna(v) else v) for k, v in row.items()}
    return {
        "run_id": run_id,
        "entity_name": entity_name,
        "record_key": None if record_key in (None, "") else str(record_key),
        "reason": reason[:255],
        "raw_payload": json.dumps(clean_payload, default=str),
    }


def _transform_products(
    raw_df: pd.DataFrame,
    run_id: str,
    rejects: list[dict[str, Any]],
) -> pd.DataFrame:
    _check_required_columns(raw_df, REQUIRED_PRODUCT_COLS, "products")
    valid_rows: list[dict[str, Any]] = []
    seen_ids: set[int] = set()

    for row in raw_df.to_dict(orient="records"):
        pid = _safe_int(row.get("product_id"))
        title = _clean_text(row.get("title"))[:255]
        category = _clean_text(row.get("category")).lower()[:100]
        price = _safe_float(row.get("price"))
        rating_rate = _safe_float(row.get("rating_rate"))
        rating_count = _safe_int(row.get("rating_count"))

        if pid is None or pid <= 0:
            rejects.append(
                _make_reject(run_id, "products", row.get("product_id"), "invalid_product_id", row)
            )
            continue
        if pid in seen_ids:
            rejects.append(_make_reject(run_id, "products", pid, "duplicate_product_id", row))
            continue
        if not title:
            rejects.append(_make_reject(run_id, "products", pid, "missing_title", row))
            continue
        if not category:
            rejects.append(_make_reject(run_id, "products", pid, "missing_category", row))
            continue
        if price is None or price <= 0:
            rejects.append(_make_reject(run_id, "products", pid, "invalid_unit_price", row))
            continue

        seen_ids.add(pid)
        valid_rows.append(
            {
                "product_id": pid,
                "title": title,
                "category": category,
                "unit_price": round(price, 2),
                "rating_rate": round(rating_rate, 2) if rating_rate is not None else None,
                "rating_count": rating_count,
            }
        )

    df = pd.DataFrame(valid_rows)
    if not df.empty:
        df = PRODUCT_SCHEMA.validate(df)
    return df


def _transform_customers(
    raw_df: pd.DataFrame,
    run_id: str,
    rejects: list[dict[str, Any]],
) -> pd.DataFrame:
    _check_required_columns(raw_df, REQUIRED_CUSTOMER_COLS, "customers")
    valid_rows: list[dict[str, Any]] = []
    seen_ids: set[int] = set()
    seen_emails: set[str] = set()

    for row in raw_df.to_dict(orient="records"):
        cid = _safe_int(row.get("customer_id"))
        username = _clean_text(row.get("username"))[:100]
        first = _clean_text(row.get("first_name")).title()
        last = _clean_text(row.get("last_name")).title()
        full_name = _clean_text(f"{first} {last}")[:150]
        email = _clean_text(row.get("email")).lower()[:180]
        city = _clean_text(row.get("city")).title()[:100]
        zipcode = _clean_text(row.get("zipcode"))[:30] or None

        if cid is None or cid <= 0:
            rejects.append(
                _make_reject(
                    run_id, "customers", row.get("customer_id"), "invalid_customer_id", row
                )
            )
            continue
        if cid in seen_ids:
            rejects.append(_make_reject(run_id, "customers", cid, "duplicate_customer_id", row))
            continue
        if not username:
            rejects.append(_make_reject(run_id, "customers", cid, "missing_username", row))
            continue
        if not full_name:
            full_name = username
        if not email or not EMAIL_REGEX.match(email):
            rejects.append(_make_reject(run_id, "customers", cid, "invalid_email", row))
            continue
        if email in seen_emails:
            rejects.append(_make_reject(run_id, "customers", cid, "duplicate_email", row))
            continue
        if not city:
            city = "Unknown"

        seen_ids.add(cid)
        seen_emails.add(email)
        valid_rows.append(
            {
                "customer_id": cid,
                "username": username,
                "full_name": full_name,
                "email": email,
                "city": city,
                "zipcode": zipcode,
            }
        )

    df = pd.DataFrame(valid_rows)
    if not df.empty:
        df = CUSTOMER_SCHEMA.validate(df)
    return df


def _build_dim_date(dates: pd.Series) -> pd.DataFrame:
    unique_dates = pd.to_datetime(dates).dt.normalize().drop_duplicates().sort_values()
    rows = []
    for dt in unique_dates:
        iso_weekday = dt.isoweekday()
        rows.append(
            {
                "date_key": int(dt.strftime("%Y%m%d")),
                "full_date": dt.date(),
                "year_num": int(dt.year),
                "quarter_num": int((dt.month - 1) // 3 + 1),
                "month_num": int(dt.month),
                "month_name": dt.strftime("%B"),
                "week_num": int(dt.isocalendar().week),
                "day_of_month": int(dt.day),
                "day_of_week": int(iso_weekday),
                "day_name": dt.strftime("%A"),
                "is_weekend": bool(iso_weekday >= 6),
            }
        )
    return pd.DataFrame(rows)


def _transform_orders(
    raw_df: pd.DataFrame,
    dim_product: pd.DataFrame,
    dim_customer: pd.DataFrame,
    source_name: str,
    run_id: str,
    rejects: list[dict[str, Any]],
) -> tuple[pd.DataFrame, pd.DataFrame]:
    _check_required_columns(raw_df, REQUIRED_ORDER_COLS, "orders")

    price_lookup = (
        dict(zip(dim_product["product_id"], dim_product["unit_price"]))
        if not dim_product.empty
        else {}
    )
    valid_customers = set(dim_customer["customer_id"]) if not dim_customer.empty else set()

    valid_rows: list[dict[str, Any]] = []
    seen_keys: set[tuple[int, int]] = set()

    for row in raw_df.to_dict(orient="records"):
        oid = _safe_int(row.get("order_id"))
        cid = _safe_int(row.get("customer_id"))
        pid = _safe_int(row.get("product_id"))
        qty = _safe_int(row.get("quantity"))
        parsed_dt = pd.to_datetime(row.get("order_date"), errors="coerce", utc=True)
        record_key = f"{oid}:{pid}"

        if oid is None or oid <= 0:
            rejects.append(_make_reject(run_id, "orders", record_key, "invalid_order_id", row))
            continue
        if cid is None or cid not in valid_customers:
            rejects.append(_make_reject(run_id, "orders", record_key, "unknown_customer_id", row))
            continue
        if pid is None or pid not in price_lookup:
            rejects.append(_make_reject(run_id, "orders", record_key, "unknown_product_id", row))
            continue
        if pd.isna(parsed_dt):
            rejects.append(_make_reject(run_id, "orders", record_key, "invalid_order_date", row))
            continue
        if qty is None or qty <= 0:
            rejects.append(_make_reject(run_id, "orders", record_key, "invalid_quantity", row))
            continue

        natural_key = (oid, pid)
        if natural_key in seen_keys:
            rejects.append(_make_reject(run_id, "orders", record_key, "duplicate_order_line", row))
            continue

        seen_keys.add(natural_key)
        order_date = parsed_dt.tz_convert(None).normalize()
        unit_price = float(price_lookup[pid])
        valid_rows.append(
            {
                "order_id": oid,
                "product_id": pid,
                "customer_id": cid,
                "date_key": int(order_date.strftime("%Y%m%d")),
                "order_date": order_date,
                "quantity": qty,
                "unit_price": round(unit_price, 2),
                "line_total": round(unit_price * qty, 2),
                "source_name": source_name,
            }
        )

    fact_df = pd.DataFrame(valid_rows)
    if fact_df.empty:
        return pd.DataFrame(), pd.DataFrame()

    dim_date = _build_dim_date(fact_df["order_date"])
    fact_df = fact_df.drop(columns=["order_date"])
    fact_df = FACT_SALES_SCHEMA.validate(fact_df)
    return dim_date, fact_df


def transform_batch(
    raw_batch: RawBatch,
    run_id: str,
    logger: logging.Logger,
) -> TransformedBatch:
    """Clean, validate, deduplicate and build star schema DataFrames."""
    rejects: list[dict[str, Any]] = []

    dim_product = _transform_products(raw_batch.products, run_id, rejects)
    dim_customer = _transform_customers(raw_batch.customers, run_id, rejects)
    dim_date, fact_sales = _transform_orders(
        raw_batch.orders,
        dim_product,
        dim_customer,
        raw_batch.source_name,
        run_id,
        rejects,
    )

    logger.info(
        "Transform complete | dim_date=%d, dim_product=%d, dim_customer=%d, "
        "fact_sales=%d, rejected=%d",
        len(dim_date),
        len(dim_product),
        len(dim_customer),
        len(fact_sales),
        len(rejects),
    )
    return TransformedBatch(
        dim_date=dim_date,
        dim_product=dim_product,
        dim_customer=dim_customer,
        fact_sales=fact_sales,
        rejected_records=rejects,
    )
