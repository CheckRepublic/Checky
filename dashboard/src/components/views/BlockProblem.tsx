import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";

import { Mascot } from "../Mascot";

interface BlockProblemProps {
  /** Name of the component as the spec wrote it. */
  component: string;
  /** "unknown": the catalog has no such component. "invalid": the block cannot be drawn. */
  kind: "unknown" | "invalid";
  reason?: string;
}

/** The compact warning that stands in for a block that cannot be drawn, Checky looking sorry beside it. */
export function BlockNotice({ title, component, reason }: { title: string; component: string; reason: string }) {
  return (
    // role="note", not the Alert default "alert": a broken block is no reason to interrupt a screen reader.
    <Alert variant="warning" role="note" className="flex items-center gap-3 py-2">
      <Mascot mood="oops" size={32} />
      <div className="flex min-w-0 flex-col gap-0.5">
        <AlertTitle className="flex flex-wrap items-baseline gap-x-2 text-[13px]">
          {title}
          <code className="text-xs font-normal text-muted-foreground">{component}</code>
        </AlertTitle>
        <AlertDescription className="text-[13px]">{reason}</AlertDescription>
      </div>
    </Alert>
  );
}

/** The visible box in place of a block that cannot be drawn. The rest of the view stays. */
export function BlockProblem({ component, kind, reason }: BlockProblemProps) {
  return (
    <BlockNotice
      title={kind === "unknown" ? "Unknown component" : "Block not drawn"}
      component={component || "(no name)"}
      reason={reason ?? (kind === "unknown" ? "The view catalog has no component with this name. The block is skipped." : "The block of the view spec cannot be used.")}
    />
  );
}
