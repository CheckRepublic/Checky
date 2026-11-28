import type { Metadata } from "next";

import { Chip } from "@/components/Chip";
import { Mascot } from "@/components/Mascot";
import { MascotCallout } from "@/components/MascotCallout";
import { PageHeader } from "@/components/PageHeader";
import { Panel } from "@/components/Panel";
import {
  DEFAULT_MASCOT_VARIANT,
  MASCOT_MOOD_MEANING,
  MASCOT_MOODS,
  MASCOT_VARIANT_IDEA,
  MASCOT_VARIANT_NAME,
  MASCOT_VARIANTS,
} from "@/lib/mascot";

import styles from "./page.module.css";

export const metadata: Metadata = { title: "Checky gallery" };

export default function MascotGallery() {
  return (
    <div className="stack">
      <PageHeader
        eyebrow="Mascot"
        title="Three proposals for Checky"
        meta={
          <span>
            pick one and set DEFAULT_MASCOT_VARIANT in src/lib/mascot.ts, currently &quot;{DEFAULT_MASCOT_VARIANT}&quot;
          </span>
        }
      />

      <div className="grid">
        {MASCOT_VARIANTS.map((variant) => (
          <Panel
            key={variant}
            title={`Variant ${variant.toUpperCase()}: ${MASCOT_VARIANT_NAME[variant]}`}
            tag={MASCOT_VARIANT_IDEA[variant]}
            actions={variant === DEFAULT_MASCOT_VARIANT ? <Chip tone="det">default</Chip> : null}
          >
            <div className={styles.swatches}>
              {(["light", "dark"] as const).map((ground) => (
                <div key={ground} className={`${styles.swatch} ${styles[ground]}`}>
                  {MASCOT_MOODS.map((mood) => (
                    <figure key={mood} className={styles.figure}>
                      <Mascot variant={variant} mood={mood} size={112} label={`Variant ${variant}, ${mood}`} />
                      <figcaption>
                        <b>{mood}</b>
                        <span>{MASCOT_MOOD_MEANING[mood]}</span>
                      </figcaption>
                    </figure>
                  ))}
                </div>
              ))}
            </div>
            <div className={styles.use}>
              <div className={styles.small}>
                <span className="eyebrow">Small sizes</span>
                {MASCOT_MOODS.map((mood) => (
                  <Mascot key={mood} variant={variant} mood={mood} size={32} still />
                ))}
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
