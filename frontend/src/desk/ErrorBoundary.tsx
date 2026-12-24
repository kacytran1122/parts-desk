import { Component, type ReactNode } from "react";

/**
 * Keeps the rest of the page when an inspection cannot be drawn, for example because the answer was none.
 * Without it, React would take the whole page away, and the way to a new inspection with it.
 */
export class ErrorBoundary extends Component<{ children: ReactNode }, { hasFailed: boolean }> {
  override state = { hasFailed: false };

  static getDerivedStateFromError() {
    return { hasFailed: true };
  }

  override render() {
    if (!this.state.hasFailed) return this.props.children;
    return <p className="panel" role="alert">This inspection cannot be shown. Reload the page, or start a new inspection.</p>;
  }
}
