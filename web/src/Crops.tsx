import { CROPS, type Crop } from './data'
import { useWords, type Key } from './i18n'

/** Onion, tomato, potato, carrot: a button for each crop that has prices. */
export function CropSwitch({ crop, crops, setCrop, plain }: { crop: Crop; crops: readonly Crop[]; setCrop: (c: Crop) => void; plain?: boolean }) {
  const { t } = useWords()
  if (crops.length < 2) return null
  return (
    <div className={plain ? 'switch plain crops' : 'switch crops'} role="group" aria-label={t('crop.pick')}>
      {CROPS.filter((c) => crops.includes(c)).map((c) => (
        <button key={c} aria-pressed={c === crop} onClick={() => setCrop(c)}>{t(`crop.${c}` as Key)}</button>
      ))}
    </div>
  )
}
