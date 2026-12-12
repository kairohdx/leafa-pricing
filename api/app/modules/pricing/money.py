from decimal import (
    Decimal,
    InvalidOperation,
    ROUND_CEILING,
    ROUND_HALF_UP,
    localcontext,
)


MAX_MONEY = Decimal("92233720368547758.07")


def _parse_decimal(value: object) -> Decimal:
    if isinstance(value, (float, bool)) or not isinstance(
        value, (str, int, Decimal)
    ):
        raise ValueError(
            "Informe valores decimais como texto ou inteiro."
        )

    try:
        result = Decimal(value)
    except (InvalidOperation, ValueError):
        raise ValueError("Valor decimal inválido.") from None

    return result


def decimal(value: object) -> Decimal:
    result = _parse_decimal(value)
    exponent = result.as_tuple().exponent

    if (
        not result.is_finite()
        or result < 0
        or result > MAX_MONEY
        or not isinstance(exponent, int)
        or exponent < -12
    ):
        raise ValueError(
            "Valor deve ser finito, não negativo, "
            "até 12 casas e dentro do limite monetário."
        )

    return result


def calculated_decimal(value: object) -> Decimal:
    result = _parse_decimal(value)
    if not result.is_finite() or result < 0 or result > MAX_MONEY:
        raise ValueError("Valor monetário calculado inválido.")
    return result


def money_round(value: Decimal | str | int) -> Decimal:
    with localcontext() as context:
        context.prec = 60
        return Decimal(value).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP,
        )


def money_text(value: Decimal | str | int) -> str:
    return format(money_round(value), ".2f")


def commercial_round(value: Decimal, policy: str) -> Decimal:
    if policy == "none":
        return value.quantize(
            Decimal("0.01"),
            rounding=ROUND_CEILING,
        )

    if policy == "integer":
        return value.to_integral_value(
            rounding=ROUND_CEILING,
        ).quantize(Decimal("0.01"))

    if policy not in ("ending_90", "ending_99"):
        raise ValueError("Arredondamento inválido.")

    minimum = value.quantize(Decimal("0.01"), rounding=ROUND_CEILING)
    whole = minimum // 1
    cents = minimum - whole
    ending = Decimal("0.90") if policy == "ending_90" else Decimal("0.99")
    return whole + ending if cents < ending else minimum
