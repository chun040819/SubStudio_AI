import { useEffect, useState } from 'react'
import { CheckField } from '@/components/fields'
import { api, type Reversal } from '@/api'
import { Button } from '@/components/ui/button'
import { type Message, useI18n } from '@/lib/i18n'

const TOOL: Record<Reversal['steps'][number]['tool'], Message> = {
  find_pauses: 'Find pauses', find_fillers: 'Find fillers', translate_cues: 'Translate', highlight_terms: 'Highlight terms',
}

/**
 * Reverse a committed task one step at a time. The preview comes from the server and shows what else
 * must go with a step and how many Cues change; approving writes one new revision with its own Undo.
 */
export function ReversalPanel({ projectId, conversationId, planId, version, busy, onApplied }: {
  projectId: string
  conversationId: string
  planId: string
  version: string
  busy: boolean
  onApplied: () => Promise<void>
}) {
  const { t } = useI18n()
  const [listing, setListing] = useState<Reversal>()
  const [chosen, setChosen] = useState<string[]>([])
  const [preview, setPreview] = useState<Reversal>()
  const [working, setWorking] = useState(false)
  const [error, setError] = useState<string>()

  useEffect(() => {
    let stopped = false
    setChosen([])
    setPreview(undefined)
    api.previewReversal(projectId, conversationId, planId)
      .then((found) => { if (!stopped) setListing(found) })
      .catch((reason: Error) => { if (!stopped) setError(reason.message) })
    return () => { stopped = true }
  }, [projectId, conversationId, planId, version])

  const choose = async (next: string[]) => {
    setChosen(next)
    setPreview(undefined)
    setError(undefined)
    if (!next.length) return
    try {
      setPreview(await api.previewReversal(projectId, conversationId, planId, next))
    } catch (reason) {
      setError((reason as Error).message)
    }
  }
  const apply = async () => {
    if (!preview || !preview.digest) return
    setWorking(true)
    setError(undefined)
    try {
      await api.reversePlanSteps(projectId, conversationId, planId, chosen, preview)
      await onApplied()
    } catch (reason) {
      setError((reason as Error).message)
    } finally {
      setWorking(false)
    }
  }
  if (!listing) return error ? <p role="alert" className="text-destructive text-sm">{error}</p> : null
  const active = listing.steps.filter((step) => step.state === 'active')
  const done = !listing.blockers.includes('CHANGED_SINCE') && active.length > 0
  const sure = !!preview?.digest && preview.blockers.length === 0
  return (
    <section aria-label={t('Reverse changes')} className="bg-muted/40 space-y-2 rounded-lg border p-3 text-sm">
      <p className="font-medium">{t('Reverse changes')}</p>
      {listing.blockers.includes('CHANGED_SINCE') && (
        <p role="status" className="text-warning">{t('The Project was edited after this task. Reversal is unavailable.')}</p>
      )}
      <ul className="space-y-1">
        {listing.steps.map((step) => (
          <li key={step.id}>
            <div className="flex items-center gap-2">
              <CheckField
                label={t(TOOL[step.tool])}
                checked={chosen.includes(step.id)}
                disabled={busy || working || !done || step.state === 'reversed'}
                onChange={(checked) => void choose(
                  checked ? [...chosen, step.id] : chosen.filter((item) => item !== step.id),
                )}
              />
              <span className="text-muted-foreground">· {step.state === 'reversed' ? t('Reversed') : t('Still applied')}</span>
            </div>
          </li>
        ))}
      </ul>
      {chosen.length === 0 && done && <p className="text-muted-foreground">{t('Choose steps to reverse')}</p>}
      {preview && preview.requires.length > 0 && (
        <p role="alert" className="text-warning">{t('Needs {steps} reversed too', { steps: preview.requires.join(', ') })}</p>
      )}
      {sure && <p>{t('Reversing changes {count} Cues', { count: preview.changes.length })}</p>}
      {error && <p role="alert" className="text-destructive">{error}</p>}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={busy || working || !sure} onClick={() => void apply()}>
          {t('Reverse selected steps')}
        </Button>
        <Button
          size="sm" variant="outline" disabled={busy || working || !done}
          onClick={() => void choose(active.map((step) => step.id))}
        >
          {t('Undo whole task')}
        </Button>
      </div>
      <p className="text-muted-foreground text-xs">{t('Redo with Undo on the Project history.')}</p>
    </section>
  )
}
