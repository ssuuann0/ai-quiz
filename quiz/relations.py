"""Проверяемые противопоставления для явно выраженных связей в лекции."""

import re

_PAIRS = (
    ("снижает", "повышает"),
    ("уменьшает", "увеличивает"),
    ("замедляет", "ускоряет"),
    ("усиливает", "ослабляет"),
    ("препятствует", "способствует"),
    ("ограничивает", "расширяет"),
    ("снижается", "повышается"),
    ("уменьшается", "увеличивается"),
    ("замедляется", "ускоряется"),
    ("возрастает", "падает"),
    ("закрываются", "открываются"),
    ("закрывается", "открывается"),
    ("нагревается", "охлаждается"),
    ("расширяется", "сжимается"),
    ("растёт", "снижается"),
    ("растет", "снижается"),
)
_OPPOSITE = {a: b for a, b in _PAIRS}
for a, b in _PAIRS:
    _OPPOSITE.setdefault(b, a)
_VERB = re.compile(r"\b(" + "|".join(_OPPOSITE) + r")\b")
_ORDER = re.compile(
    r"(Первый|Последний) (добавленный|вставленный|помещённый|загруженный) "
    r"элемент ([а-яёА-ЯЁ-]+) (извлекается|удаляется|обрабатывается) первым[.!]?"
)
_TRANSFER = {
    "поглощает": "выделяет",
    "поглощают": "выделяют",
    "выделяет": "поглощает",
    "выделяют": "поглощают",
    "отдаёт": "получает",
    "получает": "отдаёт",
    "испаряет": "поглощает",
    "испаряют": "поглощают",
    "накапливает": "расходует",
    "расходует": "накапливает",
    "пропускает": "задерживает",
    "задерживает": "пропускает",
    "передаёт": "принимает",
    "принимает": "передаёт",
    "отражает": "поглощает",
}
_PROCESS = {
    "выделяется": "поглощается",
    "поглощается": "выделяется",
    "образуется": "расходуется",
    "образуются": "расходуются",
    "расходуется": "образуется",
    "расходуются": "образуются",
}
_FLOW = {
    "поступает",
    "поступают",
    "перемещается",
    "перемещаются",
    "движется",
    "движутся",
    "передаётся",
    "передаются",
}
_EXPLICIT = re.compile(r"\b(" + "|".join(sorted(set(_TRANSFER) | set(_PROCESS) | _FLOW)) + r")\b")
_IF = re.compile(r"Если ([^,;.!?]+), (?:то )?([^,;.!?]+)[.!]?")
_DIRECTIONS = {
    "левой": "правой",
    "правой": "левой",
    "левую": "правую",
    "правую": "левую",
    "влево": "вправо",
    "вправо": "влево",
    "вверх": "вниз",
    "вниз": "вверх",
    "назад": "вперёд",
    "вперёд": "назад",
    "раньше": "позже",
    "позже": "раньше",
    **_OPPOSITE,
}


def _conditional(source):
    match = _IF.fullmatch(source)
    if not match or re.search(r"\b(не|либо|или|может|иногда|обычно)\b", source, re.I):
        return None
    premise, result = match.groups()
    opposable = [word for word in re.finditer(r"\w+", result) if word[0] in _DIRECTIONS]
    if len(opposable) != 1:
        return None
    word = opposable[0]
    alternative = result[: word.start()] + _DIRECTIONS[word[0]] + result[word.end() :]
    return premise, _upper(result), _upper(alternative)


