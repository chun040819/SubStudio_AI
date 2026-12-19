import { useState } from 'react'
import { CheckField } from '@/components/fields'
import type { PlanAction, PlanCut, PlanStep, PlanView } from '@/api'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardAction, CardContent, CardDescription, CardFooter, CardHeader, CardTitle } from '@/components/ui/card'
import { formatDuration } from '@/lib/format'
import { type Message, useI18n } from '@/lib/i18n'

const US = 1_000_000
const STATUS: Record<PlanView['status'], Message> = {
  ready: 'Ready', paused: 'Paused', failed: 'Failed', discarded: 'Discarded', committed: 'Committed',
}
const TOOL: Record<PlanStep['tool'], Message> = {
  find_pauses: 'Find pauses', find_fillers: 'Find fillers', translate_cues: 'Translate', highlight_terms: 'Highlight terms',
}
const BADGE: Record<PlanView['status'], 'default' | 'secondary' | 'destructive' | 'outline'> = {
  ready: 'default', paused: 'secondary', failed: 'destructive', discarded: 'outline', committed: 'secondary',
}
const STATE: Record<PlanStep['state'], Message> = { done: 'Done', pending: 'Pending', failed: 'Failed' }

function Step({ step, index, open, busy, onAct }: {
  step: PlanStep
  index: number
  open: boolean
  busy: boolean
  onAct: (action: PlanAction) => void
}) {
  const { t } = useI18n()
  const result = step.result
  return (
    <li className="space-y-0.5" data-state={step.state}>
      <p>
        <span className="font-medium">{index + 1}. {t(TOOL[step.tool])}</span>
        <span className="text-muted-foreground"> · {t(STATE[step.state])}</span>
        {result && step.tool.startsWith('find_') && <span> · {t('{count} found', { count: result.count })}</span>}
        {result && step.tool === 'translate_cues' && (
          <span> · {t('Translated {count} Cues', { count: result.count })} ({result.target})</span>
        )}
        {result && step.tool === 'highlight_terms' && (
          <span> · {t('Marked {count} Cues', { count: result.count })} ({result.terms?.join(', ')})</span>
        )}
        {step.blockedBy && <span className="text-muted-foreground"> · {t('Waiting for {step}', { step: step.blockedBy })}</span>}
      </p>
      {step.error && <p role="alert" className="text-destructive">{step.error.message}</p>}
      {open && step.state !== 'done' && (
        <p className="flex gap-2">
          {step.state === 'failed' && (
            <Button size="xs" variant="outline" disabled={busy} onClick={() => onAct({ action: 'retry', stepId: step.id })}>
              {t('Retry')}
            </Button>
          )}
          <Button size="xs" variant="ghost" disabled={busy} onClick={() => onAct({ action: 'removeStep', stepId: step.id })}>
            {t('Remove step')}
          </Button>
        </p>
      )}
    </li>
  )
}

function cutLabel(cut: PlanCut, t: ReturnType<typeof useI18n>['t']) {
  if (cut.startUs == null || cut.endUs == null || cut.durationUs == null) {
    return t('Filler {term}: {reason}', { term: cut.term ?? '', reason: cut.reasons.join(', ') })
  }
  const time = `${formatDuration(cut.startUs / US)}–${formatDuration(cut.endUs / US)}`
  return t('Cut {time} ({length})', { time, length: `${(cut.durationUs / US).toFixed(1)} s` })
}

