"use client";

import { Component, type ReactNode } from "react";

import { BlockNotice } from "./BlockProblem";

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
    return <BlockNotice title="Block not drawn" component={this.props.component} reason="This block failed while it was drawn. The other blocks are not affected." />;
  }
}
