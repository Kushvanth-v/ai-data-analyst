from __future__ import annotations

import numpy as np
import pandas as pd

from app.services.data_engine import data_engine
from app.services.rag_engine import rag_engine

SAAS_GLOSSARY = """
SaaS Revenue & Customer Analytics Business Glossary:

1. Monthly Recurring Revenue (MRR):
Use `SUM(mrr_usd)` from `saas_subscriptions` for active subscriptions (`status = 'active'`), or `SUM(total_mrr_usd)` in `saas_monthly_kpis` for monthly trend analysis.

2. Annual Recurring Revenue (ARR):
ARR equals `MRR * 12`. Always compute ARR as `SUM(mrr_usd) * 12` for active accounts.

3. Logo Churn Rate & Revenue Churn:
In `saas_subscriptions`, a customer is churned when `status = 'churned'`. Logo churn rate (%) is `100.0 * COUNT(*) FILTER (WHERE status = 'churned') / COUNT(*)`. In `saas_monthly_kpis`, `churn_rate_pct` tracks monthly churn percentage and `nrr_pct` tracks Net Revenue Retention (%).

4. Enterprise Segment Definition:
Customers with `plan_tier = 'Enterprise'` or `seats >= 50` are classified as Enterprise accounts.

5. Customer Acquisition Cost (CAC) & LTV:
In `saas_customers`, `ltv_usd` is Customer Lifetime Value and `cac_usd` is acquisition cost. LTV:CAC ratio is `ROUND(AVG(ltv_usd) / NULLIF(AVG(cac_usd), 0), 2)`.
""".strip()

ECOMMERCE_GLOSSARY = """
Global E-Commerce & Supply Chain Business Glossary:

1. Net Revenue & Gross Margin:
In `ecom_orders`, `net_revenue_usd = (unit_price_usd * quantity) - discount_usd`. Gross profit is `net_revenue_usd - shipping_cost_usd - (cogs_usd * quantity)`.

2. Average Order Value (AOV):
AOV is `ROUND(AVG(net_revenue_usd), 2)` excluding cancelled orders (`order_status != 'cancelled'`).

3. Return Rate:
Return rate (%) is `ROUND(100.0 * COUNT(*) FILTER (WHERE order_status = 'returned') / COUNT(*), 2)`.

4. On-Time Delivery SLA:
Orders are on-time when `delivery_days <= promised_days` and `order_status = 'delivered'`.
""".strip()


