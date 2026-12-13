import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client.js'
import { Button } from './ui.jsx'

// Кнопка Google Identity Services (https://developers.google.com/identity/gsi/web).
// Client ID берём с бэкенда (GET /api/auth/google/), чтобы не настраивать его в двух местах.
// Google отдаёт id_token в onCredential — дальше POST /api/auth/google/ (store/auth.jsx).

const GSI_SRC = 'https://accounts.google.com/gsi/client'
let gsiPromise = null

function loadGsi() {
  if (window.google?.accounts?.id) return Promise.resolve()
  if (!gsiPromise) {
    gsiPromise = new Promise((resolve, reject) => {
      const script = document.createElement('script')
      script.src = GSI_SRC
      script.async = true
      script.onload = resolve
      script.onerror = () => {
        gsiPromise = null
        reject(new Error('Не удалось загрузить кнопку Google'))
      }
      document.head.appendChild(script)
    })
  }
  return gsiPromise
}

let clientIdPromise = null
const getClientId = () => (clientIdPromise ||= api.googleConfig().then((r) => r.client_id).catch(() => null))

export default function GoogleButton({ mode = 'signin', onCredential, disabled }) {
  const box = useRef(null)
  const callback = useRef(onCredential)
  callback.current = onCredential
  const [state, setState] = useState('loading') // loading | ready | off | error

  useEffect(() => {
    let alive = true
    getClientId()
      .then((clientId) => {
        if (!clientId) throw Object.assign(new Error('off'), { off: true })
        return loadGsi().then(() => clientId)
      })
      .then((clientId) => {
        if (!alive || !box.current) return
        window.google.accounts.id.initialize({
          client_id: clientId,
          callback: (res) => callback.current?.(res.credential),
          ux_mode: 'popup',
        })
        window.google.accounts.id.renderButton(box.current, {
          type: 'standard',
          theme: 'outline',
          size: 'large',
          shape: 'pill',
          text: mode === 'signup' ? 'signup_with' : 'signin_with',
          locale: 'ru',
          width: Math.min(box.current.offsetWidth || 360, 400),
        })
        setState('ready')
      })
      .catch((e) => alive && setState(e.off ? 'off' : 'error'))
    return () => {
      alive = false
    }
  }, [mode])

  if (state === 'off' || state === 'error') {
    return (
      <div className="col" style={{ gap: 6 }}>
        <Button kind="google" size="l" block type="button" disabled>
          {mode === 'signup' ? 'Регистрация через Google' : 'Войти через Google'}
        </Button>
        <span className="t-small muted" style={{ textAlign: 'center' }}>
          {state === 'off' ? 'Вход через Google пока не настроен на сервере' : 'Не удалось загрузить кнопку Google — проверьте интернет'}
        </span>
      </div>
    )
  }

  return (
    <div
      ref={box}
      className="google-btn"
      style={{ minHeight: 44, display: 'flex', justifyContent: 'center', opacity: disabled ? 0.6 : 1, pointerEvents: disabled ? 'none' : 'auto' }}
      aria-busy={state === 'loading'}
    />
  )
}
