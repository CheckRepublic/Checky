import type { ReactNode } from "react";

import { TopBar } from "@/components/TopBar";

import shell from "../shell.module.css";

export default function HomeLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <TopBar />
      <main className={shell.wide}>{children}</main>
    </>
  );
}
