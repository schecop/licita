import { cn } from './ui'

/** Licita's mark: a pliego with a corner folded, and the check that comes from reading it. */
export function Mark({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={cn('size-7', className)} aria-hidden="true">
      <rect x="1" y="1" width="30" height="30" rx="8" className="fill-brand" />
      <path d="M10 7.5h8.5L23 12v12.5a0 0 0 0 1 0 0H10z" className="fill-background" opacity="0.96" />
      <path d="M18.5 7.5V12H23" className="fill-none stroke-brand" strokeWidth="1.2" strokeLinejoin="round" opacity="0.35" />
      <path d="M12.5 15.5h6M12.5 18.5h4" className="stroke-brand" strokeWidth="1.4" strokeLinecap="round" opacity="0.3" />
      <circle cx="21.5" cy="21.5" r="5.5" className="fill-seal" />
      <path d="m19.2 21.6 1.6 1.6 3-3.2" className="fill-none stroke-white" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  )
}

export function Logo({ className, compact }: { className?: string; compact?: boolean }) {
  return (
    <span className={cn('inline-flex items-center gap-2', className)}>
      <Mark />
      {!compact && <span className="text-[17px] font-semibold tracking-tight">Licita</span>}
    </span>
  )
}
