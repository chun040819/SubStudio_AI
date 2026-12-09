import type { DisplayMode, Project } from '@/api'
import { untranslatedNote } from '@/lib/display'
import { useStore } from '@/store'

const MODES: [DisplayMode, string][] = [
  ['original', 'Original'],
  ['translation', 'Translation'],
  ['bilingual', 'Bilingual'],
]

/** Which text the preview and subtitle files show; switching never changes the text. */
export function DisplayModeToggle({ project, locked }: { project: Project; locked: boolean }) {
  const edit = useStore((s) => s.edit)
  const current = project.displayMode ?? 'original'
  return (
    <fieldset disabled={locked} className="flex flex-col gap-2 text-sm">
      <legend className="text-muted-foreground mb-2">Display Mode</legend>
      <div role="radiogroup" className="flex rounded-md border p-0.5">
        {MODES.map(([mode, label]) => (
          <button
            key={mode}
            type="button"
            role="radio"
            aria-checked={current === mode}
            onClick={() => edit({ displayMode: mode })}
            className={`flex-1 rounded px-2 py-1 ${current === mode ? 'bg-primary text-primary-foreground' : 'hover:bg-accent'}`}
          >
            {label}
          </button>
        ))}
      </div>
      {current !== 'original' && !project.targetLang ? (
        <p className="text-muted-foreground text-xs">No Translation yet; use Translate first.</p>
      ) : (
        <UntranslatedNote project={project} />
      )}
    </fieldset>
  )
}

export function UntranslatedNote({ project }: { project: Project }) {
  const note = untranslatedNote(project.cues ?? [], project.displayMode ?? 'original')
  return note && <p className="text-xs text-amber-600">{note}</p>
}
