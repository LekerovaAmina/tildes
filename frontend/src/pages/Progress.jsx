import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api/client.js'

// Прогресс речи на странице «Звонки»: GET /api/progress/speaking/ (backend/speaking/stats.py).
// Темп по неделям — столбцы; навыки по звонкам — строка на навык со спарклайном; слабые места — списки.
// Одна серия на график, цвет — --brand; у каждого графика есть таблица («Показать таблицей») и подсказка при наведении.

const WEEK_OPTIONS = [4, 8, 12]
const SLOW_WPM = 60 // ai-service/app/analysis.py: медленнее — подсказка «Темп речи»
const BRAND = 'var(--brand)'

const dayMonth = (d) => new Date(d).toLocaleDateString('ru', { day: 'numeric', month: 'short' })
const weekLabel = (start) => {
  const a = new Date(start)
  const b = new Date(a)
  b.setDate(a.getDate() + 6)
  const end = b.toLocaleDateString('ru', { day: 'numeric', month: 'short' })
  return a.getMonth() === b.getMonth() ? `${a.getDate()}–${end}` : `${dayMonth(a)} – ${end}`
}
const num = (x) => String(x).replace('.', ',')
const times = (n) => (n % 10 >= 2 && n % 10 <= 4 && !(n % 100 >= 12 && n % 100 <= 14) ? 'раза' : 'раз')

/** Подсказка у курсора: значение крупно, подпись ниже. Текст — только через React (без innerHTML). */
function useTip() {
  const [tip, setTip] = useState(null)
  const box = useRef(null)
  // at — доля высоты зоны наведения, над которой встаёт подсказка (верх столбца), 0 — верх зоны
  const show = (e, value, label, at = 0) => {
    const r = box.current?.getBoundingClientRect()
    const t = e.currentTarget.getBoundingClientRect()
    if (!r) return
    setTip({ x: t.left + t.width / 2 - r.left, y: t.top + t.height * at - r.top, value, label })
  }
  const node = tip && (
    <div className="chart-tip" style={{ left: tip.x, top: tip.y }} role="status">
      <b>{tip.value}</b>
      <span>{tip.label}</span>
    </div>
  )
  return { box, show, hide: () => setTip(null), node }
}

/** Путь столбца: скруглён сверху (4px), прямой у основания */
function barPath(x, y, w, h) {
  const r = Math.min(4, w / 2, h)
  return `M${x},${y + h}V${y + r}Q${x},${y} ${x + r},${y}H${x + w - r}Q${x + w},${y} ${x + w},${y + r}V${y + h}Z`
}

/** Ширина блока в px: график рисуется в реальных пикселях, чтобы подписи не сжимались на телефоне */
function useWidth(ref, fallback) {
  const [w, setW] = useState(fallback)
  useEffect(() => {
    if (!ref.current || typeof ResizeObserver === 'undefined') return
    const ro = new ResizeObserver(([e]) => setW(Math.round(e.contentRect.width) || fallback))
    ro.observe(ref.current)
    return () => ro.disconnect()
  }, [ref, fallback])
  return w
}

