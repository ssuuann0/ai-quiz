"""Сборка тестов из графа и дополнительных вопросов с перемешанными повторами."""

import logging
from functools import lru_cache
from itertools import islice
from random import Random, shuffle
from time import monotonic

from quiz.context_graph import generation_deadline
from quiz.graph_questions import graph_questions
from quiz.model_io import ModelReplyError
from quiz.question_generator import (
    generate_multiple_choice,
    generate_open_question,
    generate_single_choice,
)
from quiz.quiz_text import normalize

logger = logging.getLogger(__name__)

MAX_QUESTIONS = 100
MIN_FAST_QUESTIONS = 2
EXPANSION_SECONDS = 90
POOL_CACHE_SIZE = 12

GENERATORS = {
    "single_choice": generate_single_choice,
    "multiple_choice": generate_multiple_choice,
    "open": generate_open_question,
}


class QuestionPool(list):
    """Запоминает неудачную попытку расширения до явного запроса пользователя."""

    exhausted = False


@lru_cache(maxsize=POOL_CACHE_SIZE)
def _pool(generator, text):
    return QuestionPool()


def _open_from_choice(text):
    for question in _pool(generate_single_choice, text):
        prompt = question["prompt"].casefold()
        if not prompt.startswith(("как ", "почему ", "зачем ", "чем ", "каким образом ")):
            continue
        if any(word in prompt for word in ("вариант", "перечислен", "предложенн", "выберите")):
            continue
        answer = question["options"][question["correct_indices"][0]]
        if len(answer.split()) < 3:
            continue
        yield dict(
            type="open",
            prompt=question["prompt"],
            sources=question["sources"],
            evidence=question["evidence"],
            expected_points=[answer],
        )


def _initial_pool(generator, lecture, mode):
    pool = _pool(generator, lecture.text)
    if mode and not pool:
        candidates = graph_questions(lecture.graph, lecture.text, mode, Random())
        pool.extend(islice(candidates, MAX_QUESTIONS))
    if generator is generate_open_question and not pool:
        pool.extend(_open_from_choice(lecture.text))
    return pool


def fill_cycles(questions, count):
    """Дополняет подборку полными циклами без повторов на границах, если возможно."""
    if questions and len(questions) < count:
        unique = tuple(questions)
        while len(questions) < count:
            cycle = list(unique)
            shuffle(cycle)
            if len(cycle) > 1 and cycle[0] is questions[-1]:
                cycle[0], cycle[1] = cycle[1], cycle[0]
            questions.extend(cycle[: count - len(questions)])
        logger.warning("Готово уникальных вопросов: %s. Всего с повторами: %s.", len(unique), count)

    return questions


def _request_batch(generator, lecture, prompts, source_ids, deadline):
    token = generation_deadline.set(deadline)
    try:
        return generator(
            lecture.graph,
            lecture_text=lecture.text,
            count=1,
            exclude_prompts=tuple(prompts.values()),
            used_source_ids=frozenset(source_ids),
        )
    finally:
        generation_deadline.reset(token)


def generate_quiz(generator, lecture, count, *, expand=False):
    """Возвращает до count уникальных заданий и при необходимости добавляет повторы."""
    mode = next((name for name, fn in GENERATORS.items() if generator is fn), None)
    logger.info("Генерация теста, режим: %s, вопросов: %d", mode, count)
    pool = _initial_pool(generator, lecture, mode)
    questions = pool[:count]
    used_prompts = {normalize(q["prompt"]): q["prompt"] for q in questions}
    used_source_ids = {s["sentence_id"] for q in questions for s in q["sources"]}
    deadline = monotonic() + EXPANSION_SECONDS

    # Маленькие партии дают модели время завершить JSON на CPU.
    while len(questions) < count:
        if (
            mode
            and questions
            and not expand
            and (len(questions) >= MIN_FAST_QUESTIONS or pool.exhausted)
        ):
            break
        if questions and used_source_ids.issuperset(lecture.graph["sentences"]):
            break
        if questions and monotonic() >= deadline:
            break
        try:
            batch = _request_batch(
                generator, lecture, used_prompts, used_source_ids, deadline if questions else None
            )
        except ModelReplyError:
            if not questions:
                raise
            pool.exhausted = True
            logger.warning(
                "Готово вопросов: %s из %s. Следующая партия не прошла проверку.",
                len(questions),
                count,
            )
            break
        previous_total = len(questions)
        for question in batch:
            prompt = question["prompt"]
            key = normalize(prompt)
            if key not in used_prompts:
                used_prompts[key] = prompt
                questions.append(question)
                pool.append(question)
                used_source_ids.update(
                    source["sentence_id"] for source in question.get("sources", [])
                )
                if len(questions) == count:
                    break
        if len(questions) == previous_total:
            pool.exhausted = True
            break
    return fill_cycles(questions, count)
