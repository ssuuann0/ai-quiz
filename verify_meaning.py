"""Независимые примеры для смысловой проверки на разных темах."""

import json
from time import perf_counter
from question_generator import check_open_answer


CASES = [
    (
        "Почему стек подходит для отмены действий?",
        ["Последний добавленный элемент извлекается первым."],
        [
            ("Верно", "Сначала вернётся то, что положили последним."),
            ("Неверно", "Сначала берут то, что положили первым."),
            ("Неверно", "Последний добавленный элемент не извлекается первым."),
        ],
    ),
    (
        "Что происходит при открытии клапана и почему?",
        ["Газ выходит из сосуда.", "Давление в сосуде снижается из-за выхода газа."],
        [
            ("Верно", "Из ёмкости уходит газ, поэтому давление внутри падает."),
            ("Частично верно", "Газ выходит наружу."),
            ("Частично верно", "Газ выходит, а давление растёт."),
            ("Неверно", "В сосуд закачивается газ, давление растёт."),
        ],
    ),
    (
        "Для чего растению нужен свет?",
        ["Свет даёт энергию для фотосинтеза."],
        [
            ("Верно", "Фотосинтез получает энергию от света."),
            ("Неверно", "Чтобы брать воду из почвы."),
        ],
    ),
]


if __name__ == "__main__":
    with open("meaning.jsonl", "w", encoding="utf8") as file:
        for prompt, points, cases in CASES:
            question = dict(type="open", prompt=prompt, expected_points=points, evidence=points)
            for expected, answer in cases:
                start = perf_counter()
                try:
                    actual, feedback = check_open_answer(question, answer)
                except RuntimeError as error:
                    actual, feedback = "Ошибка", str(error)
                row = dict(
                    prompt=prompt,
                    answer=answer,
                    expected=expected,
                    actual=actual,
                    ok=actual == expected,
                    feedback=feedback,
                    seconds=round(perf_counter() - start, 3),
                )
                print(json.dumps(row, ensure_ascii=False), file=file, flush=True)
                print(answer, actual, row["ok"], flush=True)
