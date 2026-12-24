"""Общие правила сравнения формулировок и вариантов."""

import re


def normalize(text: str) -> str:
    """Приводит ответ к виду, удобному для сравнения."""
    text = " ".join(text.casefold().split())
    return text.rstrip(".!?").rstrip()


def choice_key(text: str) -> str:
    """Убирает вводную часть перед списком: «нужны условия: свет, вода…»."""
    _, separator, tail = text.partition(":")
    if separator and re.search(r"[,;]|\sи\s", tail):
        text = tail
    return " ".join(re.findall(r"\w+", text.casefold().replace("ё", "е")))
