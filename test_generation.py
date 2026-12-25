"""Проверка пути генерации через модель без загрузки её весов."""

from random import Random
from unittest import TestCase
from unittest.mock import patch

from quiz.question_generator import _generate_with_model


class ModelGenerationTests(TestCase):
    def test_questions_and_keys_survive_model_review(self):
        facts = ["Фильтр задерживает пыль.", "Вентилятор подаёт воздух."]
        edges = [dict(sentence_id=i, source=fact) for i, fact in enumerate(facts, 1)]
        sources = {edge["sentence_id"]: edge for edge in edges}
        for mode in ("single_choice", "multiple_choice", "open"):
            with self.subTest(mode=mode):
                multiple = mode == "multiple_choice"
                answers = facts if multiple else facts[:1]
                item = {
                    "id": 0,
                    "question": (
                        "Какие функции выполняют устройства?"
                        if multiple
                        else "Какую функцию выполняет фильтр?"
                    ),
                    "correct": [dict(answer=a, sentence_id=i) for i, a in enumerate(answers, 1)],
                    "distractors": ["Фильтр нагревает воздух.", "Фильтр повышает давление."],
                }

                def reply(instructions, payload, **kwargs):
                    if "question_ids" in payload:
                        return {"questions": [item]}
                    if "options" in payload:
                        return {
                            key: int(value in answers) for key, value in payload["options"].items()
                        }
                    return {"approved": [0]}

                with patch("quiz.question_generator._ask_model", side_effect=reply) as ask:
                    questions = _generate_with_model(
                        {"edges": edges},
                        " ".join(facts),
                        sources,
                        mode,
                        1,
                        (),
                        Random(3),
                        False,
                        [],
                        frozenset(),
                        set(),
                    )
                self.assertEqual(len(questions), 1)
                self.assertEqual(ask.call_count, 2)
                question = questions[0]
                self.assertEqual(question["type"], mode)
                self.assertEqual(question["evidence"], answers)
                if mode == "open":
                    self.assertEqual(question["expected_points"], answers)
                else:
                    self.assertCountEqual(
                        [question["options"][i] for i in question["correct_indices"]], answers
                    )
