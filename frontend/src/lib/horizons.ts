export const HORIZONS = [
  { key: 'd0', label: 'AKTUAL', offsetDays: 0 },
  { key: 'd1', label: 'BESOK', offsetDays: 1, modelKey: 'h1' },
  { key: 'd2', label: 'LUSA', offsetDays: 2, modelKey: 'h2' },
  { key: 'w1', label: 'MINGGU 1', offsetDays: 7, modelKey: 'w1' },
  { key: 'w2', label: 'MINGGU 2', offsetDays: 14, modelKey: 'w2' },
  { key: 'w3', label: 'MINGGU 3', offsetDays: 21, modelKey: 'w3' },
  { key: 'w4', label: 'MINGGU 4', offsetDays: 28, modelKey: 'w4' },
] as const

export type HorizonKey = (typeof HORIZONS)[number]['key']

export function modelHorizonKey(horizon: HorizonKey): string {
  const item = HORIZONS.find((entry) => entry.key === horizon)
  return item && 'modelKey' in item ? item.modelKey : 'actual'
}