function TempoChart({ weeks }) {
  const tip = useTip()
  const W = useWidth(tip.box, 560)
  const H = 200
  const pad = { l: 32, r: 8, t: 18, b: 24 }
  const values = weeks.map((w) => w.wpm).filter((v) => v != null)
  const top = Math.max(120, Math.ceil(Math.max(...values, 0) / 40) * 40)
  const ticks = [0, top / 2, top]
  const y = (v) => pad.t + (H - pad.t - pad.b) * (1 - v / top)
  const slot = (W - pad.l - pad.r) / weeks.length
  const bw = Math.min(24, slot * 0.6)
  const lastIdx = weeks.map((w) => w.wpm != null).lastIndexOf(true)

  return (
    <div className="chart-box" ref={tip.box}>
      <svg viewBox={`0 0 ${W} ${H}`} className="chart-svg" role="img" aria-label="Темп речи по неделям, слов в минуту">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={pad.l} x2={W - pad.r} y1={y(t)} y2={y(t)} className="chart-grid" />
            <text x={pad.l - 6} y={y(t) + 4} className="chart-axis" textAnchor="end">
              {t}
            </text>
          </g>
        ))}
        {weeks.map((w, k) => {
          const x = pad.l + slot * k + (slot - bw) / 2
          const cx = pad.l + slot * k + slot / 2
          const label = `${weekLabel(w.week_start)} · ${w.calls ? `звонков: ${w.calls}` : 'звонков не было'}`
          const at = w.wpm != null ? (y(w.wpm) - pad.t) / (H - pad.t - pad.b) : 0.85
          const value = w.wpm != null ? `${w.wpm} слов/мин` : '—'
          return (
            <g key={w.week_start}>
              {w.wpm != null && <path d={barPath(x, y(w.wpm), bw, y(0) - y(w.wpm))} fill={BRAND} className="chart-bar" />}
              {k === lastIdx && (
                <text x={cx} y={y(w.wpm) - 6} className="chart-value" textAnchor="middle">
                  {w.wpm}
                </text>
              )}
                {(slot >= 36 || (weeks.length - 1 - k) % 2 === 0) && (
                <text x={cx} y={H - 6} className="chart-axis" textAnchor="middle">
                  {new Date(w.week_start).toLocaleDateString('ru', { day: 'numeric', month: 'numeric' })}
                </text>
              )}
              {/* зона наведения — вся полоса недели, не только столбец */}
              <rect
                x={pad.l + slot * k}
                y={pad.t}
                width={slot}
                height={H - pad.t - pad.b}
                className="chart-hit"
                tabIndex={0}
                aria-label={`${label}: ${w.wpm != null ? `${w.wpm} слов в минуту` : 'нет данных'}`}
                onPointerEnter={(e) => tip.show(e, value, label, at)}
                onFocus={(e) => tip.show(e, value, label, at)}
                onPointerLeave={tip.hide}
                onBlur={tip.hide}
              />
            </g>
          )
        })}
        {/* порог «медленно» — поверх столбцов */}
        <line x1={pad.l} x2={W - pad.r} y1={y(SLOW_WPM)} y2={y(SLOW_WPM)} className="chart-ref" />
        <text x={pad.l + 4} y={y(SLOW_WPM) - 5} className="chart-axis chart-halo">
          медленно — ниже {SLOW_WPM}
        </text>
      </svg>
      {tip.node}
    </div>
  )
}

function Sparkline({ points, calls }) {
  const tip = useTip()
  const W = 160
  const H = 36
  const pad = 6
  if (points.length === 0) return <span className="muted t-small">нет данных</span>
  const x = (k) => (points.length === 1 ? W / 2 : pad + ((W - 2 * pad) * k) / (points.length - 1))
  // своя шкала у каждого навыка (как у спарклайна), но не уже 20 пунктов — иначе шум выглядит скачком
  const vs = points.map((p) => p.value)
  const mid = (Math.max(...vs) + Math.min(...vs)) / 2
  const span = Math.max(20, Math.max(...vs) - Math.min(...vs))
  const lo = Math.max(0, Math.min(100 - span, mid - span / 2))
  const y = (v) => pad + (H - 2 * pad) * (1 - (v - lo) / span)
  const d = points.map((p, k) => `${k ? 'L' : 'M'}${x(k)},${y(p.value)}`).join('')
  const last = points[points.length - 1]
  return (
    <div className="chart-box spark" ref={tip.box}>
      <svg viewBox={`0 0 ${W} ${H}`} className="chart-svg" aria-hidden="true">
        <path d={d} fill="none" stroke={BRAND} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
        <circle cx={x(points.length - 1)} cy={y(last.value)} r="4" fill={BRAND} className="chart-dot" />
        {points.map((p, k) => {
          const c = calls[p.call]
          const label = `${c.title} · ${dayMonth(c.date)}`
          return (
            <rect
              key={k}
              x={x(k) - 12}
              y={0}
              width={24}
              height={H}
              className="chart-hit"
              onPointerEnter={(e) => tip.show(e, `${p.value} из 100`, label)}
              onPointerLeave={tip.hide}
            />
          )
        })}
      </svg>
      {tip.node}
    </div>
  )
}

