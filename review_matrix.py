"""Повторно проверяет сохранённые задания без вызова модели и изменения замеров."""

import json
import os
from pathlib import Path
from types import SimpleNamespace

import django

from quiz.quality import screen
from quiz.quiz_service import generate_quiz

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "quiz_site")
django.setup()


def replay(row):
    accepted, dropped, merged = [], [], []
    for candidate in row.get("questions", []):
        question = screen(candidate)
        if question is None:
            dropped.append(candidate["prompt"])
            continue
        if question != candidate:
            merged.append(candidate["prompt"])
        accepted.append(question)
    if accepted:

        def replay_generator(graph, **kwargs):
            return [q for q in accepted if q["prompt"] not in kwargs["exclude_prompts"]][
                : kwargs["count"]
            ]

        lecture = SimpleNamespace(text="replay", graph={"sentences": {-1}})
        result = generate_quiz(replay_generator, lecture, row["count"])
        assert len(result) == row["count"]
        keys = {q["prompt"] for q in accepted}
        assert len(keys) == len(accepted)
        for i in range(0, len(result), len(keys)):
            cycle = result[i : i + len(keys)]
            assert len({q["prompt"] for q in cycle}) == len(cycle)
            if i and len(keys) > 1:
                assert result[i - 1]["prompt"] != cycle[0]["prompt"]
    return dict(
        size=row["size"],
        mode=row["mode"],
        count=row["count"],
        ok=bool(accepted),
        original_seconds=row["seconds"],
        unique=len(accepted),
        removed=dropped,
        merged=merged,
        questions=accepted,
    )


if __name__ == "__main__":
    rows = [
        json.loads(line)
        for line in Path("matrix-qwen3.jsonl").read_text(encoding="utf8").splitlines()
    ]
    reports = [replay(row) for row in rows if row["kind"] == "generation"]
    Path("reviewed-qwen3.jsonl").write_text(
        "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in reports), encoding="utf8"
    )
    print("После фильтра:", sum(r["ok"] for r in reports), "из", len(reports))
    for r in reports:
        if r["count"] == 50:
            print(r["size"], r["mode"], r["unique"], r["removed"], r["merged"])
