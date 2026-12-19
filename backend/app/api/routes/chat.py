from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from app.api.dependencies import get_doc
from app.core.config import get_settings
from app.core.exceptions import Conflict
from app.database.database import get_db
from app.models import ChatMessage, Document
from app.schemas.api import AskRequest, AskResponse, ChatMessageOut
from app.services.answering import answer_question, suggested_questions
from app.services.settings_service import get_runtime

log = logging.getLogger(__name__)
router = APIRouter(prefix="/documents/{doc_id}", tags=["assistant"])

NOT_FOUND_TEXT = "I could not find a supported answer to that in this document."


@router.post("/ask", response_model=AskResponse)
def ask(body: AskRequest, doc: Document = Depends(get_doc), db: Session = Depends(get_db)) -> AskResponse:
    if doc.status != "completed":
        raise Conflict("The document is not ready yet. Wait until processing has completed.")
    history = [(m.role, m.content) for m in doc.messages][-6:]
    user = ChatMessage(document_id=doc.id, role="user", content=body.question.strip())
    db.add(user)
    db.commit()
    rt = get_runtime(db)
    ans = answer_question(db, [doc.id], body.question, history,
                          thresholds={"retrieval": rt["retrieval_min_similarity"], "qa": rt["qa_min_score"]})
    meta = {"answerable": ans.answerable, "method": ans.method, "kind": ans.kind, "score": ans.score,
            "retrieval_score": ans.retrieval_score, "reason": ans.reason, "elapsed_ms": ans.elapsed_ms,
            "abstain_code": ans.abstain_code, "uses_correction": ans.uses_correction, "clarification": ans.clarification,
            "score_kind": ans.score_kind if ans.score is not None else None,
            "needs_clarification": ans.method == "clarification"}
    shown = ans.answer if (ans.answerable or ans.method == "clarification") and ans.answer else NOT_FOUND_TEXT
    bot = ChatMessage(document_id=doc.id, role="assistant", content=shown,
                      sources=[e.__dict__ for e in ans.evidence], meta=meta)
    db.add(bot)
    db.commit()
    return AskResponse(user_message=ChatMessageOut.model_validate(user), assistant_message=ChatMessageOut.model_validate(bot))


@router.get("/chat", response_model=list[ChatMessageOut])
def history(doc: Document = Depends(get_doc)) -> list[ChatMessageOut]:
    return [ChatMessageOut.model_validate(m) for m in doc.messages]


@router.delete("/chat", status_code=204)
def clear_chat(doc: Document = Depends(get_doc), db: Session = Depends(get_db)) -> Response:
    db.query(ChatMessage).filter_by(document_id=doc.id).delete()
    db.commit()
    return Response(status_code=204)


@router.get("/suggestions", response_model=list[str])
def suggestions(doc: Document = Depends(get_doc)) -> list[str]:
    return suggested_questions(doc) if doc.status == "completed" else []