def relation_edges(sentences):
    for number, source in sentences.items():
        condition = _conditional(source)
        if condition:
            left, right = source.rstrip(".!").split(", ", 1)
            action, _, obj = right.partition(" ")
            if obj:
                yield dict(
                    sentence_id=number,
                    source=source,
                    subject=left + ",",
                    relation=action,
                    object=obj,
                )
                continue
        observation = _OBSERVATION.fullmatch(source)
        if observation:
            yield dict(
                sentence_id=number,
                source=source,
                subject=observation["label"] + " " + observation["id"],
                relation=observation["metric"],
                object=observation["value"] + " " + observation["units"],
            )
            continue
        order = _ORDER.fullmatch(source)
        if order:
            yield dict(
                sentence_id=number,
                source=source,
                subject=source.split(" " + order[4])[0],
                relation=order[4],
                object="первым",
            )
            continue
        if (
            len(source) > 250
            or source.endswith("?")
            or re.search(r"\b(не|либо|или|может|если)\b", source, re.I)
        ):
            continue
        line = source.rstrip(".!")
        for match in (*_VERB.finditer(line), *_EXPLICIT.finditer(line)):
            left, right = line[: match.start()].strip(), line[match.end() :].strip()
            if not left or not right or right.startswith(",") or left.endswith(" и"):
                continue
            yield dict(
                sentence_id=number, source=source, subject=left, relation=match[0], object=right
            )
            break


def _upper(s):
    return s[:1].upper() + s[1:]


def _choice(prompt, answers, wrong, edges, rng, mode):
    options = list(dict.fromkeys([*answers, *wrong]))
    rng.shuffle(options)
    return dict(
        type=mode,
        prompt=prompt,
        options=options,
        correct_indices=[i for i, o in enumerate(options) if o in answers],
        sources=[dict(sentence_id=e["sentence_id"], text=e["source"]) for e in edges],
        evidence=[e["source"] for e in edges],
    )


def _contrast(edge):
    """Возвращает тему, вопрос и альтернативу для простого процесса."""
    left, verb, right = (edge[k] for k in ("subject", "relation", "object"))
    if re.search(
        r"[,;:]|\b(но|или|если|не|может|только|иногда|обычно|затем)\b", edge["source"], re.I
    ):
        return
    if left.lower().split()[0] in {"он", "они", "оно", "она", "это", "также", "здесь", "поэтому"}:
        return
    if verb in _TRANSFER and len(left.split()) <= 5:
        if re.search(r"\b(из|от|к|в|на|для|при|по)\b", left, re.I):
            return
        # При изменении направления меняется и предлог.
        backward = right
        if right.startswith("из "):
            if verb not in {"поглощает", "поглощают"}:
                return
            match = re.fullmatch(r"из ([а-яё-]+) (.+)", right)
            if not match:
                return
            backward = match[2]
        if re.search(r"\b(из|от|для|при)\b", backward):
            return
        role = "выполняют" if verb.endswith(("ют", "ут", "ят", "ат")) else "выполняет"
        subject = left[0].lower() + left[1:] if not left.isupper() else left
        return (
            left,
            f"Какую функцию {role} {subject} согласно лекции?",
            f"{left} {_TRANSFER[verb]} {backward}.",
        )
    if verb in _PROCESS and left.startswith(("В результате ", "При ", "Во время ")):
        if " из " in left:
            return
        return (
            left,
            f"Что происходит {left[0].lower() + left[1:]}?",
            f"{left} {_PROCESS[verb]} {right}.",
        )
    if verb in _FLOW:
        if left.startswith("Через ") and " в " in left and verb == "поступает":
            via, destination = left.split(" в ", 1)
            return (
                via,
                f"Как происходит перенос вещества {via.lower()} в {destination}?",
                (f"{_upper(right)} движется {via.lower()} только наружу."),
            )
        path = re.fullmatch(r"от (\S+) к (\S+)( по .+)?", right)
        if path and verb.startswith(("движ", "перемещ")):
            subject = left[0].lower() + left[1:]
            return (
                left,
                f"В каком направлении {verb} {subject}?",
                (
                    f"{left} остаются на месте и не достигают пункта назначения."
                    if verb.endswith(("ются", "утся"))
                    else f"{left} остаётся на месте и не достигает пункта назначения."
                ),
            )
        if (
            left.startswith(("Через ", "По "))
            and right.startswith(("к ", "в ", "на "))
            and verb == "поступает"
        ):
            route, _, what = left.rpartition(" ")
            if len(route.split()) < 2:
                return
            return (
                route,
                f"Как {route.lower()} движется {what}?",
                (f"{_upper(what)} задерживается на пути и не попадает {right}."),
            )


