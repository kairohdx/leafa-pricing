"""Group products by their physical composition in the database."""
from hashlib import sha256
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Uuid, bindparam, text
from sqlalchemy.orm import selectinload

from app.core.dependencies import tenant_statement
from app.modules.pricing.catalog_simulation import _price_result
from app.modules.pricing.costs import product_costs
from app.modules.pricing.commercial import (
    fee_profile,
    to_domain_profile,
)
from app.modules.pricing.domain import ConditionalExpense
from app.modules.pricing.engine import PricingEngine
from app.modules.pricing.money import money_text
from app.modules.products.models import Product
from app.modules.pricing.validation import parse_conditional_expense


def _ctes(dialect):
    # UUID text, unsigned integers and reduced fractions cannot contain our separators.
    # Both dialects order by the unique linked item ID before concatenation.
    # SQLite calls a deterministic scalar UDF so arithmetic does not overflow to REAL.
    if dialect == "sqlite":
        rational = "leafa_physical_quantity(pm.quantity, u.factor_numerator, u.factor_denominator)"
        aggregate = "group_concat(item, ',')"
        token_material = "CAST(pm.material_id AS TEXT)"
        token_dimension = "CAST(u.dimension_id AS TEXT)"
        token_stage = "CAST(ps.production_stage_id AS TEXT)"
        token_product = "CAST(ap.id AS TEXT)"
        token_rule = "CAST(ap.effective_rule AS TEXT)"
        token_anchor = "CAST(:anchor AS TEXT)"
    elif dialect == "postgresql":
        numerator = "(CAST(pm.quantity AS numeric) * CAST(u.factor_numerator AS numeric))"
        denominator = "CAST(u.factor_denominator AS numeric)"
        divisor = f"gcd({numerator}, {denominator})"
        rational = f"CAST(div({numerator}, {divisor}) AS text) || '/' || CAST(div({denominator}, {divisor}) AS text)"
        aggregate = "string_agg(item, ',')"
        token_material = "REPLACE(CAST(pm.material_id AS TEXT), '-', '')"
        token_dimension = "REPLACE(CAST(u.dimension_id AS TEXT), '-', '')"
        token_stage = "REPLACE(CAST(ps.production_stage_id AS TEXT), '-', '')"
        token_product = "REPLACE(CAST(ap.id AS TEXT), '-', '')"
        token_rule = "REPLACE(CAST(ap.effective_rule AS TEXT), '-', '')"
        token_anchor = "REPLACE(CAST(:anchor AS TEXT), '-', '')"
    else:
        raise ValueError(f"Unsupported catalog database: {dialect}")
    return f"""
    WITH active_products AS (
        SELECT p.id, p.company_id, p.name, p.sku, p.pricing_rule_id,
               r.id AS effective_rule, r.version AS rule_version
        FROM products p
        LEFT JOIN pricing_rules r ON r.company_id = p.company_id AND r.id = p.pricing_rule_id
                                 AND r.archived_at IS NULL
        WHERE p.company_id = :company AND p.archived_at IS NULL
    ), material_tokens AS (
        SELECT pm.product_id, pm.material_id AS item_id,
               {token_material} || ':' || {token_dimension} || ':' || {rational} AS item
        FROM product_materials pm
        JOIN active_products ap ON ap.company_id = pm.company_id AND ap.id = pm.product_id
        JOIN units_of_measure u ON u.code = pm.unit_code
    ), stage_tokens AS (
        SELECT ps.product_id, ps.production_stage_id AS item_id,
               {token_stage} || ':' || CAST(ps.quantity AS TEXT) AS item
        FROM product_production_stages ps
        JOIN active_products ap ON ap.company_id = ps.company_id AND ap.id = ps.product_id
    ), material_signature AS MATERIALIZED (
        SELECT product_id, MAX(signature) AS signature FROM (
            SELECT product_id, {aggregate} OVER (
                       PARTITION BY product_id ORDER BY item_id
                       ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
                   ) AS signature
            FROM material_tokens
        ) ordered_materials GROUP BY product_id
    ), stage_signature AS MATERIALIZED (
        SELECT product_id, MAX(signature) AS signature FROM (
            SELECT product_id, {aggregate} OVER (
                       PARTITION BY product_id ORDER BY item_id
                       ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
                   ) AS signature
            FROM stage_tokens
        ) ordered_stages GROUP BY product_id
    ), product_signature AS MATERIALIZED (
        SELECT {token_product} AS product_key, ap.name, ap.sku, ap.pricing_rule_id,
               COALESCE(mat.signature, '') || '|' || COALESCE(stage.signature, '') || '|' ||
               COALESCE({token_rule}, '') || ':' || COALESCE(CAST(ap.rule_version AS TEXT), '') AS signature
        FROM active_products ap
        LEFT JOIN material_signature mat ON mat.product_id = ap.id
        LEFT JOIN stage_signature stage ON stage.product_id = ap.id
    )
    """, token_anchor


def _query(db, auth, tail, **params):
    dialect = db.get_bind().dialect.name
    ctes, anchor = _ctes(dialect)
    lower = "leafa_lower" if dialect == "sqlite" else "LOWER"
    statement = text(ctes + tail.replace("{anchor}", anchor).replace("{lower}", lower)).bindparams(
        bindparam("company", type_=Uuid()))
    if "anchor" in params:
        statement = statement.bindparams(bindparam("anchor", type_=Uuid()))
    return db.execute(statement, {"company": auth.company_id, **params}).mappings()


