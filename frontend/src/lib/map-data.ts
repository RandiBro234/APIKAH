import type { FeatureCollection, Geometry, MultiPolygon, Polygon } from 'geojson'
import { normalizeName, provinceSlug } from './slug'
import { modelHorizonKey, type HorizonKey } from './horizons'
import type {
  DataMeta,
  HotspotFeatureCollection,
  KabupatenFeatureCollection,
  KabupatenRiskRecord,
  ProvinceProperties,
  RiskFeatureCollection,
  RiskProperties,
  RiskLevel,
} from '../types/geojson'

export type RiskMapFeature = FeatureCollection<Polygon | MultiPolygon, RiskProperties>['features'][number]
export type RiskMapCollection = FeatureCollection<Polygon | MultiPolygon, RiskProperties>
export type ProvinceFeature = FeatureCollection<MultiPolygon | Polygon, ProvinceProperties>['features'][number]
export type ProvinceFeatureCollection = FeatureCollection<MultiPolygon | Polygon, ProvinceProperties>

type RiskFile = RiskFeatureCollection & {
  aggregate?: RiskFeatureCollection
  horizon?: string
  prediction_date?: string
  model_version?: string
}

type RiskApiFeatureCollection = {
  type: 'FeatureCollection'
  features: Array<{
    type: 'Feature'
    id: number
    geometry: Polygon
    properties: {
      cell_id: number
      lat_c: number
      lon_c: number
      level: 1 | 2 | 3 | 4 | null
      score: number
      province: string | null
      island: string | null
      drivers: string[]
      peat_pct: number | null
      horizon_days: number
      target_date: string
      data_status?: 'operational' | 'historical'
      data_as_of?: string | null
    }
  }>
}

type Bbox = [number, number, number, number]
type IndexedPart = { poly: number[][][]; bbox: Bbox }
type IndexedPolygonFeature = {
  key: string
  name: string
  island?: string
  bbox: Bbox
  parts: IndexedPart[]
  areaHa: number
}

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')
const staticJsonCache = new Map<string, Promise<unknown>>()
const provinceIndexCache = new WeakMap<ProvinceFeatureCollection, IndexedPolygonFeature[]>()
const kabupatenIndexCache = new WeakMap<KabupatenFeatureCollection, IndexedPolygonFeature[]>()
const cellProvinceCache = new Map<number, { name: string; island?: string } | null>()
const cellToKabupatenCache = new Map<number, string[]>()
let cellToKabupatenBuilt = false
let hotspotsCache: Promise<HotspotFeatureCollection> | null = null

function apiUrl(path: string): string {
  return `${API_BASE_URL}${path}`
}

async function readJson<T>(url: string): Promise<T> {
  const response = await fetch(url, { cache: 'no-store' })
  if (!response.ok) throw new Error(`Gagal memuat ${url}`)
  return response.json() as Promise<T>
}

function readStaticJsonCached<T>(url: string): Promise<T> {
  const cached = staticJsonCache.get(url) as Promise<T> | undefined
  if (cached) return cached
  const pending = fetch(url).then((response) => {
    if (!response.ok) throw new Error(`Gagal memuat ${url}`)
    return response.json() as Promise<T>
  }).catch((error) => {
    staticJsonCache.delete(url)
    throw error
  })
  staticJsonCache.set(url, pending)
  return pending
}

function pointInRing(x: number, y: number, ring: number[][]): boolean {
  let inside = false
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const xi = ring[i][0]
    const yi = ring[i][1]
    const xj = ring[j][0]
    const yj = ring[j][1]
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) {
      inside = !inside
    }
  }
  return inside
}

function ringBbox(ring: number[][]): Bbox {
  let minLon = Number.POSITIVE_INFINITY
  let minLat = Number.POSITIVE_INFINITY
  let maxLon = Number.NEGATIVE_INFINITY
  let maxLat = Number.NEGATIVE_INFINITY
  for (const pt of ring) {
    if (pt[0] < minLon) minLon = pt[0]
    if (pt[0] > maxLon) maxLon = pt[0]
    if (pt[1] < minLat) minLat = pt[1]
    if (pt[1] > maxLat) maxLat = pt[1]
  }
  return [minLon, minLat, maxLon, maxLat]
}