def _fact_question(mode, edge, prompt, wrong, rng):
    if mode == "open":
        return dict(
            type=mode,
            prompt=prompt,
            expected_points=[edge["source"]],
            sources=[dict(sentence_id=edge["sentence_id"], text=edge["source"])],
            evidence=[edge["source"]],
        )
    return _choice(prompt, [edge["source"]], [wrong], [edge], rng, mode)


_OBSERVATION = re.compile(
    r"(?P<label>[^\d.,;:!?]{1,60})\s+(?P<id>\d{1,6})\s+"
    r"(?P<metric>[^\d.,;:!?]{1,60})\s+(?P<value>\d{1,8})\s+"
    r"(?P<units>(?:градус(?:ов|а)?|грамм(?:ов|а)?|метр(?:ов|а)?|секунд[ыа]?|"
    r"литр(?:ов|а)?|кг|мл|см|мм|км|м|г|л|°C|Вт|Па|%)(?: [а-яё-]+){0,3})[.!]?"
)


def _comparisons(sentences, mode, rng):
    """По одной паре наблюдений на показатель, без вывода о причинности."""
    groups = {}
    for number, source in sentences.items():
        match = _OBSERVATION.fullmatch(source)
        if not match:
            continue
        key = match["label"], match["metric"], match["units"]
        rows = groups.setdefault(key, {})
        index = int(match["id"])
        value = int(match["value"])
        if index in rows and (not rows[index] or rows[index][0] != value):
            rows[index] = None
        else:
            rows[index] = value, dict(sentence_id=number, source=source)
    for rows in groups.values():
        valid = [item for item in rows.values() if item]
        if len(valid) < 2:
            continue
        low, a = min(valid, key=lambda row: row[0])
        high, b = max(valid, key=lambda row: row[0])
        if high == low:
            continue
        delta = high - low
        edges = sorted([a, b], key=lambda edge: edge["sentence_id"])
        first = edges[0] is b
        intro = " ".join(edge["source"] for edge in edges)
        larger, smaller = ("первом", "втором") if first else ("втором", "первом")
        rank = f"Максимум в {larger} наблюдении."
        difference = f"Разность значений по модулю равна {delta}."
        if mode == "open":
            question = dict(
                type=mode,
                prompt=f"{intro} В каком из двух наблюдений значение выше и на сколько?",
                expected_points=[rank, difference],
                evidence=[edge["source"] for edge in edges],
                sources=[
                    dict(sentence_id=edge["sentence_id"], text=edge["source"]) for edge in edges
                ],
            )
        elif mode == "multiple_choice":
            question = _choice(
                f"{intro} Какие два вывода следуют из этих измерений?",
                [rank, difference],
                [
                    f"Максимум в {smaller} наблюдении.",
                    f"Разность значений по модулю равна {delta + 1}.",
                ],
                edges,
                rng,
                mode,
            )
        else:
            question = _choice(
                f"{intro} Чему равна разность двух измерений по модулю?",
                [str(delta)],
                [str(delta + 1), str(delta - 1)],
                edges,
                rng,
                mode,
            )
        question["measurements"] = [high, low] if first else [low, high]
        yield question


