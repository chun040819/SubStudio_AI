import type { DisplayMode, Project } from '@/api'
import { GlassTabs } from '@/components/liquid-glass/glass-tabs'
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
    <fieldset disabled={locked} className="flex flex-col gap-2 text-sm">
      <legend className="text-muted-foreground mb-2">{t('Display Mode')}</legend>
      <GlassTabs
        aria-label={t('Display Mode')}
        size="sm"
        className="[&_[role=radio]]:flex-1 [&_[role=radio]]:px-2"
        value={current}
        options={modes.map((value) => ({ value, label: t(displayModeNames[value]) }))}
        onValueChange={(mode) => {
          if (!locked && mode !== current) edit({ displayMode: mode })
        }}
      />
      {current !== 'original' && !project.targetLang ? (
        <p className="text-muted-foreground text-xs">{t('No Translation yet; use Translate first.')}</p>
      ) : (
        <UntranslatedNote project={project} />
      )}
    </fieldset>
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
  return <p className="text-xs text-amber-400">{t(message, { count })}</p>
}
