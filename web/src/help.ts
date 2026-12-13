/** Who a farmer or shopkeeper can contact. Checked against the official pages on 13 December 2026. */
export const HELPLINE = { phone: '1800-180-1551', dial: 'tel:18001801551' }

/** Competition Commission of India: how to report suspected price fixing. */
export const REPORT_URL = 'https://www.cci.gov.in/filing/atd'
const CHENNAI = { city: 'Chennai', phone: '044-24320647', dial: 'tel:+914424320647' }
/** The Commission's regional office, for the states it serves. */
export const REPORT_OFFICE: Record<string, typeof CHENNAI | undefined> = { TN: CHENNAI, KL: CHENNAI, KA: CHENNAI, AP: CHENNAI, TS: CHENNAI }
