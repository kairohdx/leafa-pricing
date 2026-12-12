"""Exact-ratio unit conversion; no commercial or monetary rounding here."""
from decimal import Decimal, localcontext


def convert(quantity: Decimal, source, target) -> Decimal:
    if source.dimension_id != target.dimension_id:
        raise ValueError("Unidades dimensionalmente incompatíveis.")
    numerator, denominator = quantity.as_integer_ratio()
    numerator *= source.factor_numerator * target.factor_denominator
    denominator *= source.factor_denominator * target.factor_numerator
    with localcontext() as context:
        context.prec = 50
        return Decimal(numerator) / Decimal(denominator)