// Approximate geodesic area of a polygon ring in hectares (planar approximation
// on the sphere is overkill for small grid cells).
function ringAreaHectares(ring: number[][]): number {
  let sum = 0
  for (let i = 0; i < ring.length - 1; i += 1) {
    const [x1, y1] = ring[i]
    const [x2, y2] = ring[i + 1]
    sum += x1 * y2 - x2 * y1
  }
  const areaDeg = Math.abs(sum) / 2
  const midLat = ring.reduce((acc, point) => acc + point[1], 0) / ring.length
  const kmPerDegLat = 110.574
  const kmPerDegLng = 111.32 * Math.cos((midLat * Math.PI) / 180)
  return areaDeg * kmPerDegLat * kmPerDegLng * 100 // km^2 -> ha
}

function geometryAreaHectares(geometry: Polygon | MultiPolygon): number {
  const rings = geometry.type === 'Polygon' ? [geometry.coordinates[0]] : geometry.coordinates.map((polygon) => polygon[0])
  return rings.reduce((total, ring) => total + ringAreaHectares(ring as number[][]), 0)
}

function indexPolygonFeature(
  geometry: Polygon | MultiPolygon,
  key: string,
  name: string,
  island?: string,
): IndexedPolygonFeature {
  const polys = geometry.type === 'Polygon' ? [geometry.coordinates] : geometry.coordinates
  const parts: IndexedPart[] = polys.map((poly) => ({ poly: poly as number[][][], bbox: ringBbox(poly[0] as number[][]) }))
  let minLon = Number.POSITIVE_INFINITY
  let minLat = Number.POSITIVE_INFINITY
  let maxLon = Number.NEGATIVE_INFINITY
  let maxLat = Number.NEGATIVE_INFINITY
  for (const part of parts) {
    if (part.bbox[0] < minLon) minLon = part.bbox[0]
    if (part.bbox[1] < minLat) minLat = part.bbox[1]
    if (part.bbox[2] > maxLon) maxLon = part.bbox[2]
    if (part.bbox[3] > maxLat) maxLat = part.bbox[3]
  }
  return {
    key,
    name,
    island,
    bbox: [minLon, minLat, maxLon, maxLat],
    parts,
    areaHa: geometryAreaHectares(geometry),
  }
}

function pointInIndexedFeature(item: IndexedPolygonFeature, x: number, y: number): boolean {
  const [minLon, minLat, maxLon, maxLat] = item.bbox
  if (x < minLon || x > maxLon || y < minLat || y > maxLat) return false
  for (const part of item.parts) {
    const [pMinLon, pMinLat, pMaxLon, pMaxLat] = part.bbox
    if (x < pMinLon || x > pMaxLon || y < pMinLat || y > pMaxLat) continue
    if (!pointInRing(x, y, part.poly[0])) continue
    let inHole = false
    for (let h = 1; h < part.poly.length; h += 1) {
      if (pointInRing(x, y, part.poly[h])) {
        inHole = true
        break
      }
    }
    if (!inHole) return true
  }
  return false
}

export function pointInGeometry(geometry: Geometry, x: number, y: number): boolean {
  if (geometry.type !== 'Polygon' && geometry.type !== 'MultiPolygon') return false
  return pointInIndexedFeature(indexPolygonFeature(geometry, '', ''), x, y)
}

function buildProvinceIndex(provinces: ProvinceFeatureCollection): IndexedPolygonFeature[] {
  const cached = provinceIndexCache.get(provinces)
  if (cached) return cached
  const indexed = provinces.features.map((feature) =>
    indexPolygonFeature(feature.geometry, feature.properties.shape_id, feature.properties.province, feature.properties.island),
  )
  provinceIndexCache.set(provinces, indexed)
  return indexed
}

