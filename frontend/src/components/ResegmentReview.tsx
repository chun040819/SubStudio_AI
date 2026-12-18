import { useState } from 'react'
import { CheckField, TextField } from '@/components/fields'
import { api, type Project, type ReadingLimits, type Segmentation } from '@/api'
import { Diagnostic } from '@/components/Diagnostic'
import { GlassButton } from '@/components/liquid-glass/glass-button'
import { GlassDialog, GlassDialogClose, GlassDialogContent, GlassDialogFooter, GlassDialogTitle, GlassDialogTrigger } from '@/components/liquid-glass/glass-dialog'
import { useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

const FIELDS = [
  ['cjkPerLine', 'Chinese characters per line'],
  ['latinPerLine', 'English characters per line'],
  ['lines', 'Lines per language'],
  ['minSeconds', 'Shortest (seconds)'],
  ['maxSeconds', 'Longest (seconds)'],
  ['cjkPerSecond', 'Chinese characters per second'],
  ['latinPerSecond', 'English characters per second'],
] as const

const KINDS = { split: 'Split', merge: 'Merge', retime: 'Hold longer' } as const
const WARNINGS = {
  lineTooLong: 'Too many lines', translationTooLong: 'Translation has too many lines', tooShort: 'Too short', tooLong: 'Too long', tooFast: 'Too fast to read',
} as const

export function ResegmentReview({ project, locked }: { project: Project; locked: boolean }) {
  const { t } = useI18n()
  const apply = useStore((s) => s.applySegmentation)
  const error = useStore((s) => s.error)
  const [open, setOpen] = useState(false)
  const [proposal, setProposal] = useState<Segmentation | null>(null)
  const [limits, setLimits] = useState<ReadingLimits | null>(null)
  const [edited, setEdited] = useState(false)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState<string | null>(null)

  // A proposal belongs to one revision; after any edit it has to be asked for again.
  const current = proposal?.revisionId === project.revisionId ? proposal : null
  const chosen = current ? current.changes.filter((c) => selected.has(c.changeId)).map((c) => c.changeId) : []

  async function preview(override?: ReadingLimits) {
    setLoading(true)
    try {
      await useStore.getState().flush()
      const found = await api.previewSegmentation(project.id, override)
      setProposal(found)
      setLimits(found.limits)
      setSelected(new Set(found.changes.map((c) => c.changeId)))
      setLoadError(null)
    } catch (failure) {
      setLoadError(failure instanceof Error ? failure.message : String(failure))
    } finally {
      setLoading(false)
    }
  }

  async function commit() {
    if (!current) return
    const done = await apply({
      digest: current.digest, changeIds: chosen, limits: edited ? current.limits : undefined,
    }, current.revisionId)
    if (done) {
      setProposal(null)
      setEdited(false)
      setOpen(false)
    }
  }

  return (
    <GlassDialog
      open={open}
      onOpenChange={(next) => {
        setOpen(next)
        if (next) {
          setEdited(false)
          void preview()
        }
      }}
    >
      <GlassDialogTrigger asChild disabled={locked || !project.cues?.length}>
        <GlassButton size="sm" material="tinted" disabled={locked || !project.cues?.length}>{t('Resegment')}</GlassButton>
      </GlassDialogTrigger>
      <GlassDialogContent className="w-[min(46rem,calc(100%-2rem))]! max-h-[85dvh] overflow-auto">
        <GlassDialogTitle>{t('Suggested Cue boundaries')}</GlassDialogTitle>
        <p className="text-muted-foreground text-xs">
          {t('The words stay exactly as they are. Nothing changes until you apply, and one Undo reverts it.')}
        </p>
        {limits && (
          <form
            className="flex flex-wrap items-end gap-2 text-xs"
            onSubmit={(event) => {
              event.preventDefault()
              setEdited(true)
              void preview(limits)
            }}
          >
            {FIELDS.map(([key, label]) => (
              <label key={key} className="grid gap-1">{t(label)}
                <TextField
                  type="number"
                  step="any"
                  className="w-28"
                  value={Number.isNaN(limits[key]) ? '' : String(limits[key])}
                  onValueChange={(value) => {
                    setLimits({ ...limits, [key]: value === '' ? Number.NaN : Number(value) })
                    setProposal(null)
                  }}
                />
              </label>
            ))}
            <GlassButton type="submit" size="sm" disabled={loading}>{t('Preview again')}</GlassButton>
          </form>
        )}
        {(error || loadError) && <Diagnostic detail={(error ?? loadError)!} />}
        {loading && <p role="status" className="text-muted-foreground text-sm">{t('Loading…')}</p>}
        {current && current.changes.length === 0 && (
          <p role="status" className="text-muted-foreground text-sm">{t('No boundary changes are needed.')}</p>
        )}
        {current && current.warnings.length > 0 && (
          <p className="text-muted-foreground text-xs">
            {t('{count} Cues stay outside the limits.', { count: current.warnings.length })}
          </p>
        )}
        <ul className="divide-y">
          {current?.changes.map((change) => (
            <li key={change.changeId} className="space-y-1 py-3 text-sm">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <CheckField
                  label={t(KINDS[change.kind])}
                  checked={selected.has(change.changeId)}
                  disabled={locked}
                  onChange={(checked) => setSelected((previous) => {
                    const next = new Set(previous)
                    if (checked) next.add(change.changeId)
                    else next.delete(change.changeId)
                    return next
                  })}
                />
                {change.translationStale && <span className="text-destructive">{t('Translation will be marked stale')}</span>}
              </div>
              {(['before', 'after'] as const).map((side) => (
                <ol key={side} className={side === 'before' ? 'text-muted-foreground' : ''}>
                  {change[side].map((cue) => (
                    <li key={cue.id} className="flex gap-2">
                      <span className="w-24 shrink-0 text-xs tabular-nums">
                        {cue.start.toFixed(1)}–{cue.end.toFixed(1)} s
                      </span>
                      <span className="min-w-0 whitespace-pre-wrap">{cue.text}</span>
                      {'timing' in cue && (
                        <span className="text-muted-foreground ml-auto shrink-0 text-xs">
                          {cue.timing === 'estimated' && t('Estimated timing')}
                          {cue.timing === 'aligned' && t('Word-aligned')}
                          {cue.warnings.map((warning) => <span key={warning} className="text-destructive ml-2">{t(WARNINGS[warning])}</span>)}
                        </span>
                      )}
                    </li>
                  ))}
                </ol>
              ))}
            </li>
          ))}
        </ul>
        <GlassDialogFooter>
          <GlassDialogClose>{t('Close')}</GlassDialogClose>
          <GlassButton material="tinted" className="bg-neutral-900 text-white dark:bg-white dark:text-neutral-900" size="sm" disabled={locked || !current || (chosen.length === 0 && !edited)} onClick={() => void commit()}>
            {chosen.length === 0 && edited ? t('Save limits') : t('Apply selected ({count})', { count: chosen.length })}
          </GlassButton>
        </GlassDialogFooter>
      </GlassDialogContent>
    </GlassDialog>
  )
}
