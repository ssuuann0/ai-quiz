import os
from unittest.mock import patch
from types import SimpleNamespace

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "quiz_site")
import django

django.setup()
from django.test import Client, TestCase
from quiz_views import _generate_quiz, _pool
from question_generator import _grounded_wording, _distinct_distractors
from grading import _first_out
from question_generator import check_open_answer
from lecture_processing import process_lecture
from quiz_views import QUESTION_TYPES
from django.core.files.uploadedfile import SimpleUploadedFile
from quality import screen


class QuizTests(TestCase):
    def test_conditions_and_explanations(self):
        lecture = process_lecture(
            text=(
                "Если давление растёт, то клапан открывается. "
                "Если давление падает, клапан закрывается."
            )
        )
        (item,) = _generate_quiz(QUESTION_TYPES["multiple_choice"][0], lecture, 1)
        self.assertCountEqual(
            [item["options"][i] for i in item["correct_indices"]], item["evidence"]
        )
        self.assertIsNone(
            screen(
                dict(
                    type="open",
                    prompt="Почему необходима сортировка?",
                    expected_points=["Потому что требуется сравнение со средним элементом."],
                    evidence=["Для поиска необходима сортировка."],
                )
            )
        )

    @patch("context_graph.model_json_reply", side_effect=AssertionError("Лишний вызов модели"))
    def test_graph_bank_on_new_topic(self, model):
        lecture = process_lecture(
            text=(
                "Фильтр задерживает пыль. Зеркало отражает свет. "
                "Нагрев ускоряет реакцию и повышает давление. "
                "При охлаждении клапан закрывается, что уменьшает расход газа."
            )
        )
        for mode, (generator, _) in QUESTION_TYPES.items():
            batch = _generate_quiz(generator, lecture, 50)
            self.assertEqual(len(batch), 50)
            distinct = {q["prompt"] for q in batch}
            self.assertGreaterEqual(len(distinct), 3)
            self.assertEqual(len({q["prompt"] for q in batch[: len(distinct)]}), len(distinct))
            for item in batch:
                self.assertEqual(item["type"], mode)
                self.assertTrue(all(quote in lecture.text for quote in item["evidence"]))

    def test_comparison(self):
        lecture = process_lecture(
            text="В опыте 1 масса составила 18 кг. В опыте 2 масса составила 25 кг."
        )
        (q,) = _generate_quiz(QUESTION_TYPES["open"][0], lecture, 1)
        self.assertEqual(q["measurements"], [18, 25])
        for value, expected in [
            ("Во втором на 7", "Верно"),
            ("Во втором", "Частично верно"),
            ("В первом на 8", "Неверно"),
        ]:
            self.assertEqual(check_open_answer(q, value)[0], expected)
        (item,) = _generate_quiz(QUESTION_TYPES["multiple_choice"][0], lecture, 1)
        answers = [item["options"][i] for i in item["correct_indices"]]
        self.assertCountEqual(answers, q["expected_points"])

    @patch("question_generator._generate_with_model")
    def test_expand(self, model):
        from question_generator import ModelReplyError

        model.side_effect = ModelReplyError("Нет дополнительных заданий")
        lecture = process_lecture(
            text="Фильтр задерживает пыль. Зеркало отражает свет. Температуру измеряют термометром."
        )
        generator = QUESTION_TYPES["single_choice"][0]
        self.assertEqual(len(_generate_quiz(generator, lecture, 5)), 5)
        model.assert_not_called()
        self.assertEqual(len(_generate_quiz(generator, lecture, 5, expand=True)), 5)
        self.assertTrue(model.called)

    @patch("question_generator._generate_with_model")
    def test_skip_failed_retry(self, model):
        from question_generator import ModelReplyError

        model.side_effect = ModelReplyError("Нет дополнительных заданий")
        lecture = process_lecture(text="Зеркало отражает свет. Линза прозрачна.")
        generator = QUESTION_TYPES["single_choice"][0]
        self.assertEqual(len(_generate_quiz(generator, lecture, 3)), 3)
        calls = model.call_count
        self.assertGreater(calls, 0)
        self.assertEqual(len(_generate_quiz(generator, lecture, 50)), 50)
        self.assertEqual(model.call_count, calls)

    def test_quality(self):
        joint = "Нагрев ускоряет реакцию и повышает давление."
        self.assertIsNone(
            screen(
                dict(
                    type="multiple_choice",
                    prompt="Как влияет нагрев?",
                    evidence=[joint, joint],
                    correct_indices=[0, 1],
                    options=[
                        "Повышает давление",
                        "Ускоряет реакцию и повышает давление",
                        "Охлаждает",
                    ],
                )
            )
        )
        listed = screen(
            dict(
                type="open",
                prompt="Какие вещества выделились?",
                evidence=["Выделились кислород и водород."],
                expected_points=["Кислород и водород."],
            )
        )
        self.assertEqual(listed["expected_points"], ["Кислород", "водород"])
        quote = "По сосудам стебля вода поступает к листьям."
        points = [
            "Вода движется по сосудам стебля к листьям.",
            "Сосуды стебля транспортируют воду к листьям.",
        ]
        q = dict(
            type="open",
            prompt="Как вода поступает к листьям?",
            expected_points=points,
            evidence=[quote, quote],
        )
        self.assertEqual(len(screen(q)["expected_points"]), 1)
        self.assertIsNone(screen(dict(q, prompt="Почему вода движется по стеблю к листьям?")))
        self.assertIsNone(screen(dict(q, evidence=[quote, "Листья испаряют воду через устьица."])))
        self.assertIsNone(
            screen(
                dict(
                    type="single_choice",
                    prompt="Почему скорость выше?",
                    evidence=["Скорость составила 10 метров в секунду."],
                    options=["Из-за ветра", "Из-за наклона"],
                    correct_indices=[0],
                )
            )
        )

    def test_nested_options(self):
        opts = ['{"answer":"Первый","sentence_id":1}', '{"answer":', "Последний", "Первый"]
        self.assertEqual(_distinct_distractors(opts, ["Последний"]), ["Первый"])

    def test_order(self):
        self.assertEqual(_first_out("Последний добавленный элемент извлекается первым."), "последн")
        self.assertEqual(_first_out("Сначала берут то, что положили первым."), "перв")
        self.assertEqual(_first_out("Сначала вернётся то, что положили последним."), "последн")
        self.assertIsNone(_first_out("Последний добавленный элемент не извлекается первым."))

    @patch("grading._ask_model", side_effect=AssertionError("Лишний вызов модели"))
    def test_literal_list(self, model):
        question = dict(
            type="open",
            prompt="Какие детали заменили?",
            expected_points=["Пружина", "Кнопка"],
            evidence=["Заменили пружину и кнопку."],
        )
        for text, expected in [
            ("Кнопку и пружину", "Верно"),
            ("Кнопку", "Частично верно"),
            ("Ни пружину, ни кнопку", "Неверно"),
        ]:
            self.assertEqual(check_open_answer(question, text)[0], expected)

    def test_open_real_flow_and_repeat(self):
        client = Client(HTTP_HOST="localhost")
        text = "При нагревании клапан открывается, что снижает давление."
        response = client.post("/", dict(lecture=text, question_type="open", count=1))
        url = response.url
        point = client.session["quiz"]["questions"][0]["expected_points"][0]
        self.assertIn("снижает давление", point)
        response = client.post(url, dict(action="answer", answer=point), follow=True)
        self.assertNotIn("Все пункты раскрыты", response.content.decode())
        response = client.post(url, dict(action="finish"), follow=True)
        self.assertIn("Все пункты раскрыты", response.content.decode())

    @patch("grading._ask_model")
    def test_no_invented_quotes(self, model):
        q = dict(
            type="open",
            prompt="Какие условия нужны?",
            expected_points=["Питание", "Вентиляция"],
            evidence=["Нужны питание и вентиляция."],
        )
        model.return_value = dict(p1="Электричество", p2="Приток воздуха", mistake="")
        grade, feedback = check_open_answer(q, "Электричество")
        self.assertEqual(grade, "Частично верно")
        self.assertIn("Вентиляция", feedback)
        self.assertEqual(check_open_answer(q, "Я не знаю")[0], "Неверно")
        self.assertEqual(check_open_answer(q, "Электричество и приток воздуха")[0], "Верно")

    def test_txt_end_and_modes(self):
        last = "При нагревании клапан открывается, что снижает давление."
        text = "Датчик отслеживает состояние системы. " * 120 + last
        file = SimpleUploadedFile("lecture.txt", text.encode("cp1251"))
        lecture = process_lecture(uploaded_file=file)
        self.assertEqual(lecture.text, text)
        self.assertEqual(lecture.graph["edges"][-1]["source"], last)
        for mode, (generator, _) in QUESTION_TYPES.items():
            (q,) = _generate_quiz(generator, lecture, 1)
            self.assertEqual(q["evidence"], [last])
            if mode == "open":
                self.assertIn("снижает давление", q["expected_points"][0])
            else:
                answers = [q["options"][i] for i in q["correct_indices"]]
                self.assertEqual(len(answers), 1 if mode == "single_choice" else 2)
                self.assertTrue(any("снижает" in a for a in answers))

    def test_real_choice_flow(self):
        text = "При охлаждении клапан закрывается, что увеличивает давление."
        for mode in ("single_choice", "multiple_choice"):
            client = Client(HTTP_HOST="localhost")
            response = client.post("/", dict(lecture=text, question_type=mode, count=1))
            url = response.url
            q = client.session["quiz"]["questions"][0]
            response = client.post(
                url, dict(action="answer", answer=q["correct_indices"]), follow=True
            )
            self.assertEqual(response.status_code, 200)
            response = client.post(url, dict(action="finish"), follow=True)
            self.assertIn("1 из 1", response.content.decode())

    def setUp(self):
        _pool.cache_clear()

    def test_reject_example_and_invented_sites(self):
        evidence = ["За сутки растение на участке 59 потеряло 13 граммов воды."]
        self.assertFalse(
            _grounded_wording(
                "Какие условия помогут быстрее высушить влажное полотенце?", [], evidence
            )
        )
        self.assertFalse(
            _grounded_wording(
                "Какое растение потеряло больше воды за сутки?",
                ["Растение на участке 62"],
                evidence,
            )
        )
        self.assertTrue(
            _grounded_wording(
                "Сколько воды потеряло растение на участке 59?",
                ["13 граммов", "14 граммов"],
                evidence,
            )
        )

    def test_cycles_and_cache(self):
        lecture = SimpleNamespace(text="текст", graph={"sentences": {1, 2, 3}})

        def generate(graph, **kwargs):
            return [
                dict(prompt=f"Почему {i}?", sources=[dict(sentence_id=i)])
                for i in sorted(graph["sentences"] - kwargs["used_source_ids"])[: kwargs["count"]]
            ]

        first = _generate_quiz(generate, lecture, 1)
        questions = _generate_quiz(generate, lecture, 100)
        self.assertEqual(len(questions), 100)
        self.assertIs(first[0], questions[0])
        for i in range(0, 99, 3):
            self.assertEqual(len({q["prompt"] for q in questions[i : i + 3]}), 3)
            self.assertNotEqual(questions[i + 2], questions[i + 3])

    @patch("quiz_views.process_lecture")
    @patch("quiz_views._generate_quiz")
    @patch("quiz_views.check_open_answer")
    def test_open_review(self, grade, generate, process):
        process.return_value = SimpleNamespace(text="Лекция")
        generate.return_value = [dict(prompt="Как это работает?", type="open")]
        grade.return_value = ("Частично верно", "Не хватает второго пункта.")
        client = Client(HTTP_HOST="localhost")
        start = client.post("/", dict(lecture="Лекция", question_type="open", count=1))
        url = start.url
        data = dict(action="answer", answer="Первый пункт")
        for _ in range(2):
            response = client.post(url, data, follow=True)
            self.assertNotIn("Частично верно", response.content.decode())
        grade.assert_called_once()
        response = client.post(url, dict(action="finish"), follow=True)
        self.assertIn("Частично верно", response.content.decode())
        self.assertIn("Не хватает второго пункта.", response.content.decode())
