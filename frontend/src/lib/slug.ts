const PROVINCE_ALIASES: Record<string, string> = {
  bangkabelitung: 'kepulauanbangkabelitung',
  yogyakarta: 'diyogyakarta',
  jakartaraya: 'dkijakarta',
}

export function normalizeName(name: string): string {
  const cleaned = name.toLowerCase().replace(/[^a-z0-9]/g, '')
  return PROVINCE_ALIASES[cleaned] ?? cleaned
}

export function provinceSlug(name: string): string {
  return name
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-|-$/g, '')
}
