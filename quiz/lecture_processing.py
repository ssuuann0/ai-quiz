"""Принимает лекцию из формы Django и готовит данные для генерации вопросов."""

import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile

from quiz.context_graph import build_context_graph

logger = logging.getLogger(__name__)
_cached_graph = lru_cache(maxsize=4)(build_context_graph)


@dataclass(frozen=True)
class ProcessedLecture:
    text: str
    graph: dict


def _read_txt(uploaded_file: UploadedFile) -> str:
    if Path(uploaded_file.name).suffix.lower() != ".txt":
        raise ValidationError("Загрузи файл с расширением .txt.")

    try:
        # Django open() также возвращает указатель файла в начало.
        uploaded_file.open("rb")
        data = uploaded_file.read()
    except OSError as error:
        logger.exception("Не удалось прочитать файл лекции")
        raise ValidationError("Не удалось прочитать файл. Загрузи его ещё раз.") from error

    for encoding in ("utf-8-sig", "cp1251"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValidationError("Сохрани файл в кодировке UTF-8 и загрузи его ещё раз.")


def process_lecture(
    *,
    text: str = "",
    uploaded_file: UploadedFile | None = None,
) -> ProcessedLecture:
    """Обрабатывает текст или файл. Если переданы оба, использует файл."""
    lecture_text = _read_txt(uploaded_file) if uploaded_file is not None else text
    if not lecture_text.strip():
        raise ValidationError("Введи текст лекции или загрузи непустой файл .txt.")
    if "\x00" in lecture_text:
        raise ValidationError("Передай обычный текст или сохрани файл в кодировке UTF-8.")

    logger.info("Обработка лекции, символов: %d", len(lecture_text))
    try:
        graph = _cached_graph(lecture_text)
    except ValueError as error:
        # Например, текст лекции превышает лимит контекста графа.
        raise ValidationError(str(error)) from error

    return ProcessedLecture(text=lecture_text, graph=graph)
