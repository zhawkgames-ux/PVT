/** The "VT" logo mark (same drawing as src/app/icon.svg). */
export function BrandMark({ size = 24 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <rect x="1.5" y="1.5" width="29" height="29" rx="5" fill="none" stroke="var(--color-accent)" strokeWidth="2" />
      <path d="M7.5 10 L11.5 22 L15.5 10" fill="none" stroke="var(--color-ink)" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
      <path d="M18 10 H25 M21.5 10 V22" fill="none" stroke="var(--color-accent)" strokeWidth="2.6" strokeLinecap="round" />
    </svg>
  );
}
