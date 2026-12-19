import { type Message, useI18n } from '@/lib/i18n'
import type { ReactNode } from 'react'
import type { Decoration, PresetName, Project, StyleCatalog, SubtitleStyle } from '@/api'
import { CheckField, RangeSlider } from '@/components/fields'
import { Separator } from '@/components/ui/separator'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { useStore } from '@/store'

const PRESET_LABELS: Record<PresetName, Message> = { shortform: 'Short-form', lecture: 'Lecture', cinema: 'Cinema' }

function Choice<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string
  value: T
  options: [T, string][]
  onChange: (value: T) => void
}) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-muted-foreground text-xs">{label}</span>
      <ToggleGroup
        type="single"
        variant="outline"
        size="sm"
        spacing={0}
        aria-label={label}
        value={value}
        className="w-full"
        // Re-picking the current option is not an edit, so the Preset stays.
        onValueChange={(option) => option && option !== value && onChange(option as T)}
      >
        {options.map(([option, text]) => (
          <ToggleGroupItem key={option} value={option} className="min-w-0 flex-1 truncate">{text}</ToggleGroupItem>
        ))}
      </ToggleGroup>
    </div>
  )
}

function Slider({
  label,
  value,
  min,
  max,
  step,
  unit = '%',
  disabled,
  onChange,
}: {
  label: string
  value: number
  min: number
  max: number
  step: number
  unit?: string
  disabled?: boolean
  onChange: (value: number) => void
}) {
  return (
    // The slider has no disabled prop: a disabled Slider (or a locked panel) just stops answering.
    <div className={`group-disabled:pointer-events-none group-disabled:opacity-50 ${disabled ? 'pointer-events-none opacity-50' : ''}`}>
      <RangeSlider
        label={`${label} (${unit})`}
        value={value}
        min={min}
        max={max}
        step={step}
        onChange={onChange}
      />
    </div>
  )
}

