import React, { useEffect, useRef, useState } from 'react';
import {
  animate,
  AnimatePresence,
  motion,
  useMotionTemplate,
  useMotionValue,
  useSpring,
} from 'framer-motion';
import { Check, Copy } from 'lucide-react';
import { usePageVisible } from '../hooks/usePageVisible';

export const TACTILE_SPRING = { type: 'spring' as const, stiffness: 420, damping: 30, mass: 0.8 };
export const CARD_LIFT_SPRING = { type: 'spring' as const, stiffness: 280, damping: 24, mass: 0.9 };
export const SHEET_SPRING = { type: 'spring' as const, stiffness: 360, damping: 34, mass: 0.7 };
export const LIQUID_EASE: [number, number, number, number] = [0.22, 1, 0.36, 1];

export function KineticCard({
  children,
  className = '',
  enableTilt = true,
  index = 0,
}: {
  children: React.ReactNode;
  className?: string;
  enableTilt?: boolean;
  index?: number;
}) {
  const ref = useRef<HTMLDivElement | null>(null);
  const rawX = useMotionValue(0);
  const rawY = useMotionValue(0);
  const sheenX = useMotionValue(50);
  const sheenY = useMotionValue(50);

  const rotateX = useSpring(rawX, CARD_LIFT_SPRING);
  const rotateY = useSpring(rawY, CARD_LIFT_SPRING);
  const sheen = useMotionTemplate`radial-gradient(240px circle at ${sheenX}% ${sheenY}%, rgba(255,255,255,0.22), transparent 70%)`;

  const handleMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!enableTilt || e.pointerType !== 'mouse' || !ref.current) return;
    const rect = ref.current.getBoundingClientRect();
    const px = (e.clientX - rect.left) / rect.width;
    const py = (e.clientY - rect.top) / rect.height;
    rawY.set((px - 0.5) * 8); // ±4deg
    rawX.set((0.5 - py) * 8); // ±4deg
    sheenX.set(px * 100);
    sheenY.set(py * 100);
  };

  const resetTilt = () => {
    rawX.set(0);
    rawY.set(0);
  };

  return (
    <motion.div
      ref={ref}
      initial={{ opacity: 0, y: 16 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.12 }}
      transition={{ ...CARD_LIFT_SPRING, delay: Math.min(index * 0.05, 0.3) }}
      whileTap={{ scale: 0.975 }}
      onPointerMove={handleMove}
      onPointerLeave={resetTilt}
      style={{
        transformPerspective: 900,
        rotateX,
        rotateY,
      }}
      className={`relative will-change-transform ${className}`}
    >
      {children}
      {enableTilt && (
        <motion.div
          aria-hidden="true"
          style={{ background: sheen }}
          className="pointer-events-none absolute inset-0 rounded-2xl opacity-0 transition-opacity duration-200 group-hover:opacity-100"
        />
      )}
    </motion.div>
  );
}

export function AnimatedCounter({
  value,
  prefix = '',
  suffix = '',
  decimals = 0,
  className = '',
}: {
  value: number;
  prefix?: string;
  suffix?: string;
  decimals?: number;
  className?: string;
}) {
  const [display, setDisplay] = useState(value);
  const prevRef = useRef(0);

  useEffect(() => {
    const start = prevRef.current;
    const controls = animate(start, value, {
      duration: 0.7,
      ease: LIQUID_EASE,
      onUpdate: (latest) => setDisplay(latest),
    });
    prevRef.current = value;
    return () => controls.stop();
  }, [value]);

  const formatted =
    decimals > 0
      ? display.toLocaleString('en-IN', { minimumFractionDigits: decimals, maximumFractionDigits: decimals })
      : Math.round(display).toLocaleString('en-IN');

  return (
    <span className={`tabular-nums ${className}`}>
      {prefix}
      {formatted}
      {suffix}
    </span>
  );
}

export function LiquidProgress({
  percent,
  className = '',
}: {
  percent: number;
  className?: string;
}) {
  const clamped = Math.max(0, Math.min(100, percent));
  const barColor =
    clamped > 90
      ? 'bg-[#E11D48] shadow-[0_0_12px_rgba(225,29,72,0.35)]'
      : clamped >= 70
      ? 'bg-[#F59E0B] shadow-[0_0_12px_rgba(245,158,11,0.35)]'
      : 'bg-[#15803D] shadow-[0_0_12px_rgba(21,128,61,0.35)]';

  return (
    <div className={`h-3 w-full overflow-hidden rounded-full bg-slate-100 ${className}`}>
      <motion.div
        initial={{ scaleX: 0 }}
        animate={{ scaleX: clamped / 100 }}
        transition={CARD_LIFT_SPRING}
        style={{ transformOrigin: 'left center' }}
        className={`h-full w-full rounded-full ${barColor}`}
      />
    </div>
  );
}

