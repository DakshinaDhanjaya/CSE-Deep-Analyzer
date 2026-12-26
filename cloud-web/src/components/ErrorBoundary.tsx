import { Component, type ErrorInfo, type ReactNode } from 'react';

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
}

export default class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { hasError: false };

  static getDerivedStateFromError(): ErrorBoundaryState {
    return { hasError: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('View error:', error, info.componentStack);
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="min-h-screen flex items-center justify-center p-6 bg-[var(--bg-canvas,#06070a)] text-[var(--text-primary,#f8fafc)]">
          <div className="max-w-md w-full rounded-2xl border border-[var(--border-subtle,rgba(255,255,255,0.12))] bg-[var(--bg-surface,#11141c)] p-6 space-y-4">
            <h1 className="text-base font-bold">Something went wrong</h1>
            <p className="text-xs text-[var(--text-secondary,#94a3b8)] leading-relaxed">
              This view encountered an unexpected error. Please reload to continue viewing CSE market research.
            </p>
            <div className="flex gap-2">
              <button
                type="button"
                onClick={() => window.location.reload()}
                className="btn-primary px-4 py-2 text-xs font-semibold"
              >
                Reload view
              </button>
              <button
                type="button"
                onClick={() => this.setState({ hasError: false })}
                className="px-4 py-2 rounded-[var(--radius-control,10px)] border border-[var(--border-subtle,rgba(255,255,255,0.15))] text-xs font-semibold"
              >
                Try again
              </button>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
