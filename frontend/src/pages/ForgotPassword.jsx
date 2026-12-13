import { useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { api, errorText } from '../api/client.js'
import Icon from '../components/Icon.jsx'
import { Button, Field } from '../components/ui.jsx'
import { AuthShell } from './AuthPage.jsx'

// Figma «Забыли пароль» (email → «Проверьте почту») и «Новый пароль».
// API: POST /api/auth/password/reset/ и /reset/confirm/ (backend/learning/auth.py).
// Упрощение к демо: «Отправить ещё раз» без таймера.

export function ForgotPassword() {
  const [email, setEmail] = useState('')
  const [sent, setSent] = useState(false)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const [resent, setResent] = useState(false)

  const send = async () => {
    setSending(true)
    setError('')
    try {
      await api.passwordReset(email.trim())
      return true
    } catch (err) {
      setError(errorText(err))
      return false
    } finally {
      setSending(false)
    }
  }

  if (sent) {
    return (
      <AuthShell head="Проверьте почту">
        <span className="auth-icon green">
          <Icon name="mail" size={28} />
        </span>
        <div className="col" style={{ gap: 8 }}>
          <h1>Письмо отправлено</h1>
          <p className="muted">
            Если <b style={{ color: 'var(--ink-900)' }}>{email}</b> зарегистрирован в Tildes, на него придёт ссылка для
            сброса пароля. Ссылка действует 1 час.
          </p>
        </div>
        <div className="info-note">
          <Icon name="question" size={18} />
          <span>Не пришло письмо? Проверьте папку «Спам» или отправьте ещё раз.</span>
        </div>
        {error && <p className="error-text">{error}</p>}
        <Button
          kind="secondary"
          size="l"
          block
          disabled={sending}
          onClick={async () => {
            setResent(false)
            if (await send()) setResent(true)
          }}
        >
          {sending ? 'Отправляем…' : resent ? 'Отправили ещё раз' : 'Отправить ещё раз'}
        </Button>
        <Button kind="ghost" size="l" block onClick={() => setSent(false)}>
          Указать другой email
        </Button>
        <Link to="/auth" className="auth-back">
          <Icon name="arrow-left" size={16} /> Вернуться ко входу
        </Link>
      </AuthShell>
    )
  }

  const valid = email.includes('@')
  return (
    <AuthShell head="Восстановим доступ">
      <Link to="/auth" className="auth-back">
        <Icon name="arrow-left" size={16} /> Назад
      </Link>
      <span className="auth-icon">
        <Icon name="key" size={28} />
      </span>
      <div className="col" style={{ gap: 8 }}>
        <h1>Забыли пароль?</h1>
        <p className="muted">Введите email, который указывали при регистрации. Мы пришлём ссылку для создания нового пароля.</p>
      </div>
      <form
        className="col"
        onSubmit={async (e) => {
          e.preventDefault()
          if (valid && (await send())) setSent(true)
        }}
      >
        <Field label="Email" icon="mail" type="email" placeholder="you@mail.kz" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" />
        {error && <p className="error-text">{error}</p>}
        <Button size="l" block type="submit" disabled={!valid || sending}>
          {sending ? 'Отправляем…' : 'Отправить ссылку'}
        </Button>
      </form>
    </AuthShell>
  )
}

export function ResetPassword() {
  const [params] = useSearchParams()
  const navigate = useNavigate()
  const uid = params.get('uid')
  const token = params.get('token')
  const [pw, setPw] = useState('')
  const [pw2, setPw2] = useState('')
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [linkBroken, setLinkBroken] = useState(!uid || !token)
  const [done, setDone] = useState(false)
  const mismatch = pw2 && pw !== pw2

  if (done) {
    return (
      <AuthShell head="Готово!">
        <span className="auth-icon green">
          <Icon name="check" size={28} />
        </span>
        <h1>Пароль изменён</h1>
        <p className="muted">Теперь войдите с новым паролем. На других устройствах нужно будет войти заново.</p>
        <Button size="l" block onClick={() => navigate('/auth')}>
          Войти
        </Button>
      </AuthShell>
    )
  }

  if (linkBroken) {
    return (
      <AuthShell head="Ссылка не работает">
        <span className="auth-icon">
          <Icon name="key" size={28} />
        </span>
        <h1>Ссылка недействительна</h1>
        <p className="muted">Ссылка из письма действует 1 час и только один раз. Запросите новую — это займёт минуту.</p>
        <Button size="l" block to="/forgot">
          Запросить новую ссылку
        </Button>
        <Link to="/auth" className="auth-back">
          <Icon name="arrow-left" size={16} /> Вернуться ко входу
        </Link>
      </AuthShell>
    )
  }

  const submit = async (e) => {
    e.preventDefault()
    if (pw.length < 8 || mismatch) return
    setSaving(true)
    setError('')
    try {
      await api.passwordResetConfirm({ uid, token, password: pw })
      setDone(true)
    } catch (err) {
      // {detail} — ссылка устарела или уже использована; {password: [...]} — пароль не подошёл
      if (err.data?.detail && !err.data?.password) setLinkBroken(true)
      else setError(errorText(err))
    } finally {
      setSaving(false)
    }
  }

  return (
    <AuthShell head="Новый пароль">
      <span className="auth-icon">
        <Icon name="lock" size={28} />
      </span>
      <div className="col" style={{ gap: 8 }}>
        <h1>Придумайте новый пароль</h1>
        <p className="muted">Минимум 8 символов. Лучше — с цифрами и заглавными буквами.</p>
      </div>
      <form className="col" onSubmit={submit}>
        <Field label="Новый пароль" icon="lock" type="password" value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" hint={pw && pw.length < 8 ? 'Минимум 8 символов' : undefined} />
        <Field label="Повторите пароль" icon="lock" type="password" value={pw2} onChange={(e) => setPw2(e.target.value)} autoComplete="new-password" error={mismatch ? 'Пароли не совпадают' : undefined} />
        {error && <p className="error-text">{error}</p>}
        <Button size="l" block type="submit" disabled={pw.length < 8 || pw !== pw2 || saving}>
          {saving ? 'Сохраняем…' : 'Сохранить пароль'}
        </Button>
      </form>
    </AuthShell>
  )
}
