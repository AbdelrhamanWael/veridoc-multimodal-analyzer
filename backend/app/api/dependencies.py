from __future__ import annotations

import re

from fastapi import Depends
from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError
from app.database.database import get_db
from app.models import Document


def get_doc(doc_id: str, db: Session = Depends(get_db)) -> Document:
    if not re.fullmatch(r"[0-9a-f]{32}", doc_id):
        raise NotFoundError("Document not found.")
    doc = db.get(Document, doc_id)
    if doc is None:
        raise NotFoundError("Document not found.")
    return doc
