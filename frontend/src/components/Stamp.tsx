import type { Decision } from '../api'
import { DECISION_LABEL, DECISION_TONE } from '../format'

/** The rubber stamp. Used once per screen, where the decision is the point. */
export function Stamp({ decision, size = 'lg', animate = false }: { decision: Decision; size?: 'lg' | 'md'; animate?: boolean }) {
  const tone = DECISION_TONE[decision]
  const sizing = size === 'lg' ? 'text-[34px] px-4 pt-2 pb-1.5' : 'text-[20px] px-2.5 pt-1.5 pb-1'
  return (
    <span className={`stamp ${tone.ink} ${sizing} ${animate ? 'stamp-land' : ''}`} role="img"
      aria-label={`Decision: ${DECISION_LABEL[decision]}`}>
      {DECISION_LABEL[decision]}
    </span>
  )
}

/** Compact decision mark: icon + label, never colour alone. `pill` sits it on a tinted lozenge for tables. */
export function DecisionChip({ decision, quiet = false, pill = false, size = 'sm' }: { decision: Decision | null; quiet?: boolean; pill?: boolean; size?: 'sm' | 'lg' }) {
  if (!decision) return <span className="text-ink-3 text-[13px]">—</span>
  const tone = DECISION_TONE[decision]
  const iconInk = decision === 'NEEDS_REVIEW' ? 'text-ink' : 'text-white'
  const lg = size === 'lg'
  return (
    <span className={`inline-flex items-center gap-1.5 font-semibold whitespace-nowrap ${tone.ink} ${lg ? 'text-[15px]' : 'text-[13px]'} ${pill ? `${tone.soft} rounded-full py-[3px] pr-2.5 pl-[3px]` : ''}`}>
      <span aria-hidden className={`grid place-items-center leading-none font-bold ${tone.fill} ${iconInk} ${lg ? 'size-[22px] rounded-[5px] text-[13px]' : 'size-[17px] text-[11px]'} ${pill ? 'rounded-full' : lg ? '' : 'rounded-[4px]'}`}>
        {tone.icon}
      </span>
      {!quiet && DECISION_LABEL[decision]}
    </span>
  )
}

/** Small pass / warn / fail / skip mark used on the routing slip and in check lists. */
export function CheckMark({ status }: { status: string | null }) {
  const map: Record<string, [string, string, string]> = {
    pass: ['✓', 'bg-ok text-white', 'Passed'],
    warn: ['!', 'bg-review text-ink', 'Needs a look'],
    fail: ['✕', 'bg-reject text-white', 'Failed'],
    skip: ['–', 'bg-rule text-ink-2', 'Not applicable'],
  }
  const [icon, cls, label] = map[status ?? 'skip'] ?? map.skip
  return (
    <span role="img" aria-label={label} title={label}
      className={`grid size-[18px] shrink-0 place-items-center rounded-full text-[11px] leading-none font-bold ${cls}`}>
      {icon}
    </span>
  )
}

/** SVG filter that makes stamp ink look pressed rather than printed. Rendered once in the app shell. */
export function StampFilter() {
  return (
    <svg width="0" height="0" style={{ position: 'absolute' }} aria-hidden focusable="false">
      <filter id="stamp-rough" x="-5%" y="-5%" width="110%" height="110%">
        <feTurbulence type="fractalNoise" baseFrequency="0.85" numOctaves="2" seed="7" result="noise" />
        <feDisplacementMap in="SourceGraphic" in2="noise" scale="2" xChannelSelector="R" yChannelSelector="G" result="shaken" />
        <feComponentTransfer in="noise" result="specks">
          <feFuncA type="discrete" tableValues="1 1 1 1 0.25 1 1" />
        </feComponentTransfer>
        <feComposite in="shaken" in2="specks" operator="in" />
      </filter>
    </svg>
  )
}
