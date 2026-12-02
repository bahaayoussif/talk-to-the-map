// Small dependency-free chart components shared by the page.
import React from 'react'

export const COLORS = ['#2f6f4f', '#c0672c', '#3b6fb6', '#8a4fa3', '#b59b1e', '#4a9c9c']

export function Stat({ label, value }) {
  return (
    <div className="stat">
      <b>{value}</b>
      <span>{label}</span>
    </div>
  )
}

// Horizontal bars. rows: [{ label, value }]
export function Bars({ rows, format = (v) => v }) {
  const max = Math.max(...rows.map((r) => r.value), 1e-9)
  return (
    <div className="bars">
      {rows.map((r) => (
        <div className="bar" key={r.label}>
          <span>{r.label}</span>
          <i style={{ width: `${(r.value / max) * 100}%` }} />
          <em>{format(r.value)}</em>
        </div>
      ))}
    </div>
  )
}

// Line chart. series: [{ name, points: [{ x, y }] }] with numeric x and y.
export function LineChart({ series, height = 260, yLabel = '' }) {
  const all = series.flatMap((s) => s.points)
  if (!all.length) return null
  const W = 720, H = height, pad = { l: 56, r: 12, t: 10, b: 26 }
  const xs = all.map((p) => p.x), ys = all.map((p) => p.y)
  const x0 = Math.min(...xs), x1 = Math.max(...xs)
  const y0 = Math.min(...ys, 0), y1 = Math.max(...ys) || 1
  const sx = (x) => pad.l + ((x - x0) / (x1 - x0 || 1)) * (W - pad.l - pad.r)
  const sy = (y) => H - pad.b - ((y - y0) / (y1 - y0 || 1)) * (H - pad.t - pad.b)
  const ticks = [0, 0.25, 0.5, 0.75, 1].map((t) => y0 + t * (y1 - y0))
  return (
    <div>
      <svg viewBox={`0 0 ${W} ${H}`} style={{ width: '100%', height: 'auto' }} role="img" aria-label={yLabel}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={pad.l} x2={W - pad.r} y1={sy(t)} y2={sy(t)} stroke="#e3e8e3" />
            <text x={pad.l - 6} y={sy(t) + 4} textAnchor="end" fontSize="11" fill="#5d6b62">
              {Math.abs(t) >= 1000 ? `${(t / 1000).toFixed(1)}k` : t.toFixed(1)}
            </text>
          </g>
        ))}
        <text x={pad.l} y={H - 6} fontSize="11" fill="#5d6b62">{x0}</text>
        <text x={W - pad.r} y={H - 6} fontSize="11" fill="#5d6b62" textAnchor="end">{x1}</text>
        {series.map((s, i) => (
          <polyline key={s.name} fill="none" stroke={COLORS[i % COLORS.length]} strokeWidth="2"
            strokeDasharray={s.dashed ? '5 4' : undefined}
            points={s.points.map((p) => `${sx(p.x)},${sy(p.y)}`).join(' ')} />
        ))}
      </svg>
      <div className="legend">
        {series.map((s, i) => (
          <span key={s.name} style={{ '--c': COLORS[i % COLORS.length] }}>{s.name}</span>
        ))}
      </div>
    </div>
  )
}
