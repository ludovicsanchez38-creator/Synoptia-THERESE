import { useSyncExternalStore } from 'react';
import { motion } from 'framer-motion';
import { Bot, Sparkles } from '../../lib/icones';
import { useAccessibilityStore } from '../../stores/accessibilityStore';

const preferenceSysteme = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
function suivrePreferenceSysteme(onChange: () => void) {
  const preference = window.matchMedia('(prefers-reduced-motion: reduce)');
  preference.addEventListener('change', onChange);
  return () => preference.removeEventListener('change', onChange);
}

export function TypingIndicator() {
  const preferenceApp = useAccessibilityStore((state) => state.reduceMotion);
  const preferenceOS = useSyncExternalStore(suivrePreferenceSysteme, preferenceSysteme, () => false);
  const reduceMotion = preferenceApp || preferenceOS;
  const pointClassName = 'w-2 h-2 bg-accent-cyan rounded-full shadow-[0_0_8px_rgba(34,211,238,0.5)]';
  return (
    <motion.div
      initial={reduceMotion ? false : { opacity: 0, y: 10 }}
      animate={{ opacity: 1, y: 0 }}
      exit={reduceMotion ? { opacity: 1, y: 0 } : { opacity: 0, y: -10 }}
      transition={reduceMotion ? { duration: 0 } : undefined}
      className="flex gap-3"
    >
      {/* Avatar with glow */}
      <div className="w-8 h-8 rounded-md bg-accent-tint text-accent-cyan-ink flex items-center justify-center flex-shrink-0 shadow-[0_0_12px_rgba(34,211,238,0.3)]">
        <Bot className="w-4 h-4" />
      </div>

      {/* Typing indicator with premium styling */}
      <div className="bg-surface-elevated border border-border hover:border-accent-cyan/20 rounded-md px-4 py-3 shadow-[0_4px_12px_rgba(0,0,0,0.2)] transition-all">
        <div className="flex items-center gap-2">
          <Sparkles className="w-3 h-3 text-accent-cyan-ink" />
          <div className="flex items-center gap-1.5">
            {/* MotionConfig neutralise les transformations, pas l'opacité.
                B-937 : de vrais éléments statiques évitent toute pulsation. */}
            {[0, 1, 2].map((i) => reduceMotion ? (
              <div key={i} className={pointClassName} />
            ) : (
              <motion.div
                key={i}
                className={pointClassName}
                animate={{
                  y: [0, -8, 0],
                  opacity: [0.4, 1, 0.4],
                  scale: [1, 1.2, 1],
                }}
                transition={{
                  duration: 0.8,
                  repeat: Infinity,
                  delay: i * 0.15,
                  ease: 'easeInOut',
                }}
              />
            ))}
          </div>
          <span className="text-xs text-text-muted ml-1">Réflexion...</span>
        </div>
      </div>
    </motion.div>
  );
}
