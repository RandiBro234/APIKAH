import { useEffect, useMemo, useState } from 'react'
import { loadMapData, pointInGeometry } from './lib/map-data'
import { normalizeName } from './lib/slug'
import type { DataMeta, HotspotFeatureCollection, KabupatenFeatureCollection, KabupatenRiskRecord } from './types/geojson'
import { riskColor, RISK_LEVELS } from './lib/risk'
import './PeringatanPage.css'

const PROVINCE_LABELS: Record<string, string> = {
  BangkaBelitung: 'Kepulauan Bangka Belitung',
  Yogyakarta: 'DI Yogyakarta',
  JakartaRaya: 'DKI Jakarta',
}

function formatProvinceName(name: string) {
  return PROVINCE_LABELS[name] ?? name.replace(/([a-z])([A-Z])/g, '$1 $2')
}

function levelLabel(level: number) {
  return RISK_LEVELS[level as keyof typeof RISK_LEVELS]?.label ?? 'Belum tersedia'
}

function levelColor(level: number) {
  return riskColor(Math.max(1, Math.min(4, level)) as 1 | 2 | 3 | 4)
}

function formatUpdated(isoDate: string | null | undefined) {
  if (!isoDate) return 'Belum tersedia'
  const parsed = Date.parse(isoDate)
  if (!Number.isFinite(parsed)) return 'Belum tersedia'
  return new Date(parsed).toLocaleString('id-ID', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Jakarta' }) + ' WIB'
}

export function PeringatanPage() {
  const [selectedProvince, setSelectedProvince] = useState('')
  const [selectedKabupaten, setSelectedKabupaten] = useState('')
  const [kabupatenRows, setKabupatenRows] = useState<KabupatenRiskRecord[]>([])
  const [kabupatenGeometries, setKabupatenGeometries] = useState<KabupatenFeatureCollection['features']>([])
  const [hotspots, setHotspots] = useState<HotspotFeatureCollection['features']>([])
  const [riskFeatures, setRiskFeatures] = useState<import('./lib/map-data').RiskMapFeature[]>([])
  const [isMock, setIsMock] = useState(true)
  const [meta, setMeta] = useState<DataMeta | null>(null)
  const [state, setState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [now] = useState(() => Date.now())

  useEffect(() => {
    let active = true
    void loadMapData('d1').then((data) => {
      if (!active) return
      setKabupatenRows(data.kabupaten.features.map((feature) => ({
        ...feature.properties,
      })))
      setKabupatenGeometries(data.kabupaten.features)
      setHotspots(data.hotspots.features)
      setRiskFeatures(data.risk.features)
      setIsMock(data.kabupatenMeta.isMock || Boolean(data.meta.is_historical))
      setMeta(data.meta)
      setState('ready')
    }).catch(() => {
      if (active) setState('error')
    })
    return () => { active = false }
  }, [])

  const provinceOptions = useMemo(() => [...new Set(kabupatenRows.map((row) => row.provinsi))].sort((a, b) => a.localeCompare(b, 'id')), [kabupatenRows])
  const kabupatenOptions = useMemo(() => kabupatenRows
    .filter((row) => row.provinsi === selectedProvince)
    .sort((a, b) => a.kabupaten.localeCompare(b.kabupaten, 'id')), [kabupatenRows, selectedProvince])
  const selectedRow = kabupatenRows.find((row) => row.kode === selectedKabupaten && row.provinsi === selectedProvince)
  const hotspotDataAt = meta?.data_hotspot_latest_at ? new Date(meta.data_hotspot_latest_at) : null
  const hotspotDataStale = hotspotDataAt ? now - hotspotDataAt.getTime() > meta.stale_after_hours * 60 * 60 * 1000 : true
  const selectedGeometry = useMemo(
    () => kabupatenGeometries.find((feature) => feature.properties.kode === selectedKabupaten && feature.properties.provinsi === selectedProvince),
    [kabupatenGeometries, selectedKabupaten, selectedProvince],
  )
  const localHotspots = useMemo(() => {
    if (!selectedGeometry) return []
    return hotspots.filter((feature) => {
      const [lon, lat] = feature.geometry.coordinates
      return pointInGeometry(selectedGeometry.geometry, lon, lat)
    })
  }, [hotspots, selectedGeometry])
  const recentHotspots = useMemo(() => {
    return localHotspots.filter((feature) => {
      const detectedAt = new Date(feature.properties.time_local).getTime()
      return Number.isFinite(detectedAt) && now - detectedAt >= 0 && now - detectedAt <= 24 * 60 * 60 * 1000
    }).length
  }, [localHotspots, now])
  const localRisk = useMemo(() => {
    if (!selectedRow) return null
    const targetProvince = normalizeName(selectedRow.provinsi)
    const provinceFeatures = riskFeatures.filter((feature) => normalizeName(feature.properties.province) === targetProvince)
    const bestCell = provinceFeatures.length
      ? provinceFeatures.reduce((best, feature) =>
          (feature.properties.level ?? 0) > (best.properties.level ?? 0) ||
          ((feature.properties.level ?? 0) === (best.properties.level ?? 0) && feature.properties.score > best.properties.score)
            ? feature
            : best,
        )
      : null
    if (selectedRow.has_data && selectedRow.level) {
      return {
        level: selectedRow.level,
        score: selectedRow.score ?? bestCell?.properties.score ?? null,
        province: formatProvinceName(selectedRow.provinsi),
        drivers: bestCell?.properties.drivers ?? [],
        scopeLabel: 'tingkat kabupaten/kota',
      }
    }
    if (!bestCell) return null
    return {
      level: bestCell.properties.level ?? 1,
      score: bestCell.properties.score,
      province: bestCell.properties.province,
      drivers: bestCell.properties.drivers,
      scopeLabel: 'tingkat provinsi',
    }
  }, [riskFeatures, selectedRow])

  return (
    <main className="dashboard alert-page">
      <header className="topbar">
        <a className="wordmark" href="/peta" aria-label="HOTSPOT.ID, kembali ke peta"><span className="wordmark-mark" aria-hidden="true" /><span>HOTSPOT.ID</span></a>
        <nav className="main-nav" aria-label="Navigasi utama">
          <a className="nav-tab" href="/">Beranda</a><a className="nav-tab" href="/peta">Peta</a><a className="nav-tab" href="/wilayah">Wilayah</a><a className="nav-tab nav-active" href="/peringatan" aria-current="page">Peringatan</a><a className="nav-tab" href="/riwayat">Riwayat</a>
        </nav>
        {meta?.is_historical && <span className="sample-label method-sample">DATA HISTORIS · {meta.data_as_of}</span>}
      </header>

      <section className="alert-content" aria-labelledby="alert-title">
        <div className="alert-intro">
          <span className="eyebrow">PEMANTAUAN WILAYAH</span>
          <h1 id="alert-title">Kondisi di sekitar wilayahmu</h1>
          <p>Pilih provinsi dan kabupaten/kota untuk melihat risiko besok dan deteksi hotspot terbaru di dalam batas wilayah tersebut.</p>
        </div>

        <section className="alert-status" aria-label="Status pemantauan">
          <div><span className="eyebrow">STATUS DATA</span><strong>{isMock ? 'DATA CONTOH KABUPATEN' : 'DATA OPERASIONAL'}</strong><span>Prediksi diperbarui {formatUpdated(meta?.generated_at)}</span></div>
          <div><span className="eyebrow">DATA HOTSPOT</span><strong>{hotspotDataStale ? 'Pembaruan tidak terkini' : 'Pembaruan terkini'}</strong><span>Data sumber {formatUpdated(meta?.data_hotspot_latest_at)}</span></div>
        </section>

        <section className="alert-controls" aria-label="Filter pantauan">
          <div className="alert-horizon-note"><span className="eyebrow">PERIODE PERINGATAN</span><strong>Besok</strong></div>
          <label><span className="eyebrow">PROVINSI</span><select value={selectedProvince} onChange={(event) => { setSelectedProvince(event.target.value); setSelectedKabupaten('') }}><option value="">Pilih provinsi</option>{provinceOptions.map((province) => <option key={province} value={province}>{formatProvinceName(province)}</option>)}</select></label>
          <label><span className="eyebrow">KABUPATEN/KOTA</span><select value={selectedKabupaten} disabled={!selectedProvince} onChange={(event) => setSelectedKabupaten(event.target.value)}><option value="">{selectedProvince ? 'Pilih kabupaten/kota' : 'Pilih provinsi dulu'}</option>{kabupatenOptions.map((row) => <option key={row.kode} value={row.kode}>{formatProvinceName(row.kabupaten)}</option>)}</select></label>
        </section>

        <section className="alert-local-section" aria-labelledby="alert-local-title">
          <div className="alert-section-heading"><div><span className="eyebrow">KONDISI WILAYAH</span><h2 id="alert-local-title">{selectedRow ? `${formatProvinceName(selectedRow.kabupaten)}, ${formatProvinceName(selectedRow.provinsi)}` : 'Pilih lokasi pantauan'}</h2></div><span className="alert-count">{selectedRow ? 'Prediksi besok' : 'Belum dipilih'}</span></div>
          {state === 'loading' && <p className="alert-empty">Memuat data wilayah dan deteksi hotspot.</p>}
          {state === 'error' && <p className="alert-empty">Data gagal dimuat. Periksa koneksi lalu muat ulang halaman.</p>}
          {state === 'ready' && !selectedRow && <p className="alert-empty">Pilih kabupaten/kota di atas untuk melihat risiko besok dan hotspot yang terdeteksi di wilayah itu.</p>}
          {state === 'ready' && selectedRow && <>
            <div className="alert-local-overview">
              <div className="alert-local-risk">
                <span className="eyebrow">RISIKO MUNCULNYA HOTSPOT BESOK</span>
                {localRisk ? <><strong className="alert-local-level" style={{ color: levelColor(localRisk.level) }}>{levelLabel(localRisk.level)}</strong><span>{localRisk.score !== null ? `Skor ${Math.round(localRisk.score * 100)}% · ` : ''}{localRisk.scopeLabel}</span></> : <><strong className="alert-local-level">Belum tersedia</strong><span>Belum ada prediksi untuk wilayah ini.</span></>}
              </div>
              <div className="alert-local-observed">
                <span className="eyebrow">HOTSPOT TERDETEKSI</span>
                <strong className="alert-local-count">{localHotspots.length}</strong>
                <span>{recentHotspots} dalam 24 jam terakhir · {localHotspots.length} dalam 72 jam</span>
              </div>
            </div>
            <div className="alert-local-meta"><span>Data hotspot diperbarui {hotspotDataAt?.toLocaleString('id-ID', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Asia/Jakarta' }) ?? 'belum tersedia'} WIB</span><a className="alert-link" href={`/peta?provinsi=${encodeURIComponent(selectedRow.provinsi)}&kabupaten=${encodeURIComponent(selectedRow.kabupaten)}`}>Lihat di peta</a></div>
            {isMock && <p className="alert-mock-note">Data risiko kabupaten/kota belum tersedia. Model menghasilkan grid historis, bukan prediksi khusus kabupaten.</p>}
            {localRisk?.drivers.length ? <div className="alert-reason"><span className="eyebrow">FAKTOR RISIKO PROVINSI</span><p>{localRisk.drivers.join(' ')}</p><span>Faktor ini merangkum provinsi, bukan kabupaten/kota.</span></div> : null}
            <p className="alert-local-note">{isMock ? 'Deteksi hotspot tersimpan di API; angka risiko kabupaten belum tersedia. ' : 'Jumlah dihitung dari titik FIRMS dalam batas kabupaten/kota terpilih. '}{localHotspots.length === 0 ? 'Tidak ada titik pada data yang dimuat.' : ''}</p>
          </>}
        </section>

        <section className="alert-subscription" aria-labelledby="subscription-title">
          <div><span className="eyebrow">PENGATURAN NOTIFIKASI</span><h2 id="subscription-title">Pantau perubahan, bukan setiap polling</h2><p>{selectedRow ? `Wilayah dipilih: ${formatProvinceName(selectedRow.kabupaten)}, ${formatProvinceName(selectedRow.provinsi)}.` : 'Pilih kabupaten/kota di atas untuk menyiapkan wilayah pantauan.'} Notifikasi Telegram belum aktif.</p></div>
          <button type="button" className="alert-disabled-button" disabled>Telegram belum tersedia</button>
        </section>
        <p className="alert-disclaimer">Hotspot adalah deteksi satelit, bukan konfirmasi kebakaran. Data contoh tidak mewakili peringatan nyata.</p>
      </section>
    </main>
  )
}
