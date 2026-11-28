"use server";

import { revalidatePath } from "next/cache";

import { getFinding } from "@/lib/findings";
import { setDismissal, triageKey } from "@/lib/triage";
import { currentViewer } from "@/lib/viewer";

const MAX_REASON = 500;

// The role is checked here, not only by hiding the buttons: an action can be called without the page.
async function findingFor(repo: string, id: string) {
  const viewer = await currentViewer();
  if (viewer?.role !== "admin") throw new Error("Only an admin login can triage findings.");
  const finding = await getFinding(repo, id);
  if (!finding) throw new Error("This finding is not in the export.");
  return finding;
}

export async function dismissFinding(repo: string, id: string, form: FormData): Promise<void> {
  const finding = await findingFor(repo, id);
  const reason = String(form.get("reason") ?? "").trim().slice(0, MAX_REASON);
  setDismissal(repo, triageKey(finding), { at: new Date().toISOString(), reason });
  revalidatePath("/", "layout");
}

export async function restoreFinding(repo: string, id: string): Promise<void> {
  const finding = await findingFor(repo, id);
  setDismissal(repo, triageKey(finding), null);
  revalidatePath("/", "layout");
}
