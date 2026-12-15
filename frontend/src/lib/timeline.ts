import type { CutInterval } from '@/api'

export type TimeBase = 'source' | 'preview'
export type Range = { start: number; end: number }

/** Sorted, non-overlapping cuts. */
export function mergeCuts(cuts: CutInterval[]): CutInterval[] {
  const merged: CutInterval[] = []
  for (const cut of [...cuts].sort((a, b) => a.start - b.start)) {
    const last = merged[merged.length - 1]
    if (last && cut.start <= last.end) last.end = Math.max(last.end, cut.end)
    else merged.push({ ...cut })
  }
  return merged
}

/** Preview Time of a Source Time; a time inside a cut collapses onto its join. */
export function toPreview(cuts: CutInterval[], source: number): number {
  let removed = 0
  for (const { start, end } of cuts) {
    if (start >= source) break
    removed += Math.min(end, source) - start
  }
  return source - removed
}

/** Source Time of a Preview Time. A join maps to the start of its cut. */
export function toSource(cuts: CutInterval[], preview: number): number {
  let source = preview
  for (const { start, end } of cuts) {
    if (start < source) source += end - start
    else break
  }
  return source
}

export const toBase = (cuts: CutInterval[], base: TimeBase, source: number) =>
  base === 'source' ? source : toPreview(cuts, source)

export const fromBase = (cuts: CutInterval[], base: TimeBase, value: number) =>
  base === 'source' ? value : toSource(cuts, value)

export const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value))

/** Validation of one boundary pair in Source Time. Returns a message key or null. */
export function rangeProblem(range: Range, duration: number): 'INVALID_NUMBER' | 'ORDER' | 'BOUNDS' | null {
  if (!Number.isFinite(range.start) || !Number.isFinite(range.end)) return 'INVALID_NUMBER'
  if (range.start < 0 || range.end > duration) return 'BOUNDS'
  if (range.start >= range.end) return 'ORDER'
  return null
}

/** Merge ranges that touch or overlap. */
export function mergeRanges(ranges: Range[]): Range[] {
  return mergeCuts(ranges)
}
