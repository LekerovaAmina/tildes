// Клиент API Django-бэкенда (backend/learning/urls.py).
// В разработке Vite проксирует /api и /django-admin на http://127.0.0.1:8000 (vite.config.js).
// Для продакшена укажите адрес бэкенда в VITE_API_URL (см. .env.example).

const BASE = (import.meta.env.VITE_API_URL || '').replace(/\/$/, '')

// Адрес страницы на бэкенде (например, Django-админки /django-admin/)
export const serverUrl = (path) => `${BASE}${path}`

const DEVICE_KEY = 'tildes-device-id'

// id устройства: бэкенд переносит анонимный прогресс устройства в аккаунт при регистрации
function deviceId() {
  try {
    let id = localStorage.getItem(DEVICE_KEY)
    if (!id) {
      id = crypto.randomUUID()
      localStorage.setItem(DEVICE_KEY, id)
    }
    return id
  } catch {
    return 'anonymous'
  }
}

// Токен входа (POST /api/auth/login/ или /register/, backend/learning/auth.py)
const TOKEN_KEY = 'tildes-auth-token'

export function getToken() {
  try {
    return localStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

function setToken(token) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token)
    else localStorage.removeItem(TOKEN_KEY)
  } catch {
    /* приватный режим — токен живёт до перезагрузки */
  }
}

// Понятный текст ошибки от сервера (для форм входа и регистрации)
export function errorText(err) {
  const data = err?.data
  if (!data) return err?.status ? `Ошибка сервера (${err.status})` : 'Нет связи с сервером. Запустите бэкенд (см. README).'
  if (typeof data.detail === 'string') return data.detail
  return Object.values(data).flat().join(' ')
}

async function request(path, { method = 'GET', body } = {}) {
  const headers = { 'Content-Type': 'application/json', 'X-Device-Id': deviceId() }
  const token = getToken()
  if (token) headers.Authorization = `Token ${token}`
  const res = await fetch(`${BASE}/api${path}`, {
    method,
    headers,
    body: body ? JSON.stringify(body) : undefined,
  })
  if (!res.ok) {
    const err = new Error(`API ${method} ${path}: ${res.status}`)
    err.status = res.status
    err.data = await res.json().catch(() => null)
    // 401 — токен устарел или удалён, сайт просит войти заново (store/auth.jsx).
    // 403 — «нет прав» (например, ученик в админ-панели), из аккаунта не выкидываем.
    // На /auth/login/ 401 значит «неверный email или пароль» — это ошибка формы, а не выход.
    if (token && res.status === 401 && !path.startsWith('/auth/login/')) {
      setToken(null)
      window.dispatchEvent(new Event('tildes:logout'))
    }
    throw err
  }
  return res.json()
}

// Загрузка файла (картинка карточки) — multipart, поэтому без JSON-заголовка
async function upload(path, file) {
  const form = new FormData()
  form.append('file', file)
  const token = getToken()
  const res = await fetch(`${BASE}/api${path}`, {
    method: 'POST',
    headers: token ? { Authorization: `Token ${token}` } : {},
    body: form,
  })
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    const err = new Error(`API POST ${path}: ${res.status}`)
    err.status = res.status
    err.data = data
    throw err
  }
  return data
}

// multipart-запрос от ученика (запись ответа в звонке): токен или X-Device-Id, как у request()
async function sendForm(path, fields) {
  const form = new FormData()
  for (const [k, v] of Object.entries(fields)) {
    if (v == null) continue
    if (Array.isArray(v)) form.append(k, v[0], v[1])  // [blob, имя файла]
    else form.append(k, v)
  }
  const headers = { 'X-Device-Id': deviceId() }
  const token = getToken()
  if (token) headers.Authorization = `Token ${token}`
  const res = await fetch(`${BASE}/api${path}`, { method: 'POST', headers, body: form })
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    const err = new Error(`API POST ${path}: ${res.status}`)
    err.status = res.status
    err.data = data
    throw err
  }
  return data
}

// GET, который возвращает и код ответа: разбор звонка отвечает 202, пока ИИ проверяет ответы
async function requestWithStatus(path) {
  const headers = { 'X-Device-Id': deviceId() }
  const token = getToken()
  if (token) headers.Authorization = `Token ${token}`
  const res = await fetch(`${BASE}/api${path}`, { headers })
  const data = await res.json().catch(() => null)
  if (!res.ok) {
    const err = new Error(`API GET ${path}: ${res.status}`)
    err.status = res.status
    err.data = data
    throw err
  }
  return { status: res.status, data }
}

