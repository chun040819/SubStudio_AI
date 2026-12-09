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

/** Cues with text but no Translation; left out of Translation files, original-only in Bilingual. */
export const untranslatedCount = (cues: Cue[]) => cues.filter((cue) => cue.text.trim() && !cue.translation).length

/** Warning for Cues a Display Mode cannot show in full, or null when every Cue is covered. */
export function untranslatedNote(cues: Cue[], mode: DisplayMode): string | null {
  const count = untranslatedCount(cues)
  if (mode === 'original' || count === 0) return null
  const cuesLabel = `${count} Cue${count === 1 ? ' has' : 's have'} no Translation`
  return mode === 'translation' ? `${cuesLabel} and will be left out.` : `${cuesLabel} and will show the original only.`
}
