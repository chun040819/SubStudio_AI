import { useRef, useState } from 'react'
import { api, type FillerReport, type Project } from '@/api'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import type { useDrafts } from '@/lib/drafts'
import { formatTime } from '@/lib/format'
import { useI18n, type Message } from '@/lib/i18n'
import { timelineWarnings } from '@/lib/timeline-warnings'

const US = 1_000_000
const reasons: Record<NonNullable<FillerReport['candidates'][number]['reason']>, Message> = {
  CONTEXT_REQUIRED: 'Meaning depends on context',
  ALIGNMENT_REQUIRED: 'Verified word alignment required',
  PARTIAL_WORD: 'The match covers only part of an aligned word',
  PROTECTED_TEXT: 'The match includes protected text',
  OVERLAPPING_CUE: 'Another Cue overlaps this cut',
}

export function FillerPanel({ project, drafts, locked }: {
  project: Project
  drafts: ReturnType<typeof useDrafts>
  locked: boolean
}) {
  const { t } = useI18n()
  const [custom, setCustom] = useState('')
  const [report, setReport] = useState<FillerReport | null>(null)
  const [selectedIds, setSelectedIds] = useState<string[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [staged, setStaged] = useState(false)
  const requestKey = useRef<string | null>(null)
  const terms = custom.split(/[,，\n]/).map((term) => term.trim()).filter(Boolean)
  const disabled = locked || busy || drafts.busy
  const selection = report && { terms, selectedIds, revisionId: report.revisionId }
  const impact = report?.impact

  const review = async (preview: boolean) => {
    setBusy(true)
    setError(null)
    setStaged(false)
    if (!preview) {
      setReport(null)
      setSelectedIds([])
    }
    try {
      setReport(await api.reviewFillers(project.id, preview && selection ? selection : { terms }))
      requestKey.current = null
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : String(failure))
    } finally {
      setBusy(false)
    }
  }

  const stage = async () => {
    if (!selection || !impact) return
    const key = requestKey.current ??= crypto.randomUUID()
    if (await drafts.run(() => api.stageFillers(project.id, selection, t('Review filler cuts'), key))) setStaged(true)
  }

  return (
    <section aria-label={t('Review filler cuts')} className="flex shrink-0 flex-col gap-2 rounded-lg border p-3 text-sm">
      <div className="flex flex-wrap items-end gap-x-4 gap-y-2">
        <h3 className="self-center font-medium">{t('Review filler cuts')}</h3>
        <label className="flex flex-wrap items-center gap-2">
          {t('Custom filler terms (comma-separated)')}
          <input
            className="w-full rounded-md border bg-background px-2 py-1"
            value={custom}
            disabled={disabled}
            onChange={(event) => {
              setCustom(event.target.value)
              setReport(null)
              setSelectedIds([])
              setStaged(false)
              setError(null)
            }}
          />
        </label>
        <GlassButton size="sm" disabled={disabled} onClick={() => void review(false)}>{t('Find fillers')}</GlassButton>
      </div>

      {error && <p role="alert" className="text-destructive">{error}</p>}
      {report?.candidates.length === 0 && <p role="status">{t('No filler candidates')}</p>}
      {report && report.candidates.length > 0 && (
        <>
          <ul className="max-h-56 divide-y overflow-y-auto">
            {report.candidates.map((item) => {
              const chars = Array.from(item.cueText)
              return (
                <li key={item.id} className="py-1.5">
                  <label className="flex flex-wrap items-center gap-x-3">
                    <input
                      type="checkbox"
                      aria-label={item.term}
                      disabled={disabled || !item.range}
                      checked={selectedIds.includes(item.id)}
                      onChange={(event) => {
                        setSelectedIds(event.target.checked ? [...selectedIds, item.id] : selectedIds.filter((id) => id !== item.id))
                        setReport({ ...report, impact: null })
                        setStaged(false)
                        setError(null)
                      }}
                    />
                    {item.range && <span className="tabular-nums">{formatTime(item.range.startUs / US)} – {formatTime(item.range.endUs / US)}</span>}
                    <span>{chars.slice(0, item.from).join('')}<mark>{item.term}</mark>{chars.slice(item.to).join('')}</span>
                    {item.repeated && <span className="text-muted-foreground">{t('Repeated filler')}</span>}
                    {item.reason && <span className="text-muted-foreground">{t(reasons[item.reason])}</span>}
                  </label>
                </li>
              )
            })}
          </ul>
          <GlassButton className="self-start" size="sm" disabled={disabled || !selectedIds.length} onClick={() => void review(true)}>
            {t('Preview selected filler cuts')}
          </GlassButton>
        </>
      )}

      {impact && (
        <div className="flex flex-col gap-2 border-t pt-2" aria-live="polite">
          <p className="tabular-nums">
            {t('Preview duration changes from {before} to {after} s', {
              before: (impact.beforeDurationUs / US).toFixed(3), after: (impact.afterDurationUs / US).toFixed(3),
            })}
          </p>
          <ul className="max-h-40 list-inside list-disc overflow-y-auto">
            {impact.cues.map((cue) => {
              const original = project.cues?.find((item) => item.id === cue.cueId)
              return (
                <li key={cue.cueId}>
                  {original && <span className="mr-2 tabular-nums text-muted-foreground">{formatTime(original.start)}</span>}
                  {cue.text ?? (original ? <del>{original.text}</del> : t('Removed Cue'))}
                  {cue.translationStale && <span className="ml-2 text-muted-foreground">{t('Translation needs review')}</span>}
                </li>
              )
            })}
            {impact.warnings.map((warning) => <li key={warning} className="text-muted-foreground">{t(timelineWarnings[warning])}</li>)}
          </ul>
          <GlassButton className="self-start" size="sm" material="tinted" disabled={disabled || staged} onClick={() => void stage()}>
            {t('Stage as a new draft')}
          </GlassButton>
          {staged && <p role="status">{t('Staged. Review and commit it in Draft Edit Plans.')}</p>}
        </div>
      )}
    </section>
  )
}
