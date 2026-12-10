import { type Message, useI18n } from '@/lib/i18n'
import type { ReactNode } from 'react'
import type { Decoration, PresetName, Project, StyleCatalog, SubtitleStyle } from '@/api'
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
      <div role="radiogroup" aria-label={label} className="flex rounded-md border p-0.5">
        {options.map(([option, text]) => (
          <button
            key={option}
            type="button"
            role="radio"
            aria-checked={value === option}
            // Re-picking the current option is not an edit, so the Preset stays.
            onClick={() => option !== value && onChange(option)}
            className={`flex-1 rounded px-1.5 py-1 text-xs ${value === option ? 'bg-primary text-primary-foreground' : 'hover:bg-accent'}`}
          >
            {text}
          </button>
        ))}
      </div>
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
    <label className="flex flex-col gap-1 text-xs has-disabled:opacity-50">
      <span className="text-muted-foreground flex justify-between">
        {label}
        <span className="tabular-nums">
          {value}
          {unit}
        </span>
      </span>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        disabled={disabled}
        onChange={(event) => onChange(Number(event.target.value))}
      />
    </label>
  )
}

function ColorField({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  return (
    <label className="flex items-center justify-between text-xs">
      <span className="text-muted-foreground">{label}</span>
      <input
        type="color"
        value={value.toLowerCase()}
        onChange={(event) => onChange(event.target.value)}
        className="h-6 w-10 cursor-pointer rounded border bg-transparent"
      />
    </label>
  )
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h3 className="text-muted-foreground text-xs font-medium">{title}</h3>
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
    <fieldset disabled={locked} className="flex flex-col gap-5 text-sm">
      <legend className="text-muted-foreground mb-2">{t('Subtitle Style')}</legend>

      <div className="flex flex-col gap-1">
        <div role="radiogroup" aria-label={t('Preset')} className="grid grid-cols-3 gap-1">
          {presetNames.map((name) => (
            <button
              key={name}
              type="button"
              role="radio"
              aria-checked={style.preset === name}
              disabled={!presets}
              onClick={() => presets && edit({ style: structuredClone(presets[name]) })}
              className={`rounded-md border px-1 py-1.5 text-xs ${style.preset === name ? 'bg-primary text-primary-foreground' : 'hover:bg-accent'}`}
            >
              {t(PRESET_LABELS[name])}
            </button>
          ))}
        </div>
        {style.preset === 'custom' && <p className="text-muted-foreground text-xs">{t('Custom — pick a Preset to start over.')}</p>}
      </div>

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
        <label className="flex items-center gap-2 text-xs">
          <input type="checkbox" checked={style.bold} onChange={(event) => change({ bold: event.target.checked })} />
          {t('Bold')}
        </label>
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
