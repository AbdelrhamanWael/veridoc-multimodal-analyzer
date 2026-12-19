"""Pre-download the two Hugging Face models into the local cache (run once, needs internet)."""
from sentence_transformers import SentenceTransformer
from transformers import AutoModelForQuestionAnswering, AutoTokenizer

from app.core.config import get_settings

s = get_settings()
print("Embedding model:", s.embedding_model)
SentenceTransformer(s.embedding_model)
print("QA model:", s.qa_model)
AutoTokenizer.from_pretrained(s.qa_model)
AutoModelForQuestionAnswering.from_pretrained(s.qa_model)
print("Models ready.")
