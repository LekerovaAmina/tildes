from django.urls import path

from . import ai, auth, panel_api, views
from . import path as lesson_path  # путь по урокам; имя path занято django.urls.path

# API админ-панели (/admin на фронтенде) — только для admin / teacher, см. learning/panel_api.py
panel_urls = [
    path('panel/dashboard/', panel_api.dashboard),
    path('panel/search/', panel_api.search),
    path('panel/levels/', panel_api.levels),
    path('panel/levels/<str:code>/', panel_api.level_update),
    path('panel/levels/<str:code>/modules/', panel_api.level_modules),
    path('panel/levels/<str:code>/modules/reorder/', panel_api.modules_reorder),
    path('panel/modules/<int:pk>/', panel_api.module_update),
    path('panel/modules/<int:module_id>/lessons/', panel_api.lesson_create),
    path('panel/lessons/<int:pk>/', panel_api.lesson),
    path('panel/lessons/<int:pk>/publish/', panel_api.lesson_publish),
    path('panel/lessons/<int:pk>/blocks/', panel_api.blocks_add),
    path('panel/lessons/<int:pk>/blocks/reorder/', panel_api.blocks_reorder),
    path('panel/lessons/<int:pk>/blocks/<str:block>/', panel_api.blocks_delete),
    path('panel/lessons/<int:pk>/words/', panel_api.words),
    path('panel/lessons/<int:pk>/words/bulk/', panel_api.words_bulk),
    path('panel/lessons/<int:pk>/words/import/', panel_api.words_import),
    path('panel/words/<int:pk>/', panel_api.word),
    path('panel/lessons/<int:pk>/grammar/', panel_api.grammar),
    path('panel/lessons/<int:pk>/text-quiz/', panel_api.text_quiz),
    path('panel/media/', panel_api.media_upload),
    path('panel/users/', panel_api.users),
    path('panel/users/<int:pk>/', panel_api.user_card),
    path('panel/users/<int:pk>/role/', panel_api.user_role),
    path('panel/online/', panel_api.online),
]

urlpatterns = [
    path('auth/register/', auth.register),
    path('auth/login/', auth.login),
    path('auth/logout/', auth.logout),
    path('auth/me/', auth.me),
    path('auth/password/reset/', auth.password_reset),
    path('auth/password/reset/confirm/', auth.password_reset_confirm),
    path('auth/google/', auth.google_login),
    path('me/', auth.profile),
    path('levels/', views.levels),
    path('levels/<str:code>/modules/', views.level_modules),
    path('levels/<str:code>/content/', views.level_content),
    path('levels/<str:code>/path/', lesson_path.level_path),
    path('lessons/<int:pk>/', lesson_path.lesson_detail),
    path('lessons/<int:pk>/steps/<int:block_id>/complete/', lesson_path.step_complete),
    path('modules/<int:pk>/', views.module_detail),
    path('modules/<int:pk>/quiz/', views.quiz_submit),
    path('cards/review/', views.cards_review),
    path('cards/review/summary/', views.cards_review_summary),
    path('cards/answer/', views.cards_answer),
    path('cards/complete/', views.cards_complete),
    path('topics/read/', views.topic_read),
    path('progress/', views.progress),
    path('progress/reset/', views.progress_reset),
    path('leaderboard/', views.leaderboard),
    # Проверка ответов ИИ-сервисом (learning/ai.py)
    path('ai/answers/', ai.answer_create),
    path('ai/answers/<uuid:pk>/', ai.answer_detail),
    path('internal/ai-results/<uuid:pk>/', ai.internal_result),  # только для воркера ai-service
] + panel_urls
