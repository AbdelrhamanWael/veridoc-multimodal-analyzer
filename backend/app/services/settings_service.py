"""User-editable runtime settings persisted in the database (app_settings table)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.exceptions import ValidationFailed
from app.models import AppSetting

# key -> (default factory, validator)
SPEC: dict[str, dict] = {
    "display_name": {"default": "Local user", "type": "str", "max": 60, "group": "general"},
    "default_view": {"default": "grid", "type": "choice", "choices": ["grid", "table"], "group": "general"},
    "preprocessing": {"default": "auto", "type": "choice", "choices": ["auto", "off"], "group": "processing"},
    "ocr_psm": {"default": 3, "type": "choice", "choices": [3, 4, 6], "group": "processing"},
    "qa_field_fallback": {"default": True, "type": "bool", "group": "processing"},
    "show_ocr_boxes": {"default": False, "type": "bool", "group": "general"},
    "retrieval_min_similarity": {"default": None, "type": "float", "min": 0.0, "max": 0.9, "group": "qa"},
    "qa_min_score": {"default": None, "type": "float", "min": 0.0, "max": 0.9, "group": "qa"},
}


def defaults() -> dict:
    s = get_settings()
    out = {k: v["default"] for k, v in SPEC.items()}
    out["retrieval_min_similarity"] = s.retrieval_min_similarity
    out["qa_min_score"] = s.qa_min_score
    return out


def get_runtime(db: Session) -> dict:
    out = defaults()
    for row in db.query(AppSetting).all():
        if row.key in SPEC:
            out[row.key] = row.value
    return out


def update_runtime(db: Session, changes: dict) -> dict:
    for k, v in changes.items():
        spec = SPEC.get(k)
        if spec is None:
            raise ValidationFailed(f"Unknown setting '{k}'.")
        t = spec["type"]
        if t == "str":
            v = str(v).strip()[: spec["max"]]
            if not v:
                raise ValidationFailed(f"'{k}' cannot be empty.")
        elif t == "bool":
            if not isinstance(v, bool):
                raise ValidationFailed(f"'{k}' must be true or false.")
        elif t == "choice":
            if v not in spec["choices"]:
                raise ValidationFailed(f"'{k}' must be one of {spec['choices']}.")
        elif t == "float":
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise ValidationFailed(f"'{k}' must be a number.") from None
            if not spec["min"] <= v <= spec["max"]:
                raise ValidationFailed(f"'{k}' must be between {spec['min']} and {spec['max']}.")
        row = db.get(AppSetting, k)
        if row is None:
            db.add(AppSetting(key=k, value=v))
        else:
            row.value = v
    db.commit()
    return get_runtime(db)


def reset_runtime(db: Session) -> dict:
    db.query(AppSetting).delete()
    db.commit()
    return get_runtime(db)
