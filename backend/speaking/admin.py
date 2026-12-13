from django.contrib import admin

from .models import CallAnswer, CallReport, CallSession, Character, ScenarioStep, SpeakingScenario, VoiceConsent


@admin.register(Character)
class CharacterAdmin(admin.ModelAdmin):
    list_display = ['name', 'description']
    search_fields = ['name']
    raw_id_fields = ['avatar']


class ScenarioStepInline(admin.TabularInline):
    model = ScenarioStep
    extra = 0
    fields = ['sort_order', 'step_type', 'text_kz', 'text_ru', 'expected_text', 'max_seconds']


@admin.register(SpeakingScenario)
class SpeakingScenarioAdmin(admin.ModelAdmin):
    list_display = ['__str__', 'lesson', 'character', 'status', 'updated_at']
    list_filter = ['status', 'lesson__module__level']
    raw_id_fields = ['lesson']
    inlines = [ScenarioStepInline]


class CallAnswerInline(admin.TabularInline):
    model = CallAnswer
    extra = 0
    can_delete = False
    fields = ['step_type', 'prompt_kz', 'duration_sec', 'ai_answer', 'audio', 'audio_deleted_at']
    readonly_fields = fields


@admin.register(CallSession)
class CallSessionAdmin(admin.ModelAdmin):
    list_display = ['started_at', 'user', 'scenario', 'status']
    list_filter = ['status']
    readonly_fields = ['user', 'scenario', 'status', 'started_at', 'finished_at']
    inlines = [CallAnswerInline]

    def has_add_permission(self, request):
        return False


@admin.register(CallReport)
class CallReportAdmin(admin.ModelAdmin):
    list_display = ['session', 'status', 'score', 'answered', 'total', 'ready_at']
    list_filter = ['status']
    readonly_fields = [f.name for f in CallReport._meta.fields]

    def has_add_permission(self, request):
        return False


@admin.register(VoiceConsent)
class VoiceConsentAdmin(admin.ModelAdmin):
    list_display = ['user', 'version', 'accepted_at', 'revoked_at']
    list_filter = ['version']
    readonly_fields = [f.name for f in VoiceConsent._meta.fields]

    def has_add_permission(self, request):
        return False
