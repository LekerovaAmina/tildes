// Регионы — те же коды, что users.region на бэкенде (backend/learning/models.py, класс Region).
export const REGION_OPTIONS = [
  { code: 'astana', label: 'Астана' },
  { code: 'almaty', label: 'Алматы' },
  { code: 'shymkent', label: 'Шымкент' },
  { code: 'abai', label: 'Абайская область' },
  { code: 'akmola', label: 'Акмолинская область' },
  { code: 'aktobe', label: 'Актюбинская область' },
  { code: 'almaty_region', label: 'Алматинская область' },
  { code: 'atyrau', label: 'Атырауская область' },
  { code: 'east_kz', label: 'Восточно-Казахстанская область' },
  { code: 'zhambyl', label: 'Жамбылская область' },
  { code: 'zhetysu', label: 'Жетысуская область' },
  { code: 'west_kz', label: 'Западно-Казахстанская область' },
  { code: 'karaganda', label: 'Карагандинская область' },
  { code: 'kostanay', label: 'Костанайская область' },
  { code: 'kyzylorda', label: 'Кызылординская область' },
  { code: 'mangystau', label: 'Мангистауская область' },
  { code: 'pavlodar', label: 'Павлодарская область' },
  { code: 'north_kz', label: 'Северо-Казахстанская область' },
  { code: 'turkestan', label: 'Туркестанская область' },
  { code: 'ulytau', label: 'Улытауская область' },
  { code: 'other', label: 'Другая страна' },
]

export const regionLabel = (code) => REGION_OPTIONS.find((r) => r.code === code)?.label || ''
