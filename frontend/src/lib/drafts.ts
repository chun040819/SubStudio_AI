import { useEffect, useState } from 'react'
import { api, type DraftState } from '@/api'

export function useDrafts(projectId: string) {
  const [state, setState] = useState<DraftState | null>(null)
  const [busy, setBusy] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let mounted = true
    api.readDrafts(projectId).then(
      (next) => { if (mounted) setState(next) },
      (reason: Error) => { if (mounted) setError(reason.message) },
    ).finally(() => { if (mounted) setBusy(false) })
    return () => { mounted = false }
  }, [projectId])

  const run = async (action: () => Promise<DraftState | void>) => {
    if (busy) return false
    setBusy(true)
    setError(null)
    try {
      const next = await action()
      if (next) setState(next)
      return true
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason))
      return false
    } finally {
      setBusy(false)
    }
  }
  const active = state?.drafts.find((draft) => draft.id === state.activeDraftId)
  return { state, active, busy, error, run }
}
