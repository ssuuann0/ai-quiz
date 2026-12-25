"""Консервативная проверка уже собранного вопроса перед показом."""

import re


def _terms(text):
    stop = {
        "почему",
        "зачем",
        "какой",
        "каким",
        "какие",
        "потому",
        "поэтому",
        "через",
        "чтобы",
        "когда",
        "который",
        "вследствие",
        "благодаря",
    }
    return {
        re.sub(r"^([а-я]{3})[аяуыиюе]$", r"\1", word)[:4]
        for word in re.findall(r"\w{4,}", text.casefold().replace("ё", "е"))
        if word not in stop
    }


def screen(question):
    """Возвращает копию при объединении пунктов. None означает отклонение."""
    prompt = question["prompt"]
    if question["type"] == "open":
        answers = question["expected_points"]
    else:
        answers = [question["options"][i] for i in question["correct_indices"]]
    evidence = question["evidence"]
    support = " ".join(evidence)
    if "measurements" in question:
        values = question["measurements"]
        if len(values) != 2 or len(evidence) != 2 or values[0] == values[1]:
            return None
        if any(re.findall(r"\d+", quote)[-1:] != [str(v)] for v, quote in zip(values, evidence)):
            return None
        return question
    if re.search(r"\d", support):
        # Одно измерение само по себе не доказывает причину или сравнение.
        if re.search(
            r"\b(почему|причин\w*|больше|меньше|выше|ниже)\b", prompt, re.I
        ) and not re.search(
            r"\b(из-за|поскольку|поэтому|влияет|больше|меньше|выше|ниже|причин\w*)\b", support, re.I
        ):
            return None
        if any(len(_terms(a)) >= 3 and not (_terms(a) & _terms(support)) for a in answers):
            return None
    if prompt.casefold().startswith("почему "):
        body = _terms(prompt)
        for answer in answers:
            terms = _terms(answer)
            if len(body & terms) >= 3 and len(body - terms) <= 1 and len(terms - body) <= 1:
                return None
            # Цитата, которая повторяет лишь предпосылку, не объясняет её.
            if terms and not ((terms - body) & _terms(support)):
                return None
    if question["type"] == "multiple_choice" and len(set(evidence)) == 1:
        for i, answer in enumerate(answers):
            if re.search(r"\sи\s", answer) and any(
                _terms(answer) & _terms(other) for j, other in enumerate(answers) if i != j
            ):
                return None
    if question["type"] != "open":
        return question
    if len(answers) != len(evidence):
        return question
    # Перечисление без глаголов: используем лишь дословные короткие группы
    # из исходной фразы. Не объединяем пересказ с дополнительными требованиями.
    if prompt.casefold().startswith("какие ") and len(set(evidence)) == 1:
        for answer in answers:
            parts = re.split(r",\s+|\s+и\s+", answer.rstrip("."))
            if (
                2 <= len(parts) <= 4
                and all(1 <= len(p.split()) <= 2 for p in parts)
                and all(_terms(p) and _terms(p) <= _terms(evidence[0]) for p in parts)
                and all(_terms(answer) & _terms(other) for other in answers)
            ):
                return dict(question, expected_points=parts, evidence=[evidence[0]] * len(parts))
    if len(answers) < 2:
        return question
    points, quotes = [], []
    for point, quote in zip(answers, evidence):
        words = _terms(point)
        if len(words) >= 4 and 2 * len(words & _terms(quote)) < len(words):
            return None
        if quote in quotes:
            previous = _terms(points[quotes.index(quote)])
            if len(previous & words) >= 3 and len(previous ^ words) <= 2:
                continue
        points.append(point)
        quotes.append(quote)
    return dict(question, expected_points=points, evidence=quotes)
