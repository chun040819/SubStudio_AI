import type { Message } from '@/lib/i18n'

export const timelineWarnings: Record<string, Message> = {
  CUE_BOUNDARY: 'A cut boundary divides a Cue',
  TRANSLATION_BOUNDARY: 'A cut boundary divides a Translation',
  WORD_BOUNDARY: 'A cut boundary divides a timed word',
  SPEECH_BOUNDARY: 'A cut boundary divides speech',
  SPEECH_JOIN: 'The join sits between two stretches of speech',
  SPEECH_EVIDENCE_UNAVAILABLE: 'Speech evidence is unavailable',
  CUE_REVIEW_REQUIRED: 'Some Cues need review after this cut',
}
