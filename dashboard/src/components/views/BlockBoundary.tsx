"use client";

import { Component, type ReactNode } from "react";

import { Mascot } from "../Mascot";

import styles from "./views.module.css";

interface Props {
  component: string;
  children: ReactNode;
}

/** Catches an error inside one block, so a broken block never takes the page down. */
export class BlockBoundary extends Component<Props, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className={styles.problem} role="note">
        <Mascot mood="oops" size={36} />
        <div className={styles.problemBody}>
          <span className={styles.problemTitle}>
            Block not drawn
            <code>{this.props.component}</code>
          </span>
          <span className={styles.problemReason}>This block failed while it was drawn. The other blocks are not affected.</span>
        </div>
      </div>
    );
  }
}