def _group_id(representative, signature):
    return f"{representative}.{sha256(signature.encode('ascii')).hexdigest()}"


def list_groups(db, auth, query):
    escaped_search = query.search.lower().replace("!", "!!").replace("%", "!%").replace("_", "!_")
    rows = _query(db, auth, """
    , grouped AS (
        SELECT signature, MIN(product_key) AS representative, COUNT(*) AS product_count
        FROM product_signature
        GROUP BY signature
        HAVING MAX(CASE WHEN :search = '%%' OR {lower}(name) LIKE :search ESCAPE '!'
                         OR {lower}(sku) LIKE :search ESCAPE '!' THEN 1 ELSE 0 END) = 1
    ), totals AS (
        SELECT COUNT(*) AS group_total, COALESCE(SUM(product_count), 0) AS total_products FROM grouped
    ), page AS (
        SELECT grouped.*, product_signature.name, product_signature.sku
        FROM grouped JOIN product_signature ON product_key = representative
        ORDER BY {lower}(name), representative
        LIMIT :page_size OFFSET :offset
    )
    SELECT page.*, totals.group_total, totals.total_products
    FROM totals LEFT JOIN page ON 1 = 1
    ORDER BY {lower}(page.name), page.representative
    """, search=f"%{escaped_search}%", page_size=query.page_size, offset=query.offset).all()
    ids = [UUID(row.representative) for row in rows if row.representative]
    products = {product.id: product for product in db.scalars(
        tenant_statement(Product, auth).where(Product.id.in_(ids)).options(selectinload(Product.pricing_rule))
    )} if ids else {}
    costs = product_costs(db, auth, list(products.values()))
    profile_record = fee_profile(db, auth)
    profile = (
        to_domain_profile(profile_record)
        if profile_record is not None
        else None
    )
    expenses: tuple[ConditionalExpense, ...] = tuple(
        parse_conditional_expense(expense.model_dump())
        for expense in query.expenses
    )
    items = []
    for row in rows:
        product = products.get(UUID(row.representative)) if row.representative else None
        if product is None:
            continue
        cost = costs[product.id]
        base = cost["exact_base_cost"]
        price = _price_result(base, product.pricing_rule, profile,)
        reason, gain = cost["reason"], None
        if reason is None:
            if price is None:
                reason = ("Selecione uma regra de preço para calcular o preço de referência."
                          if product.pricing_rule is None or product.pricing_rule.archived_at else
                          "Não foi possível calcular o preço com os dados atuais. Confira os custos e a regra de preço.")
            elif profile is None:
                reason = "Configure as taxas da sua loja para calcular o ganho estimado por venda."
            else:
                try:
                    gain = PricingEngine.simulate(base, price, query.discount, profile,
                        conditional_expenses=expenses,
                    ).settlement.gain_after_all_conditional_expenses
                except ValueError as error:
                    reason = str(error)
        items.append(dict(group_id=_group_id(row.representative, row.signature), product_id=product.id,
                          product_name=product.name, sku=product.sku, pricing_rule_id=product.pricing_rule_id,
                          product_count=row.product_count, total_cost=cost["base_cost"],
                          reference_price=money_text(price) if price is not None else None,
                          estimated_gain=money_text(gain) if gain is not None else None,
                          reason=reason))
    return dict(items=items, total=rows[0].group_total, total_products=rows[0].total_products,
                page=query.page, page_size=query.page_size, marketplace_profile_id=profile_record.id if profile_record else None,
                discount=query.discount)


def members(db, auth, group_id, params):
    try:
        raw_anchor, digest = group_id.split(".", 1)
        anchor = UUID(raw_anchor)
    except ValueError:
        raise HTTPException(404, "Agrupamento não encontrado.") from None
    rows = _query(db, auth, """
    , selected AS (
        SELECT signature FROM product_signature WHERE product_key = {anchor}
    ), matched AS MATERIALIZED (
        SELECT p.* FROM product_signature p JOIN selected s ON p.signature = s.signature
    ), totals AS (
        SELECT MIN(product_key) AS representative, MIN(signature) AS signature, COUNT(*) AS total FROM matched
    ), page AS (
        SELECT * FROM matched ORDER BY {lower}(name), product_key LIMIT :page_size OFFSET :offset
    )
    SELECT page.*, totals.representative, totals.signature AS group_signature, totals.total
    FROM totals LEFT JOIN page ON 1 = 1
    ORDER BY {lower}(page.name), page.product_key
    """, anchor=anchor, page_size=params.page_size, offset=params.offset).all()
    summary = rows[0]
    if summary.representative != anchor.hex or _group_id(anchor.hex, summary.group_signature) != f"{anchor.hex}.{digest}":
        raise HTTPException(404, "O agrupamento mudou. Atualize a lista.")
    return dict(items=[dict(id=UUID(row.product_key), name=row.name, sku=row.sku,
                            pricing_rule_id=row.pricing_rule_id) for row in rows if row.product_key],
                total=summary.total, page=params.page, page_size=params.page_size)
