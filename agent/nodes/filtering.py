import logging
from functools import lru_cache
from math import sqrt
from typing import Any

from agent.nodes.discovery import DEFAULT_KEYWORDS
from agent.state import AgentState, JobRecord
from documents.docx_tailor import extract_resume_structure
from storage import d1_client, r2_client

logger = logging.getLogger(__name__)

SENIORITY_EXCLUSIONS = ("senior", "staff", "principal", "lead", "director", "vp", "head of")


async def filter_and_score(state: AgentState) -> dict:
    settings = await d1_client.get_settings()
    threshold = float(settings["match_score_threshold"])
    active_resume_key = state["active_resume_docx_key"]
    resume_bytes = await r2_client.download_file(active_resume_key)
    resume_text = extract_resume_structure(resume_bytes)["full_text"]

    candidates = [job for job in state["filtered_jobs"] if _passes_rule_filters(job)]
    if not candidates:
        return {"filtered_jobs": []}

    descriptions = [job.get("description") or "" for job in candidates]
    embedding_scores = _embedding_similarities(resume_text, descriptions)

    final_jobs: list[JobRecord] = []
    errors: list[str] = []
    for job, embedding_score in zip(candidates, embedding_scores, strict=True):
        keyword_score = _keyword_score(job)
        match_score = round(100 * (0.5 * embedding_score + 0.5 * keyword_score))
        job["match_score"] = float(match_score)
        try:
            await d1_client.update_job_match_score(job["job_id"], job["match_score"])
        except Exception as exc:
            message = f"Failed to persist match score for {job['job_id']}: {exc}"
            logger.warning(message)
            errors.append(message)
        if job["match_score"] >= threshold:
            final_jobs.append(job)

    update: dict = {"filtered_jobs": final_jobs}
    if errors:
        update["errors"] = errors
    return update


def _passes_rule_filters(job: JobRecord) -> bool:
    if not job["remote"]:
        return False
    title = job["title"].lower()
    return not any(exclusion in title for exclusion in SENIORITY_EXCLUSIONS)


def _keyword_score(job: JobRecord) -> float:
    haystack = f"{job['title']} {job['description']}".lower()
    if not DEFAULT_KEYWORDS:
        return 0.0
    matches = sum(1 for keyword in DEFAULT_KEYWORDS if keyword.lower() in haystack)
    return matches / len(DEFAULT_KEYWORDS)


def _embedding_similarities(resume_text: str, descriptions: list[str]) -> list[float]:
    model = _get_embedding_model()
    resume_embedding = model.encode(resume_text or " ", convert_to_numpy=False)
    job_embeddings = model.encode(
        [description or " " for description in descriptions],
        convert_to_numpy=False,
    )
    return [_cosine_similarity(resume_embedding, embedding) for embedding in job_embeddings]


@lru_cache(maxsize=1)
def _get_embedding_model() -> Any:
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer("all-MiniLM-L6-v2")


def _cosine_similarity(left: Any, right: Any) -> float:
    left_values = [float(value) for value in left]
    right_values = [float(value) for value in right]
    numerator = sum(a * b for a, b in zip(left_values, right_values, strict=True))
    left_norm = sqrt(sum(value * value for value in left_values))
    right_norm = sqrt(sum(value * value for value in right_values))
    if left_norm == 0 or right_norm == 0:
        return 0.0
    return max(0.0, min(1.0, numerator / (left_norm * right_norm)))
