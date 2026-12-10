import type { CSSProperties } from 'react'
import type { StyleCatalog, SubtitleStyle } from '@/api'
import type { Row } from '@/lib/display'

type Size = { width: number; height: number }
type Layout = StyleCatalog['layout']

const rgba = (hex: string, alpha: number) => {
  const [r, g, b] = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16))
  return `rgba(${r}, ${g}, ${b}, ${alpha})`
}

/**
 * CSS for the overlay drawn over a video shown at `video` px, mirroring the ASS export:
 * sizes, margins, Outline width and Box padding are % of the rendered video height.
 */
export function overlayCss(style: SubtitleStyle, layout: Layout, video: Size) {
  const pct = (value: number) => (video.height * value) / 100
  const { position, align, decoration } = style
  const placement: CSSProperties =
    position === 'middle'
      ? { top: '50%', transform: 'translateY(-50%)' }
      : { [position]: pct(style.marginPct) }

  const container: CSSProperties = {
    ...placement,
    alignItems: { left: 'flex-start', center: 'center', right: 'flex-end' }[align],
    textAlign: align,
    paddingInline: (video.width * layout.sideMarginPct) / 100,
    fontFamily: `'${style.font}', sans-serif`,
    fontWeight: style.bold ? 700 : 400,
    // libass stacks lines at the font's ascent + descent; matching it keeps row gaps and bottom placement.
    lineHeight: layout.lineHeightEm[style.font],
    // ASS draws the Outline outside the glyph; a CSS stroke is centred on the edge,
    // so it is twice as wide with its inner half painted over by the fill.
    ...(decoration.type === 'outline' && {
      WebkitTextStroke: `${2 * pct(decoration.width)}px ${decoration.color}`,
      paintOrder: 'stroke fill',
    }),
  }

  const row = (kind: Row['kind']): { line: CSSProperties; text: CSSProperties } => ({
    line: { fontSize: pct(style[kind].sizePct), color: style[kind].color },
    text:
      decoration.type === 'box'
        ? {
            background: rgba(decoration.color, decoration.opacity),
            padding: pct(layout.boxPaddingPct),
            boxDecorationBreak: 'clone',
            WebkitBoxDecorationBreak: 'clone',
          }
        : {},
  })

  return { container, row }
}