function Change({ value }) {
  if (value == null) return <span className="t-small muted">мало звонков</span>
  if (value === 0) return <span className="t-small muted">без изменений</span>
  const up = value > 0
  return (
    <span className={`t-small row ${up ? 'c-green' : 'c-red'}`} style={{ gap: 2 }}>
      <span aria-hidden="true">{up ? '▲' : '▼'}</span>
      {up ? '+' : '−'}
      {Math.abs(value)} к прошлым звонкам
    </span>
  )
}

function SkillsByCalls({ skills, calls }) {
  return (
    <div className="col" style={{ gap: 4 }}>
      {skills.map((s) => {
        const points = calls.map((c, k) => (s.key in c.skills ? { call: k, value: c.skills[s.key] } : null)).filter(Boolean)
        return (
          <div key={s.key} className="skill-row">
            <span className="skill-name">{s.name}</span>
            <Sparkline points={points} calls={calls} />
            <b className="skill-val">{s.value}</b>
            <Change value={s.change} />
          </div>
        )
      })}
    </div>
  )
}

function TableView({ children }) {
  return (
    <details className="chart-table">
      <summary className="t-small muted">Показать таблицей</summary>
      <div className="table-wrap">
        <table className="table">{children}</table>
      </div>
    </details>
  )
}

