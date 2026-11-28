import { AppLink } from "@/components/AppLink";
import { EmptyState } from "@/components/EmptyState";
import { TopBar } from "@/components/TopBar";

import shell from "./shell.module.css";

export default function NotFound() {
  return (
    <>
      <TopBar />
      <main className={shell.wide}>
        <EmptyState title="This page does not exist" mood="attentive">
          <p>
            The address matches no repository and no view. <AppLink href="/">Go to the repositories</AppLink>.
          </p>
        </EmptyState>
      </main>
    </>
  );
}