export function SteamWisp({ className = '' }: { className?: string }) {
  const visible = usePageVisible();

  return (
    <div aria-hidden="true" className={`pointer-events-none flex items-end gap-1.5 ${className}`}>
      {[0, 0.35, 0.7].map((delay, idx) => (
        <motion.span
          key={idx}
          animate={
            visible
              ? {
                  y: [0, -14, -22],
                  opacity: [0, 0.75, 0],
                  scale: [0.85, 1.05, 0.9],
                }
              : { opacity: 0.25, y: 0 }
          }
          transition={{
            duration: 2.2,
            repeat: visible ? Infinity : 0,
            delay,
            ease: 'easeInOut',
          }}
          className="block h-3.5 w-1.5 rounded-full bg-amber-200/80"
        />
      ))}
    </div>
  );
}

export function CopyPill({
  text,
  label = 'Copy',
  onCopied,
}: {
  text: string;
  label?: string;
  onCopied?: () => void;
}) {
  const [copied, setCopied] = useState(false);

  const handleCopy = () => {
    void navigator.clipboard?.writeText(text);
    setCopied(true);
    onCopied?.();
    window.setTimeout(() => setCopied(false), 1800);
  };

  return (
    <motion.button
      type="button"
      whileTap={{ scale: 0.94 }}
      transition={TACTILE_SPRING}
      onClick={handleCopy}
      className={`inline-flex min-h-[34px] items-center gap-1 rounded-lg border px-2.5 py-1 text-xs font-bold transition-colors ${
        copied
          ? 'border-[#15803D] bg-[#15803D] text-white'
          : 'border-emerald-200 bg-emerald-50 text-[#15803D] hover:bg-emerald-100'
      }`}
    >
      <AnimatePresence mode="wait" initial={false}>
        {copied ? (
          <motion.span
            key="copied"
            initial={{ scale: 0.7, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            exit={{ scale: 0.7, opacity: 0 }}
            transition={TACTILE_SPRING}
            className="inline-flex items-center gap-1"
          >
            <Check className="h-3.5 w-3.5" />
            <span>Copied!</span>
          </motion.span>
        ) : (
          <motion.span
            key="copy"
            initial={{ scale: 0.85, opacity: 0 }}
            animate={{ scale: 1, opacity: 1 }}
            exit={{ scale: 0.85, opacity: 0 }}
            transition={TACTILE_SPRING}
            className="inline-flex items-center gap-1"
          >
            <Copy className="h-3 w-3" />
            <span>{label}</span>
          </motion.span>
        )}
      </AnimatePresence>
    </motion.button>
  );
}

export function SparklineSvg({
  points = [18, 28, 24, 38, 34, 48, 56],
  stroke = '#15803D',
  className = '',
}: {
  points?: number[];
  stroke?: string;
  className?: string;
}) {
  const safe = points.length >= 2 ? points : [10, 20];
  const min = Math.min(...safe);
  const max = Math.max(...safe, min + 1);
  const w = 88;
  const h = 28;
  const d = safe
    .map((val, i) => {
      const x = (i / (safe.length - 1)) * (w - 4) + 2;
      const y = h - 4 - ((val - min) / (max - min)) * (h - 8);
      return `${i === 0 ? 'M' : 'L'} ${x.toFixed(1)} ${y.toFixed(1)}`;
    })
    .join(' ');

  return (
    <svg viewBox={`0 0 ${w} ${h}`} className={`h-7 w-22 overflow-visible ${className}`} aria-hidden="true">
      <motion.path
        d={d}
        fill="none"
        stroke={stroke}
        strokeWidth="2.5"
        strokeLinecap="round"
        strokeLinejoin="round"
        initial={{ pathLength: 0, opacity: 0.4 }}
        animate={{ pathLength: 1, opacity: 1 }}
        transition={{ duration: 0.9, ease: LIQUID_EASE }}
      />
    </svg>
  );
}

export function MagneticButton({
  children,
  className = '',
}: {
  children: React.ReactNode;
  className?: string;
}) {
  const ref = useRef<HTMLDivElement | null>(null);
  const x = useMotionValue(0);
  const y = useMotionValue(0);
  const sx = useSpring(x, TACTILE_SPRING);
  const sy = useSpring(y, TACTILE_SPRING);

  const onMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (e.pointerType !== 'mouse' || !ref.current) return;
    const rect = ref.current.getBoundingClientRect();
    x.set(((e.clientX - rect.left) / rect.width - 0.5) * 10);
    y.set(((e.clientY - rect.top) / rect.height - 0.5) * 8);
  };

  const onLeave = () => {
    x.set(0);
    y.set(0);
  };

  return (
    <motion.div
      ref={ref}
      onPointerMove={onMove}
      onPointerLeave={onLeave}
      whileTap={{ scale: 0.96 }}
      style={{ x: sx, y: sy }}
      className={`inline-block ${className}`}
    >
      {children}
    </motion.div>
  );
}