function buildKabupatenIndex(kabupaten: KabupatenFeatureCollection): IndexedPolygonFeature[] {
  const cached = kabupatenIndexCache.get(kabupaten)
  if (cached) return cached
  const indexed = kabupaten.features.map((feature) =>
    indexPolygonFeature(feature.geometry, feature.properties.kode, feature.properties.kabupaten, feature.properties.provinsi),
  )
  kabupatenIndexCache.set(kabupaten, indexed)
  return indexed
}

function findFeatureAtPoint(indexed: IndexedPolygonFeature[], x: number, y: number): IndexedPolygonFeature | null {
  for (const item of indexed) {
    if (pointInIndexedFeature(item, x, y)) return item
  }
  return null
}

function findCellProvince(indexed: IndexedPolygonFeature[], cell: RiskMapFeature, lon: number, lat: number): { name: string; island?: string } | null {
  const cellId = cell.properties.cell_id
  if (cellProvinceCache.has(cellId)) return cellProvinceCache.get(cellId) ?? null
  const hit =
    findFeatureAtPoint(indexed, lon, lat) ??
    findFeatureAtPoint(indexed, lon - 0.1, lat) ??
    findFeatureAtPoint(indexed, lon + 0.1, lat) ??
    findFeatureAtPoint(indexed, lon, lat - 0.1) ??
    findFeatureAtPoint(indexed, lon, lat + 0.1)
  const resolved = hit ? { name: hit.name, island: hit.island } : null
  cellProvinceCache.set(cellId, resolved)
  return resolved
}

async function readHotspots(): Promise<HotspotFeatureCollection> {
  if (hotspotsCache) return hotspotsCache
  hotspotsCache = readJson<HotspotFeatureCollection>(apiUrl('/v1/hotspots'))
    .then((response) => ({
      ...response,
      features: response.features.map((feature) => {
        const confidence = feature.properties.confidence ?? 'n'
        const frp = feature.properties.frp ?? 0
        return {
          ...feature,
          properties: {
            ...feature.properties,
            confidence,
            frp,
            density: (confidence === 'h' || frp >= 30 ? 'high' : 'normal') as 'high' | 'normal',
          },
        }
      }),
    }))
    .catch((error) => {
      hotspotsCache = null
      throw error
    })
  return hotspotsCache
}

function riskApiHorizon(horizon: string): string | null {
  if (horizon === 'd0') return null
  return modelHorizonKey(horizon as HorizonKey)
}

function cellCenter(ring: number[][]): [number, number] {
  if (ring.length >= 4) return [(ring[0][0] + ring[2][0]) / 2, (ring[0][1] + ring[2][1]) / 2]
  return [
    ring.reduce((sum, point) => sum + point[0], 0) / ring.length,
    ring.reduce((sum, point) => sum + point[1], 0) / ring.length,
  ]
}

async function readRisk(horizon: string): Promise<RiskFile> {
  const apiHorizon = riskApiHorizon(horizon) ?? 'd0'
  const response = await readJson<RiskApiFeatureCollection>(apiUrl(`/v1/risk/${apiHorizon}`))
  return {
    type: 'FeatureCollection',
    features: response.features.map((feature) => {
      const [lon, lat] = cellCenter(feature.geometry.coordinates[0])
      return {
        ...feature,
        properties: {
          ...feature.properties,
          lat_c: lat,
          lon_c: lon,
          province: feature.properties.province ?? 'Tidak diketahui',
          island: feature.properties.island ?? 'Tidak diketahui',
          drivers: feature.properties.drivers,
          peat_pct: feature.properties.peat_pct ?? 0,
          prediction_date: feature.properties.target_date,
          horizon: horizon as RiskProperties['horizon'],
          level: feature.properties.level ?? undefined,
          data_status: feature.properties.data_status,
          data_as_of: feature.properties.data_as_of,
        },
      }
    }),
  }
}

async function readMeta(): Promise<DataMeta> {
  const meta = await readJson<Partial<DataMeta>>(apiUrl('/v1/meta'))
  return {
    generated_at: meta.generated_at ?? new Date(0).toISOString(),
    data_hotspot_latest_at: meta.data_hotspot_latest_at ?? null,
    model_version: meta.model_version ?? 'belum tersedia',
    data_version: meta.data_version ?? 'belum tersedia',
    stale_after_hours: meta.stale_after_hours ?? 24,
    is_sample: meta.is_sample ?? meta.model_version?.toLowerCase() === 'contoh',
    is_historical: meta.is_historical,
    horizons: meta.horizons,
    data_as_of: meta.data_as_of,
  }
}

