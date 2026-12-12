from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from app.modules.pricing.money import decimal


RoundingPolicy = Literal[
    "none",
    "integer",
    "ending_90",
    "ending_99",
]

StrategyKey = Literal[
    "markup_percent",
    "target_margin",
    "margin_fees",
    "markup_fees",
    "cost_multiplier",
    "fixed_addition",
    "fixed_gain",
]

CommercialStrategy = Literal[
    "margin_fees",
    "markup_fees",
]

FeeSource = Literal["manual", "profile"]

GoalType = Literal["fixed", "markup_percent"]

ROUNDING_POLICIES: tuple[RoundingPolicy, ...] = (
    "none",
    "integer",
    "ending_90",
    "ending_99",
)


def _require_decimal(value: object, name: str) -> Decimal:
    if not isinstance(value, Decimal):
        raise ValueError(f"{name} deve ser Decimal.")
    return decimal(value)


def validate_rounding_policy(value: object) -> RoundingPolicy:
    if not isinstance(value, str):
        raise ValueError("Arredondamento inválido.")
    if value == "none":
        return "none"
    if value == "integer":
        return "integer"
    if value == "ending_90":
        return "ending_90"
    if value == "ending_99":
        return "ending_99"
    raise ValueError("Arredondamento inválido.")


def _require_margin_below_100(value: Decimal) -> None:
    if value >= 100:
        raise ValueError("Margem deve ser menor que 100%.")


@dataclass(frozen=True, slots=True)
class FeeBand:
    minimum_price: Decimal
    maximum_price: Decimal | None
    commission_percent: Decimal
    fixed_fee: Decimal

    def __post_init__(self) -> None:
        minimum = _require_decimal(self.minimum_price, "minimum_price")
        _require_decimal(self.commission_percent, "commission_percent")
        _require_decimal(self.fixed_fee, "fixed_fee")

        if self.maximum_price is not None:
            maximum = _require_decimal(
                self.maximum_price,
                "maximum_price",
            )
            if maximum <= minimum:
                raise ValueError(
                    "O limite máximo deve ser maior que o mínimo."
                )


@dataclass(frozen=True, slots=True)
class FeeProfile:
    bands: tuple[FeeBand, ...]
    mandatory_percent: Decimal = Decimal(0)
    mandatory_fixed_fee: Decimal = Decimal(0)
    mandatory_percent_cap: Decimal | None = None

    def __post_init__(self) -> None:
        required_rate = _require_decimal(
            self.mandatory_percent,
            "mandatory_percent",
        )
        _require_decimal(
            self.mandatory_fixed_fee,
            "mandatory_fixed_fee",
        )
        if self.mandatory_percent_cap is not None:
            _require_decimal(
                self.mandatory_percent_cap,
                "mandatory_percent_cap",
            )

        if not isinstance(self.bands, tuple) or any(
            not isinstance(band, FeeBand)
            for band in self.bands
        ):
            raise ValueError("Faixas comerciais devem ser uma tupla de FeeBand.")
        if not self.bands:
            raise ValueError("Perfil sem faixas de taxas.")

        ordered = tuple(
            sorted(self.bands, key=lambda band: band.minimum_price)
        )
        if ordered[0].minimum_price != 0:
            raise ValueError("Faixas devem começar em zero.")

        for index, band in enumerate(ordered):
            if band.commission_percent + required_rate >= 100:
                raise ValueError(
                    "Taxas percentuais combinadas devem ser menores que 100%."
                )

            last = index == len(ordered) - 1
            upper = band.maximum_price
            if last != (upper is None):
                raise ValueError(
                    "A última faixa deve ser aberta e as anteriores limitadas."
                )

            if upper is not None:
                next_band = ordered[index + 1]
                if upper != next_band.minimum_price:
                    raise ValueError(
                        "Faixas devem ser contíguas e crescentes."
                    )

        object.__setattr__(self, "bands", ordered)


@dataclass(frozen=True, slots=True)
class ConditionalExpense:
    name: str
    percent: Decimal = Decimal(0)
    fixed_amount: Decimal = Decimal(0)
    percent_cap: Decimal | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str):
            raise ValueError("Nome da despesa deve ser texto.")
        _require_decimal(self.percent, "percent")
        _require_decimal(self.fixed_amount, "fixed_amount")
        if self.percent_cap is not None:
            _require_decimal(self.percent_cap, "percent_cap")


@dataclass(frozen=True, slots=True)
class MarkupPercentParameters:
    percentage: Decimal
    rounding: RoundingPolicy = "none"

    def __post_init__(self) -> None:
        _require_decimal(self.percentage, "percentage")
        validate_rounding_policy(self.rounding)


@dataclass(frozen=True, slots=True)
class TargetMarginParameters:
    margin: Decimal
    rounding: RoundingPolicy = "none"

    def __post_init__(self) -> None:
        margin = _require_decimal(self.margin, "margin")
        _require_margin_below_100(margin)
        validate_rounding_policy(self.rounding)


@dataclass(frozen=True, slots=True)
class ManualMarginFeesParameters:
    margin: Decimal
    fees: Decimal
    fixed_cost: Decimal
    rounding: RoundingPolicy = "none"

    def __post_init__(self) -> None:
        margin = _require_decimal(self.margin, "margin")
        fees = _require_decimal(self.fees, "fees")
        _require_decimal(self.fixed_cost, "fixed_cost")
        _require_margin_below_100(margin)
        if margin + fees >= 100:
            raise ValueError("Margem mais taxas deve ser menor que 100%.")
        validate_rounding_policy(self.rounding)


