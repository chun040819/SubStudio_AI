import { useRef, useState } from 'react'
import { CheckField, TextField } from '@/components/fields'
import { api, type FillerReport, type Project } from '@/api'
import { Search } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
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
    <section aria-label={t('Review filler cuts')} className="flex flex-col gap-3">
      <div className="flex flex-col gap-0.5">
        <h3 className="text-sm font-semibold">{t('Review filler cuts')}</h3>
        <p className="text-muted-foreground text-xs">{t('Find hesitation words such as "um" and cut them in a draft.')}</p>
      </div>
      <div className="flex flex-col gap-1.5">
        <Label htmlFor="filler-terms" className="text-xs">{t('Custom filler terms (comma-separated)')}</Label>
        <div className="flex gap-2">
          <TextField
            id="filler-terms"
            className="min-w-0 flex-1"
            value={custom}
            disabled={disabled}
            onValueChange={(value) => {
              setCustom(value)
              setReport(null)
              setSelectedIds([])
              setStaged(false)
              setError(null)
            }}
          />
          <Button variant="outline" disabled={disabled} onClick={() => void review(false)}>
            <Search />
            {t('Find fillers')}
          </Button>
        </div>
      </div>

      {error && <p role="alert" className="text-destructive text-xs">{error}</p>}
      {report?.candidates.length === 0 && <p role="status" className="text-muted-foreground text-xs">{t('No filler candidates')}</p>}
      {report && report.candidates.length > 0 && (
        <>
          <ul className="max-h-64 divide-y overflow-y-auto rounded-md border text-xs">
            {report.candidates.map((item) => {
              const chars = Array.from(item.cueText)
              return (
                <li key={item.id} className="defer-row px-2 py-2 [contain-intrinsic-size:auto_none_auto_3rem]">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <CheckField
                      hideLabel
                      label={item.term}
                      disabled={disabled || !item.range}
                      checked={selectedIds.includes(item.id)}
                      onChange={(checked) => {
                        setSelectedIds(checked ? [...selectedIds, item.id] : selectedIds.filter((id) => id !== item.id))
                        setReport({ ...report, impact: null })
                        setStaged(false)
                        setError(null)
                      }}
                    />
                    {item.range && <span className="text-muted-foreground tabular-nums">{formatTime(item.range.startUs / US)} – {formatTime(item.range.endUs / US)}</span>}
                    <span className="min-w-0 basis-full">{chars.slice(0, item.from).join('')}<mark className="bg-warning/25 text-foreground rounded-sm px-0.5">{item.term}</mark>{chars.slice(item.to).join('')}</span>
                    {item.repeated && <Badge variant="outline">{t('Repeated filler')}</Badge>}
                    {item.reason && <Badge variant="outline" className="text-muted-foreground">{t(reasons[item.reason])}</Badge>}
                  </div>
                </li>
              )
            })}
          </ul>
          <Button className="self-start" variant="outline" size="sm" disabled={disabled || !selectedIds.length} onClick={() => void review(true)}>
            {t('Preview selected filler cuts')}
          </Button>
        </>
      )}

      {impact && (
        <div className="flex flex-col gap-2 border-t pt-3 text-xs" aria-live="polite">
          <p className="font-medium tabular-nums">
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
          <Button className="self-start" size="sm" disabled={disabled || staged} onClick={() => void stage()}>
            {t('Stage as a new draft')}
          </Button>
          {staged && <p role="status" className="text-success">{t('Staged. Review and commit it in Draft Edit Plans.')}</p>}
        </div>
      )}
    </section>
  )
}
