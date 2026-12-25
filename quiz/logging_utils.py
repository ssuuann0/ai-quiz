"""Форматирование ошибок без содержимого запросов и ответов модели."""

import logging
import traceback


class QuizFormatter(logging.Formatter):
    def formatException(self, exc_info):
        # Сообщения исключений сторонних библиотек могут содержать входные данные.
        error_type, _, tb = exc_info
        frames = [
            f"  {frame.filename}:{frame.lineno} in {frame.name}"
            for frame in traceback.extract_tb(tb)
        ]
        return "\n".join(["Traceback (most recent call last):", *frames, error_type.__name__])
