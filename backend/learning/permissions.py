"""Права доступа к API админ-панели.

IsTeacher — учитель или администратор: контент (уровни, модули, уроки, слова, грамматика, тесты, медиа).
IsAdmin   — только администратор: пользователи, онлайн, журнал действий.
"""

from rest_framework.permissions import BasePermission


class IsTeacher(BasePermission):
    message = 'Доступно только учителям и администраторам.'

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_teacher)


class IsAdmin(BasePermission):
    message = 'Доступно только администраторам.'

    def has_permission(self, request, view):
        user = request.user
        return bool(user and user.is_authenticated and user.is_admin)
