// Checks a seller's bill: the sum, and who has to pay each charge. No imports from the browser, so tests/bill.test.mjs can run it alone.

/** Everything an agent takes off a bill. own: the lorry fare or an advance, which is the seller's own cost and is not judged. */
export const CUTS = ['commission', 'fee', 'loading', 'weighing', 'cut', 'donation', 'other', 'own'] as const
export type Cut = (typeof CUTS)[number]
/**
 * What an official text says about a charge (charges.json).
 * buyer: the buyer pays. free: this market takes nothing from farmers for it. no: not allowed at all.
 * after: the buyer pays for work done after the sale. listed: only if the market's rules name it. seller: sellers do pay it. unknown: no official text found.
 */
export type Status = 'buyer' | 'free' | 'no' | 'after' | 'listed' | 'seller' | 'unknown' | 'own'
export type Rules = Partial<Record<Exclude<Cut, 'own'>, readonly [Status, string?]>>

/** Weights in kg, price in rupees for 100 kg, everything else in rupees. brought: only if it is not the weight on the bill. */
export type Bill = { weight: number; price: number; brought: number; paid: number; cuts: Record<Cut, number> }
export const NO_CUTS: Record<Cut, number> = { commission: 0, fee: 0, loading: 0, weighing: 0, cut: 0, donation: 0, other: 0, own: 0 }

/** Not the seller's to pay: worth asking back. */
const NOT_YOURS: readonly Status[] = ['buyer', 'free', 'no']
/** Bills are rounded to the rupee, sometimes on every line. */
export const ROUNDING = 5

export type Line = { cut: Cut; amount: number; /** kg taken off the weight, when that is the cut */ kg?: number; status: Status; source?: string }
export type Checked = {
  gross: number
  lines: Line[]
  /** what the bill's own sum leaves; zero or less means the seller pays to sell */
  due: number
  /** due minus what was paid; null when no payment was typed in */
  missing: number | null
  /** taken although the law does not put it on the seller */
  back: number
  /** cuts the agent should show a written rule for */
  ask: number
}

export function checkBill(bill: Bill, rules: Rules): Checked | null {
  if (bill.weight <= 0 || bill.price <= 0) return null
  const rate = bill.price / 100
  const line = (cut: Cut, amount: number, kg?: number): Line => {
    const [status, source] = cut === 'own' ? (['own'] as const) : (rules[cut] ?? (['unknown'] as const))
    return { cut, amount, status, ...(source && { source }), ...(kg && { kg }) }
  }
  const lines = CUTS.filter((c) => bill.cuts[c] > 0).map((c) => line(c, bill.cuts[c]))
  // Weight that disappeared between the lorry and the bill. It never reached the bill's sum, so it is no part of due.
  const lost = bill.brought - bill.weight
  if (lost > 0) lines.push(line('cut', Math.round(lost * rate), lost))
  const gross = Math.round(bill.weight * rate)
  const due = gross - CUTS.reduce((sum, c) => sum + bill.cuts[c], 0)
  const total = (wanted: (s: Status) => boolean) => lines.filter((l) => wanted(l.status)).reduce((sum, l) => sum + l.amount, 0)
  return {
    gross,
    lines,
    due,
    missing: bill.paid > 0 ? due - bill.paid : null,
    back: total((s) => NOT_YOURS.includes(s)),
    ask: total((s) => !NOT_YOURS.includes(s) && s !== 'own'),
  }
}
export const notYours = (s: Status) => NOT_YOURS.includes(s)
/** A difference bigger than rounding: 1 paid too little, -1 paid more than the bill says, 0 right. */
export const wrongSum = (missing: number | null) => (missing == null || Math.abs(missing) <= ROUNDING ? 0 : Math.sign(missing))
