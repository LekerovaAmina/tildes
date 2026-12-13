"""users.last_seen_at — когда пользователь последний раз обращался к API (для раздела «Онлайн»).

Пишем не чаще раза в минуту на пользователя: сначала проверяем ключ в кеше (без запроса к базе),
а сам UPDATE срабатывает, только если прошлое значение старше минуты — так ограничение
соблюдается, даже если кеш сброшен или у каждого процесса свой.
"""

import hashlib
import logging
from datetime import timedelta

from django.core.cache import cache
from django.db import DatabaseError
from django.db.models import Q
from django.utils import timezone

from . import services
from .models import User

logger = logging.getLogger(__name__)

LAST_SEEN_INTERVAL = timedelta(minutes=1)


def visitor(request):
    """Кто сделал запрос: ('token', key) или ('device', id) — так же, как его узнают представления API."""
    auth = request.headers.get('Authorization', '')
    if auth.startswith('Token ') and auth[6:].strip():
        return 'token', auth[6:].strip()
    device_id = request.headers.get('X-Device-Id', '').strip()[:64]
    if device_id:
        return 'device', device_id
    return None


def touch_last_seen(request):
    who = visitor(request)
    if who is None:
        return
    kind, value = who
    key = 'last-seen:' + hashlib.sha256(f'{kind}:{value}'.encode()).hexdigest()
    if not cache.add(key, 1, timeout=int(LAST_SEEN_INTERVAL.total_seconds())):
        return  # уже обновляли в последнюю минуту
    now = timezone.now()
    users = User.objects.filter(is_active=True).filter(
        Q(last_seen_at__isnull=True) | Q(last_seen_at__lt=now - LAST_SEEN_INTERVAL))
    if kind == 'token':
        users = users.filter(auth_token__key=value)
    else:
        users = users.filter(email=services.device_email(value))
    users.update(last_seen_at=now)


class LastSeenMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        # После ответа: анонимный пользователь устройства к этому моменту уже создан
        if request.path.startswith('/api/'):
            try:
                touch_last_seen(request)
            except DatabaseError:
                logger.exception('Не удалось обновить last_seen_at')
        return response
