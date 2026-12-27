import { ChevronRight } from 'lucide-react'
import type { ComponentProps, ReactNode } from 'react'

/** One tappable row of a grouped list: icon, title, an optional second line, and a chevron when it opens something. */
export function ToolRow({ icon, title, detail, value, chevron = true, ...rest }: Omit<ComponentProps<'button'>, 'title' | 'value'> & {
  icon?: ReactNode
  title: ReactNode
  detail?: ReactNode
  value?: ReactNode
  chevron?: boolean
}) {
  return (
    <button type="button" className="ap-row disabled:opacity-50" {...rest}>
      {icon && <span className="text-primary">{icon}</span>}
      <span className="ap-row-text">
        <span>{title}</span>
        {detail && <span className="ap-row-sub">{detail}</span>}
      </span>
      {value !== undefined && <span className="ap-row-value text-sm">{value}</span>}
      {chevron && <ChevronRight className="ap-icon ap-chevron" aria-hidden="true" />}
    </button>
  )
}

/** A titled inset group. Rows go straight inside; free-form controls use `form`. */
export function Group({ title, footnote, form = false, children, label }: {
  title?: ReactNode
  footnote?: ReactNode
  form?: boolean
  children: ReactNode
  label?: string
}) {
  return (
    <section className="ap-section" aria-label={label}>
      {title && <h2 className="ap-section-title">{title}</h2>}
      <div className={form ? 'ap-group ap-form' : 'ap-group'}>{children}</div>
      {footnote && <div className="ap-footnote">{footnote}</div>}
    </section>
  )
}
