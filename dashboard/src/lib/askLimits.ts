// Limits of the question field. No server code here: the form in the browser uses them too.

export const MAX_QUESTION_LENGTH = 500;

// Below the 100 seconds Cloudflare waits for an answer, so a slow question ends with a message and not a 524.
export const ASK_TIMEOUT_SECONDS = 90;

// Checky's chat gives up on the full answer sooner and answers quickly from the page instead (docs/adr/0310):
// 45 s plus the quick answer stays well below the 100 s of Cloudflare.
export const CHAT_TIMEOUT_SECONDS = 45;

/** Removes control characters and surrounding space. The text stays one line. */
export function cleanQuestion(value: unknown): string {
  if (typeof value !== "string") return "";
  return value.replace(/[\u0000-\u001f\u007f]+/g, " ").replace(/\s+/g, " ").trim();
}

/** Says why a question cannot be sent, or null when it can. */
export function questionProblem(text: string): string | null {
  if (text.length === 0) return "Type a question first.";
  if (text.length > MAX_QUESTION_LENGTH) return `A question has at most ${MAX_QUESTION_LENGTH} characters. This one has ${text.length}.`;
  // The text is passed to the command as one argument. A leading dash would read as an option there.
  if (text.startsWith("-")) return "A question cannot start with a dash.";
  return null;
}
