import React, { useEffect, useState } from 'react'
import { get, post } from './api'
import MapView from './MapView'

export default function App() {
  const [examples, setExamples] = useState([])
  const [text, setText] = useState('')
  const [result, setResult] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => { get('/examples').then((r) => { setExamples(r.examples); setText(r.examples[0]) }) }, [])

  async function ask(q = text) {
    setText(q); setBusy(true); setError('')
    try { setResult(await post('/query', { text: q })) } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  const p = result?.parsed
  return (
    <div className="page">
      <h1>Talk to the Map</h1>
      <p className="sub">Ask for places in plain language. The question becomes an OpenStreetMap query you can read.</p>
      <form className="card" onSubmit={(e) => { e.preventDefault(); ask() }}>
        <div className="row">
          <input style={{ flex: 1, minWidth: 240 }} value={text} onChange={(e) => setText(e.target.value)} aria-label="Question" />
          <button disabled={busy}>{busy ? 'Searching...' : 'Search'}</button>
        </div>
        <div className="row">{examples.map((q) => <button type="button" key={q} className="ghost" onClick={() => ask(q)}>{q}</button>)}</div>
        {error && <p className="error">{error}</p>}
      </form>
      <MapView points={(result?.features || []).map((f) => ({ lat: f.lat, lon: f.lon, label: f.name }))} />
      {result && (
        <div className="grid">
          <div className="card">
            <h2>How the question was read</h2>
            <p>Looking for <b>{p.target}</b>{p.near && <> within <b>{p.radius_m} m</b> of a <b>{p.near}</b></>}{p.place && <> in <b>{result.place_found || p.place}</b></>}.</p>
            <pre>{result.overpass_ql}</pre>
          </div>
          <div className="card">
            <h2>{result.count} places found</h2>
            <table><tbody>{result.features.slice(0, 15).map((f) => (
              <tr key={f.id}><td>{f.name}</td><td className="sub">{f.address}</td></tr>
            ))}</tbody></table>
          </div>
        </div>
      )}
    </div>
  )
}
