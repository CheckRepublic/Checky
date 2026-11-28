"use client";

import { usePathname } from "next/navigation";

import type { NavLink } from "@/lib/nav";

import { AppLink } from "./AppLink";
import styles from "./SideNav.module.css";

interface SideNavProps {
  /** Path of the repo start page, "/<repo>". */
  root: string;
  links: readonly NavLink[];
  /** The role of the login, when login is on. Shows the logout button. */
  session?: string | null;
}

/** Navigation of one repo. The links come from lib/nav.ts, already filtered by the data. */
export function SideNav({ root, links, session = null }: SideNavProps) {
  const pathname = usePathname();
  const isActive = (href: string) => (href === root ? pathname === root : pathname === href || pathname.startsWith(`${href}/`));

  return (
    <nav className={styles.nav} aria-label="Views">
      <span className={styles.group}>Views</span>
      {links.map((link) => (
        <AppLink key={link.id} href={link.href} className={styles.link} aria-current={isActive(link.href) ? "page" : undefined}>
          <span>{link.label}</span>
          {link.count !== null ? <span className={styles.count}>{link.count.toLocaleString("en-US")}</span> : null}
        </AppLink>
      ))}

      <span className={styles.group}>Who wrote a note</span>
      <ul className={styles.legend}>
        <li>
          <i className={styles.det} />
          deterministic
        </li>
        <li>
          <i className={styles.dm} />
          decision model
        </li>
        <li>
          <i className={styles.llm} />
          LLM
        </li>
      </ul>

      {session ? (
        <form method="post" action="/logout" className={styles.session}>
          <span className={styles.group}>Logged in: {session}</span>
          <button type="submit" className={styles.logout}>Log out</button>
        </form>
      ) : null}
    </nav>
  );
}
