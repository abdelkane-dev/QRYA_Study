"use client";

import { LazyMotion, MotionConfig, domAnimation } from "motion/react";

/** Charge seulement les fonctions d'animation utiles et respecte prefers-reduced-motion. */
export function MotionProvider({ children }: { children: React.ReactNode }) {
  return (
    <MotionConfig reducedMotion="user">
      <LazyMotion features={domAnimation} strict>
        {children}
      </LazyMotion>
    </MotionConfig>
  );
}