@dataclass(frozen=True, slots=True)
class ProfileMarginFeesParameters:
    margin: Decimal
    rounding: RoundingPolicy = "none"

    def __post_init__(self) -> None:
        margin = _require_decimal(self.margin, "margin")
        _require_margin_below_100(margin)
        validate_rounding_policy(self.rounding)


@dataclass(frozen=True, slots=True)
class MarkupFeesParameters:
    percentage: Decimal
    rounding: RoundingPolicy = "none"

    def __post_init__(self) -> None:
        _require_decimal(self.percentage, "percentage")
        validate_rounding_policy(self.rounding)


@dataclass(frozen=True, slots=True)
class CostMultiplierParameters:
    multiplier: Decimal
    rounding: RoundingPolicy = "none"

    def __post_init__(self) -> None:
        multiplier = _require_decimal(self.multiplier, "multiplier")
        if multiplier == 0:
            raise ValueError("Multiplicador deve ser maior que zero.")
        validate_rounding_policy(self.rounding)


@dataclass(frozen=True, slots=True)
class FixedAdditionParameters:
    addition: Decimal
    rounding: RoundingPolicy = "none"

    def __post_init__(self) -> None:
        _require_decimal(self.addition, "addition")
        validate_rounding_policy(self.rounding)


@dataclass(frozen=True, slots=True)
class FixedGainParameters:
    gain: Decimal
    rounding: RoundingPolicy = "none"

    def __post_init__(self) -> None:
        _require_decimal(self.gain, "gain")
        validate_rounding_policy(self.rounding)


StrategyParameters = (
    MarkupPercentParameters
    | TargetMarginParameters
    | ManualMarginFeesParameters
    | ProfileMarginFeesParameters
    | MarkupFeesParameters
    | CostMultiplierParameters
    | FixedAdditionParameters
    | FixedGainParameters
)


def strategy_key_for(parameters: StrategyParameters) -> StrategyKey:
    if isinstance(parameters, MarkupPercentParameters):
        return "markup_percent"
    if isinstance(parameters, TargetMarginParameters):
        return "target_margin"
    if isinstance(parameters, (ManualMarginFeesParameters, ProfileMarginFeesParameters)):
        return "margin_fees"
    if isinstance(parameters, MarkupFeesParameters):
        return "markup_fees"
    if isinstance(parameters, CostMultiplierParameters):
        return "cost_multiplier"
    if isinstance(parameters, FixedAdditionParameters):
        return "fixed_addition"
    if isinstance(parameters, FixedGainParameters):
        return "fixed_gain"
    raise ValueError("Parâmetros de precificação inválidos.")


@dataclass(frozen=True, slots=True)
class FeeBandBounds:
    minimum_price: Decimal
    maximum_price: Decimal | None


@dataclass(frozen=True, slots=True)
class ConditionalExpenseResult:
    name: str
    amount: Decimal
    gain_after_expense: Decimal


@dataclass(frozen=True, slots=True)
class SettlementResult:
    effective_price: Decimal
    fee_band: FeeBandBounds
    commission: Decimal
    fixed_fee: Decimal
    mandatory_percent_fee: Decimal
    mandatory_fixed_fee: Decimal
    total_fees: Decimal
    estimated_receipt: Decimal
    estimated_gain: Decimal
    total_fees_with_conditional_expenses: Decimal
    conditional_expenses: tuple[ConditionalExpenseResult, ...]
    conditional_expenses_total: Decimal
    gain_after_all_conditional_expenses: Decimal


@dataclass(frozen=True, slots=True)
class SimulationResult:
    announced_price: Decimal
    discount_percent: Decimal
    settlement: SettlementResult


@dataclass(frozen=True, slots=True)
class SimplePricingDetails:
    rounding: RoundingPolicy
    fees_amount: Decimal
    resulting_margin_percent: Decimal | None


@dataclass(frozen=True, slots=True)
class CommercialPricingDetails:
    rounding: RoundingPolicy
    fees_amount: Decimal
    total_cost: Decimal
    estimated_gain: Decimal
    target_gain: Decimal
    resulting_margin_percent: Decimal | None
    resulting_markup_percent: Decimal | None
    fee_band: FeeBandBounds


PricingDetails = SimplePricingDetails | CommercialPricingDetails


@dataclass(frozen=True, slots=True)
class AvailablePricingResult:
    base_cost: Decimal
    parameters: StrategyParameters
    price_before_adjustment: Decimal
    suggested_price: Decimal
    adjustment: Decimal
    details: PricingDetails


@dataclass(frozen=True, slots=True)
class UnavailablePricingResult:
    base_cost: Decimal | None
    parameters: StrategyParameters
    reason: str


PricingResult = AvailablePricingResult | UnavailablePricingResult


@dataclass(frozen=True, slots=True)
class MinimumPriceAvailable:
    goal_type: GoalType
    goal_value: Decimal
    target_gain: Decimal
    discount_percent: Decimal
    announced_price: Decimal
    regular: SimulationResult
    promotion: SimulationResult


@dataclass(frozen=True, slots=True)
class MinimumPriceUnavailable:
    reason: str
    target_gain: Decimal


MinimumAnnouncedPriceResult = MinimumPriceAvailable | MinimumPriceUnavailable


@dataclass(frozen=True, slots=True)
class MaximumDiscountAvailable:
    goal_type: GoalType
    target_gain: Decimal
    maximum_discount_percent: Decimal
    simulation: SimulationResult


@dataclass(frozen=True, slots=True)
class MaximumDiscountUnavailable:
    reason: str
    target_gain: Decimal


MaximumDiscountResult = MaximumDiscountAvailable | MaximumDiscountUnavailable
