// Tiny fetch helpers. Set VITE_API_URL to point at a deployed backend.
const BASE = import.meta.env.VITE_API_URL || '/api'

async function handle(res) {
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.detail || res.statusText)
  }
  return res.json()
}

export const get = (path) => fetch(BASE + path).then(handle)

export const post = (path, body) =>
  fetch(BASE + path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }).then(handle)

export const upload = (path, file, field = 'file') => {
  const form = new FormData()
  form.append(field, file)
  return fetch(BASE + path, { method: 'POST', body: form }).then(handle)
}

export const streamUrl = (path) => BASE + path
