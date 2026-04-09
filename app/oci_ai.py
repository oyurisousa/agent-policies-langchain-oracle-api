import oci
from functools import lru_cache
from langchain_oci import ChatOCIGenAI, OCIGenAIEmbeddings

from app.config import settings
from app.dependencies import _get_oci_config


def _make_inference_client() -> oci.generative_ai_inference.GenerativeAiInferenceClient:
    return oci.generative_ai_inference.GenerativeAiInferenceClient(
        config=_get_oci_config(),
        service_endpoint=settings.OCI_GENAI_ENDPOINT,
    )


@lru_cache(maxsize=1)
def get_embeddings() -> OCIGenAIEmbeddings:
    return OCIGenAIEmbeddings(
        client=_make_inference_client(),
        model_id=settings.OCI_EMBEDDING_MODEL,
        service_endpoint=settings.OCI_GENAI_ENDPOINT,
        compartment_id=settings.OCI_COMPARTMENT_ID,
    )


@lru_cache(maxsize=1)
def get_llm() -> ChatOCIGenAI:
    return ChatOCIGenAI(
        client=_make_inference_client(),
        model_id=settings.OCI_LLM_MODEL,
        service_endpoint=settings.OCI_GENAI_ENDPOINT,
        compartment_id=settings.OCI_COMPARTMENT_ID,
        model_kwargs={"max_tokens": settings.OCI_LLM_MAX_TOKENS},
    )