function WeakSpots({ weak }) {
  const empty = !weak.sounds.length && !weak.fixes.length && !weak.grammar.length && !weak.skill
  if (empty) return <p className="muted">Слабых мест за последние 30 дней не нашли — так держать!</p>
  return (
    <div className="weak-grid">
      {weak.skill && (
        <div className="weak-item">
          <span className="t-small muted">Самый слабый навык</span>
          <b>
            {weak.skill.name} — {weak.skill.value} из 100
          </b>
        </div>
      )}
      {weak.sounds.length > 0 && (
        <div className="weak-item">
          <span className="t-small muted">Звуки, где чаще ошибки</span>
          <div className="row" style={{ gap: 8, flexWrap: 'wrap' }}>
            {weak.sounds.map((s) => (
              <span key={s.letter} className="sound-chip bad" title={`верно ${s.ok} из ${s.total}`}>
                {s.letter}
                <span className="sound-count">
                  {s.ok}/{s.total}
                </span>
              </span>
            ))}
          </div>
        </div>
      )}
      {weak.fixes.length > 0 && (
        <div className="weak-item">
          <span className="t-small muted">Что чаще всего советовали</span>
          <ul className="weak-list">
            {weak.fixes.map((f) => (
              <li key={f.code}>
                {f.title} <span className="muted">· {f.count} {times(f.count)}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
      {weak.grammar.length > 0 && (
        <div className="weak-item weak-wide">
          <span className="t-small muted">Последние ошибки в грамматике</span>
          <ul className="weak-list">
            {weak.grammar.map((g, k) => (
              <li key={k}>
                <s className="muted">{g.wrong}</s> → <b>{g.right}</b>
                {g.why && <div className="t-small muted">{g.why}</div>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  )
}

/** Блок «Прогресс речи». Звонков ещё не было или сервер недоступен — ничего не показывает. */
export function SpeakingProgress() {
  const [weeks, setWeeks] = useState(8)
  const [data, setData] = useState(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    setLoading(true)
    api
      .speakingProgress(weeks)
      .then(setData)
      .catch(() => setData(null))
      .finally(() => setLoading(false))
  }, [weeks])

  if (!data || !data.calls.length) return null
  const t = data.totals
  const spoke = data.weeks.some((w) => w.wpm != null)

  return (
    <section className="col progress-block" style={{ gap: 16, opacity: loading ? 0.6 : 1 }}>
      <div className="row" style={{ justifyContent: 'space-between', gap: 12, flexWrap: 'wrap' }}>
        <h2 className="t-h2">Прогресс речи</h2>
        <label className="row t-small muted" style={{ gap: 8 }}>
          Период
          <select value={weeks} onChange={(e) => setWeeks(Number(e.target.value))} className="input-sm">
            {WEEK_OPTIONS.map((n) => (
              <option key={n} value={n}>
                {n} недель
              </option>
            ))}
          </select>
        </label>
      </div>

      <div className="stat-tiles">
        <div className="ui-card stat-tile">
          <span className="t-small muted">Звонков</span>
          <b className="t-h2">{t.calls}</b>
        </div>
        <div className="ui-card stat-tile">
          <span className="t-small muted">Минут речи</span>
          <b className="t-h2">{num(t.speech_min)}</b>
        </div>
        <div className="ui-card stat-tile">
          <span className="t-small muted">Ответов проверено</span>
          <b className="t-h2">{t.answers}</b>
        </div>
      </div>

      <div className="ui-card pad-20 col" style={{ gap: 10 }}>
        <div>
          <h3 className="t-h3">Темп по неделям</h3>
          <span className="t-small muted">Средний темп ответов, слов в минуту. Обычное чтение по-казахски — 80–130.</span>
        </div>
        {spoke ? <TempoChart weeks={data.weeks} /> : <p className="muted">За этот период звонков не было.</p>}
        <TableView>
          <thead>
            <tr>
              <th>Неделя</th>
              <th>Слов в минуту</th>
              <th>Звонков</th>
              <th>Минут речи</th>
              <th>Долгих пауз на 10 ответов</th>
            </tr>
          </thead>
          <tbody>
            {data.weeks.map((w) => (
              <tr key={w.week_start}>
                <td>{weekLabel(w.week_start)}</td>
                <td>{w.wpm ?? '—'}</td>
                <td>{w.calls}</td>
                <td>{num(w.speech_min)}</td>
                <td>{w.long_pauses_per_10 == null ? '—' : num(w.long_pauses_per_10)}</td>
              </tr>
            ))}
          </tbody>
        </TableView>
      </div>

      {data.skills.length > 0 && (
        <div className="ui-card pad-20 col" style={{ gap: 10 }}>
          <div>
            <h3 className="t-h3">Навыки по звонкам</h3>
            <span className="t-small muted">
              Последние {data.calls.length} {data.calls.length === 1 ? 'звонок' : 'звонков'}; число — среднее за 3 последних, 0–100.
            </span>
          </div>
          <SkillsByCalls skills={data.skills} calls={data.calls} />
          <TableView>
            <thead>
              <tr>
                <th>Звонок</th>
                {data.skills.map((s) => (
                  <th key={s.key}>{s.name}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {data.calls.map((c) => (
                <tr key={c.call_id}>
                  <td>
                    <Link to={`/lessons/${c.lesson_id}/call/report?call=${c.call_id}`} className="link">
                      {c.title}
                    </Link>{' '}
                    <span className="muted">{dayMonth(c.date)}</span>
                  </td>
                  {data.skills.map((s) => (
                    <td key={s.key}>{c.skills[s.key] ?? '—'}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </TableView>
        </div>
      )}

      <div className="ui-card pad-20 col" style={{ gap: 12 }}>
        <div>
          <h3 className="t-h3">Слабые места</h3>
          <span className="t-small muted">По звонкам за последние 30 дней — с этого стоит начать.</span>
        </div>
        <WeakSpots weak={data.weak} />
      </div>
    </section>
  )
}
