"""Dataclass <-> JSON-safe dict conversion used by the SQLite backend.

Type hints of the domain dataclasses drive decoding, so enums, dates,
datetimes, ``Dict[int, int]`` keys and nested lists come back with their real
Python types. Fields missing from a stored row get their dataclass default,
which makes adding a new field to a model a zero-migration change.
"""
from __future__ import annotations

import dataclasses
import json
import types
import typing
from datetime import date, datetime
from enum import Enum
from functools import lru_cache
from typing import Any, Dict, Type, TypeVar

T = TypeVar("T")

_UNION_TYPES = (typing.Union, getattr(types, "UnionType", typing.Union))


def encode_value(value: Any) -> Any:
    """Turn a domain value into something ``json.dumps`` accepts."""
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):          # must be tested before ``date``
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (list, tuple, set)):
        return [encode_value(v) for v in value]
    if isinstance(value, dict):
        return {str(k): encode_value(v) for k, v in value.items()}
    if dataclasses.is_dataclass(value) and not isinstance(value, type):
        return encode_entity(value)
    return value


def encode_entity(entity: Any) -> Dict[str, Any]:
    """Dataclass instance -> plain dict (``id`` included)."""
    return {f.name: encode_value(getattr(entity, f.name)) for f in dataclasses.fields(entity)}


def dumps(entity: Any) -> str:
    return json.dumps(encode_entity(entity), ensure_ascii=False, separators=(",", ":"))


@lru_cache(maxsize=None)
def _hints(cls: type) -> Dict[str, Any]:
    return typing.get_type_hints(cls)


def _strip_optional(tp: Any) -> Any:
    if typing.get_origin(tp) in _UNION_TYPES:
        args = [a for a in typing.get_args(tp) if a is not type(None)]
        return args[0] if len(args) == 1 else Any
    return tp


def decode_value(value: Any, tp: Any) -> Any:
    """Inverse of :func:`encode_value` guided by the declared type ``tp``."""
    if value is None:
        return None
    tp = _strip_optional(tp)
    origin = typing.get_origin(tp)
    if origin in (list, typing.List, tuple, set):
        args = typing.get_args(tp)
        inner = args[0] if args else Any
        return [decode_value(v, inner) for v in value]
    if origin in (dict, typing.Dict):
        args = typing.get_args(tp)
        key_t, val_t = (args if len(args) == 2 else (Any, Any))
        return {decode_value(k, key_t): decode_value(v, val_t) for k, v in value.items()}
    if tp is Any or not isinstance(tp, type):
        return value
    if issubclass(tp, Enum):
        return tp(value)
    if tp is datetime:
        return datetime.fromisoformat(value)
    if tp is date:
        return date.fromisoformat(value)
    if tp is int and isinstance(value, str):     # JSON object keys
        return int(value)
    if dataclasses.is_dataclass(tp):
        return decode_entity(tp, value)
    return value


def decode_entity(cls: Type[T], data: Dict[str, Any]) -> T:
    """Plain dict -> dataclass instance; unknown keys are ignored."""
    hints = _hints(cls)
    kwargs = {}
    for f in dataclasses.fields(cls):
        if f.name in data:
            kwargs[f.name] = decode_value(data[f.name], hints.get(f.name, Any))
    return cls(**kwargs)


def loads(cls: Type[T], text: str) -> T:
    return decode_entity(cls, json.loads(text))


def to_json(value: Any, indent: int | None = None) -> str:
    """Serialize any domain value (entity, list of entities, dict ...)."""
    return json.dumps(encode_value(value), ensure_ascii=False, indent=indent)
