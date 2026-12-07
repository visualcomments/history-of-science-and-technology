# SPDX-License-Identifier: GPL-3.0-or-later
"""Опциональное ранжирование пар «запрос — метаданные публикации»."""

from math import isfinite

DEFAULT_MODEL = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"


def _load_model(model_name: str):
    try:
        from sentence_transformers import CrossEncoder
    except ImportError as exc:
        raise RuntimeError(
            "для --rerank-model установите sentence-transformers "
            "(см. docs/MASS-ACQUISITION.md)"
        ) from exc
    try:
        return CrossEncoder(
            model_name,
            device="cpu",
            max_length=384,
            trust_remote_code=False,
            model_kwargs={"use_safetensors": True},
        )
    except (OSError, ValueError, RuntimeError) as exc:
        raise RuntimeError(
            f"не удалось загрузить модель {model_name!r} ({type(exc).__name__}); "
            "проверьте доступ к Hugging Face или укажите локальный каталог "
            "модели с весами safetensors"
        ) from exc


def rerank(query: str, rows: list[dict], model_name: str) -> list[dict]:
    """Оценить кандидатов одним запуском модели, сохраняя порядок при равных баллах."""
    pairs = []
    scored_rows = []
    without_text = []
    for row in rows:
        fields = [row.get("title"), row.get("abstract") or row.get("abstract_ru")]
        text = "\n".join(field.strip() for field in fields if isinstance(field, str) and field.strip())
        if text:
            pairs.append((query, text))
            scored_rows.append(row)
        else:
            without_text.append(row)
    if not pairs:
        return without_text

    model = _load_model(model_name)
    scores = model.predict(pairs, batch_size=8, show_progress_bar=False)
    if getattr(scores, "ndim", 1) != 1 or len(scores) != len(scored_rows):
        raise ValueError("cross-encoder должен возвращать один балл релевантности на статью")
    ranked = []
    for row, score in zip(scored_rows, scores, strict=True):
        score = float(score)
        if not isfinite(score):
            raise ValueError("cross-encoder вернул некорректный балл релевантности")
        ranked.append({**row, "rerank_score": score})
    ranked.sort(key=lambda row: row["rerank_score"], reverse=True)
    return ranked + without_text
