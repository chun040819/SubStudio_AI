import { useSyncExternalStore } from 'react'
import { useStore } from '@/store'

export const SECTIONS = ['cues', 'tools', 'style', 'edit', 'export'] as const
export type Section = (typeof SECTIONS)[number]
type Route = { projectId?: string; section: Section }

const HOME = '#/'
export const projectHash = (id: string, section: Section = 'cues') => `#/p/${encodeURIComponent(id)}/${section}`

function parse(hash: string): Route {
  const [, id, name] = /^#\/p\/([^/]+)(?:\/(\w+))?/.exec(hash) ?? []
  const section = SECTIONS.find((item) => item === name) ?? 'cues'
  try {
    return { projectId: id && decodeURIComponent(id), section }
  } catch {
    return { section }
  }
}

const subscribe = (notify: () => void) => {
  window.addEventListener('hashchange', notify)
  return () => window.removeEventListener('hashchange', notify)
}
const readHash = () => window.location.hash

export function useRoute(): Route {
  return parse(useSyncExternalStore(subscribe, readHash))
}

/** `replaceState` is silent, so tell the listeners. */
function replaceHash(hash: string) {
  window.history.replaceState(null, '', hash)
  window.dispatchEvent(new HashChangeEvent('hashchange'))
}

let following = false

/** Open or close Projects until the store matches the address. */
async function follow() {
  if (following) return
  following = true
  try {
    for (;;) {
      const wanted = parse(readHash()).projectId
      const { current, open, close } = useStore.getState()
      if (wanted === current?.id) return
      if (current) {
        await close()
        // Closing waits for the save and can be refused; stay on the Project then.
        const kept = useStore.getState().current
        if (kept) return replaceHash(projectHash(kept.id))
      } else if (wanted) {
        await open({ id: wanted })
        // A failed open leaves its reason on the home screen.
        if (!useStore.getState().current && parse(readHash()).projectId === wanted) return replaceHash(HOME)
      }
    }
  } finally {
    following = false
  }
}

/** Keep the address and the open Project in step, both ways. Returns the cleanup. */
export function connectRoute() {
  const stopFollowing = subscribe(() => void follow())
  const stopWatching = useStore.subscribe((state, previous) => {
    if (following || state.current?.id === previous.current?.id) return
    window.location.hash = state.current ? projectHash(state.current.id) : HOME
  })
  void follow()
  return () => {
    stopFollowing()
    stopWatching()
  }
}
