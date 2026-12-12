import { Link } from 'react-router-dom'
import Icon from './Icon.jsx'

// Базовые компоненты дизайн-системы (страница «00 · Дизайн-система» в Figma «Tildes — UI/UX v2»).
// Цвета, отступы и шрифты — в styles.css (переменные --brand, --ink-*, --surface-* и т.д.).

/** Кнопка. type: primary | secondary | ghost | danger | google; size: l | m. Если передан to — это ссылка. */
export function Button({ kind = 'primary', size = 'm', icon, iconRight, to, href, block, className = '', children, ...rest }) {
  const cls = `ui-btn ui-btn-${kind} ui-btn-${size} ${block ? 'ui-btn-block' : ''} ${className}`
  const content = (
    <>
      {kind === 'google' ? <Icon name="google" size={size === 'l' ? 20 : 18} /> : icon && <Icon name={icon} size={size === 'l' ? 20 : 18} />}
      {children && <span>{children}</span>}
      {iconRight && <Icon name={iconRight} size={18} />}
    </>
  )
  if (to) return <Link to={to} className={cls} {...rest}>{content}</Link>
  if (href) return <a href={href} className={cls} {...rest}>{content}</a>
  return <button type="button" className={cls} {...rest}>{content}</button>
}

/** Поле ввода с подписью, иконкой и подсказкой. state: default | error */
export function Field({ label, icon, hint, error, right, className = '', inputRef, select, children, ...input }) {
  return (
    <label className={`ui-field ${error ? 'is-error' : ''} ${input.disabled ? 'is-disabled' : ''} ${className}`}>
      {label && <span className="ui-field-label">{label}</span>}
      <span className="ui-field-box">
        {icon && <Icon name={icon} size={18} />}
        {select ? <select {...input}>{children}</select> : <input ref={inputRef} {...input} />}
        {right}
      </span>
      {(error || hint) && <span className="ui-field-hint">{error || hint}</span>}
    </label>
  )
}

/** Бейдж статуса. tone: neutral | violet | green | amber | red | blue */
export function Badge({ tone = 'neutral', dot = true, children, className = '' }) {
  return (
    <span className={`ui-badge ui-badge-${tone} ${className}`}>
      {dot && <i />}
      {children}
    </span>
  )
}

export const ROLE_TONE = { admin: 'red', teacher: 'blue', student: 'violet' }
const ROLE_RU = { admin: 'админ', teacher: 'учитель', student: 'ученик' }
export const roleName = (r) => ROLE_RU[r] || r
export function RoleBadge({ role }) {
  return <Badge tone={ROLE_TONE[role] || 'neutral'}>{roleName(role)}</Badge>
}

export const initials = (name = '') =>
  name
    .split(/[\s@.]+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((s) => s[0].toUpperCase())
    .join('') || '?'

export function Avatar({ name, size = 40, className = '' }) {
  return (
    <span className={`ui-avatar ${className}`} style={{ width: size, height: size, fontSize: size >= 64 ? 20 : size >= 40 ? 14 : 12 }}>
      {initials(name)}
    </span>
  )
}

/** Полоса прогресса, value — от 0 до 1 */
export function Progress({ value = 0, className = '', light }) {
  const pct = Math.max(0, Math.min(1, value)) * 100
  return (
    <span className={`ui-progress ${light ? 'is-light' : ''} ${className}`}>
      <i style={{ width: `${pct}%`, minWidth: pct > 0 ? 8 : 0 }} />
    </span>
  )
}

export function Card({ as: Tag = 'div', className = '', children, ...rest }) {
  return (
    <Tag className={`ui-card ${className}`} {...rest}>
      {children}
    </Tag>
  )
}

/** Узел урока на карте: locked | available | progress | done | soon */
export function LessonNode({ state, code, title, progress = 0, to, onClick }) {
  const icon = { locked: 'lock', soon: 'clock', available: 'play', progress: 'play', done: 'check' }[state]
  const inner = (
    <>
      <span className="node-disc" style={state === 'progress' ? { '--p': `${progress * 360}deg` } : undefined}>
        <span className="node-core">
          <Icon name={icon} size={26} />
        </span>
      </span>
      <span className="node-code">{state === 'soon' ? `Урок ${code} · скоро` : `Урок ${code}`}</span>
      <span className="node-title">{title}</span>
    </>
  )
  const cls = `lesson-node is-${state}`
  if (to && (state === 'available' || state === 'progress' || state === 'done'))
    return <Link to={to} className={cls}>{inner}</Link>
  return (
    <span className={cls} onClick={onClick} aria-disabled="true">
      {inner}
    </span>
  )
}

/** Шаг урока: done | current | locked. highlight — только что пройден (возврат из шага). */
export function StepItem({ state, icon, title, meta, to, highlight }) {
  const body = (
    <>
      <span className="step-icon">
        <Icon name={icon} size={20} />
      </span>
      <span className="step-text">
        <b>{title}</b>
        <small>{meta}</small>
      </span>
      {state === 'done' && (
        <span className="step-right is-done">
          <Icon name="check" size={16} /> Пройдено
        </span>
      )}
      {state === 'current' && (
        <span className="step-right is-current">
          Продолжить <Icon name="chevron-right" size={16} />
        </span>
      )}
      {state === 'locked' && <Icon name="lock" size={18} className="step-right is-locked" />}
    </>
  )
  const cls = `step-item is-${state}${highlight ? ' just-done' : ''}`
  if (to && state !== 'locked') return <Link to={to} className={cls}>{body}</Link>
  return <div className={cls}>{body}</div>
}

/** Пометка, что данные на экране — демо (API ещё нет). task — номер задачи из плана. */
export function DemoNote({ children, task }) {
  return (
    <div className="demo-note">
      <span className="demo-tag">Демо</span>
      <span>
        {children}
        {task && <span className="demo-task"> · план: {task}</span>}
      </span>
    </div>
  )
}

export function Spinner() {
  return (
    <div className="ui-center">
      <div className="spinner" aria-label="Загрузка" />
    </div>
  )
}

export function Stat({ icon, color, value, label }) {
  return (
    <div className="ui-stat">
      <Icon name={icon} size={18} style={{ color }} />
      <b>{value}</b>
      <span>{label}</span>
    </div>
  )
}
