import { IconButton } from '@/components/AppButton'
import { SegmentedTabs } from '@/components/SegmentedTabs'
import { setInterfaceLanguage, useI18n } from '@/lib/i18n'

const languages = [
  { value: 'zh-TW', label: <span lang="zh-TW">繁體中文</span> },
  { value: 'en', label: <span lang="en">English</span> },
] as const

export function LanguageControl() {
  const { language, t } = useI18n()
  return <SegmentedTabs aria-label={t('Interface language')} value={language} options={languages} onValueChange={setInterfaceLanguage} />
}

/** Compact switch for the workspace bar: shows the language it switches to. */
export function LanguageButton() {
  const { language, t } = useI18n()
  const next = language === 'en' ? 'zh-TW' : 'en'
  return (
    <IconButton label={`${t('Interface language')}: ${next === 'en' ? 'English' : '繁體中文'}`} className="text-foreground text-sm font-semibold max-sm:hidden"
      onClick={() => setInterfaceLanguage(next)}>
      <span lang={next}>{next === 'en' ? 'EN' : '中'}</span>
    </IconButton>
  )
}
