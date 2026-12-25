import logging
from io import StringIO
from unittest.mock import patch

from django.test import SimpleTestCase

from quiz.lecture_processing import process_lecture


class QuizLoggingTests(SimpleTestCase):
    def capture_console(self, name):
        logger = logging.getLogger(name)
        self.assertFalse(logger.propagate)
        self.assertEqual(len(logger.handlers), 1)
        handler = logger.handlers[0]
        stream = StringIO()
        self.addCleanup(handler.setStream, handler.setStream(stream))
        return stream

    def test_lecture_logged_once_without_text(self):
        stream = self.capture_console("quiz")
        lecture = "Если давление растёт, то клапан открывается."
        process_lecture(text=lecture)
        output = stream.getvalue()
        self.assertEqual(output.count("Обработка лекции"), 1)
        self.assertRegex(output, r"\d\d:\d\d:\d\d INFO quiz\.lecture_processing ")
        self.assertNotIn(lecture, output)

    @patch("quiz_views.process_lecture", side_effect=RuntimeError("secret-token"))
    def test_generation_error_keeps_stack_without_private_data(self, process):
        stream = self.capture_console("quiz_views")
        response = self.client.post(
            "/", {"lecture": "private-lecture", "question_type": "single_choice", "count": 1}
        )
        self.assertEqual(response.status_code, 503)
        output = stream.getvalue()
        self.assertEqual(output.count("ERROR quiz_views Ошибка генерации теста"), 1)
        self.assertIn("_start_quiz", output)
        self.assertIn("RuntimeError", output)
        self.assertNotIn("secret-token", output)
        self.assertNotIn("private-lecture", output)
