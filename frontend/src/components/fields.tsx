import type { ComponentProps, ReactNode } from 'react'

import { Checkbox } from '@/components/liquid-glass/controls/Checkbox'
import { RangeSlider } from '@/components/liquid-glass/controls/RangeSlider'
import { GlassInput } from '@/components/liquid-glass/glass-input'
import { GlassSelect, type GlassSelectOption } from '@/components/liquid-glass/glass-select'

// Thin call-site adapters over the installed Liquid Glass controls: they only
// translate the app's call shape (label text, option lists), never restyle.

export function CheckField({ label, hideLabel, onChange, checked, disabled, name }: {
  label: string
  /** Keep the label for screen readers only (a bare box in a dense row). */
  hideLabel?: boolean
  checked: boolean
  onChange: (checked: boolean) => void
  disabled?: boolean
  name?: string
}) {
  return (
    <span className={hideLabel ? 'inline-flex [&_label]:sr-only' : 'inline-flex'}>
      <Checkbox size="sm" label={label} checked={checked} onChange={onChange} disabled={disabled} name={name} />
    </span>
  )
}

export function SelectField({ label, options, value, onChange, disabled, className = 'w-56', placeholder }: {
  label: ReactNode
  options: GlassSelectOption[]
  value: string
  onChange: (value: string) => void
  disabled?: boolean
  className?: string
  placeholder?: string
}) {
  return (
    <GlassSelect
      label={label}
      options={options}
      value={value}
      placeholder={placeholder}
      disabled={disabled}
      className={className}
      onValueChange={(next) => next !== null && onChange(next)}
    />
  )
}

export function TextField({ size = 'sm', clearable = false, ...rest }: ComponentProps<typeof GlassInput>) {
  return <GlassInput size={size} clearable={clearable} {...rest} />
}

export { RangeSlider }
