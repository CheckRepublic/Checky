import type { Metadata } from "next";

import { Chip } from "@/components/Chip";
import { Mascot } from "@/components/Mascot";
import { MascotCallout } from "@/components/MascotCallout";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import {
  BRIEFING_MOODS,
  DEFAULT_MASCOT_VARIANT,
  MASCOT_MOOD_MEANING,
  MASCOT_MOODS,
  MASCOT_VARIANT_IDEA,
  MASCOT_VARIANT_NAME,
  MASCOT_VARIANTS,
  PAGE_MOODS,
  type MascotMood,
  type MascotVariant,
} from "@/lib/mascot";

import styles from "./page.module.css";

export const metadata: Metadata = { title: "Checky gallery" };

const GROUPS: { title: string; tag: string; moods: readonly MascotMood[] }[] = [
  { title: "Briefing moods", tag: "The backend picks one per briefing.", moods: BRIEFING_MOODS },
  { title: "Page states", tag: "The frontend picks one from the state of the page.", moods: PAGE_MOODS },
];

function Swatches({ variant, moods }: { variant: MascotVariant; moods: readonly MascotMood[] }) {
  return (
    <div className={styles.swatches}>
      {(["light", "dark"] as const).map((ground) => (
        <div key={ground} className={`${styles.swatch} ${styles[ground]}`}>
          {moods.map((mood) => (
            <figure key={mood} className={styles.figure}>
              <Mascot variant={variant} mood={mood} size={112} label={`Checky, ${mood}`} />
              <figcaption>
                <b>{mood}</b>
                <span>{MASCOT_MOOD_MEANING[mood]}</span>
              </figcaption>
            </figure>
          ))}
        </div>
      ))}
    </div>
  );
}

export default function MascotGallery() {
  return (
    <div className="stack">
      <PageHeader
        eyebrow="Mascot"
        title="Checky"
        meta={<span>drawings from scripts/build-checky.mjs, variant &quot;{DEFAULT_MASCOT_VARIANT}&quot;</span>}
      />

      <div className="grid">
        {MASCOT_VARIANTS.map((variant) => (
          <Panel
            key={variant}
            title={`Variant ${variant.toUpperCase()}: ${MASCOT_VARIANT_NAME[variant]}`}
            tag={MASCOT_VARIANT_IDEA[variant]}
            actions={variant === DEFAULT_MASCOT_VARIANT ? <Chip tone="det">default</Chip> : null}
          >
            {GROUPS.map((group) => (
              <section key={group.title} className={styles.group}>
                <h3 className={styles.groupTitle}>
                  {group.title} <span>{group.tag}</span>
                </h3>
                <Swatches variant={variant} moods={group.moods} />
              </section>
            ))}
            <div className={styles.use}>
              <div className={styles.small}>
                <span className="eyebrow">Small sizes, still</span>
                {MASCOT_MOODS.map((mood) => (
                  <Mascot key={mood} variant={variant} mood={mood} size={32} still />
                ))}
              </div>
              <div className={styles.small}>
                {MASCOT_MOODS.map((mood) => (
                  <Mascot key={mood} variant={variant} mood={mood} size={20} still />
                ))}
              </div>
              <MascotCallout
                variant={variant}
                mood="attentive"
                size={56}
                text="Cycle between lecture and exam over 14 references. In the app this sentence links to its note."
              />
            </div>
          </Panel>
        ))}
      </div>
    </div>
  );
}