export function levelFromHotspotCount(count: number): RiskLevel {
  if (count >= 1000) return 4
  if (count >= 450) return 3
  if (count >= 150) return 2
  return 1
}

export function levelFromKabupatenHotspots(count: number): RiskLevel {
  if (count >= 250) return 4
  if (count >= 80) return 3
  if (count >= 15) return 2
  return 1
}

function assignAndEnrichProvinces(
  rawRisk: RiskFile,
  hotspots: HotspotFeatureCollection,
  provinces: ProvinceFeatureCollection,
  horizon: string,
): { risk: RiskFile; provinces: ProvinceFeatureCollection } {
  const indexed = buildProvinceIndex(provinces)
  const cellsByProvince = new Map<string, RiskFile['features']>()
  const hotspotsByProvince = new Map<string, number>()

  for (const hotspot of hotspots.features) {
    const [lon, lat] = hotspot.geometry.coordinates
    const hit = findFeatureAtPoint(indexed, lon, lat)
    if (!hit) continue
    const key = normalizeName(hit.name)
    hotspotsByProvince.set(key, (hotspotsByProvince.get(key) ?? 0) + 1)
  }

  const assignedFeatures: RiskFile['features'] = rawRisk.features.map((cell) => {
    const ring = cell.geometry.coordinates[0]
    const [lon, lat] = cellCenter(ring)
    const hasProvince = Boolean(cell.properties.province && cell.properties.province !== 'Tidak diketahui')
    const matched = hasProvince
      ? { name: cell.properties.province, island: cell.properties.island !== 'Tidak diketahui' ? cell.properties.island : undefined }
      : findCellProvince(indexed, cell, lon, lat)

    const enrichedCell: RiskFile['features'][number] = matched
      ? {
          ...cell,
          properties: {
            ...cell.properties,
            province: matched.name,
            island: matched.island ?? cell.properties.island,
          },
        }
      : cell

    if (matched) {
      const key = normalizeName(matched.name)
      const bucket = cellsByProvince.get(key) ?? []
      bucket.push(enrichedCell)
      cellsByProvince.set(key, bucket)
    }
    return enrichedCell
  })

  const hasHotspotObservations = hotspots.features.length > 0

  const enrichedProvinces: ProvinceFeatureCollection = {
    ...provinces,
    features: provinces.features.map((province) => {
      const key = normalizeName(province.properties.province)
      const provinceCells = cellsByProvince.get(key) ?? []
      const observedHotspots = hotspotsByProvince.get(key)
      const horizonLevel = (province.properties as Record<string, unknown>)[`level_${horizon}`] as 1 | 2 | 3 | 4 | undefined
      const maximumLevel = provinceCells.length ? Math.max(...provinceCells.map((cell) => cell.properties.level ?? 0)) : 0
      const actualLevel = horizon === 'd0' && hasHotspotObservations
        ? levelFromHotspotCount(observedHotspots ?? 0)
        : undefined
      const aggregatedLevel = provinceCells.length
        ? maximumLevel ? (maximumLevel as RiskProperties['level']) : undefined
        : actualLevel ?? horizonLevel ?? province.properties.level
      const actualScore = horizon === 'd0' && hasHotspotObservations
        ? (observedHotspots ? Math.min(0.99, Math.round((observedHotspots / 600) * 1000) / 1000) : 0.05)
        : 0
      return {
        ...province,
        properties: {
          ...province.properties,
          has_data: aggregatedLevel !== undefined,
          level: aggregatedLevel,
          score: provinceCells.length ? provinceCells.reduce((score, cell) => Math.max(score, cell.properties.score), 0) : actualScore,
          high_count: provinceCells.filter((cell) => cell.properties.level === 3).length,
          very_high_count: provinceCells.filter((cell) => cell.properties.level === 4).length,
          cell_count: provinceCells.length,
          island: province.properties.island,
          risk_area_ha: Math.round(provinceCells.reduce((total, cell) => total + geometryAreaHectares(cell.geometry), 0)),
          hotspot_72h: observedHotspots ?? province.properties.hotspot_72h ?? 0,
          kabupaten_terdampak: province.properties.kabupaten_terdampak,
        },
      }
    }),
  }

  return {
    risk: { ...rawRisk, features: assignedFeatures },
    provinces: enrichedProvinces,
  }
}

