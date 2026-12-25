"""Запросы к модели и разбор JSON, включая оборванные ответы локальной модели."""

import json
import re

from quiz.context_graph import QuizModelError, model_json_reply


class ModelReplyError(QuizModelError):
    """Модель ответила, но её ответ не удалось разобрать."""


def _parse_model_reply(reply: str) -> dict:
    decoder = json.JSONDecoder()
    try:
        result = json.loads(reply)
    except json.JSONDecodeError as error:
        # При достижении лимита берём только полностью записанные вопросы.
        start = re.match(r'\s*\{\s*"(questions|distractors)"\s*:\s*\[', reply)
        if start:
            field = start.group(1)
            item_type = dict if field == "questions" else str
            entries = []
            remaining = reply[start.end() :].lstrip()
            while remaining:
                try:
                    entry, end = decoder.raw_decode(remaining)
                except json.JSONDecodeError:
                    if field == "questions":
                        partial = _recover_question_before_distractors(remaining)
                        if partial is not None:
                            entries.append(partial)
                    break
                if not isinstance(entry, item_type):
                    break
                entries.append(entry)
                remaining = remaining[end:].lstrip()
                if not remaining.startswith(","):
                    break
                remaining = remaining[1:].lstrip()
            if entries:
                return {field: entries}
        raise ModelReplyError(
            "Модель не завершила ответ. Попробуй сгенерировать один вопрос."
        ) from error
    if not isinstance(result, dict):
        raise ModelReplyError("Модель вернула ответ в неожиданном формате.")
    return result


def _recover_question_before_distractors(fragment: str) -> dict | None:
    """Сохраняет готовую формулировку и ключ при обрыве списка вариантов."""
    start = re.search(r',\s*"distractors"\s*:\s*\[', fragment)
    if start is None:
        return None
    try:
        question = json.loads(fragment[: start.start()] + "}")
    except json.JSONDecodeError:
        return None
    if not isinstance(question, dict) or not isinstance(question.get("correct"), list):
        return None
    try:
        parsed = _parse_model_reply('{"distractors":' + fragment[start.end() - 1 :])
    except ModelReplyError:
        parsed = {}
    question["distractors"] = parsed.get("distractors", [])
    return question


def _ask_model(
    instructions, data, *, schema, max_new_tokens, max_time=120, examples=(), temperature=0
):
    reply = model_json_reply(
        [
            {"role": "system", "content": instructions},
            *examples,
            {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
        ],
        schema,
        max_tokens=max_new_tokens,
        max_time=max_time,
        temperature=temperature,
    )
    return _parse_model_reply(reply)
