// Checky, the mascot. The drawings are plain SVG files in public/checky/<variant>/<mood>.svg.

export const MASCOT_VARIANTS = ["a", "b", "c"] as const;
export type MascotVariant = (typeof MASCOT_VARIANTS)[number];

export const MASCOT_MOODS = ["calm", "attentive", "alarmed", "happy"] as const;
export type MascotMood = (typeof MASCOT_MOODS)[number];

/** Change this one constant to switch the mascot in the whole app. */
export const DEFAULT_MASCOT_VARIANT: MascotVariant = "a";

export const MASCOT_VARIANT_NAME: Record<MascotVariant, string> = {
  a: "Tick box",
  b: "Owl",
  c: "Magnifier",
};

export const MASCOT_VARIANT_IDEA: Record<MascotVariant, string> = {
  a: "A ticked checkbox with a face. The check mark is its crest.",
  b: "An owl whose brow is a check mark.",
  c: "A magnifying glass whose smile is a check mark.",
};

export const MASCOT_MOOD_MEANING: Record<MascotMood, string> = {
  calm: "Nothing needs attention.",
  attentive: "There is a finding to look at.",
  alarmed: "A finding needs action now.",
  happy: "Better than the last run.",
};

export function mascotSrc(variant: MascotVariant, mood: MascotMood): string {
  return `/checky/${variant}/${mood}.svg`;
}