def _order_questions(graph, mode, rng):
    orders = {}
    for edge in graph["edges"]:
        match = _ORDER.fullmatch(edge["source"])
        if match:
            orders.setdefault(match[3], {})[match[1]] = edge
    ordering = []
    for name, rules in orders.items():
        if len(rules) != 1:
            continue
        order, edge = next(iter(rules.items()))
        match = _ORDER.fullmatch(edge["source"])
        action = {"извлекается": "извлекут", "удаляется": "удалят", "обрабатывается": "обработают"}[
            match[4]
        ]
        first, other = ("А", "Б") if order == "Первый" else ("Б", "А")
        ordering.append(
            (
                edge,
                f"Первым {action} элемент {first} из {name}.",
                f"Первым {action} элемент {other} из {name}.",
            )
        )
        prompt = f"Сначала добавили элемент А, затем Б. Какой элемент {name} {action} первым"
        if mode == "single_choice":
            yield _choice(
                prompt + "?", [f"Элемент {first}"], [f"Элемент {other}"], [edge], rng, mode
            )
        elif mode == "open":
            yield dict(
                type=mode,
                prompt=prompt + " и почему?",
                expected_points=[f"Элемент {first}.", edge["source"]],
                sources=[dict(sentence_id=edge["sentence_id"], text=edge["source"])],
                evidence=[edge["source"]],
            )
    if mode == "multiple_choice":
        for i in range(0, len(ordering) - 1, 2):
            a, b = ordering[i : i + 2]
            yield _choice(
                "В каждую структуру сначала добавили А, затем Б. Какие прогнозы верны?",
                [a[1], b[1]],
                [a[2], b[2]],
                [a[0], b[0]],
                rng,
                mode,
            )


def _edge_questions(edge, mode, rng, known, contrasts, simple):
    condition = _conditional(edge["source"])
    if condition:
        premise, outcome, opposite = condition
        if any(f"если {premise}, {prefix}{opposite}".casefold() in known for prefix in ("", "то ")):
            return
        prompt = f"Что произойдёт, если {premise}?"
        if mode == "open":
            yield dict(
                type=mode,
                prompt=prompt,
                expected_points=[outcome],
                sources=[dict(sentence_id=edge["sentence_id"], text=edge["source"])],
                evidence=[edge["source"]],
            )
        elif mode == "single_choice":
            yield _choice(prompt, [outcome], [opposite], [edge], rng, mode)
        else:
            contrasts.append(
                (
                    "Если " + premise,
                    edge,
                    f"Если {premise}, то {opposite[0].lower() + opposite[1:]}.",
                )
            )
        return
    contrast = _contrast(edge)
    if contrast:
        topic, prompt, wrong = contrast
        if wrong.casefold().rstrip(".!") not in known:
            if mode != "multiple_choice":
                yield _fact_question(mode, edge, prompt, wrong, rng)
            else:
                contrasts.append((topic, edge, wrong))
        return
    yield from _effect_questions(edge, mode, rng, known, simple)