function aggregateCellsToKabupaten(
  risk: RiskFile,
  hotspots: HotspotFeatureCollection,
  kabupatenGeom: KabupatenFeatureCollection,
  horizon = 'd1',
): KabupatenFeatureCollection {
  const indexedKab = buildKabupatenIndex(kabupatenGeom)

  if (!cellToKabupatenBuilt && risk.features.length > 0) {
    const matchedKodes = new Set<string>()
    for (const cell of risk.features) {
      const ring = cell.geometry.coordinates[0]
      const [lon, lat] = cellCenter(ring)
      const hits: string[] = []
      for (const kab of indexedKab) {
        if (lon < kab.bbox[0] - 0.125 || lon > kab.bbox[2] + 0.125 || lat < kab.bbox[1] - 0.125 || lat > kab.bbox[3] + 0.125) continue
        const overlaps = kab.parts.some((part) => {
          if (lon < part.bbox[0] - 0.125 || lon > part.bbox[2] + 0.125 || lat < part.bbox[1] - 0.125 || lat > part.bbox[3] + 0.125) return false
          return (
            pointInRing(lon, lat, part.poly[0]) ||
            pointInRing(lon - 0.12, lat - 0.12, part.poly[0]) ||
            pointInRing(lon + 0.12, lat - 0.12, part.poly[0]) ||
            pointInRing(lon + 0.12, lat + 0.12, part.poly[0]) ||
            pointInRing(lon - 0.12, lat + 0.12, part.poly[0]) ||
            pointInRing((part.bbox[0] + part.bbox[2]) / 2, (part.bbox[1] + part.bbox[3]) / 2, ring)
          )
        })
        if (overlaps) {
          hits.push(kab.key)
          matchedKodes.add(kab.key)
        }
      }
      if (hits.length > 0) cellToKabupatenCache.set(cell.properties.cell_id, hits)
    }
    // Nearest-cell fallback for tiny island/coastal kabupaten smaller than 0.25°
    for (const kab of indexedKab) {
      if (matchedKodes.has(kab.key)) continue
      const cx = (kab.bbox[0] + kab.bbox[2]) / 2
      const cy = (kab.bbox[1] + kab.bbox[3]) / 2
      let nearestCellId: number | null = null
      let nearestDist = Number.POSITIVE_INFINITY
      for (const cell of risk.features) {
        const [lon, lat] = cellCenter(cell.geometry.coordinates[0])
        const dist = (lon - cx) ** 2 + (lat - cy) ** 2
        if (dist < nearestDist) {
          nearestDist = dist
          nearestCellId = cell.properties.cell_id
        }
      }
      if (nearestCellId !== null && nearestDist <= 0.25) {
        const existing = cellToKabupatenCache.get(nearestCellId) ?? []
        existing.push(kab.key)
        cellToKabupatenCache.set(nearestCellId, existing)
      }
    }
    cellToKabupatenBuilt = true
  }

  const cellsByKab = new Map<string, RiskFile['features']>()
  for (const cell of risk.features) {
    const kodes = cellToKabupatenCache.get(cell.properties.cell_id)
    if (!kodes) continue
    for (const kode of kodes) {
      const bucket = cellsByKab.get(kode) ?? []
      bucket.push(cell)
      cellsByKab.set(kode, bucket)
    }
  }

  const hotspotsByKab = new Map<string, number>()
  for (const hotspot of hotspots.features) {
    const [lon, lat] = hotspot.geometry.coordinates
    const hit = findFeatureAtPoint(indexedKab, lon, lat)
    if (hit) hotspotsByKab.set(hit.key, (hotspotsByKab.get(hit.key) ?? 0) + 1)
  }

  const CELL_HA = 77000
  return {
    ...kabupatenGeom,
    features: kabupatenGeom.features.map((feature, index) => {
      const kode = feature.properties.kode
      const cells = cellsByKab.get(kode) ?? []
      const kabHotspots = hotspotsByKab.get(kode) ?? 0
      const areaHa = Math.max(1, Math.round(indexedKab[index]?.areaHa ?? 0))
      const cellMaxLevel = cells.length ? Math.max(...cells.map((cell) => cell.properties.level ?? 1)) : 0
      const maxLevel = horizon === 'd0' ? levelFromKabupatenHotspots(kabHotspots) : cellMaxLevel
      const maxScore = horizon === 'd0'
        ? Math.min(0.99, Math.round((kabHotspots / 300) * 1000) / 1000)
        : cells.reduce((best, cell) => Math.max(best, cell.properties.score), 0)
      const cakupan = horizon === 'd0'
        ? Math.min(100, Math.round(((kabHotspots * 400) / areaHa) * 1000) / 10)
        : Math.min(100, Math.round(((cells.length * CELL_HA) / areaHa) * 1000) / 10)
      const affectedCells = cells.filter((cell) => (cell.properties.level ?? 1) >= 2).length || cells.length
      const maxAffectedHa = horizon === 'd0'
        ? Math.min(areaHa, kabHotspots * 400)
        : Math.min(areaHa, Math.round(affectedCells * CELL_HA))
      const minAffectedHa = Math.round(maxAffectedHa * 0.5)
      const hasData = horizon === 'd0' ? true : cells.length > 0
      return {
        ...feature,
        properties: {
          ...feature.properties,
          has_data: hasData,
          level: hasData ? (maxLevel as RiskLevel) : undefined,
          score: maxScore,
          n_sel: cells.length || Math.max(1, Math.round(areaHa / CELL_HA)),
          n_sel_penuh: cells.length || Math.max(1, Math.floor(areaHa / CELL_HA)),
          cakupan_pct: cakupan,
          luas_kabupaten_ha: areaHa,
          luas_terdampak_ha_min: minAffectedHa,
          luas_terdampak_ha_max: maxAffectedHa,
          hotspot_72h: kabHotspots,
          unmatched: !hasData,
        },
      }
    }),
  }
}

