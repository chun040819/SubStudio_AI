import type { Cue, DisplayMode, RowOrder } from '@/api'

export type Row = { kind: 'original' | 'translation'; text: string }

/** Rows a Cue shows in a Display Mode, matching the backend's subtitle files. */
export function rows(cue: Cue, mode: DisplayMode, order: RowOrder = 'originalFirst'): Row[] {
  const original: Row = { kind: 'original', text: cue.text }
  const translation: Row | null = cue.translation ? { kind: 'translation', text: cue.translation } : null
  if (mode === 'original') return [original]
  if (mode === 'translation') return translation ? [translation] : []
  const pair = order === 'translationFirst' ? [translation, original] : [original, translation]
  return pair.filter((row): row is Row => row !== null && row.text !== '')
}