function ColorField({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  return (
    <label className="flex items-center justify-between gap-2 text-xs">
      <span className="text-muted-foreground">{label}</span>
      <span className="flex items-center gap-2">
        <span className="text-muted-foreground font-mono uppercase">{value}</span>
        <input
          type="color"
          value={value.toLowerCase()}
          onChange={(event) => onChange(event.target.value)}
          className="border-input size-7 cursor-pointer rounded-md border bg-transparent p-0.5 disabled:cursor-not-allowed disabled:opacity-50"
        />
      </span>
    </label>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <h4 className="text-muted-foreground text-xs font-medium tracking-wide uppercase">{title}</h4>
      {children}
    </section>
  )
}

/** Starting values for a newly picked decoration: those of the first Preset that uses it. */
function decorationFrom(presets: StyleCatalog['presets'], type: Decoration['type']): Decoration | undefined {
  return Object.values(presets).find((preset) => preset.decoration.type === type)?.decoration
}

/** Right-panel Subtitle Style controls; every change shows in the preview at once. */
export function StylePanel({ project, locked }: { project: Project; locked: boolean }) {
  const { t } = useI18n()
  const edit = useStore((s) => s.edit)
  const presets = useStore((s) => s.styles?.presets)
  const presetNames = (presets ? Object.keys(presets) : Object.keys(PRESET_LABELS)) as PresetName[]
  const style = project.style
  // Any hand edit leaves the Preset behind.
  const change = (patch: Partial<SubtitleStyle>) => edit({ style: { ...style, ...patch, preset: 'custom' } })
  const { decoration } = style

  return (
    <fieldset disabled={locked} aria-label={t('Subtitle Style')} className="group flex min-w-0 flex-col gap-5">
      <div className="flex flex-col gap-0.5">
        <h3 className="text-sm font-semibold">{t('Subtitle Style')}</h3>
        <p className="text-muted-foreground text-xs">{t('Every change shows in the preview at once.')}</p>
      </div>

      <div className="flex flex-col gap-1.5">
        <ToggleGroup
          type="single"
          variant="outline"
          size="sm"
          spacing={0}
          aria-label={t('Preset')}
          value={style.preset}
          className="w-full"
          onValueChange={(name) => {
            if (presets && name && name !== 'custom' && presets[name as PresetName]) edit({ style: structuredClone(presets[name as PresetName]) })
          }}
        >
          {presetNames.map((name) => (
            <ToggleGroupItem key={name} value={name} className="flex-1">{t(PRESET_LABELS[name])}</ToggleGroupItem>
          ))}
        </ToggleGroup>
        {style.preset === 'custom' && <p className="text-muted-foreground text-xs">{t('Custom — pick a Preset to start over.')}</p>}
      </div>

      <Separator />

      <Section title={t('Text')}>
        <Choice
          label={t('Font')}
          value={style.font}
          options={[
            ['Noto Sans TC', t('Sans')],
            ['Noto Serif TC', t('Serif')],
          ]}
          onChange={(font) => change({ font })}
        />
        <CheckField checked={style.bold} onChange={(bold) => change({ bold })} label={t('Bold')} />
      </Section>

      <Section title={t('Layout')}>
        <Choice
          label={t('Position')}
          value={style.position}
          options={[
            ['top', t('Top')],
            ['middle', t('Middle')],
            ['bottom', t('Bottom')],
          ]}
          onChange={(position) => change({ position })}
        />
        <Slider
          label={t('Margin')}
          value={style.marginPct}
          min={0}
          max={40}
          step={0.5}
          disabled={style.position === 'middle'}
          onChange={(marginPct) => change({ marginPct })}
        />
        <Choice
          label={t('Alignment')}
          value={style.align}
          options={[
            ['left', t('Left')],
            ['center', t('Center')],
            ['right', t('Right')],
          ]}
          onChange={(align) => change({ align })}
        />
        <Choice
          label={t('Bilingual order')}
          value={style.order}
          options={[
            ['originalFirst', t('Original on top')],
            ['translationFirst', t('Translation on top')],
          ]}
          onChange={(order) => change({ order })}
        />
      </Section>

      <Section title={t('Legibility')}>
        <Choice
          label={t('Decoration')}
          value={decoration.type}
          options={[
            ['outline', t('Outline')],
            ['box', t('Box')],
          ]}
          onChange={(type) => {
            const next = presets && decorationFrom(presets, type)
            if (next) change({ decoration: { ...next } })
          }}
        />
        {decoration.type === 'outline' ? (
          <>
            <Slider
              label={t('Outline width')}
              value={decoration.width}
              min={0}
              max={2}
              step={0.05}
              onChange={(width) => change({ decoration: { ...decoration, width } })}
            />
            <ColorField label={t('Outline color')} value={decoration.color} onChange={(color) => change({ decoration: { ...decoration, color } })} />
          </>
        ) : (
          <>
            <Slider
              label={t('Box opacity')}
              value={Math.round(decoration.opacity * 100)}
              min={0}
              max={100}
              step={5}
              onChange={(opacity) => change({ decoration: { ...decoration, opacity: opacity / 100 } })}
            />
            <ColorField label={t('Box color')} value={decoration.color} onChange={(color) => change({ decoration: { ...decoration, color } })} />
          </>
        )}
      </Section>

      {(['original', 'translation'] as const).map((kind) => (
        <Section key={kind} title={t(kind === 'original' ? 'Original row' : 'Translation row')}>
          <Slider
            label={t('Size (of video height)')}
            value={style[kind].sizePct}
            min={1}
            max={20}
            step={0.1}
            onChange={(sizePct) => change({ [kind]: { ...style[kind], sizePct } })}
          />
          <ColorField label={t('Color')} value={style[kind].color} onChange={(color) => change({ [kind]: { ...style[kind], color } })} />
        </Section>
      ))}
    </fieldset>
  )
}
