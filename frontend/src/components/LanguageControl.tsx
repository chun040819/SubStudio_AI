import { GlassTabs } from '@/components/liquid-glass/glass-tabs'
import { setInterfaceLanguage, useI18n } from '@/lib/i18n'

const languages = [
  { value: 'zh-TW', label: <span lang="zh-TW">繁體中文</span> },
  { value: 'en', label: <span lang="en">English</span> },
] as const

export function LanguageControl() {
  const { language, t } = useI18n()
  return (
    <GlassTabs
      aria-label={t('Interface language')}
      value={language}
      options={languages}
      onValueChange={setInterfaceLanguage}
    />
  )
}
