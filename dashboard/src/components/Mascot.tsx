import { DEFAULT_MASCOT_VARIANT, mascotSrc, type MascotMood, type MascotVariant } from "@/lib/mascot";

interface MascotProps {
  mood?: MascotMood;
  variant?: MascotVariant;
  /** Edge length in pixels. */
  size?: number;
  /** Shows the drawing without motion, for example in dense lists and at small sizes. */
  still?: boolean;
  /** Text for screen readers. Leave empty when text next to Checky says the same. */
  label?: string;
}

/**
 * Checky. The drawing is an SVG file that animates itself, so a new variant needs no code change.
 * The page cannot pause motion inside an <img>, so `still` loads the copy without motion.
 */
export function Mascot({ mood = "calm", variant = DEFAULT_MASCOT_VARIANT, size = 64, still = false, label = "" }: MascotProps) {
  return (
    <span className="inline-block flex-none leading-none" style={{ width: size, height: size }}>
      {/* A plain img keeps the SVG files swappable and needs no image optimizer. */}
      {/* eslint-disable-next-line @next/next/no-img-element */}
      <img className="block size-full" src={mascotSrc(variant, mood, still)} width={size} height={size} alt={label} draggable={false} />
    </span>
  );
}
