import { AppLink } from "@/components/AppLink";
import { EmptyState } from "@/components/EmptyState";
import { shellMain } from "@/components/shell";
import { TopBar } from "@/components/TopBar";
import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <>
      <TopBar />
      <main className={shellMain}>
        <EmptyState
          title="Page not found"
          mood="confused"
          action={
            <Button asChild>
              <AppLink href="/">Back to the repositories</AppLink>
            </Button>
          }
        >
          <p>The address matches no repository and no view. It may have moved, or the link has a typo.</p>
        </EmptyState>
      </main>
    </>
  );
}
