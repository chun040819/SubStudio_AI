import { useRef, useState } from 'react'
import { isRunning, TARGET_LANGUAGES, type Project, type TargetLanguage } from '@/api'
import { Button } from '@/components/ui/button'
import { useStore } from '@/store'

/** Top-bar Translate button: translates every Cue into one target language. */
export function TranslateControl({ project }: { project: Project }) {
  const translate = useStore((s) => s.translate)
  const dialog = useRef<HTMLDialogElement>(null)
  const [target, setTarget] = useState<TargetLanguage>(project.targetLang ?? 'en')
  const [overwrite, setOverwrite] = useState(false)
  const cues = project.cues ?? []
  const edited = cues.filter((cue) => cue.translationEdited && cue.translation).length

  const open = () => {
    setTarget(project.targetLang ?? 'en')
    setOverwrite(false)
    dialog.current?.showModal()
  }

  return (
    <>
      <Button variant="outline" disabled={isRunning(project) || cues.length === 0} onClick={open}>
        Translate
      </Button>
      <dialog ref={dialog} className="bg-popover text-popover-foreground m-auto w-80 rounded-lg border p-5">
        <form
          method="dialog"
          className="flex flex-col gap-4"
          onSubmit={() => void translate({ target, overwriteEdited: overwrite })}
        >
          <h2 className="font-medium">Translate Cues</h2>
          <label className="flex flex-col gap-1 text-sm">
            Translate into
            <select
              value={target}
              onChange={(event) => setTarget(event.target.value as TargetLanguage)}
              className="bg-background rounded-md border px-2 py-1.5"
            >
              {TARGET_LANGUAGES.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          {edited > 0 && (
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" checked={overwrite} onChange={(event) => setOverwrite(event.target.checked)} />
              <span>
                Also replace {edited} Translation{edited === 1 ? '' : 's'} you edited by hand
                {overwrite ? '' : ' (kept as they are)'}
              </span>
            </label>
          )}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={() => dialog.current?.close()}>
              Cancel
            </Button>
            <Button type="submit">Translate</Button>
          </div>
        </form>
      </dialog>
    </>
  )
}
