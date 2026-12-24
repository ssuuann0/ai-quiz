"""Страницы Django для регистрации, запуска теста и просмотра попыток."""

import logging
from threading import Lock
from uuid import uuid4

from django.core.exceptions import ValidationError
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.core.paginator import Paginator
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from context_graph import QuizModelError
from attempts.models import Attempt
from lecture_processing import process_lecture
from grading import check_open_answer, score_quiz
from quiz_service import GENERATORS, MAX_QUESTIONS, generate_quiz as _generate_quiz, _pool as _pool

logger = logging.getLogger(__name__)
_generation_lock = Lock()

QUESTION_TYPES = {
    mode: (generator, f"question_{mode.removesuffix('_choice')}.html")
    for mode, generator in GENERATORS.items()
}


@never_cache
@require_http_methods(["GET", "POST"])
def register(request):
    if request.user.is_authenticated:
        return redirect("history")
    form = UserCreationForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        login(request, form.save())
        return redirect("home")
    return render(request, "account.html", {"form": form, "registering": True})


@never_cache
@login_required
def history(request):
    attempts = request.user.attempts.defer("questions", "reviews")
    page = Paginator(attempts, 10).get_page(request.GET.get("page"))
    return render(request, "history.html", {"page": page})


@never_cache
@require_http_methods(["GET", "POST"])
def home(request):
    if request.method == "GET":
        return render(request, "index.html")

    if not _generation_lock.acquire(blocking=False):
        return render(
            request,
            "index.html",
            {
                "lecture": request.POST.get("lecture", ""),
                "question_type": request.POST.get("question_type"),
                "count": request.POST.get("count", "10"),
                "error": "Тест уже создаётся. Дождись результата в первой вкладке.",
            },
            status=409,
        )
    try:
        return _start_quiz(request)
    finally:
        _generation_lock.release()


def _start_quiz(request):
    text = request.POST.get("lecture", "")
    question_type = request.POST.get("question_type")
    context = {
        "lecture": text,
        "question_type": question_type,
        "count": 10,
        "expand": request.POST.get("expand") == "1",
    }
    try:
        try:
            count = int(request.POST.get("count", ""))
        except ValueError:
            raise ValidationError("Укажи целое число вопросов от 1 до 100.") from None
        if not 1 <= count <= MAX_QUESTIONS:
            raise ValidationError(f"Укажи число вопросов от 1 до {MAX_QUESTIONS}.")
        context["count"] = count
        if question_type not in QUESTION_TYPES:
            raise ValidationError("Выбери тип вопроса.")

        lecture = process_lecture(text=text, uploaded_file=request.FILES.get("lecture_file"))
        context["lecture"] = lecture.text
        generator, _ = QUESTION_TYPES[question_type]
        questions = _generate_quiz(generator, lecture, count, expand=context["expand"])
        if not questions:
            raise ValidationError(
                "По этой лекции не удалось составить вопросы. Попробуй другой фрагмент."
            )
    except ValidationError as error:
        context["error"] = " ".join(error.messages)
        return render(request, "index.html", context, status=400)
    except QuizModelError as error:
        logger.exception("Ошибка модели")
        context["error"] = str(error)
        return render(request, "index.html", context, status=503)
    except (MemoryError, RuntimeError, ImportError, OSError, ValueError):
        logger.exception("Ошибка генерации теста")
        context["error"] = (
            "Не удалось создать тест. Посмотри последний этап и ошибку в терминале Django."
        )
        return render(request, "index.html", context, status=503)

    if request.user.is_authenticated:
        attempt = Attempt.objects.create(
            owner=request.user,
            mode=question_type,
            lecture=lecture.text,
            requested=count,
            expanded=context["expand"],
            questions=questions,
        )
        return redirect("question", quiz_id=attempt.pk, number=1)

    quiz_id = str(uuid4())
    request.session["quiz"] = {
        "id": quiz_id,
        "type": question_type,
        "requested": count,
        "questions": questions,
        "answers": {},
        "lecture": lecture.text if question_type == "open" else "",
        "reviews": {},
        "finished": False,
    }
    return redirect("question", quiz_id=quiz_id, number=1)