/** One compound edit: ordered steps, cut cards, durations, and the single approval that applies it all. */
export function PlanCard({ plan, available, busy, onAct, revisionId, draftId }: {
  plan: PlanView
  available: boolean
  busy: boolean
  revisionId: string
  draftId: string | null
  onAct: (action: PlanAction) => void
}) {
  const { t } = useI18n()
  const cards = plan.cuts?.cards ?? []
  const [chosen, setChosen] = useState(() => new Set(plan.cuts?.selectedIds ?? []))
  const changed = cards.some((card) => card.selectable && card.selected !== chosen.has(card.id))
  const open = plan.status === 'ready' || plan.status === 'failed' || plan.status === 'paused'
  const blocked = plan.blockers.filter((blocker) => blocker !== 'INCOMPLETE')
  return (
    <Card size="sm" role="region" aria-label={t('Plan: {status}', { status: t(STATUS[plan.status]) })} data-status={plan.status}>
      <CardHeader>
        <CardTitle>{t('Plan')}</CardTitle>
        <CardAction><Badge variant={BADGE[plan.status]}>{t(STATUS[plan.status])}</Badge></CardAction>
        <CardDescription className="break-words">{plan.request}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-2">
      <ol aria-label={t('Plan steps')} className="space-y-1.5">
        {plan.steps.map((step, index) => (
          <Step key={step.id} step={step} index={index} open={open && !busy} busy={busy} onAct={onAct} />
        ))}
      </ol>
      {plan.pause && (
        <div role="status" className="space-y-1">
          <p>{t('Paused: {reason}', { reason: plan.pause.message })}</p>
          <Button size="sm" variant="outline" disabled={busy} onClick={() => onAct({ action: 'resume' })}>{t('Resume')}</Button>
        </div>
      )}
      {plan.cuts && (
        <div className="space-y-1">
          <p className="font-medium">{t('Cuts')}</p>
          <p>{t('Duration {before} → {after}', {
            before: formatDuration(plan.cuts.beforeDurationUs / US), after: formatDuration(plan.cuts.afterDurationUs / US),
          })}</p>
          {cards.length === 0 && <p className="text-muted-foreground">{t('No cuts in this plan')}</p>}
          <ul className="space-y-1">
            {cards.map((cut) => (
              <li key={cut.id} className="rounded-lg border bg-background p-2">
                <div className="flex items-start gap-2">
                  <CheckField
                    hideLabel
                    label={cutLabel(cut, t)}
                    disabled={!cut.selectable || !open || busy}
                    checked={chosen.has(cut.id)}
                    onChange={(checked) => setChosen((all) => {
                      const next = new Set(all)
                      if (checked) next.add(cut.id)
                      else next.delete(cut.id)
                      return next
                    })}
                  />
                  <span className="break-words">
                    {cutLabel(cut, t)}
                    {cut.uncertain && <span className="text-muted-foreground"> · {t('Uncertain, review before cutting')}</span>}
                  </span>
                </div>
              </li>
            ))}
          </ul>
          {changed && (
            <Button size="sm" variant="outline" disabled={busy} onClick={() => onAct({ action: 'select', cutIds: [...chosen] })}>
              {t('Apply cuts')}
            </Button>
          )}
        </div>
      )}
      {plan.changes.length > 0 && <p>{t('{count} Cue changes', { count: plan.changes.length })}</p>}
      {plan.warnings.map((warning) => <p className="text-muted-foreground" key={warning}>{warning}</p>)}
      {plan.status === 'ready' && blocked.includes('NOTHING_TO_APPLY') && <p role="status">{t('Nothing to apply')}</p>}
      {plan.stale && open && <p role="alert" className="text-warning">{t('The Project changed after this plan was made. Revalidate it before applying.')}</p>}
      {plan.status === 'committed' && <p role="status" className="text-success">{t('Compound edit applied')}</p>}
      </CardContent>
      {open && (
        <CardFooter className="flex flex-wrap gap-2">
          {plan.stale ? (
            <Button size="sm" disabled={busy} onClick={() => onAct({ action: 'revalidate', revisionId })}>
              {t('Revalidate plan')}
            </Button>
          ) : plan.status === 'ready' && plan.digest && (
            <Button
              size="sm" disabled={busy || !available || changed || blocked.length > 0}
              onClick={() => onAct({ action: 'commit', digest: plan.digest ?? '', draftId })}
            >
              {t('Apply plan')}
            </Button>
          )}
          <Button size="sm" variant="ghost" className="ml-auto" disabled={busy} onClick={() => onAct({ action: 'discard' })}>{t('Discard plan')}</Button>
        </CardFooter>
      )}
    </Card>
  )
}
