import React from 'react';
import { RefreshCw, ShieldAlert } from 'lucide-react';
import { MessoraLogo } from './MessoraLogo';

interface State {
  hasError: boolean;
}

export class ErrorBoundary extends React.Component<{ children: React.ReactNode }, State> {
  state: State = { hasError: false };

  static getDerivedStateFromError(): State {
    return { hasError: true };
  }

  componentDidCatch(error: Error) {
    // Avoid printing sensitive state in production console
    if (import.meta.env.DEV) {
      console.error('Messora runtime error:', error);
    }
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="flex min-h-screen items-center justify-center bg-[#FAFBF9] px-4 py-12">
          <div className="w-full max-w-md space-y-5 rounded-3xl border border-slate-200 bg-white p-8 text-center shadow-lg">
            <div className="flex justify-center">
              <MessoraLogo variant="horizontal" surface="light" size="md" />
            </div>
            <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-amber-100 text-amber-800">
              <ShieldAlert className="h-6 w-6" />
            </div>
            <div className="space-y-1.5">
              <h1 className="text-xl font-extrabold text-[#0F3D2E]">Something went sideways</h1>
              <p className="text-sm text-slate-600">
                An unexpected error interrupted this screen. Your saved orders and meal passes are safe on Messora.
              </p>
            </div>
            <div className="flex flex-col gap-2.5 sm:flex-row">
              <button
                type="button"
                onClick={() => window.location.reload()}
                className="inline-flex min-h-[48px] flex-1 items-center justify-center gap-2 rounded-xl bg-[#15803D] px-5 text-sm font-bold text-white hover:bg-[#0F3D2E]"
              >
                <RefreshCw className="h-4 w-4" />
                <span>Reload Messora</span>
              </button>
              <a
                href="/"
                className="inline-flex min-h-[48px] flex-1 items-center justify-center rounded-xl border border-slate-300 bg-white px-5 text-sm font-bold text-slate-800 hover:bg-slate-50"
              >
                Go Home
              </a>
            </div>
          </div>
        </div>
      );
    }
    return this.props.children;
  }
}
