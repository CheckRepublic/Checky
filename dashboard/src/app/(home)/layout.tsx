import type { ReactNode } from "react";

import { Footer } from "@/components/Footer";
import { TopBar } from "@/components/TopBar";

// No <main> here: the start page draws its hero in the full window width, right under the bar,
// so each page of this group renders its own <main>.
export default function HomeLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <TopBar />
      {children}
      <Footer />
    </>
  );
}
