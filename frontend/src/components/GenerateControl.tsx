import { useRef, useState } from 'react'
import { isRunning, TARGET_LANGUAGES, type Project, type SourceLanguage, type TargetLanguage } from '@/api'
import { Button } from '@/components/ui/button'
import { useStore } from '@/store'

const LANGUAGES: [SourceLanguage, string][] = [
  ['auto', 'Auto detect'],
  ['zh', 'Chinese'],
  ['en', 'English'],
  ['ja', 'Japanese'],
  ['ko', 'Korean'],
]

export function GenerateControl({ project }: { project: Project }) {
  const generate = useStore((s) => s.generate)
  const dialog = useRef<HTMLDialogElement>(null)
  const [language, setLanguage] = useState<SourceLanguage>('auto')
  const [target, setTarget] = useState<TargetLanguage | ''>('')
  const running = isRunning(project)
  const reason = !project.video.hasAudio ? 'This video has no audio track' : null

  return (
    <div className="flex items-center gap-3">
      {reason && <span className="text-muted-foreground text-sm">{reason}</span>}
      <Button disabled={running || reason !== null} onClick={() => dialog.current?.showModal()}>
        Generate
      </Button>
      <dialog ref={dialog} className="bg-popover text-popover-foreground m-auto w-80 rounded-lg border p-5">
        <form
          method="dialog"
          className="flex flex-col gap-4"
          onSubmit={() => void generate(language, target || null)}
        >
          <h2 className="font-medium">Generate Cues</h2>
          {(project.cues?.length ?? 0) > 0 && (
            <p role="alert" className="text-destructive text-sm">
              This replaces all {project.cues!.length} existing Cues, including your edits.
            </p>
          )}
          <label className="flex flex-col gap-1 text-sm">
            Source language
            <select
              value={language}
              onChange={(event) => setLanguage(event.target.value as SourceLanguage)}
              className="bg-background rounded-md border px-2 py-1.5"
            >
              {LANGUAGES.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="flex flex-col gap-1 text-sm">
            Translate into
            <select
              value={target}
              onChange={(event) => setTarget(event.target.value as TargetLanguage | '')}
              className="bg-background rounded-md border px-2 py-1.5"
            >
              <option value="">No translation</option>
              {TARGET_LANGUAGES.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={() => dialog.current?.close()}>
              Cancel
            </Button>
            <Button type="submit">{project.cues?.length ? 'Replace Cues' : 'Generate'}</Button>
          </div>
        </form>
      </dialog>
    </div>
  )
}
