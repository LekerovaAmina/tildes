from django.urls import path

from . import panel, tts, views

urlpatterns = [
    # ученик
    path('speaking/consent/', views.consent),
    path('lessons/<int:pk>/scenario/', views.lesson_scenario),
    path('calls/', views.calls),
    path('calls/<uuid:pk>/', views.call_detail),
    path('calls/<uuid:pk>/answers/', views.answer_upload),
    path('calls/<uuid:pk>/finish/', views.call_finish),
    path('calls/<uuid:pk>/report/', views.call_report),
    path('progress/speaking/', views.speaking_progress),
    # учитель
    path('panel/scenarios/', panel.scenarios),
    path('panel/ai/', panel.ai_queue),
    path('panel/lessons/<int:pk>/scenario/', panel.lesson_scenario),
    path('panel/lessons/<int:pk>/scenario/tts/', panel.scenario_tts),
    # только для воркера ai-service
    path('internal/tts-results/<int:pk>/', tts.internal_tts_result),
]
