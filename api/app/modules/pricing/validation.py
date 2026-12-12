from collections.abc import Mapping
from collections.abc import Sequence
from decimal import Decimal
from app.modules.pricing.domain import (
    ConditionalExpense,
    CostMultiplierParameters,
    FeeSource,
    FeeBand,
    FeeProfile,
    FixedAdditionParameters,
    ManualMarginFeesParameters,
    MarkupFeesParameters,
    MarkupPercentParameters,
    ProfileMarginFeesParameters,
    StrategyParameters,
    TargetMarginParameters,
    validate_rounding_policy,
)
from app.modules.pricing.money import decimal



def parse_fee_band(data: Mapping[str, object]) -> FeeBand:
    maximum = data["maximum_price"]

    return FeeBand(
        minimum_price=decimal(data["minimum_price"]),
        maximum_price=(
            decimal(maximum) if maximum is not None else None
        ),
        commission_percent=decimal(data["commission_percent"]),
        fixed_fee=decimal(data["fixed_fee"]),
    )


def parse_conditional_expense(
    data: Mapping[str, object],
) -> ConditionalExpense:
    cap = data.get("percent_cap")

    return ConditionalExpense(
        name=str(data.get("name")),
        percent=decimal(data.get("percent", 0)),
        fixed_amount=decimal(data.get("fixed_amount", 0)),
        percent_cap=decimal(cap) if cap is not None else None,
    )


def parse_fee_bands(data: object) -> tuple[FeeBand, ...]:
    if not isinstance(data, (list, tuple)):
        raise ValueError("Faixas comerciais inválidas.")

    bands: list[FeeBand] = []

    for item in data:
        if not isinstance(item, Mapping):
            raise ValueError("Faixa comercial inválida.")

        bands.append(parse_fee_band(item))

    return tuple(bands)


def parse_fee_profile(
    data: Mapping[str, object],
) -> FeeProfile:
    cap = data.get("mandatory_percent_cap")

    return FeeProfile(
        bands=parse_fee_bands(data["bands"]),
        mandatory_percent=decimal(
            data["mandatory_percent"]
        ),
        mandatory_fixed_fee=decimal(
            data["mandatory_fixed_fee"]
        ),
        mandatory_percent_cap=(
            decimal(cap) if cap is not None else None
        ),
    )


def parse_strategy_parameters(
    strategy: str,
    data: Mapping[str, object],
) -> StrategyParameters:
    if not isinstance(data, Mapping):
        raise ValueError("Parâmetros inválidos.")

    if strategy == "markup_percent":
        _require_parameter_keys(data, {"percentage"}, {"rounding"})
        return MarkupPercentParameters(
            percentage=decimal(data["percentage"]),
            rounding=validate_rounding_policy(
                data.get("rounding", "none")
            ),
        )

    if strategy == "target_margin":
        _require_parameter_keys(data, {"margin"}, {"rounding"})
        return TargetMarginParameters(
            margin=decimal(data["margin"]),
            rounding=validate_rounding_policy(
                data.get("rounding", "none")
            ),
        )

    if strategy == "margin_fees":
        fee_source = _parse_fee_source(data.get("fee_source", "manual"))
        optional = {"fee_source", "rounding"}
        if fee_source == "manual":
            _require_parameter_keys(
                data,
                {"margin", "fees", "fixed_cost"},
                optional,
            )
            return ManualMarginFeesParameters(
                margin=decimal(data["margin"]),
                fees=decimal(data["fees"]),
                fixed_cost=decimal(data["fixed_cost"]),
                rounding=validate_rounding_policy(
                    data.get("rounding", "none")
                ),
                fee_source=fee_source,
            )

        _require_parameter_keys(data, {"margin"}, optional)
        return ProfileMarginFeesParameters(
            margin=decimal(data["margin"]),
            rounding=validate_rounding_policy(
                data.get("rounding", "none")
            ),
            fee_source=fee_source,
        )

    if strategy == "markup_fees":
        _require_parameter_keys(data, {"percentage"}, {"rounding"})
        return MarkupFeesParameters(
            percentage=decimal(data["percentage"]),
            rounding=validate_rounding_policy(
                data.get("rounding", "none")
            ),
        )

    if strategy == "cost_multiplier":
        _require_parameter_keys(data, {"multiplier"}, {"rounding"})
        return CostMultiplierParameters(
            multiplier=decimal(data["multiplier"]),
            rounding=validate_rounding_policy(
                data.get("rounding", "none")
            ),
        )

    if strategy == "fixed_addition":
        _require_parameter_keys(data, {"addition"}, {"rounding"})
        return FixedAdditionParameters(
            addition=decimal(data["addition"]),
            rounding=validate_rounding_policy(
                data.get("rounding", "none")
            ),
        )

    raise ValueError("Estratégia desconhecida.")


def serialize_strategy_parameters(
    parameters: StrategyParameters,
) -> dict[str, str]:
    serialized: dict[str, str]
    match parameters:
        case MarkupPercentParameters(percentage=percentage, rounding=rounding):
            serialized = {"percentage": str(percentage)}
        case TargetMarginParameters(margin=margin, rounding=rounding):
            serialized = {"margin": str(margin)}
        case ManualMarginFeesParameters(
            margin=margin,
            fees=fees,
            fixed_cost=fixed_cost,
            fee_source=fee_source,
            rounding=rounding,
        ):
            serialized = {
                "margin": str(margin),
                "fees": str(fees),
                "fixed_cost": str(fixed_cost),
                "fee_source": fee_source,
            }
        case ProfileMarginFeesParameters(
            margin=margin,
            fee_source=fee_source,
            rounding=rounding,
        ):
            serialized = {
                "margin": str(margin),
                "fee_source": fee_source,
            }
        case MarkupFeesParameters(percentage=percentage, rounding=rounding):
            serialized = {"percentage": str(percentage)}
        case CostMultiplierParameters(multiplier=multiplier, rounding=rounding):
            serialized = {"multiplier": str(multiplier)}
        case FixedAdditionParameters(addition=addition, rounding=rounding):
            serialized = {"addition": str(addition)}
    serialized["rounding"] = rounding
    return serialized


def _require_parameter_keys(
    data: Mapping[str, object],
    required: set[str],
    optional: set[str],
) -> None:
    if required - data.keys() or data.keys() - required - optional:
        raise ValueError(
            "Parâmetros obrigatórios: "
            + ", ".join(sorted(required))
            + "; opcionais: "
            + ", ".join(sorted(optional))
        )


def _parse_fee_source(value: object) -> FeeSource:
    if value == "manual":
        return "manual"
    if value == "profile":
        return "profile"
    raise ValueError("Origem das taxas inválida.")


def select_fee_band(
    bands: Sequence[FeeBand],
    price: Decimal,
) -> FeeBand:
    for band in bands:
        if price < band.minimum_price:
            continue

        maximum = band.maximum_price

        if maximum is None or price < maximum:
            return band

    raise ValueError(
        "Nenhuma faixa de taxa cobre o preço efetivo."
    )