def load_saas_sample_dataset() -> dict:
    rng = np.random.default_rng(42)

    regions = ["North America", "Europe", "APAC", "LATAM"]
    industries = ["FinTech", "HealthTech", "AI & DevTools", "E-Commerce", "EdTech", "Logistics"]
    channels = ["Organic Search", "Product-Led", "Enterprise Sales", "Partner Referral", "Paid Social"]
    tiers = ["Starter", "Growth", "Scale", "Enterprise"]
    tier_mrr = {"Starter": (149, 349), "Growth": (499, 1199), "Scale": (1499, 3200), "Enterprise": (4500, 12500)}
    tier_seats = {"Starter": (3, 10), "Growth": (11, 35), "Scale": (30, 80), "Enterprise": (60, 350)}

    # 1. saas_customers (180 rows)
    n_cust = 180
    cust_ids = [f"CUST-{1000 + i}" for i in range(n_cust)]
    cust_tiers = rng.choice(tiers, size=n_cust, p=[0.32, 0.33, 0.21, 0.14])
    cust_regions = rng.choice(regions, size=n_cust, p=[0.46, 0.28, 0.18, 0.08])
    cust_industries = rng.choice(industries, size=n_cust)
    cust_channels = rng.choice(channels, size=n_cust, p=[0.26, 0.30, 0.18, 0.12, 0.14])
    signup_dates = pd.to_datetime("2025-01-01") + pd.to_timedelta(rng.integers(0, 650, size=n_cust), unit="D")

    cacs = []
    ltvs = []
    nps_scores = []
    for t, ch in zip(cust_tiers, cust_channels):
        base_cac = {"Starter": 280, "Growth": 750, "Scale": 1850, "Enterprise": 5200}[t]
        if ch == "Product-Led":
            base_cac *= 0.6
        elif ch == "Enterprise Sales":
            base_cac *= 1.35
        cac = round(float(base_cac * rng.uniform(0.8, 1.25)), 2)
        ltv_mult = {"Starter": 3.4, "Growth": 4.5, "Scale": 5.2, "Enterprise": 6.8}[t]
        ltv = round(float(cac * ltv_mult * rng.uniform(0.75, 1.35)), 2)
        cacs.append(cac)
        ltvs.append(ltv)
        nps_scores.append(int(np.clip(rng.normal(46 if t != "Enterprise" else 58, 18), -40, 95)))

    customers_df = pd.DataFrame(
        {
            "customer_id": cust_ids,
            "company_name": [f"{ind.split()[0]}Corp {i+1}" for i, ind in enumerate(cust_industries)],
            "region": cust_regions,
            "industry": cust_industries,
            "acquisition_channel": cust_channels,
            "plan_tier": cust_tiers,
            "signup_date": signup_dates.strftime("%Y-%m-%d"),
            "cac_usd": cacs,
            "ltv_usd": ltvs,
            "nps_score": nps_scores,
        }
    )

    # 2. saas_subscriptions (180 rows)
    statuses = []
    mrrs = []
    seats_list = []
    churn_reasons = []
    usage_scores = []
    for t, reg in zip(cust_tiers, cust_regions):
        lo, hi = tier_mrr[t]
        mrr = round(float(rng.uniform(lo, hi) * (1.08 if reg == "North America" else 1.0)), 2)
        s_lo, s_hi = tier_seats[t]
        seats = int(rng.integers(s_lo, s_hi))
        churn_prob = {"Starter": 0.24, "Growth": 0.14, "Scale": 0.08, "Enterprise": 0.04}[t]
        status = "churned" if rng.random() < churn_prob else ("trial" if rng.random() < 0.06 else "active")
        reason = (
            rng.choice(["Price / Budget", "Low Adoption", "Switched Competitor", "Missing Feature"])
            if status == "churned"
            else None
        )
        usage = round(float(np.clip(rng.normal(76 if status == "active" else 34, 15), 5, 100)), 1)
        statuses.append(status)
        mrrs.append(mrr)
        seats_list.append(seats)
        churn_reasons.append(reason)
        usage_scores.append(usage)

    subs_df = pd.DataFrame(
        {
            "subscription_id": [f"SUB-{2000 + i}" for i in range(n_cust)],
            "customer_id": cust_ids,
            "plan_tier": cust_tiers,
            "billing_cycle": rng.choice(["monthly", "annual"], size=n_cust, p=[0.42, 0.58]),
            "status": statuses,
            "mrr_usd": mrrs,
            "arr_usd": [round(m * 12, 2) for m in mrrs],
            "seats": seats_list,
            "product_usage_score": usage_scores,
            "churn_reason": churn_reasons,
        }
    )

    # 3. saas_monthly_kpis (18 months time-series)
    months = pd.date_range("2025-07-01", periods=18, freq="MS")
    base_mrr = 245000.0
    monthly_rows = []
    for idx, m_dt in enumerate(months):
        growth = 1.0 + 0.048 + rng.normal(0, 0.012)
        base_mrr = base_mrr * growth
        new_mrr = round(base_mrr * rng.uniform(0.08, 0.12), 2)
        expansion_mrr = round(base_mrr * rng.uniform(0.04, 0.07), 2)
        churned_mrr = round(base_mrr * rng.uniform(0.022, 0.041), 2)
        active_custs = int(115 + idx * 5 + rng.integers(-2, 4))
        churn_pct = round((churned_mrr / base_mrr) * 100, 2)
        nrr_pct = round(100 + ((expansion_mrr - churned_mrr) / base_mrr) * 100, 2)
        monthly_rows.append(
            {
                "month": m_dt.strftime("%Y-%m-%d"),
                "total_mrr_usd": round(base_mrr, 2),
                "total_arr_usd": round(base_mrr * 12, 2),
                "new_mrr_usd": new_mrr,
                "expansion_mrr_usd": expansion_mrr,
                "churned_mrr_usd": churned_mrr,
                "active_customers": active_custs,
                "churn_rate_pct": churn_pct,
                "nrr_pct": nrr_pct,
            }
        )
    monthly_df = pd.DataFrame(monthly_rows)

    t1 = data_engine.ingest_dataframe(
        customers_df,
        "saas_customers",
        dataset_group="saas_analytics",
        description="B2B SaaS customer directory with region, industry, acquisition channel, CAC, LTV, and NPS.",
    )
    t2 = data_engine.ingest_dataframe(
        subs_df,
        "saas_subscriptions",
        dataset_group="saas_analytics",
        description="Subscription billing records including plan tier, MRR, ARR, seats, status, and churn reasons.",
    )
    t3 = data_engine.ingest_dataframe(
        monthly_df,
        "saas_monthly_kpis",
        dataset_group="saas_analytics",
        description="18-month SaaS executive KPI time series: MRR, ARR, expansion, churn rate, and Net Revenue Retention.",
    )

    for t in (t1, t2, t3):
        rag_engine.index_table_schema(t)

    rag_engine.add_glossary_document(
        title="SaaS Revenue & Churn Business Glossary",
        content=SAAS_GLOSSARY,
        doc_key="saas_glossary",
    )

    rag_engine.add_few_shot_example(
        question="What is the monthly MRR and NRR trend over time?",
        sql=(
            "SELECT month, total_mrr_usd, nrr_pct, churn_rate_pct "
            "FROM saas_monthly_kpis ORDER BY month ASC"
        ),
        table_name="saas_monthly_kpis",
        example_id="saas_ex_1",
    )
    rag_engine.add_few_shot_example(
        question="Show active MRR and customer count by plan tier",
        sql=(
            "SELECT plan_tier, COUNT(*) AS active_accounts, ROUND(SUM(mrr_usd), 2) AS total_mrr_usd, "
            "ROUND(AVG(mrr_usd), 2) AS avg_mrr_usd "
            "FROM saas_subscriptions WHERE status = 'active' "
            "GROUP BY plan_tier ORDER BY total_mrr_usd DESC"
        ),
        table_name="saas_subscriptions",
        example_id="saas_ex_2",
    )

    return {
        "dataset_group": "saas_analytics",
        "tables": [t1.name, t2.name, t3.name],
        "sample_questions": [
            "Show monthly MRR and Net Revenue Retention trend over time",
            "Break down active MRR and account count by plan tier",
            "Which acquisition channel has the best LTV to CAC ratio?",
            "What are the top churn reasons and average product usage score by status?",
            "Compare total ARR and average NPS score across regions",
        ],
    }


