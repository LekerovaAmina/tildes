from django.urls import path

from . import panel, views

urlpatterns = [
    # ученик
    path('speaking/consent/', views.consent),
    path('lessons/<int:pk>/scenario/', views.lesson_scenario),
    path('calls/', views.calls),
    path('calls/<uuid:pk>/', views.call_detail),
    path('calls/<uuid:pk>/answers/', views.answer_upload),
    path('calls/<uuid:pk>/finish/', views.call_finish),
    path('calls/<uuid:pk>/report/', views.call_report),
    # учитель
    path('panel/scenarios/', panel.scenarios),
    path('panel/ai/', panel.ai_queue),
    path('panel/lessons/<int:pk>/scenario/', panel.lesson_scenario),
]
