"""Адреса главной страницы и вопросов."""

from django.urls import path
from django.contrib.auth.views import LoginView, LogoutView

from quiz_views import history, home, question_page, register


urlpatterns = [
    path("", home, name="home"),
    path("register/", register, name="register"),
    path("login/", LoginView.as_view(template_name="account.html"), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("history/", history, name="history"),
    path("quiz/<uuid:quiz_id>/question/<int:number>/", question_page, name="question"),
]
