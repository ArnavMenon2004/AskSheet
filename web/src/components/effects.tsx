/*! Adapted from Magic UI (https://magicui.design), MIT License. Copyright (c) Magic UI. Full text: /magicui-license.txt */
import { motion, useReducedMotion } from 'motion/react'
import { useId, type ReactNode } from 'react'

/** Fades content in with a small upward slide. Based on Magic UI's Blur Fade, without the blur. */
export const Rise = ({ children, ms = 180, className }: { children: ReactNode; ms?: number; className?: string }) => (
  <motion.div className={className} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: ms / 1000, ease: 'easeOut' }}>{children}</motion.div>
)

/** Opens and closes its content's height. Use inside AnimatePresence. With reduced motion, it only fades. */
export function Collapse({ children, className = '', appear = true }: { children: ReactNode; className?: string; appear?: boolean }) {
  const still = useReducedMotion()
  const size = { duration: still ? 0 : 0.22, ease: 'easeOut' as const }
  return (
    <motion.div className={`clip ${className}`} initial={appear ? { height: 0, opacity: 0 } : false} animate={{ height: 'auto', opacity: 1 }} exit={{ height: 0, opacity: 0 }} transition={{ height: size, opacity: { duration: 0.18 } }}>{children}</motion.div>
  )
}

/** A light that runs around its parent's border. The parent needs "relative" and rounded corners. */
export const BorderBeam = () => <span aria-hidden="true" className="beam"><span /></span>

/** A still background of dots. One repeated tile, so it costs nothing while the AI is working. */
export function DotPattern() {
  const id = useId()
  return (
    <svg aria-hidden="true" className="dots pointer-events-none absolute inset-0 size-full">
      <defs><pattern id={id} width="20" height="20" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r="1.25" fill="currentColor" /></pattern></defs>
      <rect width="100%" height="100%" fill={`url(#${id})`} />
    </svg>
  )
}