// Изменяющие запросы (ответы на карточки и т.п.) отправляем строго по очереди:
// порядок сохраняется, и бэкенд не получает пачку одновременных записей.
let writeQueue = Promise.resolve()
function write(path, body, method = 'POST') {
  const run = () => request(path, { method, body })
  const p = writeQueue.then(run, run)
  writeQueue = p.catch(() => {})
  return p
}

export const api = {
  register: (data) => request('/auth/register/', { method: 'POST', body: data }).then((r) => (setToken(r.token), r)),
  login: (email, password) =>
    request('/auth/login/', { method: 'POST', body: { email, password } }).then((r) => (setToken(r.token), r)),
  logout: () => request('/auth/logout/', { method: 'POST' }).finally(() => setToken(null)),
  me: () => request('/auth/me/'),
  // Вход через Google: client_id для кнопки и обмен id_token на наш токен (X-Device-Id переносит анонимный прогресс)
  googleConfig: () => request('/auth/google/'),
  google: (idToken) => request('/auth/google/', { method: 'POST', body: { id_token: idToken } }).then((r) => (setToken(r.token), r)),
  // Восстановление пароля: письмо со ссылкой, затем новый пароль по uid и token из ссылки
  passwordReset: (email) => request('/auth/password/reset/', { method: 'POST', body: { email } }),
  passwordResetConfirm: (data) => request('/auth/password/reset/confirm/', { method: 'POST', body: data }),
  // Профиль: { name?, level?, region? } → { user }
  updateMe: (data) => write('/me/', data, 'PATCH'),
  levels: () => request('/levels/'),
  modules: (level = 'b2') => request(`/levels/${level}/modules/`),
  content: (level = 'b2') => request(`/levels/${level}/content/`),
  module: (id) => request(`/modules/${id}/`),
  submitQuiz: (id, answers) => write(`/modules/${id}/quiz/`, { answers }),
  // Путь по урокам (backend/learning/path.py): карта уровня, урок с шагами, «шаг пройден»
  levelPath: (level = 'b2') => request(`/levels/${level}/path/`),
  lesson: (id) => request(`/lessons/${id}/`),
  completeStep: (lessonId, stepId) => write(`/lessons/${lessonId}/steps/${stepId}/complete/`),
  reviewDeck: (size = 20) => request(`/cards/review/?size=${size}`),
  reviewSummary: () => request('/cards/review/summary/'),
  answerCard: (wordId, result) => write('/cards/answer/', { word_id: wordId, result }),
  completeTopic: (moduleId = null) => write('/cards/complete/', { module_id: moduleId }),
  // Старый прогресс по темам: фронтенд перешёл на шаги уроков (completeStep), эндпоинт пока остаётся на сервере
  markRead: (moduleId, section) => write('/topics/read/', { module_id: moduleId, section }),
  progress: () => request('/progress/'),
  updateProfile: (data) => write('/progress/', data, 'PATCH'),
  resetProgress: () => write('/progress/reset/'),
  // { region?, limit? } → { region, total, top: [{place, name, points, region_label, me}], me: {place, points} | null }
  leaderboard: ({ region = '', limit = 100 } = {}) => request(`/leaderboard/?${new URLSearchParams({ region, limit })}`),
  // Звонки с персонажем (backend/speaking): согласие на запись голоса, сценарий урока, звонок, ответы, разбор
  voiceConsent: () => request('/speaking/consent/'),
  acceptVoiceConsent: () => request('/speaking/consent/', { method: 'POST' }),
  revokeVoiceConsent: () => request('/speaking/consent/', { method: 'DELETE' }),
  callScenario: (lessonId) => request(`/lessons/${lessonId}/scenario/`),
  calls: () => request('/calls/'),
  speakingProgress: (weeks = 8) => request(`/progress/speaking/?weeks=${weeks}`),
  startCall: (lessonId) => request('/calls/', { method: 'POST', body: { lesson_id: lessonId } }),
  // ответ на шаг: запись уходит в очередь ИИ, сервер отвечает 202 сразу
  uploadCallAnswer: (callId, stepId, blob, durationS) =>
    sendForm(`/calls/${callId}/answers/`, {
      step_id: stepId,
      duration_s: durationS.toFixed(2),
      audio: [blob, `answer.${(blob.type.split('/')[1] || 'webm').split(';')[0]}`],
    }),
  finishCall: (callId) => request(`/calls/${callId}/finish/`, { method: 'POST' }),
  // { status: 200 | 202, data: разбор } — 202, пока ИИ проверяет ответы
  callReport: (callId) => requestWithStatus(`/calls/${callId}/report/`),
}