def _save_answer(request, quiz, number):
    question = quiz["questions"][number - 1]
    if quiz["type"] == "open":
        answer = request.POST.get("answer", "").strip()
    else:
        try:
            answer = sorted({int(value) for value in request.POST.getlist("answer")})
        except ValueError:
            return "Выбери вариант из списка."
        if any(index < 0 or index >= len(question["options"]) for index in answer):
            return "Выбери вариант из списка."
        if quiz["type"] == "single_choice" and len(answer) > 1:
            return "Выбери только один вариант."

    if not answer:
        return "Выбери вариант ответа или введи текст."
    if quiz["type"] == "open" and quiz["answers"].get(str(number)) != answer:
        if not _generation_lock.acquire(blocking=False):
            return "Модель занята. Попробуй сохранить ответ ещё раз."
        try:
            reviews = quiz.setdefault("reviews", {})
            previous = next(
                (
                    reviews[key]
                    for key, value in quiz["answers"].items()
                    if value == answer
                    and key in reviews
                    and quiz["questions"][int(key) - 1] == question
                ),
                None,
            )
            reviews[str(number)] = previous or check_open_answer(
                question, answer, lecture_text=quiz.get("lecture")
            )
        except (RuntimeError, ValueError, OSError):
            logger.exception("Ошибка оценки ответа")
            return "Не удалось проверить ответ. Попробуй сохранить его ещё раз."
        finally:
            _generation_lock.release()
    quiz["answers"][str(number)] = answer
    return ""


def _load_quiz(request, quiz_id, number):
    """Получает попытку владельца, блокируя строку только при изменениях."""
    attempt = None
    if request.user.is_authenticated:
        attempts = request.user.attempts.all()
        if request.method == "POST":
            attempts = attempts.select_for_update()
        attempt = get_object_or_404(attempts, pk=quiz_id)
        quiz = attempt.as_quiz()
    else:
        quiz = request.session.get("quiz")
    if not quiz or quiz["id"] != str(quiz_id) or not 1 <= number <= len(quiz["questions"]):
        raise Http404("Вопрос не найден. Начни тест с главной страницы.")
    return attempt, quiz


@never_cache
@require_http_methods(["GET", "POST"])
@transaction.atomic
def question_page(request, quiz_id, number):
    attempt, quiz = _load_quiz(request, quiz_id, number)
    questions = quiz["questions"]
    saved = quiz["answers"]
    error = ""
    action = None
    if request.method == "POST":
        if quiz["finished"]:
            return redirect("question", quiz_id=quiz_id, number=number)
        action = request.POST.get("action")
        if action == "answer":
            error = _save_answer(request, quiz, number)
            if not error:
                if attempt:
                    attempt.save(update_fields=["answers", "reviews"])
                else:
                    request.session["quiz"] = quiz
                return redirect("question", quiz_id=quiz_id, number=number)
        elif action == "finish":
            if len(saved) != len(questions):
                error = "Сначала сохрани ответ на каждый вопрос."
            else:
                quiz["finished"] = True
                if attempt:
                    attempt.finish(score_quiz(quiz))
                else:
                    request.session["quiz"] = quiz
                return redirect("question", quiz_id=quiz_id, number=1)
        else:
            error = "Не удалось распознать действие."

    return _render_question(request, quiz, attempt, number, action, error)


def _render_question(request, quiz, attempt, number, action, error):
    quiz_id = quiz["id"]
    questions, saved = quiz["questions"], quiz["answers"]
    question = questions[number - 1]
    is_open = quiz["type"] == "open"
    finished = quiz["finished"]
    answer = (
        request.POST.get("answer", "")
        if error and is_open and action == "answer"
        else saved.get(str(number), "" if is_open else [])
    )
    correct_indices = set(question["correct_indices"]) if finished and not is_open else set()
    options = [
        {
            "index": index,
            "text": text,
            "selected": index in answer,
            "correct": index in correct_indices,
            "incorrect": finished and index in answer and index not in correct_indices,
        }
        for index, text in enumerate(question.get("options", []))
    ]
    score = (attempt.points if attempt else score_quiz(quiz)) if finished else None

    _, template = QUESTION_TYPES[quiz["type"]]
    return render(
        request,
        template,
        {
            "quiz_id": quiz["id"],
            "number": number,
            "numbers": range(1, len(questions) + 1),
            "total": len(questions),
            "unique_count": len({item["prompt"] for item in questions}),
            "requested": quiz["requested"],
            "prompt": question["prompt"],
            "options": options,
            "answer": answer,
            "answered": str(number) in saved and not error,
            "saved_count": len(saved),
            "finished": finished,
            "score": score,
            "is_open": is_open,
            "review": quiz.get("reviews", {}).get(str(number)) if finished else None,
            "error": error,
        },
    )
