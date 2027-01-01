"""Schema-led binding of bounded scenario quantities.

This module parses requests only. The deterministic model still owns the run.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re

from analyst_context import ABSOLUTE_TIME

SMALL = dict(zip("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                 "fifteen sixteen seventeen eighteen nineteen".split(), range(20)))
TENS = dict(zip("twenty thirty forty fifty sixty seventy eighty ninety".split(), range(20, 100, 10)))
SCALES = {"thousand": 1_000, "million": 1_000_000}
NUMBER_WORDS = r"(?:no|" + "|".join((*SMALL, *TENS, "hundred", *SCALES)) + r")"
WORDS = NUMBER_WORDS + r"(?:(?:[\s-]+(?:and\s+)?)" + NUMBER_WORDS + r"){0,7}"
DIGITS = r"\d+(?:[,.]\d+)*"
NUMBER = rf"(?:[+-]?{DIGITS}(?:\s+(?:thousand|million))?|(?:minus\s+|negative\s+|plus\s+)?{WORDS})"
LEFT = r"(?<![\w./])"
RIGHT = r"(?!\w|[,.]\d)"
CURRENCY = r"(?:usd|eur|gbp|cad|aud|dkk|us\s+dollars?|dollars?|euros?|pounds?|\$|€|£)"
DIMENSION = (r"(?:(?:mwh|kwh|mw|kw|kilowatts?|watts?|w|minutes?|mins?|hours?|hrs?|days?|weeks?|kilograms?|kg|"
             r"metric\s+(?:tons?|tonnes?)|tonnes?|tons?|percent|per\s+cent)\b|%)")
UNIT = rf"(?:{CURRENCY}|{DIMENSION})"
QUANTITY = rf"{LEFT}(?:(?P<currency>{CURRENCY})\s*)?(?P<number>{NUMBER}){RIGHT}"
QUALIFIED = rf"{QUANTITY}(?:\s*(?P<unit>{UNIT}))?"
ASSIGN = r"(?:\s*(?:=|:)\s*|\s+(?:(?:is|are|of|at|to|equals?|stands at|is set to)\s+)?)"
CHANGE = (r"decreas(?:e|es|ed)|reduc(?:e|es|ed)|fall(?:s|en)?|drops?|lower(?:s|ed)?|cut(?:s)?|"
          r"increas(?:e|es|ed)|ris(?:e|es|en)|grow(?:s|n)?|rais(?:e|es|ed)|boost(?:s|ed)?|"
          r"halv(?:e|es|ed)|doubl(?:e|es|ed)")
DOWN = re.compile(r"\b(?:decreas\w*|reduc\w*|fall\w*|drop\w*|lower\w*|cut\w*)\b")

_LABELS = {
    "people": r"people(?:\s+(?:needing|in need of)\s+shelter)?|evacuees|displaced people",
    "passengers": r"passengers|travel(?:l)?ers|riders",
    "days": r"days?|outage duration|outage horizon",
    "hours": r"hours?|service window|duration",
    "existing_beds": (r"(?:existing|normal|available|open|baseline)\s+(?:shelter\s+)?beds|"
                      r"beds\s+(?:are\s+)?(?:(?:already|currently)\s+)?(?:available|open|exist)"),
    "reserve_beds": r"reserve\s+beds|beds\s+in\s+reserve",
    "mutual_aid_beds": r"(?:mutual[\s-]aid|aid)\s+beds",
    "initial_queue": r"queue|backlog|vessels\s+already\s+waiting",
    "arrivals_per_day": r"new\s+vessels\s+daily|ships\s+arrive|incoming\s+vessels|daily\s+(?:arrivals|incoming ships)",
    "extra_capacity": r"extra[\s-]shift(?:\s+capacity)?|extra\s+(?:berth\s+)?slots",
    "divert_per_day": r"can\s+divert|(?:vessels\s+)?diverted\s+daily|daily\s+diversions",
    "demand": r"(?:kw\s+)?(?:demand|load)|electric(?:ity|al)\s+demand",
    "initial_charge": r"(?:kwh\s+)?battery|kwh\s+of\s+usable\s+storage|usable\s+storage|usable\s+battery|battery\s+charge",
    "grid_supply": r"(?:kw\s+)?grid\s+supply|grid\s+power",
    "recharge_power": r"(?:kw\s+)?independent\s+charging(?:\s+supply)?|charging\s+connection\s+offers|recharg(?:e|ing)\s+power",
    "lease_power": r"(?:kw\s+)?(?:of\s+)?(?:offered\s+)?temporary\s+supply|leased\s+power|(?:a\s+)?lease",
    "required_tonnes": (r"tonnes\s+of\s+(?:civilian|relief)\s+supplies|tonne[\s-]request|"
                        r"requested\s+(?:cargo|tonnage)|cargo\s+demand"),
    "trip_capacity": r"tonnes\s+each|tonne[\s-](?:relief\s+)?trips?|payload\s+per\s+trip",
    "local_trips": r"local\s+trips|scheduled\s+trips|(?:trips\s+)?are\s+local",
    "contract_trips": r"contract\s+trips|supplemental\s+trips",
    "detour_capacity": r"detour\s+seats|detour\s+capacity",
    "shuttle_capacity": r"shuttle\s+seats|shuttle\s+capacity",
    "stock": r"inventory\s+lots|lots\s+in\s+stock|stock|existing",
    "capacity": r"eligible\s+backup(?:\s+lots)?|backup\s+(?:lots|capacity)|lot[\s-]backup\s+cap|available\s+capacity",
    "budget": r"(?:(?:new|incremental|response|operating|committed|additional|extra|total)\s+)*budget|spending\s+cap|funding",
}

_UNIT_KEY = {
    "kw": ("power", 1000), "kilowatt": ("power", 1000), "kilowatts": ("power", 1000), "mw": ("power", 1_000_000),
    "w": ("power", 1), "watt": ("power", 1), "watts": ("power", 1),
    "kwh": ("energy", 1_000), "mwh": ("energy", 1_000_000),
    "minute": ("duration", 1), "minutes": ("duration", 1), "min": ("duration", 1), "mins": ("duration", 1),
    "hr": ("duration", 60), "hrs": ("duration", 60), "hour": ("duration", 60), "hours": ("duration", 60),
    "day": ("duration", 1440), "days": ("duration", 1440),
    "week": ("duration", 10080), "weeks": ("duration", 10080),
    "kg": ("mass", 1), "kilogram": ("mass", 1), "kilograms": ("mass", 1),
    "metric ton": ("mass", 1000), "metric tons": ("mass", 1000), "metric tonne": ("mass", 1000),
    "metric tonnes": ("mass", 1000), "tonne": ("mass", 1000), "tonnes": ("mass", 1000),
    "usd": ("currency", 1), "$": ("currency", 1), "dollar": ("currency", 1), "dollars": ("currency", 1),
    "us dollar": ("currency", 1), "us dollars": ("currency", 1),
}

INTENT = re.compile(r"\b(?:simulat\w*|scenario|what if|what changes if|alternatives?|recommendation|options under|"
                    r"assessment change)\b")


class Clarification(ValueError):
    """A request cannot safely be turned into typed assumptions."""

    def __init__(self, message, fields=()):
        super().__init__(message)
        self.fields = list(fields)


def _anchor(model_id, name, field):
    aliases = field.get("aliases") or ()
    labels = {name.replace("_", " "), str(field.get("label") or name).casefold(),
              *(item.casefold() for item in aliases if isinstance(item, str))}
    expressions = [r"[\s_-]+".join(re.escape(piece) for piece in label.split())
                   for label in sorted(labels, key=len, reverse=True)]
    if name in _LABELS:
        expressions.append(_LABELS[name])
    if name == "base_capacity":
        expressions.append(r"daily\s+berths|normal\s+handling|can\s+berth\s+normally" if
                           model_id == "port-congestion" else r"existing\s+seats|normal\s+seats|operating\s+seats")
    if name == "days" and model_id == "manufacturing-inventory":
        expressions.append(r"duration")
    return r"\b(?:" + "|".join(expressions) + r")\b"


def _decimal_token(raw):
    if match := re.fullmatch(rf"([+-]?{DIGITS})\s+(thousand|million)", raw):
        return _decimal_token(match[1]) * SCALES[match[2]]
    if re.fullmatch(rf"[+-]?{DIGITS}", raw):
        # A single three-digit group is a thousands group. Mixed separators
        # take the final separator as decimal and require proper grouping.
        sign = "-" if raw.startswith("-") else ""
        number = raw.lstrip("+-")
        if re.fullmatch(r"\d{1,3}(?:,\d{3})+", number) or re.fullmatch(r"\d{1,3}(?:\.\d{3}){2,}", number):
            return Decimal(sign + re.sub(r"[,.]", "", number))
        if "," in number and "." in number:
            split_at = max(number.rindex(","), number.rindex("."))
            integer, fraction = number[:split_at], number[split_at + 1:]
            thousands = "," if number[split_at] == "." else "."
            if not re.fullmatch(rf"\d{{1,3}}(?:{re.escape(thousands)}\d{{3}})+", integer):
                raise Clarification("Use a consistent decimal or thousands separator.")
            return Decimal(sign + integer.replace(thousands, "") + "." + fraction)
        if number.count(",") + number.count(".") > 1:
            raise Clarification("Use a consistent decimal or thousands separator.")
        return Decimal(sign + number.replace(",", "."))

    tokens = re.split(r"[\s-]+", raw)
    direction = -1 if tokens[0] in {"negative", "minus"} else 1
    if tokens[0] in {"negative", "minus", "plus"}:
        tokens.pop(0)
    if tokens == ["no"]:
        return Decimal(0)
    total, current, prior = 0, 0, None
    for word in tokens:
        if word in SMALL or word in TENS:
            if prior in SMALL or (prior in TENS and word not in SMALL) or (
                    prior in TENS and word in SMALL and not 0 < SMALL[word] < 10):
                raise Clarification("Give one written number for each input.")
            current += (SMALL | TENS)[word]
        elif word == "hundred" and 1 <= current <= 9:
            current *= 100
        elif word in SCALES and current:
            if total and total < SCALES[word]:
                raise Clarification("Write large number groups in descending order.")
            total += current * SCALES[word]
            current = 0
        elif word != "and":
            raise Clarification("Write a complete number or enter it as digits.")
        prior = word
    return Decimal(direction * (total + current))


def _checked(name, field, number, unit):
    field_unit = field.get("unit", "").casefold().partition("/")[0]
    display = field.get("label", name)
    if unit:
        input_unit = _UNIT_KEY.get(unit.casefold())
        output_unit = _UNIT_KEY.get(field_unit)
        if not input_unit or not output_unit or input_unit[0] != output_unit[0]:
            raise Clarification(f"{display} requires {field.get('unit', 'the model unit')}.", (name,))
        number = number * input_unit[1] / output_unit[1]
    if not number.is_finite() or number != number.to_integral_value():
        raise Clarification(f"{display} requires a whole number in {field.get('unit', 'the model unit')}.", (name,))
    if not field.get("min", 0) <= number <= field.get("max", 100_000_000):
        raise Clarification(f"{display} is outside the model range {field.get('min')} to {field.get('max')}.", (name,))
    return int(number)


def _base_patterns(anchor, name, model):
    qualified = QUALIFIED if name not in {"days", "hours", "required_tonnes", "trip_capacity"} else QUANTITY
    # An amount next to a label belongs to that field; a currency amount
    # without a label is treated as a separate pattern below.
    patterns = [
        (rf"{anchor}{ASSIGN}{QUALIFIED}", "explicit"),
        (rf"{qualified}[\s-]+{anchor}", "explicit"),
        (rf"{anchor}\s+(?:{CHANGE})\s+by\s+{QUALIFIED}", "relative"),
        (rf"\b(?:{CHANGE})\s+(?:the\s+)?{anchor}\s+by\s+{QUALIFIED}", "relative"),
        (rf"\b(?P<operation>halve|double)\s+(?:the\s+)?{anchor}", "factor"),
        (rf"{anchor}{ASSIGN}{QUALIFIED}\s+of\s+(?:the\s+)?(?:current|prior|previous|default|baseline)\b", "proportion"),
    ]
    if name == "budget":
        patterns += [(rf"\b(?:under|with|at most|up to|limited to|cap at|for)\s+(?=(?:{CURRENCY}))"
                      rf"{QUALIFIED}", "explicit"),
                     (rf"{LEFT}(?=(?:{CURRENCY})){QUALIFIED}", "currency"),
                     (r"\b(?:without\s+(?:new\s+)?funds|without\s+another\s+purchase|no\s+(?:new\s+)?spending)\b", "zero")]
    if name == "lease_power":
        patterns += [(r"\b(?:without\s+(?:a\s+)?lease|no\s+temporary\s+supply)\b", "zero")]
    if name in {"days", "hours"}:
        patterns += [(rf"\b(?:duration|planning horizon|service window)\s+(?:(?:is|of|to)\s+)?{QUALIFIED}", "explicit"),
                     (rf"{QUANTITY}[\s-]*(?P<unit>hours?|hrs?|days?|weeks?|minutes?|mins?)\b", "explicit")]
    if name == "local_trips":
        patterns += [(rf"{QUANTITY}\s+(?:scheduled|existing|local)\s+{NUMBER}[\s-]tonne[\s-](?:relief\s+)?trips?\b",
                      "explicit")]
    if name == "trip_capacity":
        patterns += [(rf"{QUANTITY}\s*(?P<unit>{DIMENSION})\s+(?:on|per)\s+(?:each\s+)?trip\b", "explicit")]
    if name == "required_tonnes":
        patterns += [(rf"\b(?:carry|deliver|request(?:ed)?)\s+{QUALIFIED}", "explicit")]
    return patterns


def _quantity_spans(query):
    spans = []
    skip = [match.span() for match in ABSOLUTE_TIME.finditer(query)]
    for match in re.finditer(QUANTITY, query):
        start, end = match.span("number")
        if match.group("number") == "no":
            continue
        if not any(left <= start < right for left, right in skip):
            spans.append((start, end))
    return spans


def _find_bindings(query, model_id, fields):
    matches = []
    for name, field in fields.items():
        if not isinstance(field, dict) or field.get("type") != "integer":
            continue
        anchor = _anchor(model_id, name, field)
        for pattern, mode in _base_patterns(anchor, name, model_id):
            for match in re.finditer(pattern, query):
                spans = match.groupdict()
                start, end = match.span("number") if spans.get("number") else match.span()
                if spans.get("number") == "no" and mode in {"relative", "currency"}:
                    continue
                if mode == "explicit" and re.search(r"\bby\s*$", query[match.start():start]):
                    continue
                if mode == "currency" and (re.search(r"\b(?:unit cost|cost per|price|fee|revenue)\b[^,.;?]{0,26}$",
                                                     query[:match.start()]) or
                                           re.match(r"\s*(?:per\b|each\b)", query[match.end():])):
                    continue
                unit = spans.get("unit") or spans.get("currency")
                model_unit = field.get("unit", "").casefold().partition("/")[0]
                found_unit, expected_unit = _UNIT_KEY.get(unit, (None,)), _UNIT_KEY.get(model_unit, (None,))
                unit_mismatch = unit and found_unit[0] != expected_unit[0] and mode not in {"relative", "proportion"}
                matches.append((start, end, name, mode, match, bool(unit_mismatch)))
        for match in re.finditer(rf"\bno\s+[^,.;?]{{1,50}}?\s+or\s+{anchor}", query):
            matches.append((match.start(), match.start() + 2, name, "zero", match, False))
    return sorted(matches, key=lambda val: (val[0], -val[1], val[5], val[3] == "currency", -len(val[4][0])))


def bind_inputs(query, model_id, fields, configured=None, prior=None):
    """Return typed fields with explicit, derived, prior and default provenance."""
    configured, prior = configured or {}, prior or {}
    if "budget" in fields and re.search(r"\b(?:unlimited\s+budget|(?:budget|spending cap)\s+(?:is\s+)?"
                                        r"(?:unlimited|unbounded|unknown|tbd|undecided|not available))\b", query):
        raise Clarification("Set a numeric budget cap for this model, or explicitly keep the displayed default.",
                            ("budget",))
    values = {}
    for name, schema in fields.items():
        if not isinstance(schema, dict) or schema.get("type") != "integer":
            continue
        if name in prior:
            value, origin = prior[name], "prior"
        elif name in configured:
            value, origin = configured[name], "exercise-default"
        else:
            value, origin = schema.get("default"), "model-default"
        values[name] = {"name": name, "label": schema.get("label", name), "unit": schema.get("unit"),
                        "value": value, "origin": origin, "raw": None}

    occupied, changes = {}, {}
    dates = [match.span() for match in ABSOLUTE_TIME.finditer(query)]
    for start, end, name, mode, match, unit_mismatch in _find_bindings(query, model_id, fields):
        if any(left <= start < right for left, right in dates):
            continue
        key = start, end
        covered = next(((interval, owner) for interval, owner in occupied.items()
                        if interval[0] <= start < interval[1]), None)
        if covered is not None:
            _, (owner, claimed_mode, (owner_start, owner_end)) = covered
            if owner == name or mode == "currency" or unit_mismatch:
                continue
            if (mode != "zero" and claimed_mode != "zero" and owner_start <= match.start() and
                    match.end() <= owner_end and match.span() != (owner_start, owner_end)):
                continue
            if mode != "zero" and claimed_mode != "zero":
                raise Clarification("One quantity could apply to multiple inputs. Name the intended field.",
                                    (owner, name))
        parts = match.groupdict()
        raw = parts.get("number") or "zero"
        currency, unit = parts.get("currency"), parts.get("unit")
        equivalent_currency = currency and _UNIT_KEY.get(currency) == ("currency", 1) == _UNIT_KEY.get(unit)
        if currency and unit and currency != unit and not equivalent_currency:
            raise Clarification("Use a single currency or unit for each supplied input.", (name,))
        unit = unit or currency
        try:
            number = _decimal_token(raw)
            if mode in {"relative", "factor", "proportion"}:
                basis = values[name]["value"]
                if type(basis) is not int:
                    raise Clarification("Set a baseline before changing this input.", (name,))
                if mode == "factor":
                    number = Decimal(basis) / 2 if parts["operation"] == "halve" else Decimal(basis) * 2
                elif mode == "proportion" and unit not in ("%", "percent", "per cent"):
                    raise Clarification("Give the share of the baseline as a percentage.", (name,))
                elif unit in ("%", "percent", "per cent"):
                    if not 0 <= number <= 1000:
                        raise Clarification("Use a non-negative percentage within the model range.", (name,))
                    direction = -1 if DOWN.search(match[0]) else 1
                    factor = number / 100 if mode == "proportion" else 1 + direction * number / 100
                    number = Decimal(basis) * factor
                else:
                    delta = _checked(name, fields[name], number, unit)
                    direction = -1 if DOWN.search(match[0]) else 1
                    number = Decimal(basis + direction * delta)
                unit = None
            result = _checked(name, fields[name], number, unit)
        except InvalidOperation as exc:
            raise Clarification("Use a valid whole number or an exactly convertible unit.", (name,)) from exc
        if name in changes and changes[name] != result:
            raise Clarification(f"Give one value for {fields[name].get('label', name)}.", (name,))
        occupied[key] = (name, mode, match.span())
        changes[name] = result
        values[name].update(value=result, origin="derived" if mode in {"relative", "factor", "proportion"} else "explicit",
                            raw=match[0].strip())
    if any(not any(first <= left and right <= last for first, last in occupied)
           for left, right in _quantity_spans(query)):
        raise Clarification("Name each supplied quantity and use the model's declared units.")
    # An explicitly requested existing-configuration comparison does not
    # assume a generic model's illustrative new-spending allowance.
    if ("budget" in values and values["budget"]["origin"] == "model-default" and re.search(
            r"\b(?:this|the current|the existing|the stated)\s+(?:configuration|setup)\s+(?:serve|cover|handle|deliver)\b",
            query)):
        changes["budget"] = 0
        values["budget"].update(value=0, origin="derived", raw="Estimate the stated setup without new spending.")
    return changes, list(values.values())
