export interface MessoraLogoProps {
  variant?: 'full' | 'mark' | 'horizontal';
  surface?: 'light' | 'dark';
  dark?: boolean;
  size?: 'sm' | 'md' | 'lg';
  subtitle?: string;
  className?: string;
}

export function MessoraLogo({
  variant = 'horizontal',
  surface,
  dark = false,
  size = 'md',
  subtitle,
  className = '',
}: MessoraLogoProps) {
  const effectiveSurface: 'light' | 'dark' = surface ?? (dark ? 'dark' : 'light');

  const markSizes: Record<'sm' | 'md' | 'lg', string> = {
    sm: 'h-7 w-7',
    md: 'h-8 w-8',
    lg: 'h-10 w-10',
  };
  const fullSizes: Record<'sm' | 'md' | 'lg', string> = {
    sm: 'h-10 w-auto',
    md: 'h-14 w-auto',
    lg: 'h-20 w-auto',
  };
  const wordmarkSizes: Record<'sm' | 'md' | 'lg', string> = {
    sm: 'text-lg',
    md: 'text-xl',
    lg: 'text-2xl',
  };

  if (variant === 'full') {
    const img = (
      <img
        src="/logo-full.png"
        alt="Messora"
        className={`${fullSizes[size]} object-contain select-none`}
      />
    );
    if (effectiveSurface === 'dark') {
      return (
        <div className={`inline-flex flex-col items-center gap-1.5 rounded-2xl bg-[#FAFBF9] px-3.5 py-2.5 shadow-sm ${className}`}>
          {img}
          {subtitle && (
            <span className="text-[11px] font-bold uppercase tracking-wider text-[#15803D]">{subtitle}</span>
          )}
        </div>
      );
    }
    return (
      <div className={`inline-flex flex-col items-start gap-1 ${className}`}>
        {img}
        {subtitle && (
          <span className="text-xs font-bold uppercase tracking-wider text-[#15803D]">{subtitle}</span>
        )}
      </div>
    );
  }

  const markElement =
    effectiveSurface === 'dark' ? (
      <span className="inline-flex shrink-0 items-center justify-center rounded-xl bg-[#FAFBF9] p-1.5 shadow-sm">
        <img
          src="/logo-mark.png"
          alt="Messora"
          className={`${markSizes[size]} object-contain select-none`}
        />
      </span>
    ) : (
      <img
        src="/logo-mark.png"
        alt="Messora"
        className={`${markSizes[size]} shrink-0 object-contain select-none`}
      />
    );

  if (variant === 'mark') {
    return <span className={`inline-flex items-center ${className}`}>{markElement}</span>;
  }

  return (
    <div className={`inline-flex items-center gap-2.5 ${className}`}>
      {markElement}
      <div className="flex flex-col leading-none">
        <span
          className={`${wordmarkSizes[size]} font-extrabold tracking-tight ${
            effectiveSurface === 'dark' ? 'text-white' : 'text-[#0F3D2E]'
          }`}
        >
          Messora
        </span>
        {subtitle && (
          <span
            className={`mt-0.5 text-[11px] font-bold tracking-wide ${
              effectiveSurface === 'dark' ? 'text-emerald-200/80' : 'text-[#15803D]'
            }`}
          >
            {subtitle}
          </span>
        )}
      </div>
    </div>
  );
}
