from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse

from .models import Attempt


class AccountTests(TestCase):
    lecture = "При нагревании клапан открывается, что снижает давление."
    password = "Sample-Quiz-Registration-987"

    def register(self):
        response = self.client.post(
            "/register/",
            {"username": "Ученик_1", "password1": self.password, "password2": self.password},
        )
        self.assertRedirects(response, "/")
        user = get_user_model().objects.get(username="Ученик_1")
        self.assertTrue(user.check_password(self.password))
        return user

    def start(self, mode="single_choice"):
        response = self.client.post(
            "/",
            {
                "question_type": mode,
                "count": 1,
                "lecture_file": SimpleUploadedFile("lesson.txt", self.lecture.encode()),
            },
        )
        self.assertEqual(response.status_code, 302)
        return response.url

    @patch("quiz.context_graph.load_quiz_model", side_effect=AssertionError("Лишний вызов Qwen"))
    def test_login_to_history_without_model(self, load_model):
        user = get_user_model().objects.create_user("student", password=self.password)
        self.client.post("/login/", {"username": user.username, "password": self.password})
        response = self.client.post(
            "/",
            {
                "lecture": "Если давление растёт, то клапан открывается. "
                "Если давление падает, клапан закрывается.",
                "question_type": "single_choice",
                "count": 1,
            },
        )
        self.assertEqual(response.status_code, 302)
        attempt = user.attempts.get()
        answer = attempt.questions[0]["correct_indices"]
        self.client.post(response.url, {"action": "answer", "answer": answer})
        attempt.refresh_from_db()
        self.assertEqual(attempt.answers["1"], answer)
        self.client.post(response.url, {"action": "finish"})
        attempt.refresh_from_db()
        self.assertEqual(attempt.points, 1)
        self.assertIsNotNone(attempt.finished_at)
        history = self.client.get("/history/")
        self.assertContains(history, response.url)
        self.assertContains(history, "100%")
        load_model.assert_not_called()

    def test_registration_login_and_resume(self):
        user = self.register()
        url = self.start()
        attempt = user.attempts.get()
        self.assertEqual(attempt.lecture, self.lecture)
        self.assertNotIn("quiz", self.client.session)
        self.client.post(
            url, {"action": "answer", "answer": attempt.questions[0]["correct_indices"]}
        )
        second = self.start("multiple_choice")
        self.assertNotEqual(second, url)
        self.assertEqual(user.attempts.count(), 2)
        self.client.post("/logout/")
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertRedirects(self.client.get("/history/"), "/login/?next=/history/")
        response = self.client.post(
            "/login/", {"username": user.username, "password": self.password}, follow=True
        )
        self.assertContains(response, url)
        self.assertContains(response, second)
        self.client.post(url, {"action": "finish"})
        attempt.refresh_from_db()
        self.assertEqual(attempt.points, 1)
        self.assertIsNotNone(attempt.finished_at)
        self.assertContains(self.client.get("/history/"), "100%")
        self.assertContains(self.client.get(url), "1 из 1")
        self.client.post(url, {"action": "answer", "answer": [999]})
        attempt.refresh_from_db()
        self.assertEqual(attempt.answers["1"], attempt.questions[0]["correct_indices"])

    def test_other_user_cannot_access_attempt(self):
        self.register()
        url = self.start()
        other = Client()
        other.force_login(get_user_model().objects.create_user("other"))
        self.assertNotContains(other.get("/history/"), self.lecture)
        self.assertEqual(other.get(url).status_code, 404)
        self.assertEqual(other.post(url, {"action": "answer", "answer": "0"}).status_code, 404)
        self.assertEqual(other.post(url, {"action": "finish"}).status_code, 404)
        self.assertEqual(Attempt.objects.get().answers, {})

    @patch("quiz_views.check_open_answer", return_value=("Частично верно", "Уточни причину."))
    def test_half_point_review(self, grade):
        self.register()
        url = self.start("open")
        self.client.post(url, {"action": "answer", "answer": "Давление падает."})
        self.assertNotContains(self.client.get(url), "Уточни причину.")
        self.client.post(url, {"action": "finish"})
        self.assertEqual(Attempt.objects.get().points, Decimal("0.5"))
        self.assertContains(self.client.get("/history/"), "50%")
        self.assertContains(self.client.get(url), "Уточни причину.")
        grade.assert_called_once()

    def test_multiple_choice_and_zero_score(self):
        self.register()
        url = self.start("multiple_choice")
        q = Attempt.objects.get().questions[0]
        self.client.post(url, {"action": "answer", "answer": q["correct_indices"][:1]})
        self.client.post(url, {"action": "finish"})
        self.assertEqual(Attempt.objects.get().points, 0)
        self.assertContains(self.client.get("/history/"), "0%")

    def test_registration_validation_and_csrf(self):
        strict = Client(enforce_csrf_checks=True)
        self.assertEqual(strict.post(reverse("register"), {}).status_code, 403)
        self.assertEqual(self.client.get("/logout/").status_code, 405)
        self.client.post("/register/", {"username": "test", "password1": "123", "password2": "123"})
        self.assertFalse(get_user_model().objects.exists())

    def test_guest_creates_no_history(self):
        self.start()
        self.assertFalse(Attempt.objects.exists())
