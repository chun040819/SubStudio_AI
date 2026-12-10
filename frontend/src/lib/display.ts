import type { Cue, DisplayMode, RowOrder } from '@/api'
import type { Message } from '@/lib/i18n'

export const displayModeNames = {
  original: 'Original',
  translation: 'Translation',
  bilingual: 'Bilingual',
} as const satisfies Record<DisplayMode, Message>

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

/** Cues with text but no Translation; left out of Translation files, original-only in Bilingual. */
export const untranslatedCount = (cues: Cue[]) => cues.filter((cue) => cue.text.trim() && !cue.translation).length