export function enrichProvinceKabupaten(
  kabupatenGeom: KabupatenFeatureCollection,
  risk: RiskMapCollection | undefined,
  hotspots: HotspotFeatureCollection | undefined,
  horizon: string,
): KabupatenFeatureCollection {
  const indexedKab = buildKabupatenIndex(kabupatenGeom)
  const cellsByKab = new Map<string, RiskMapFeature[]>()
  if (risk && risk.features.length > 0) {
    for (const cell of risk.features) {
      const ring = (cell.geometry.type === 'Polygon' ? cell.geometry.coordinates[0] : cell.geometry.coordinates[0][0]) as number[][]
      const [lon, lat] = cellCenter(ring)
      for (const kab of indexedKab) {
        if (lon < kab.bbox[0] - 0.125 || lon > kab.bbox[2] + 0.125 || lat < kab.bbox[1] - 0.125 || lat > kab.bbox[3] + 0.125) continue
        const overlaps = kab.parts.some((part) => {
          if (lon < part.bbox[0] - 0.125 || lon > part.bbox[2] + 0.125 || lat < part.bbox[1] - 0.125 || lat > part.bbox[3] + 0.125) return false
          return (
            pointInRing(lon, lat, part.poly[0]) ||
            pointInRing(lon - 0.12, lat - 0.12, part.poly[0]) ||
            pointInRing(lon + 0.12, lat - 0.12, part.poly[0]) ||
            pointInRing(lon + 0.12, lat + 0.12, part.poly[0]) ||
            pointInRing(lon - 0.12, lat + 0.12, part.poly[0]) ||
            pointInRing((part.bbox[0] + part.bbox[2]) / 2, (part.bbox[1] + part.bbox[3]) / 2, ring)
          )
        })
        if (overlaps) {
          const bucket = cellsByKab.get(kab.key) ?? []
          bucket.push(cell)
          cellsByKab.set(kab.key, bucket)
        }
      }
    }
  }

  const hotspotsByKab = new Map<string, number>()
  if (hotspots && hotspots.features.length > 0) {
    for (const hotspot of hotspots.features) {
      const [lon, lat] = hotspot.geometry.coordinates
      const hit = findFeatureAtPoint(indexedKab, lon, lat)
      if (hit) hotspotsByKab.set(hit.key, (hotspotsByKab.get(hit.key) ?? 0) + 1)
    }
  }

  const CELL_HA = 77000
  return {
    ...kabupatenGeom,
    features: kabupatenGeom.features.map((feature, index) => {
      const kode = feature.properties.kode
      const cells = cellsByKab.get(kode) ?? []
      const hasLiveHotspots = Boolean(hotspots && hotspots.features.length > 0)
      const kabHotspots = hasLiveHotspots ? (hotspotsByKab.get(kode) ?? 0) : (feature.properties.hotspot_72h ?? 0)
      const areaHa = Math.max(1, Math.round(indexedKab[index]?.areaHa ?? feature.properties.luas_kabupaten_ha ?? 0))
      const cellMaxLevel = cells.length ? Math.max(...cells.map((cell) => cell.properties.level ?? 1)) : 0
      const level = horizon === 'd0'
        ? levelFromKabupatenHotspots(kabHotspots)
        : (cells.length > 0 ? (cellMaxLevel as RiskLevel) : feature.properties.level)
      const score = horizon === 'd0'
        ? Math.min(0.99, Math.round((kabHotspots / 300) * 1000) / 1000)
        : (cells.length > 0 ? cells.reduce((best, cell) => Math.max(best, cell.properties.score), 0) : (feature.properties.score ?? 0))
      const cakupan = horizon === 'd0'
        ? Math.min(100, Math.round(((kabHotspots * 400) / areaHa) * 1000) / 10)
        : (cells.length > 0 ? Math.min(100, Math.round(((cells.length * CELL_HA) / areaHa) * 1000) / 10) : (feature.properties.cakupan_pct ?? 0))
      const maxAffectedHa = horizon === 'd0'
        ? Math.min(areaHa, kabHotspots * 400)
        : (cells.length > 0 ? Math.min(areaHa, Math.round(cells.length * CELL_HA)) : (feature.properties.luas_terdampak_ha_max ?? 0))
      const minAffectedHa = Math.round(maxAffectedHa * 0.5)
      return {
        ...feature,
        properties: {
          ...feature.properties,
          has_data: level !== undefined,
          level,
          score,
          n_sel: cells.length || feature.properties.n_sel || Math.max(1, Math.round(areaHa / CELL_HA)),
          n_sel_penuh: cells.length || feature.properties.n_sel_penuh || Math.max(1, Math.floor(areaHa / CELL_HA)),
          cakupan_pct: cakupan,
          luas_kabupaten_ha: areaHa,
          luas_terdampak_ha_min: minAffectedHa,
          luas_terdampak_ha_max: maxAffectedHa,
          hotspot_72h: kabHotspots,
          unmatched: level === undefined,
        },
      }
    }),
  }
}

