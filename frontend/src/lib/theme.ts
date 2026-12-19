import { create } from 'zustand'

/** `system` follows the OS setting; the other two override it for this browser. */
export type ThemePreference = 'system' | 'light' | 'dark'

const storageKey = 'substudio.theme'
const query = window.matchMedia('(prefers-color-scheme: dark)')

function saved(): ThemePreference {
  try {
    const value = localStorage.getItem(storageKey)
    if (value === 'light' || value === 'dark') return value
  } catch {
    // Storage can be disabled; the OS setting still applies.
  }
  return 'system'
}

function apply(preference: ThemePreference) {
  const dark = preference === 'dark' || (preference === 'system' && query.matches)
  const root = document.documentElement
  root.classList.toggle('dark', dark)
  root.style.colorScheme = dark ? 'dark' : 'light'
}

const useTheme = create<{ theme: ThemePreference }>(() => ({ theme: saved() }))
apply(useTheme.getState().theme)
query.addEventListener('change', () => apply(useTheme.getState().theme))

export function setTheme(theme: ThemePreference) {
  useTheme.setState({ theme })
  apply(theme)
  try {
    if (theme === 'system') localStorage.removeItem(storageKey)
    else localStorage.setItem(storageKey, theme)
  } catch {
    // The choice still applies to this session.
  }
}

export function useThemePreference(): ThemePreference {
  return useTheme((state) => state.theme)
}