// API админ-панели (backend/learning/panel_api.py) — только для admin / teacher
const send = (path, method, body) => request(path, { method, body })
export const panelApi = {
  dashboard: (level = 'B2') => request(`/panel/dashboard/?level=${level}`),
  search: (q) => request(`/panel/search/?q=${encodeURIComponent(q)}`),
  levels: () => request('/panel/levels/'),
  createLevel: (data) => send('/panel/levels/', 'POST', data),
  updateLevel: (code, data) => send(`/panel/levels/${code}/`, 'PATCH', data),
  modules: (code) => request(`/panel/levels/${code}/modules/`),
  createModule: (code, data) => send(`/panel/levels/${code}/modules/`, 'POST', data),
  reorderModules: (code, ids) => send(`/panel/levels/${code}/modules/reorder/`, 'POST', { ids }),
  updateModule: (id, data) => send(`/panel/modules/${id}/`, 'PATCH', data),
  createLesson: (moduleId, data = {}) => send(`/panel/modules/${moduleId}/lessons/`, 'POST', data),
  lesson: (id) => request(`/panel/lessons/${id}/`),
  updateLesson: (id, data) => send(`/panel/lessons/${id}/`, 'PATCH', data),
  deleteLesson: (id) => send(`/panel/lessons/${id}/`, 'DELETE'),
  publishLesson: (id) => send(`/panel/lessons/${id}/publish/`, 'POST'),
  addBlock: (id, type) => send(`/panel/lessons/${id}/blocks/`, 'POST', { type }),
  deleteBlock: (id, type) => send(`/panel/lessons/${id}/blocks/${type}/`, 'DELETE'),
  reorderBlocks: (id, types) => send(`/panel/lessons/${id}/blocks/reorder/`, 'POST', { types }),
  words: (lessonId) => request(`/panel/lessons/${lessonId}/words/`),
  createWord: (lessonId, data) => send(`/panel/lessons/${lessonId}/words/`, 'POST', data),
  updateWord: (id, data) => send(`/panel/words/${id}/`, 'PATCH', data),
  deleteWord: (id) => send(`/panel/words/${id}/`, 'DELETE'),
  wordsBulk: (lessonId, ids, action) => send(`/panel/lessons/${lessonId}/words/bulk/`, 'POST', { ids, action }),
  importWords: (lessonId, csv) => send(`/panel/lessons/${lessonId}/words/import/`, 'POST', { csv }),
  uploadImage: (file) => upload('/panel/media/', file),
  grammar: (lessonId) => request(`/panel/lessons/${lessonId}/grammar/`),
  saveGrammar: (lessonId, data) => send(`/panel/lessons/${lessonId}/grammar/`, 'PUT', data),
  textQuiz: (lessonId) => request(`/panel/lessons/${lessonId}/text-quiz/`),
  saveTextQuiz: (lessonId, data) => send(`/panel/lessons/${lessonId}/text-quiz/`, 'PUT', data),
  // Сценарий звонка урока (backend/speaking/panel.py)
  scenarios: () => request('/panel/scenarios/'),
  aiQueue: () => request('/panel/ai/'),
  scenario: (lessonId) => request(`/panel/lessons/${lessonId}/scenario/`),
  saveScenario: (lessonId, data) => send(`/panel/lessons/${lessonId}/scenario/`, 'PUT', data),
  revoiceScenario: (lessonId) => send(`/panel/lessons/${lessonId}/scenario/tts/`, 'POST', {}),
  // Только админ (IsAdmin): пользователи и онлайн
  users: ({ q = '', role = '' } = {}) => request(`/panel/users/?${new URLSearchParams({ q, role })}`),
  user: (id) => request(`/panel/users/${id}/`),
  setUserRole: (id, role) => send(`/panel/users/${id}/role/`, 'PATCH', { role }),
  online: () => request('/panel/online/'),
}
