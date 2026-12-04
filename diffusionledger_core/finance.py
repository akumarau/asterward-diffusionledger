"""Finance responsibilities for the evidence engine.

Active contract behavior extracted without changing schema 2.0.
See docs/PACKAGE_DESIGN.md and docs/MODULES.md for invariants and handover.
"""

from __future__ import annotations

import copy
import math
from typing import Any, Iterable, Sequence
from .contracts import (
    CUSTOMER_CONTEXT_SOURCE,
    DataValidationError,
    SYSTEM_TEMPLATE_SOURCE,
)
from .periods import (
    _validate_date,
)
from .validation import (
    _exact_object,
    _finite_number,
    _nonempty_text,
    _valid_iso_date_text,
)


def _normalise_financial_context(context: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(context, dict):
        raise DataValidationError("financial context must be an object.")

    normalised = copy.deepcopy(context)
    aud = normalised.get("aud")
    usd = normalised.get("usd")
    exchange = normalised.get("exchange_rate")

    def validate_currency(
        value: Any,
        currency: str,
    ) -> dict[str, Any] | None:
        if value is None:
            return None
        if not isinstance(value, dict):
            raise DataValidationError(
                f"financial context '{currency}' must be an object."
            )
        try:
            amount = float(value["amount"])
        except (KeyError, TypeError, ValueError) as exc:
            raise DataValidationError(
                f"financial context '{currency}' has invalid amount."
            ) from exc
        if not math.isfinite(amount) or amount < 0:
            raise DataValidationError(
                f"financial context '{currency}' has invalid amount."
            )
        basis = str(value.get("basis", "")).strip()
        if not basis:
            raise DataValidationError(
                f"financial context '{currency}' requires a basis."
            )
        return {
            "amount": round(amount, 2),
            "basis": basis,
            "calculated_by_agent": False,
        }

    aud_value = validate_currency(aud, "aud")
    usd_value = validate_currency(usd, "usd")
    exchange_value: dict[str, Any] | None = None

    if exchange is not None:
        if not isinstance(exchange, dict):
            raise DataValidationError(
                "financial context has invalid exchange input."
            )
        try:
            rate = float(exchange["usd_per_aud"])
        except (KeyError, TypeError, ValueError) as exc:
            raise DataValidationError(
                "financial context has invalid USD per AUD rate."
            ) from exc
        if not math.isfinite(rate) or rate <= 0:
            raise DataValidationError(
                "financial context has invalid USD per AUD rate."
            )
        exchange_date = _validate_date(
            str(exchange.get("as_of_date", "")),
            "exchange_rate",
        )
        source = str(exchange.get("source", "")).strip()
        if not source:
            raise DataValidationError(
                "financial context lacks an exchange rate source."
            )
        exchange_value = {
            "usd_per_aud": round(rate, 6),
            "as_of_date": exchange_date,
            "source": source,
        }

    if aud_value is None and usd_value is None:
        raise DataValidationError(
            "financial context requires an AUD or USD amount."
        )

    if aud_value is None or usd_value is None:
        if exchange_value is None:
            raise DataValidationError(
                "financial context requires supplied exchange inputs."
            )
        try:
            rate = float(exchange["usd_per_aud"])
        except (KeyError, TypeError, ValueError) as exc:
            raise DataValidationError(
                "financial context has invalid USD per AUD rate."
            ) from exc
        if not math.isfinite(rate) or rate <= 0:
            raise DataValidationError(
                "financial context has invalid USD per AUD rate."
            )
        _validate_date(str(exchange.get("as_of_date", "")), "exchange_rate")
        source = str(exchange.get("source", "")).strip()
        if not source:
            raise DataValidationError(
                "financial context requires an exchange rate source."
            )
        if aud_value is None and usd_value is not None:
            aud_value = {
                "amount": round(usd_value["amount"] / rate, 2),
                "basis": (
                    "Agent-derived conversion using the customer-supplied "
                    "exchange rate input."
                ),
                "calculated_by_agent": True,
            }
        elif usd_value is None and aud_value is not None:
            usd_value = {
                "amount": round(aud_value["amount"] * rate, 2),
                "basis": (
                    "Agent-derived conversion using the customer-supplied "
                    "exchange rate input."
                ),
                "calculated_by_agent": True,
            }

    currency_consistency: dict[str, Any] | None = None
    if exchange_value is not None and aud_value is not None and usd_value is not None:
        aud_amount = aud_value["amount"]
        usd_amount = usd_value["amount"]
        if aud_amount == 0:
            implied_rate = None
            within_tolerance = usd_amount == 0
        else:
            implied_rate = round(usd_amount / aud_amount, 6)
            relative_difference = abs(
                implied_rate - exchange_value["usd_per_aud"]
            ) / exchange_value["usd_per_aud"]
            within_tolerance = relative_difference <= 0.02
        if not within_tolerance:
            raise DataValidationError(
                "AUD and USD values conflict with the supplied exchange rate."
            )
        currency_consistency = {
            "implied_usd_per_aud": implied_rate,
            "declared_usd_per_aud": exchange_value["usd_per_aud"],
            "within_two_percent": True,
        }

    normalised["aud"] = aud_value
    normalised["usd"] = usd_value
    normalised["exchange_rate"] = exchange_value
    normalised["currency_consistency"] = currency_consistency
    normalised["verified_by_agent"] = False
    return normalised


def _valid_currency(value: Any) -> bool:
    return (
        _exact_object(value, {"amount", "basis", "calculated_by_agent"})
        and _finite_number(value["amount"], 0.0)
        and _nonempty_text(value["basis"], 500)
        and isinstance(value["calculated_by_agent"], bool)
    )


def _valid_financial_context(value: Any) -> bool:
    fields = {
        "status",
        "aud",
        "usd",
        "exchange_rate",
        "currency_consistency",
        "verified_by_agent",
    }
    if (
        not _exact_object(value, fields)
        or not _nonempty_text(value["status"], 500)
        or not _valid_currency(value["aud"])
        or not _valid_currency(value["usd"])
        or value["verified_by_agent"] is not False
    ):
        return False
    aud = value["aud"]
    usd = value["usd"]
    if aud["calculated_by_agent"] and usd["calculated_by_agent"]:
        return False

    exchange = value["exchange_rate"]
    consistency = value["currency_consistency"]
    if exchange is None:
        return (
            consistency is None
            and not aud["calculated_by_agent"]
            and not usd["calculated_by_agent"]
        )
    if (
        not _exact_object(
            exchange,
            {"usd_per_aud", "as_of_date", "source"},
        )
        or not _finite_number(exchange["usd_per_aud"], 0.0)
        or exchange["usd_per_aud"] <= 0
        or not _valid_iso_date_text(exchange["as_of_date"])
        or not _nonempty_text(exchange["source"], 500)
        or not _exact_object(
            consistency,
            {
                "implied_usd_per_aud",
                "declared_usd_per_aud",
                "within_two_percent",
            },
        )
        or consistency["within_two_percent"] is not True
        or consistency["declared_usd_per_aud"] != exchange["usd_per_aud"]
    ):
        return False

    if aud["amount"] == 0:
        implied_rate = None
        within_tolerance = usd["amount"] == 0
    else:
        implied_rate = round(usd["amount"] / aud["amount"], 6)
        within_tolerance = (
            abs(implied_rate - exchange["usd_per_aud"])
            / exchange["usd_per_aud"]
            <= 0.02
        )
    if (
        consistency["implied_usd_per_aud"] != implied_rate
        or not within_tolerance
    ):
        return False
    if aud["calculated_by_agent"]:
        return (
            aud["amount"] == round(usd["amount"] / exchange["usd_per_aud"], 2)
            and aud["basis"].startswith("Agent-derived conversion")
        )
    if usd["calculated_by_agent"]:
        return (
            usd["amount"] == round(aud["amount"] * exchange["usd_per_aud"], 2)
            and usd["basis"].startswith("Agent-derived conversion")
        )
    return True


def _financial_values(plan: dict[str, Any]) -> dict[str, Any]:
    financial = plan["financial_context"]
    result: dict[str, Any] = {
        "aud": None,
        "usd": None,
        "exchange_rate": None,
        "currency_consistency": copy.deepcopy(financial["currency_consistency"]),
        "verified_by_system": False,
    }
    for currency in ("aud", "usd"):
        value = financial[currency]
        if value is not None:
            result[currency] = {
                "amount": value["amount"],
                "source": (
                    SYSTEM_TEMPLATE_SOURCE
                    if value["calculated_by_agent"]
                    else CUSTOMER_CONTEXT_SOURCE
                ),
                "derivation": (
                    "exchange_rate_conversion"
                    if value["calculated_by_agent"]
                    else "supplied_value"
                ),
            }
    exchange = financial["exchange_rate"]
    if exchange is not None:
        result["exchange_rate"] = {
            "usd_per_aud": exchange["usd_per_aud"],
            "as_of_date": exchange["as_of_date"],
            "source": CUSTOMER_CONTEXT_SOURCE,
        }
    if not _valid_financial_values(result):
        raise DataValidationError("financial context cannot be canonically derived.")
    return result


def _valid_financial_values(financial: Any) -> bool:
    """Validate the single-root currency derivation used by build and verify."""
    if not _exact_object(
        financial,
        {
            "aud",
            "usd",
            "exchange_rate",
            "currency_consistency",
            "verified_by_system",
        },
    ) or financial["verified_by_system"] is not False:
        return False

    supplied: list[str] = []
    derived: list[str] = []
    for currency in ("aud", "usd"):
        item = financial[currency]
        if (
            not _exact_object(item, {"amount", "source", "derivation"})
            or not isinstance(item["amount"], float)
            or not _finite_number(item["amount"], 0.0)
            or item["amount"] != round(item["amount"], 2)
        ):
            return False
        label = (item["source"], item["derivation"])
        if label == (CUSTOMER_CONTEXT_SOURCE, "supplied_value"):
            supplied.append(currency)
        elif label == (SYSTEM_TEMPLATE_SOURCE, "exchange_rate_conversion"):
            derived.append(currency)
        else:
            return False

    if not supplied or len(derived) > 1:
        return False

    exchange = financial["exchange_rate"]
    if exchange is None:
        return not derived and financial["currency_consistency"] is None
    if (
        not _exact_object(exchange, {"usd_per_aud", "as_of_date", "source"})
        or not isinstance(exchange["usd_per_aud"], float)
        or not _finite_number(exchange["usd_per_aud"], 0.0)
        or exchange["usd_per_aud"] <= 0
        or exchange["usd_per_aud"] != round(exchange["usd_per_aud"], 6)
        or not _valid_iso_date_text(exchange["as_of_date"])
        or exchange["source"] != CUSTOMER_CONTEXT_SOURCE
    ):
        return False

    aud_amount = financial["aud"]["amount"]
    usd_amount = financial["usd"]["amount"]
    rate = exchange["usd_per_aud"]
    if derived == ["aud"] and aud_amount != round(usd_amount / rate, 2):
        return False
    if derived == ["usd"] and usd_amount != round(aud_amount * rate, 2):
        return False

    implied_rate = None if aud_amount == 0 else round(usd_amount / aud_amount, 6)
    within_tolerance = (
        usd_amount == 0
        if aud_amount == 0
        else abs(implied_rate - rate) / rate <= 0.02
    )
    return within_tolerance and financial["currency_consistency"] == {
        "implied_usd_per_aud": implied_rate,
        "declared_usd_per_aud": rate,
        "within_two_percent": True,
    }
