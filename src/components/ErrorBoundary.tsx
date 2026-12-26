import { Component, type ErrorInfo, type ReactNode } from 'react';

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  hasError: boolean;
  message: string;
}

export default class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  public state: ErrorBoundaryState = { hasError: false, message: '' };

  constructor(props: ErrorBoundaryProps) {
    super(props);
  }

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return {
      hasError: true,
      message: error?.message || 'Unexpected rendering error.',
    };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('UI ErrorBoundary caught error:', error, info.componentStack);
  }

  render() {
    const props = (this as unknown as { props: ErrorBoundaryProps }).props;
    if (this.state.hasError) {
      return (
        <div className="min-h-screen flex items-center justify-center p-6 bg-[var(--bg-canvas,#0b0d12)] text-[var(--text-primary,#f1f5f9)]">
          <div className="max-w-md w-full rounded-[var(--r-card,12px)] border border-[var(--border-hairline,rgba(255,255,255,0.12))] bg-[var(--bg-surface,#12161f)] p-6 space-y-4">
            <h1 className="text-base font-bold">Something went wrong</h1>
            <p className="text-xs text-[var(--text-secondary,#94a3b8)] leading-relaxed">
              This view hit an unexpected rendering error. Reloading usually resolves it without losing saved data.
            </p>
            {this.state.message && (
              <div className="text-[11px] font-mono rounded border border-[var(--border-hairline,rgba(255,255,255,0.1))] bg-black/20 px-3 py-2 break-words opacity-80">
                {this.state.message}
              </div>
            )}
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
                onClick={() => {
                  (this as unknown as { setState: (s: ErrorBoundaryState) => void }).setState({
                    hasError: false,
                    message: '',
                  });
                }}
                className="btn-secondary px-4 py-2 text-xs font-semibold"
              >
                Try again
              </button>
            </div>
          </div>
        </div>
      );
    }
    return props.children;
  }
}
