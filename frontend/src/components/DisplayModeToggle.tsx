import type { DisplayMode, Project } from '@/api'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { displayModeNames, untranslatedCount } from '@/lib/display'
import { useI18n } from '@/lib/i18n'
import { useStore } from '@/store'

const modes = Object.keys(displayModeNames) as DisplayMode[]

/** Which text the preview and subtitle files show; switching never changes the text. */
export function DisplayModeToggle({ project, locked }: { project: Project; locked: boolean }) {
  const { t } = useI18n()
  const edit = useStore((s) => s.edit)
  const current = project.displayMode ?? 'original'
  return (
    <section aria-label={t('Display Mode')} className="flex flex-col gap-3">
      <div className="flex flex-col gap-0.5">
        <h3 className="text-sm font-semibold">{t('Display Mode')}</h3>
        <p className="text-muted-foreground text-xs">{t('Which text the preview and subtitle files show.')}</p>
      </div>
      <ToggleGroup
        type="single"
        variant="outline"
        size="sm"
        spacing={0}
        aria-label={t('Display Mode')}
        disabled={locked}
        value={current}
        className="w-full"
        onValueChange={(mode) => {
          if (!locked && mode && mode !== current) edit({ displayMode: mode as DisplayMode })
        }}
      >
        {modes.map((value) => (
          <ToggleGroupItem key={value} value={value} className="flex-1">{t(displayModeNames[value])}</ToggleGroupItem>
        ))}
      </ToggleGroup>
      {current !== 'original' && !project.targetLang ? (
        <p className="text-muted-foreground text-xs">{t('No Translation yet; use Translate first.')}</p>
      ) : (
        <UntranslatedNote project={project} />
      )}
    </section>
  )
}

/** Warning for Cues a Display Mode cannot show in full, or null when every Cue is covered. */
export function UntranslatedNote({ project }: { project: Project }) {
  const { t } = useI18n()
  const count = untranslatedCount(project.cues ?? [])
  const mode = project.displayMode ?? 'original'
  if (mode === 'original' || !count) return null
  const message = mode === 'translation'
    ? count === 1
      ? '{count} Cue has no Translation and will be left out.'
      : '{count} Cues have no Translation and will be left out.'
    : count === 1
      ? '{count} Cue has no Translation and will show the original only.'
      : '{count} Cues have no Translation and will show the original only.'
  return <p className="text-warning text-xs">{t(message, { count })}</p>
}
