import { create } from 'zustand'

export type InterfaceLanguage = 'en' | 'zh-TW'

const taiwanese = {
  'Interface language': '介面語言',
  Projects: '專案',
  'Project name': '專案名稱',
  Saved: '已儲存',
  'Saving…': '儲存中…',
  'Not saved': '尚未儲存',
  Duration: '長度',
  Resolution: '解析度',
  Codec: '編碼格式',
  Audio: '音訊',
  Yes: '有',
  'No audio track': '沒有音軌',
  'Adding video…': '新增影片中…',
  'Drop a video here': '將影片拖曳到這裡',
  'Choose video': '選擇影片',
  'MP4, MOV or WebM with an audio track.': '支援含音軌的 MP4、MOV 或 WebM。',
  'Reading video metadata…': '讀取影片資訊中…',
  'Upload complete. Checking video…': '上傳完成，正在檢查影片…',
  'Uploading video — {percent}%': '上傳影片中（{percent}%）',
  'Video upload': '影片上傳進度',
  'Recent Projects': '最近的專案',
  'No Projects yet.': '目前沒有專案。',
  Open: '開啟',
  Delete: '刪除',
  'This Project cannot be read: {reason}': '無法讀取此專案：{reason}',
  'Delete {name}?': '要刪除「{name}」嗎？',
  'This deletes the Project and its files.': '專案和相關檔案都會刪除。',
  'Auto detect': '自動偵測',
  Chinese: '中文',
  'Chinese (Taiwan)': '繁體中文（台灣）',
  English: '英文',
  Japanese: '日文',
  Korean: '韓文',
  'This video has no audio track': '這部影片沒有音軌',
  Generate: '產生字幕',
  'Generate Cues': '產生字幕',
  'This replaces all {count} existing Cues, including your edits.': '此操作會取代現有的 {count} 則字幕，包括已編輯的內容。',
  'Source language': '來源語言',
  'Translate into': '翻譯成',
  'No translation': '不翻譯',
  Cancel: '取消',
  'Replace Cues': '取代字幕',
  Translate: '翻譯',
  'Translate Cues': '翻譯字幕',
  'Replace {count} manually edited Translation': '取代 {count} 則手動編輯的譯文',
  'Replace {count} manually edited Translations': '取代 {count} 則手動編輯的譯文',
  'AI Polish': 'AI 潤飾',
  'Review ({count})': '檢視（{count}）',
  'AI Polish suggestions': 'AI 潤飾建議',
  'Accept all': '全部採用',
  'No suggestions to review.': '目前沒有可檢視的建議。',
  Suggested: '建議',
  'Remove all text': '移除所有文字',
  Revert: '還原',
  Accept: '採用',
  Close: '關閉',
  'Display Mode': '字幕顯示模式',
  Original: '原文',
  Translation: '譯文',
  Bilingual: '雙語',
  'No Translation yet; use Translate first.': '目前沒有譯文，請先翻譯。',
  '{count} Cue has no Translation and will be left out.': '有 {count} 則字幕缺少譯文，將略過該字幕。',
  '{count} Cues have no Translation and will be left out.': '有 {count} 則字幕缺少譯文，將略過這些字幕。',
  '{count} Cue has no Translation and will show the original only.': '有 {count} 則字幕缺少譯文，將只顯示原文。',
  '{count} Cues have no Translation and will show the original only.': '有 {count} 則字幕缺少譯文，將只顯示原文。',
  Export: '匯出',
  'SRT subtitles': 'SRT 字幕',
  'WebVTT subtitles': 'WebVTT 字幕',
  'ASS subtitles (styled)': 'ASS 字幕（含樣式）',
  'Render MP4 with burned-in subtitles': '將字幕嵌入 MP4',
  'Download rendered MP4 ({mode})': '下載已輸出的 MP4（{mode}）',
  Render: '輸出影片',
  '{job} failed': '「{job}」失敗',
  Retry: '重試',
  'Retry Generate and replace all {count} existing Cues, including your edits?': '要重新產生字幕並取代現有的 {count} 則字幕（包括已編輯的內容）嗎？',
  Starting: '啟動中',
  'Extracting audio': '擷取音訊中',
  'Detecting silence': '偵測靜音區段中',
  'Saving Cues': '儲存字幕中',
  'Splitting audio': '切分音訊中',
  Transcribing: '轉錄中',
  'Shaping Cues': '整理字幕中',
  Translating: '翻譯中',
  'Polishing Cues': '潤飾字幕中',
  Rendering: '輸出影片中',
  'Job complete': '處理完成',
  'Nothing to translate': '沒有需要翻譯的字幕',
  'No readability changes suggested': '無須潤飾',
  'Setup problem': '環境設定問題',
  'Check the FFmpeg installation and subtitle support.': '請檢查 FFmpeg 是否已安裝並支援字幕。',
  'Check the iAI API key configuration.': '請檢查 iAI API 金鑰設定。',
  'Something went wrong.': '操作失敗。',
  'Technical details': '技術詳細資訊',
  'Cannot reach the SubStudio backend. Is it running?': '無法連線至 SubStudio 後端。請確認後端已啟動。',
  'This file exceeds the 2 GB upload limit': '檔案超過 2 GB 上傳上限',
  'Only MP4, MOV or WebM video is supported': '僅支援 MP4、MOV 或 WebM 影片',
  'This video exceeds the 2 hour duration limit': '影片長度超過 2 小時上限',
  'The upload was interrupted. Try again.': '上傳中斷，請再試一次。',
  'The video could not be read; the file may be corrupt or incomplete': '無法讀取影片，檔案可能已損毀或不完整',
  'This video has no audio track. Choose a video with audio': '這部影片沒有音軌。請選擇含音軌的影片。',
  'The Project changed. Reopen it before trying again': '專案已變更。請重新開啟專案後再試。',
  'The file has no video stream': '檔案沒有視訊串流',
  'This video has no audio track, so there is no speech to transcribe': '這部影片沒有音軌，無法轉錄',
  'Upload failed': '上傳失敗',
  'Request failed': '請求失敗',
  'No speech detected': '未偵測到語音',
  'The service rejected the API key. Check the iAI configuration.': '服務拒絕 API 金鑰，請檢查 iAI 設定。',
  'Could not reach the iAI service. Check the network connection.': '無法連線至 iAI 服務，請檢查網路連線。',
  '{count} Cue': '{count} 則字幕',
  '{count} Cues': '{count} 則字幕',
  'Add at playhead': '在播放位置新增',
  Undo: '復原',
  Redo: '重做',
  'Locked while a Job is running.': '處理期間暫停編輯。',
  'No Cues yet.': '目前沒有字幕。',
  'Times must be 0 or more': '時間必須大於或等於 0',
  'Start must be before end': '開始時間必須早於結束時間',
  'Start time (seconds)': '開始時間（秒）',
  'End time (seconds)': '結束時間（秒）',
  'Set start to current time': '將開始時間設為目前播放位置',
  'Set end to current time': '將結束時間設為目前播放位置',
  'Delete Cue': '刪除字幕',
  'Cue text': '字幕原文',
  'Translation ({language})': '譯文（{language}）',
  'Stale Translation: the original changed': '原文已更新，譯文待更新',
  'Re-translate': '重新翻譯',
  'Split at playhead': '從播放位置分割',
  'Merge with next': '與下一則合併',
  'Overlaps a neighbouring Cue': '與相鄰字幕的時間重疊',
  'Cue timeline seek': '跳至字幕時間軸位置',
  "This browser cannot play the video's codec ({codec}).": '此瀏覽器不支援播放這部影片的編碼格式（{codec}）。',
  'Subtitle Style': '字幕樣式',
  Preset: '預設樣式',
  'Short-form': '短影音',
  Lecture: '講課',
  Cinema: '電影',
  'Custom — pick a Preset to start over.': '自訂樣式。可選用預設樣式重新開始。',
  Text: '文字',
  Font: '字型',
  Sans: '黑體',
  Serif: '明體',
  Bold: '粗體',
  Layout: '版面',
  Position: '位置',
  Top: '上方',
  Middle: '中間',
  Bottom: '下方',
  Margin: '邊距',
  Alignment: '對齊',
  Left: '靠左',
  Center: '置中',
  Right: '靠右',
  'Bilingual order': '雙語順序',
  'Original on top': '原文在上',
  'Translation on top': '譯文在上',
  Legibility: '辨識度',
  Decoration: '文字效果',
  Outline: '描邊',
  Box: '底色',
  'Outline width': '描邊寬度',
  'Outline color': '描邊顏色',
  'Box opacity': '底色不透明度',
  'Box color': '底色顏色',
  'Original row': '原文',
  'Translation row': '譯文',
  'Size (of video height)': '大小（占影片高度）',
  Color: '顏色',
} as const

export type Message = keyof typeof taiwanese

const storageKey = 'substudio.interfaceLanguage'

function initialLanguage(): InterfaceLanguage {
  try {
    const saved = localStorage.getItem(storageKey)
    if (saved === 'en' || saved === 'zh-TW') return saved
  } catch {
    // A browser can disable storage while allowing the rest of the app.
  }
  return /^zh(?:-|$)/i.test(navigator.language) ? 'zh-TW' : 'en'
}

const initial = initialLanguage()
document.documentElement.lang = initial

const useLanguage = create<{ language: InterfaceLanguage }>(() => ({ language: initial }))

export function setInterfaceLanguage(language: InterfaceLanguage) {
  document.documentElement.lang = language
  useLanguage.setState({ language })
  try {
    localStorage.setItem(storageKey, language)
  } catch {
    // The change still applies to this session.
  }
}

export function useI18n() {
  const language = useLanguage((state) => state.language)
  const t = (message: Message, values?: Record<string, string | number>) => {
    const text = language === 'zh-TW' ? taiwanese[message] : message
    return values ? text.replace(/\{(\w+)\}/g, (slot, key: string) => String(values[key] ?? slot)) : text
  }
  return { language, t }
}