def load_ecommerce_sample_dataset() -> dict:
    rng = np.random.default_rng(108)

    categories = ["AI Hardware", "Cloud Accessories", "Smart Home", "Audio & Studio", "Workstation"]
    regions = ["US-West", "US-East", "EU-Central", "UK", "APAC"]
    statuses = ["delivered", "shipped", "returned", "cancelled"]

    n_products = 24
    prod_ids = [f"PROD-{100 + i}" for i in range(n_products)]
    prod_cats = [categories[i % len(categories)] for i in range(n_products)]
    unit_prices = [round(float(rng.uniform(45, 680)), 2) for _ in range(n_products)]
    cogs_list = [round(p * float(rng.uniform(0.42, 0.65)), 2) for p in unit_prices]

    products_df = pd.DataFrame(
        {
            "product_id": prod_ids,
            "product_name": [f"{cat.split()[0]} Pro Item {i+1}" for i, cat in enumerate(prod_cats)],
            "category": prod_cats,
            "unit_price_usd": unit_prices,
            "cogs_usd": cogs_list,
            "supplier_tier": rng.choice(["Tier-1", "Tier-2"], size=n_products, p=[0.7, 0.3]),
        }
    )

    n_orders = 420
    order_dates = pd.to_datetime("2026-01-01") + pd.to_timedelta(rng.integers(0, 330, size=n_orders), unit="D")
    picked_idx = rng.integers(0, n_products, size=n_orders)
    quantities = rng.integers(1, 5, size=n_orders)
    discounts = [round(float(rng.choice([0, 0, 10, 25, 40])), 2) for _ in range(n_orders)]
    o_statuses = rng.choice(statuses, size=n_orders, p=[0.76, 0.11, 0.08, 0.05])
    promised = rng.integers(2, 6, size=n_orders)
    delivery = [int(max(1, p + rng.integers(-1, 4))) for p in promised]

    orders_rows = []
    for i in range(n_orders):
        p_idx = int(picked_idx[i])
        u_price = unit_prices[p_idx]
        qty = int(quantities[i])
        disc = min(discounts[i], u_price * qty * 0.25)
        net_rev = round((u_price * qty) - disc, 2)
        ship_cost = round(float(rng.uniform(6.5, 24.0)), 2)
        orders_rows.append(
            {
                "order_id": f"ORD-{5000 + i}",
                "order_date": order_dates[i].strftime("%Y-%m-%d"),
                "product_id": prod_ids[p_idx],
                "category": prod_cats[p_idx],
                "region": str(rng.choice(regions)),
                "order_status": str(o_statuses[i]),
                "quantity": qty,
                "unit_price_usd": u_price,
                "discount_usd": round(disc, 2),
                "net_revenue_usd": net_rev,
                "shipping_cost_usd": ship_cost,
                "cogs_usd": cogs_list[p_idx],
                "promised_days": int(promised[i]),
                "delivery_days": delivery[i],
            }
        )
    orders_df = pd.DataFrame(orders_rows)

    t1 = data_engine.ingest_dataframe(
        products_df,
        "ecom_products",
        dataset_group="ecommerce_analytics",
        description="E-commerce product catalog with category, unit price, COGS, and supplier tier.",
    )
    t2 = data_engine.ingest_dataframe(
        orders_df,
        "ecom_orders",
        dataset_group="ecommerce_analytics",
        description="Order transactions with revenue, discounts, shipping costs, status, and delivery SLA metrics.",
    )

    for t in (t1, t2):
        rag_engine.index_table_schema(t)

    rag_engine.add_glossary_document(
        title="E-Commerce Revenue & Fulfillment Glossary",
        content=ECOMMERCE_GLOSSARY,
        doc_key="ecom_glossary",
    )

    rag_engine.add_few_shot_example(
        question="What is total net revenue and order count by category?",
        sql=(
            "SELECT category, COUNT(*) AS order_count, ROUND(SUM(net_revenue_usd), 2) AS net_revenue_usd "
            "FROM ecom_orders WHERE order_status != 'cancelled' "
            "GROUP BY category ORDER BY net_revenue_usd DESC"
        ),
        table_name="ecom_orders",
        example_id="ecom_ex_1",
    )

    return {
        "dataset_group": "ecommerce_analytics",
        "tables": [t1.name, t2.name],
        "sample_questions": [
            "What is total net revenue and order count by category?",
            "Show monthly revenue trend excluding cancelled orders",
            "Which region has the highest return rate and average delivery days?",
            "Show top 10 products by gross profit",
        ],
    }
