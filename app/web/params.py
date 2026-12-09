import re
from typing import Annotated, Any

from fastapi import HTTPException, Query
from pydantic import BeforeValidator

_INT_RE = re.compile(r"^[+-]?\d+$")
_TRUE_VALUES = frozenset({"true", "1", "yes", "on", "t", "y"})
_FALSE_VALUES = frozenset({"false", "0", "no", "off", "f", "n"})


def coerce_empty_str_to_none(value: Any) -> Any:
    """Coerce empty or whitespace-only strings from HTML forms to None."""
    if value is None:
        return None
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped else None
    return value


def coerce_optional_int(value: Any) -> int | None:
    """Coerce empty strings to None and parse strict integer values or raise HTTP 400."""
    if value is None:
        return None
    if isinstance(value, bool):
        raise HTTPException(
            status_code=400, detail=f"Invalid integer parameter: {value!r}"
        )
    if isinstance(value, int):
        return value
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        if not _INT_RE.fullmatch(stripped):
            raise HTTPException(
                status_code=400, detail=f"Invalid integer value: {value!r}"
            )
        return int(stripped)
    raise HTTPException(status_code=400, detail=f"Invalid integer parameter: {value!r}")


def coerce_optional_bool(value: Any) -> bool:
    """Coerce empty strings to False and parse common boolean form values or raise HTTP 400."""
    if value is None:
        return False
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        if value in (0, 1):
            return bool(value)
        raise HTTPException(
            status_code=400, detail=f"Invalid boolean parameter: {value!r}"
        )
    if isinstance(value, str):
        stripped = value.strip().lower()
        if not stripped:
            return False
        if stripped in _TRUE_VALUES:
            return True
        if stripped in _FALSE_VALUES:
            return False
        raise HTTPException(status_code=400, detail=f"Invalid boolean value: {value!r}")
    raise HTTPException(status_code=400, detail=f"Invalid boolean parameter: {value!r}")


OptionalStrQuery = Annotated[
    str | None, BeforeValidator(coerce_empty_str_to_none), Query()
]
OptionalIntQuery = Annotated[int | None, BeforeValidator(coerce_optional_int), Query()]
BoolQuery = Annotated[bool, BeforeValidator(coerce_optional_bool), Query()]

OptionalFormStr = Annotated[str | None, BeforeValidator(coerce_empty_str_to_none)]
OptionalFormInt = Annotated[int | None, BeforeValidator(coerce_optional_int)]
FormBool = Annotated[bool, BeforeValidator(coerce_optional_bool)]
