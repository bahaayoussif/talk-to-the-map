// Leaflet map that draws circle markers. points: [{ lat, lon, radius, color, label }]
import React, { useEffect, useRef } from 'react'
import L from 'leaflet'
import 'leaflet/dist/leaflet.css'

export default function MapView({ points, center = [20, 0], zoom = 2 }) {
  const el = useRef(null)
  const map = useRef(null)
  const layer = useRef(null)

  useEffect(() => {
    map.current = L.map(el.current).setView(center, zoom)
    L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
      attribution: '&copy; OpenStreetMap contributors',
    }).addTo(map.current)
    layer.current = L.layerGroup().addTo(map.current)
    return () => map.current.remove()
  }, [])

  useEffect(() => {
    if (!layer.current) return
    layer.current.clearLayers()
    const latlngs = []
    points.forEach((p) => {
      const m = L.circleMarker([p.lat, p.lon], {
        radius: p.radius || 6, color: p.color || '#2f6f4f', weight: 1, fillOpacity: 0.55,
      })
      if (p.label) m.bindPopup(p.label)
      m.addTo(layer.current)
      latlngs.push([p.lat, p.lon])
    })
    if (latlngs.length) map.current.fitBounds(latlngs, { padding: [30, 30], maxZoom: 14 })
  }, [points])

  return <div className="map" ref={el} />
}
