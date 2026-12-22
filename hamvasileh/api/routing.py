"""Tiny framework-free HTTP routing: requests, responses, path patterns."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Callable, Dict, List, Optional, Pattern, Tuple
from urllib.parse import parse_qs, urlsplit

from ..exceptions import ValidationError
from ..repositories.serialization import encode_value


@dataclass
class Request:
    method: str
    path: str
    query: Dict[str, str] = field(default_factory=dict)
    body: Dict[str, Any] = field(default_factory=dict)
    headers: Dict[str, str] = field(default_factory=dict)
    params: Dict[str, Any] = field(default_factory=dict)
    user_id: Optional[int] = None
    token: Optional[str] = None

    @classmethod
    def build(cls, method: str, target: str, headers: Optional[Dict[str, str]] = None,
              raw_body: bytes = b"") -> "Request":
        parts = urlsplit(target)
        query = {k: v[-1] for k, v in parse_qs(parts.query, keep_blank_values=True).items()}
        body: Dict[str, Any] = {}
        if raw_body:
            try:
                body = json.loads(raw_body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise ValidationError("بدنهٔ درخواست باید JSON معتبر باشد.")
            if not isinstance(body, dict):
                raise ValidationError("بدنهٔ درخواست باید یک شیء JSON باشد.")
        norm = {k.lower(): v for k, v in (headers or {}).items()}
        return cls(method.upper(), parts.path.rstrip("/") or "/", query, body, norm)

    # -- typed accessors (raise ValidationError with a Persian message) ------
    def _source(self, name: str, from_query: bool):
        return self.query.get(name) if from_query else self.body.get(name)

    def str(self, name: str, default: Optional[str] = None, required: bool = False,
            from_query: bool = False) -> Optional[str]:
        value = self._source(name, from_query)
        if value is None or value == "":
            if required:
                raise ValidationError(f"فیلد «{name}» الزامی است.")
            return default
        return str(value)

    def int(self, name: str, default: Optional[int] = None, required: bool = False,
            from_query: bool = False) -> Optional[int]:
        value = self._source(name, from_query)
        if value is None or value == "":
            if required:
                raise ValidationError(f"فیلد «{name}» الزامی است.")
            return default
        if isinstance(value, bool):
            raise ValidationError(f"فیلد «{name}» باید عدد صحیح باشد.")
        try:
            return int(value)
        except (TypeError, ValueError):
            raise ValidationError(f"فیلد «{name}» باید عدد صحیح باشد.")

    def bool(self, name: str, default: bool = False, from_query: bool = False) -> bool:
        value = self._source(name, from_query)
        if value is None or value == "":
            return default
        if isinstance(value, bool):
            return value
        return str(value).lower() in ("1", "true", "yes", "on")

    def date(self, name: str, default: Optional[date] = None, required: bool = False,
             from_query: bool = False) -> Optional[date]:
        value = self.str(name, required=required, from_query=from_query)
        if value is None:
            return default
        try:
            return date.fromisoformat(value)
        except ValueError:
            raise ValidationError(f"فیلد «{name}» باید تاریخ به شکل YYYY-MM-DD باشد.")

    def list(self, name: str) -> List[Any]:
        value = self.body.get(name, [])
        if not isinstance(value, list):
            raise ValidationError(f"فیلد «{name}» باید فهرست باشد.")
        return value


@dataclass
class Response:
    status: int = 200
    body: Any = None
    content_type: str = "application/json; charset=utf-8"
    headers: Dict[str, str] = field(default_factory=dict)

    def payload(self) -> bytes:
        if self.body is None:
            return b""
        if isinstance(self.body, (bytes, bytearray)):
            return bytes(self.body)
        if self.content_type.startswith("application/json"):
            return json.dumps(encode_value(self.body), ensure_ascii=False).encode("utf-8")
        return str(self.body).encode("utf-8")

    def json(self) -> Any:
        """Decoded body (tests / clients)."""
        raw = self.payload()
        return json.loads(raw) if raw and self.content_type.startswith("application/json") else raw


def ok(body: Any = None, status: int = 200) -> Response:
    return Response(status, {"ok": True, "data": body})


def created(body: Any) -> Response:
    return ok(body, 201)


def text(body: str, content_type: str, filename: Optional[str] = None) -> Response:
    headers = {"Content-Disposition": f'attachment; filename="{filename}"'} if filename else {}
    return Response(200, body, content_type, headers)


Handler = Callable[[Request], Response]
_PARAM = re.compile(r"\{(\w+)(?::(int|str))?\}")


@dataclass
class Route:
    method: str
    pattern: Pattern
    template: str
    handler: Handler
    converters: Dict[str, Callable[[str], Any]]
    auth: bool
    summary: str


class Router:
    def __init__(self) -> None:
        self.routes: List[Route] = []

    def add(self, method: str, template: str, handler: Handler, auth: bool = True,
            summary: str = "") -> None:
        converters: Dict[str, Callable[[str], Any]] = {}

        def repl(match: "re.Match") -> str:
            name, kind = match.group(1), match.group(2) or "str"
            converters[name] = int if kind == "int" else str
            return rf"(?P<{name}>\d+)" if kind == "int" else rf"(?P<{name}>[^/]+)"

        regex = re.compile("^" + _PARAM.sub(repl, template.rstrip("/")) + "$")
        self.routes.append(Route(method.upper(), regex, template, handler, converters, auth,
                                 summary or handler.__doc__ or ""))

    def route(self, method: str, template: str, auth: bool = True):
        def deco(fn: Handler) -> Handler:
            self.add(method, template, fn, auth)
            return fn
        return deco

    def match(self, method: str, path: str) -> Tuple[Optional[Route], Dict[str, Any], bool]:
        """(route, params, path_exists). ``path_exists`` distinguishes 404 / 405."""
        path_exists = False
        for route in self.routes:
            m = route.pattern.match(path)
            if not m:
                continue
            path_exists = True
            if route.method == method:
                params = {k: route.converters[k](v) for k, v in m.groupdict().items()}
                return route, params, True
        return None, {}, path_exists

    def describe(self) -> List[Dict[str, Any]]:
        return [{"method": r.method, "path": r.template, "auth": r.auth,
                 "summary": (r.summary or "").strip().splitlines()[0] if r.summary else ""}
                for r in self.routes]