export async function loadMapBaseData(horizon: string): Promise<{
  risk: RiskMapCollection
  hotspots: HotspotFeatureCollection
  provinces: ProvinceFeatureCollection
  kabupatenIndex: KabupatenRiskRecord[]
  meta: DataMeta
}> {
  const [rawRisk, hotspots, provinces, meta] = await Promise.all([
    readRisk(horizon),
    readHotspots(),
    readStaticJsonCached<ProvinceFeatureCollection>('/data/provinsi.geojson'),
    readMeta(),
  ])
  const { risk, provinces: enrichedProvinces } = assignAndEnrichProvinces(rawRisk, hotspots, provinces, horizon)

  return {
    risk: risk as RiskMapCollection,
    hotspots,
    provinces: enrichedProvinces,
    kabupatenIndex: [],
    meta,
  }
}

export async function loadKabupatenGeojson(provinceName: string): Promise<KabupatenFeatureCollection> {
  return readStaticJsonCached<KabupatenFeatureCollection>(`/data/kabupaten/${provinceSlug(provinceName)}.geojson`)
}

export async function loadMapData(horizon: string): Promise<{
  risk: RiskMapCollection
  hotspots: HotspotFeatureCollection
  provinces: ProvinceFeatureCollection
  kabupaten: KabupatenFeatureCollection
  kabupatenMeta: { isMock: boolean; periode: string; horizon: string }
  meta: DataMeta
}> {
  const [rawRisk, hotspots, provinces, meta, kabupatenGeom] = await Promise.all([
    readRisk(horizon),
    readHotspots(),
    readStaticJsonCached<ProvinceFeatureCollection>('/data/provinsi.geojson'),
    readMeta(),
    readStaticJsonCached<KabupatenFeatureCollection>('/data/kabupaten.geojson'),
  ])
  const { risk, provinces: enrichedProvinces } = assignAndEnrichProvinces(rawRisk, hotspots, provinces, horizon)
  const apiHorizon = riskApiHorizon(horizon)
  const predictions = apiHorizon && !meta.is_historical && !meta.is_sample
    ? await readJson<{ predictions: Array<{ region_code: string; region_name: string; predicted_class: 0 | 1 | 2 | 3; level: RiskLevel }> }>(apiUrl(`/v1/predictions/${apiHorizon}`))
        .catch(() => ({ predictions: [] }))
    : { predictions: [] }

  let enrichedKabupaten: KabupatenFeatureCollection
  if (predictions.predictions.length > 0) {
    const riskByCode = new Map(predictions.predictions.map((row) => [row.region_code, row.level]))
    enrichedKabupaten = {
      ...kabupatenGeom,
      features: kabupatenGeom.features.map((feature) => {
        const predictedLevel = riskByCode.get(feature.properties.kode)
        const level = predictedLevel === undefined ? undefined : (predictedLevel as RiskLevel)
        return {
          ...feature,
          properties: { ...feature.properties, has_data: predictedLevel !== undefined, level, unmatched: predictedLevel === undefined },
        }
      }),
    }
  } else {
    enrichedKabupaten = aggregateCellsToKabupaten(risk, hotspots, kabupatenGeom, horizon)
  }

  return {
    risk: risk as RiskMapCollection,
    hotspots,
    provinces: enrichedProvinces,
    kabupaten: enrichedKabupaten,
    kabupatenMeta: { isMock: meta.is_sample, periode: meta.generated_at, horizon },
    meta,
  }
}

