import { isRecord, list, num, str } from "./payload";
import type { Level, Note } from "./types";

/**
 * A note from JSON that did not come through the export files, for example the output of
 * "checky ask". Same shape and defaults as the notes board.ts reads. Returns null without an id.
 */
export function noteFromJson(raw: unknown): Note | null {
  if (!isRecord(raw) || typeof raw.id !== "string" || raw.id.length === 0) return null;
  const level = num(raw.level) ?? 0;
  return {
    id: raw.id,
    kind: str(raw.kind, "unknown"),
    schema_version: num(raw.schema_version) ?? 0,
    level: (level >= 0 && level <= 4 ? Math.trunc(level) : 0) as Level,
    summary: str(raw.summary),
    subject: list(raw.subject)
      .filter(isRecord)
      .map((subject) => ({ type: str(subject.type), ref: str(subject.ref) })),
    time_model: str(raw.time_model, "state") as Note["time_model"],
    valid_from: str(raw.valid_from),
    valid_to: typeof raw.valid_to === "string" ? raw.valid_to : null,
    recorded_at: str(raw.recorded_at),
    status: str(raw.status, "active") as Note["status"],
    confidence: num(raw.confidence),
    payload: isRecord(raw.payload) ? raw.payload : {},
    locator: isRecord(raw.locator) ? (raw.locator as Note["locator"]) : null,
    frame: str(raw.frame),
    finding_key: typeof raw.finding_key === "string" ? raw.finding_key : null,
    thinker: str(raw.thinker),
    has_attachment: raw.has_attachment === true,
    current: raw.current !== false,
    payload_omitted: raw.payload_omitted === true,
    omitted_sources: null,
  };
}