def _effect_questions(edge, mode, rng, known, simple):
    left, verb, right = (edge[k] for k in ("subject", "relation", "object"))
    if verb not in _OPPOSITE or edge["source"].rstrip(".!") != f"{left} {verb} {right}":
        return
    if re.search(r"\b(не|или|может|если|либо)\b", edge["source"], re.I):
        return
    opposite = _OPPOSITE[verb]
    if f"{left} {opposite} {right}".casefold() in known:
        return
    double = re.fullmatch(r"([^,;]+) и (\w+) ([^,;]+)", right)
    if double and double[2] in _OPPOSITE and "," not in left:
        first, second, obj = double.groups()
        prompt = f"Какие два последствия имеет {left[0].lower() + left[1:]}?"
        correct = [f"{left} {verb} {first}.", f"{left} {second} {obj}."]
        wrong = [f"{left} {opposite} {first}.", f"{left} {_OPPOSITE[second]} {obj}."]
        if len(set(correct + wrong)) != 4 or any(s.casefold().rstrip(".") in known for s in wrong):
            return
        if mode == "multiple_choice":
            yield _choice(prompt, correct, wrong, [edge], rng, mode)
        elif mode == "open":
            item = _fact_question(mode, edge, prompt, "", rng)
            item["expected_points"] = correct
            yield item
        else:
            yield _choice(
                prompt,
                [edge["source"]],
                [
                    f"{left} {opposite} {first} и {second} {obj}.",
                    f"{left} {verb} {first} и {_OPPOSITE[second]} {obj}.",
                ],
                [edge],
                rng,
                mode,
            )
        return
    # У глагола перед запятой нет пробела, поэтому разбираем исходную строку.
    pair = re.fullmatch(
        r"При ([а-яё-]+) ([^,]+) (\w+), что (\w+) ([^,;]+)", edge["source"].rstrip(".!")
    )
    if pair and mode == "multiple_choice":
        when, subject, action, effect, obj = pair.groups()
        if action in _OPPOSITE and effect in _OPPOSITE:
            answers = [_upper(subject) + " " + action, "Происходящее " + effect + " " + obj]
            wrong = [
                _upper(subject) + " " + _OPPOSITE[action],
                "Происходящее " + _OPPOSITE[effect] + " " + obj,
            ]
            yield _choice(
                f"Что происходит при {when} и к чему это приводит?",
                answers,
                wrong,
                [edge],
                rng,
                mode,
            )
        return
    if left.endswith(", что"):
        cause = left[:-5]
        prompt = f"Какое последствие имеет следующая ситуация: «{cause}»?"
        prefix = "Это"
    elif (
        verb
        in {
            "снижает",
            "повышает",
            "уменьшает",
            "увеличивает",
            "замедляет",
            "ускоряет",
            "усиливает",
            "ослабляет",
            "препятствует",
            "способствует",
            "ограничивает",
            "расширяет",
        }
        and not re.search(r"[,;:]|\b(и|а|но)\b", left + " " + right)
        and not left.startswith(("При ", "Если ", "Когда ", "Это ", "Он ", "Она "))
    ):
        prompt = f"Какое действие оказывает {left[:1].lower() + left[1:]}?"
        prefix = left
    else:
        return
    correct = f"{prefix} {verb} {right}."
    wrong = f"{prefix} {opposite} {right}."
    if mode == "open":
        yield dict(
            type=mode,
            prompt=prompt,
            expected_points=[correct],
            sources=[dict(sentence_id=edge["sentence_id"], text=edge["source"])],
            evidence=[edge["source"]],
        )
    elif mode == "single_choice":
        yield _choice(prompt, [correct], [wrong], [edge], rng, mode)
    elif prefix == left:
        simple.append((edge, correct, wrong))


def _paired_questions(contrasts, simple, mode, rng):
    for i in range(0, len(contrasts) - 1, 2):
        a, b = contrasts[i : i + 2]
        options = [a[1]["source"], b[1]["source"], a[2], b[2]]
        if len(set(options)) != 4 or a[0] == b[0]:
            continue
        yield _choice(
            "Какие утверждения верно передают смысл фрагментов, "
            f"начинающихся со слов «{a[0]}» и «{b[0]}»?",
            options[:2],
            options[2:],
            [a[1], b[1]],
            rng,
            mode,
        )
    for i in range(0, len(simple) - 1, 2):
        a, b = simple[i : i + 2]
        if a[0]["subject"] == b[0]["subject"] or len({a[1], b[1], a[2], b[2]}) != 4:
            continue
        yield _choice(
            "Какие эффекты описаны в лекции для двух факторов "
            f"«{a[0]['subject']}» и «{b[0]['subject']}»?",
            [a[1], b[1]],
            [a[2], b[2]],
            [a[0], b[0]],
            rng,
            mode,
        )


def relation_questions(graph, mode, rng):
    """Строит задания только для поддержанных конструкций. Остальные обрабатывает LLM."""
    simple = []
    contrasts = []
    sentences = graph.get("sentences", {})
    known = {s.casefold().rstrip(".!") for s in sentences.values()}
    yield from _order_questions(graph, mode, rng)
    for edge in graph["edges"]:
        yield from _edge_questions(edge, mode, rng, known, contrasts, simple)
    yield from _paired_questions(contrasts, simple, mode, rng)
    yield from _comparisons(sentences, mode, rng)
