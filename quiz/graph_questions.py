"""Единая проверка кандидатов из графа для генератора и веб-приложения."""

from quiz.quality import screen
from quiz.quiz_text import normalize
from quiz.relations import relation_questions


def graph_questions(graph, text, mode, rng, exclude_prompts=()):
    """Сохраняет порядок выдачи, убирает повторы и проверяет цитаты."""
    seen = {normalize(prompt) for prompt in exclude_prompts}
    for candidate in relation_questions(graph, mode, rng):
        key = normalize(candidate["prompt"])
        if key in seen or any(quote not in text for quote in candidate["evidence"]):
            continue
        checked = screen(candidate)
        if checked is not None:
            seen.add(key)
            yield checked
