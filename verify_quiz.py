"""Локальная проверка. --short запускает три режима по одному вопросу."""

import json
import os
import sys
from time import perf_counter

import django

from quiz.grading import check_open_answer
from quiz.lecture_processing import process_lecture
from quiz.quality import screen
from quiz.quiz_service import GENERATORS, _pool, generate_quiz

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "quiz_site")
os.environ.setdefault("HF_HOME", r"D:\hf-cache")
os.environ["HF_HUB_OFFLINE"] = "1"
variant = next((name for name in ("qwen3", "gemma", "3b") if "--" + name in sys.argv), "1.5b")
os.environ["QUIZ_MODEL_SIZE"] = variant
os.environ.pop("QUIZ_MODEL_PATH", None)
django.setup()

SHORT = (
    "Корни растения поглощают из почвы воду и минеральные соли. "
    "По сосудам стебля вода поступает к листьям. "
    "Листья испаряют воду через устьица. При засухе устьица закрываются, что снижает потерю воды."
)
MEDIUM = SHORT + (
    " Свет необходим растениям для фотосинтеза. Хлорофилл поглощает энергию света. "
    "При фотосинтезе из углекислого газа и воды образуются органические вещества. "
    "В результате фотосинтеза выделяется кислород. Через устьица в лист поступает углекислый газ. "
    "Закрытие устьиц ограничивает поступление углекислого газа и замедляет фотосинтез. "
    "Органические вещества перемещаются от листьев к корням по флоэме."
)
LONG = (
    MEDIUM
    + " "
    + " ".join(
        f"На участке {i} исследователи поддерживали температуру {15 + i % 10} градусов. "
        f"За сутки растение на участке {i} потеряло {10 + i % 7} граммов воды."
        for i in range(1, 61)
    )
    + " Восковой налёт на поверхности листа уменьшает испарение воды."
)
STRUCTURES = (
    "В стеке элементы добавляются на вершину и извлекаются с вершины. "
    "Последний добавленный элемент стека извлекается первым. "
    "В очереди новые элементы добавляются в конец, а удаляются из начала. "
    "Первый добавленный элемент очереди извлекается первым. "
    "Стек подходит для отмены последних действий. "
    "Очередь подходит для обслуживания запросов в порядке поступления."
)


def measure(kind, operation, **row):
    start = perf_counter()
    try:
        row.update(operation())
    except Exception as exc:
        row.update(ok=False, error=repr(exc))
    row.update(kind=kind, seconds=round(perf_counter() - start, 3))
    print(row, flush=True)
    with open(report, "a", encoding="utf8") as file:
        print(json.dumps(row, ensure_ascii=False), file=file)


def generate():
    if "--cold" in sys.argv:
        from quiz.lecture_processing import _cached_graph

        _cached_graph.cache_clear()
        _pool.cache_clear()
    cached = len(_pool(generator, lecture))
    questions = generate_quiz(
        generator, process_lecture(text=lecture), count, expand="--expand" in sys.argv
    )
    unique = {q["prompt"]: q for q in questions}
    assert len(questions) == count
    for i in range(0, count, len(unique)):
        cycle = questions[i : i + len(unique)]
        assert len({q["prompt"] for q in cycle}) == len(cycle)
    for q in unique.values():
        assert screen(q) is not None, q["prompt"]
        assert q["type"] == mode and q["evidence"] and all(e in lecture for e in q["evidence"])
        if mode == "open":
            assert q["expected_points"]
        else:
            keys = set(q["correct_indices"])
            assert all("sentence_id" not in o and not o.startswith("{") for o in q["options"])
            assert len(keys) in ((1,) if mode == "single_choice" else (2, 3, 4))
            assert keys < set(range(len(q["options"])))
    return dict(
        ok=True, cached=min(count, cached), unique=len(unique), questions=list(unique.values())
    )


def grade():
    quote = SHORT.split(". ")[0] + "."
    q = dict(
        type="open",
        prompt="Какие вещества корни получают из почвы?",
        expected_points=["Вода", "Минеральные соли"],
        evidence=[quote],
        sources=[dict(sentence_id=1, text=quote)],
    )
    actual, feedback = check_open_answer(q, answer, lecture_text=SHORT)
    return dict(actual=actual, feedback=feedback, ok=actual == expected)


if __name__ == "__main__":
    short = "--short" in sys.argv
    suffix = "-" + variant if variant != "1.5b" else ""
    suffix += "".join("-" + name for name in ("cold", "expand") if "--" + name in sys.argv)
    grades_only = "--grades-only" in sys.argv
    extra = "--structures" in sys.argv
    report = (
        ("structures" if extra else "grades" if grades_only else "short" if short else "matrix")
        + suffix
        + ".jsonl"
    )
    open(report, "w").close()
    if (
        (not short and not extra and "--cold" not in sys.argv)
        or "--grades" in sys.argv
        or grades_only
    ):
        for expected, answers in [
            (
                "Верно",
                [
                    "Воду и минеральные соли",
                    "Из земли поступают влага и растворённые в ней соли.",
                    "Соли минералов вместе с водой",
                    "Корни всасывают воду с минеральными солями.",
                ],
            ),
            ("Частично верно", ["Воду", "Растение получает влагу.", "Минеральные соли"]),
            (
                "Неверно",
                ["Сахар", "Из грунта поступает только кислород.", "Ни воду, ни минеральные соли."],
            ),
        ]:
            for answer in answers:
                measure("grade", grade, answer=answer, expected=expected)
    if grades_only:
        sys.exit()
    lectures = [STRUCTURES] if extra else [SHORT] if short else [SHORT, MEDIUM, LONG]
    for size, lecture in enumerate(lectures):
        for mode, generator in GENERATORS.items():
            for count in [1] if short or extra else [1, 3, 50]:
                measure("generation", generate, mode=mode, size=size, count=count)
