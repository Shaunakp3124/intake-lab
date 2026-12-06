"""The JSON Schema the model fills. Identical for every arm.

Written for strict structured output: every object lists all of its properties as
required, forbids additional properties, and uses only ``type``, ``enum``,
``properties``, ``required``, ``additionalProperties``, ``items``, ``anyOf`` and
``$ref``/``$defs``. Nullable values use a type list such as ``["string", "null"]``.
No ``pattern``, ``format``, length or range keywords: the mapping step checks
values against the contract instead.

``validate`` is a small checker for exactly this keyword subset, so the adapter
can reject a malformed response without a runtime dependency on ``jsonschema``.
"""

import hashlib
import json
from typing import Any

MODEL_SCHEMA_VERSION = "0.1.0"

_STATUS = ["read", "ambiguous", "unreadable", "absent", "unknown"]
_COMPLETENESS = ["complete", "partial", "not_itemized", "unknown"]
SIGN_RULES = [
    "printed_sign",
    "debit_column",
    "credit_column",
    "dr_cr_marker",
    "section_heading",
    "unknown",
]

_F = {"$ref": "#/$defs/field"}
_STR_LIST = {"type": "array", "items": {"type": "string"}}


def _obj(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "additionalProperties": False,
        "required": list(properties),
        "properties": properties,
    }


def _enum(values: list[str]) -> dict[str, Any]:
    return {"type": "string", "enum": values}


def _fields(*names: str) -> dict[str, Any]:
    return dict.fromkeys(names, _F)


_SALES_COMMON: dict[str, Any] = {
    "pages": {"type": "array", "items": {"type": "integer"}},
    **_fields("currency", "merchant", "document_date", "document_ref"),
    "line_items": {"type": "array", "items": {"$ref": "#/$defs/line_item"}},
    "items_complete": _enum(_COMPLETENESS),
    "subtotal": _F,
    "adjustments": {"type": "array", "items": {"$ref": "#/$defs/adjustment"}},
    "adjustments_complete": _enum(_COMPLETENESS),
    "total": _F,
    "additional_amounts": {"type": "array", "items": {"$ref": "#/$defs/additional_amount"}},
    **_fields("amount_paid", "payment_state", "payment_method", "card_last4"),
}

MODEL_SCHEMA: dict[str, Any] = {
    "$defs": {
        "field": _obj(
            {
                "status": _enum(_STATUS),
                "value": {"type": ["string", "null"]},
                "raw_text": {"type": ["string", "null"]},
                "candidates": _STR_LIST,
                "refs": _STR_LIST,
            }
        ),
        "line_item": _obj(_fields("description", "amount", "quantity", "unit_price")),
        "adjustment": _obj(
            {
                "kind": _enum(["tax", "discount", "fee", "tip", "shipping", "other"]),
                "label": _F,
                "amount": _F,
                "effect": _enum(["adds", "subtracts", "included", "unknown"]),
                "scope": _enum(["document", "line", "unknown"]),
                "line_indexes": {"type": "array", "items": {"type": "integer"}},
            }
        ),
        "additional_amount": _obj(
            {
                "role": _enum(
                    ["total_before_tip", "charged_in_other_currency", "deposit", "other"]
                ),
                **_fields("label", "amount", "currency"),
            }
        ),
        "receipt": _obj(
            {
                "record_type": _enum(["receipt"]),
                **_SALES_COMMON,
                **_fields("tendered", "change", "payer"),
            }
        ),
        "invoice": _obj(
            {
                "record_type": _enum(["invoice"]),
                **_SALES_COMMON,
                **_fields("due_date", "terms", "amount_due", "bill_to"),
            }
        ),
        "bank_line": _obj(
            {
                "record_type": _enum(["bank_line"]),
                "pages": {"type": "array", "items": {"type": "integer"}},
                **_fields("currency", "posting_date", "transaction_date", "description"),
                "amount": _F,
                "amount_sign_rule": _enum(SIGN_RULES),
                **_fields("balance_after", "reference", "card_last4"),
            }
        ),
        "statement": _obj(
            {
                **_fields(
                    "account_id",
                    "account_owner",
                    "currency",
                    "period_start",
                    "period_end",
                    "opening_balance",
                    "closing_balance",
                ),
                "lines_complete": _enum(_COMPLETENESS),
            }
        ),
    },
    **_obj(
        {
            "document_type": _enum(
                ["receipt", "invoice", "bank_statement", "email_receipt", "unknown"]
            ),
            "records_complete": _enum(["complete", "partial", "unknown"]),
            "statement": {"anyOf": [{"$ref": "#/$defs/statement"}, {"type": "null"}]},
            "records": {
                "type": "array",
                "items": {
                    "anyOf": [
                        {"$ref": "#/$defs/receipt"},
                        {"$ref": "#/$defs/invoice"},
                        {"$ref": "#/$defs/bank_line"},
                    ]
                },
            },
            "quotes": {
                "type": "array",
                "items": _obj(
                    {
                        "id": {"type": "string"},
                        "page": {"type": "integer"},
                        "text": {"type": "string"},
                    }
                ),
            },
        }
    ),
}


def schema_json() -> str:
    """Canonical serialisation, used for hashing and size reporting."""
    return json.dumps(MODEL_SCHEMA, sort_keys=True, separators=(",", ":"))


def schema_sha256() -> str:
    return hashlib.sha256(schema_json().encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- validation

_JSON_TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "number": lambda v: isinstance(v, int | float) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}


def _resolve(node: dict[str, Any], root: dict[str, Any]) -> dict[str, Any]:
    ref = node.get("$ref")
    if ref is None:
        return node
    prefix = "#/$defs/"
    if not ref.startswith(prefix):
        raise ValueError(f"unsupported $ref {ref}")
    return root["$defs"][ref[len(prefix) :]]


def _check(value: Any, node: dict[str, Any], root: dict[str, Any], path: str, out: list[str]):
    node = _resolve(node, root)
    if "anyOf" in node:
        trials = []
        for option in node["anyOf"]:
            trial: list[str] = []
            _check(value, option, root, path, trial)
            if not trial:
                return
            if not trial[0].startswith(f"{path}: "):
                trials.append(trial)  # the shape matched; something inside it did not
        if trials:
            out.extend(min(trials, key=len))
        else:
            out.append(f"{path}: matches none of the allowed shapes")
        return
    types = node.get("type")
    if types is not None:
        allowed = [types] if isinstance(types, str) else types
        if not any(_JSON_TYPES[t](value) for t in allowed):
            out.append(f"{path}: expected {'/'.join(allowed)}")
            return
    if "enum" in node and value not in node["enum"]:
        out.append(f"{path}: {value!r} is not one of {node['enum']}")
        return
    if isinstance(value, dict) and "properties" in node:
        props = node["properties"]
        for key in node.get("required", []):
            if key not in value:
                out.append(f"{path}/{key}: missing")
        if node.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    out.append(f"{path}/{key}: not allowed")
        for key, sub in props.items():
            if key in value:
                _check(value[key], sub, root, f"{path}/{key}", out)
    if isinstance(value, list) and "items" in node:
        for index, item in enumerate(value):
            _check(item, node["items"], root, f"{path}/{index}", out)


def validate(instance: Any, schema: dict[str, Any] = MODEL_SCHEMA) -> list[str]:
    """Return schema violations as ``path: message`` strings; empty when valid."""
    errors: list[str] = []
    _check(instance, schema, schema, "", errors)
    return errors