export function aggregateRisks(features: RiskMapFeature[]): RiskMapCollection {
  const blocks = new Map<string, RiskMapFeature>()

  for (const feature of features) {
    const ring = feature.geometry.type === 'Polygon' ? feature.geometry.coordinates[0] : feature.geometry.coordinates[0][0]
    const points = ring.slice(0, -1)
    if (points.length === 0) continue

    const longitude = points.reduce((sum, point) => sum + point[0], 0) / points.length
    const latitude = points.reduce((sum, point) => sum + point[1], 0) / points.length
    const blockKey = `${feature.properties.island}-${Math.floor(longitude)}-${Math.floor(latitude)}`
    const previous = blocks.get(blockKey)
    if (!previous || (feature.properties.level ?? 0) > (previous.properties.level ?? 0)) {
      blocks.set(blockKey, feature)
    }
  }

  return {
    type: 'FeatureCollection',
    features: [...blocks.values()].map((feature) => {
      const ring = feature.geometry.coordinates[0]
      const longitudes = ring.map((point) => point[0])
      const latitudes = ring.map((point) => point[1])
      const west = Math.floor(Math.min(...longitudes))
      const east = west + 1
      const south = Math.floor(Math.min(...latitudes))
      const north = south + 1
      return {
        ...feature,
        geometry: {
          type: 'Polygon',
          coordinates: [[[west, south], [east, south], [east, north], [west, north], [west, south]]],
        },
      }
    }),
  }
}
