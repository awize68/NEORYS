import { Component, type ReactNode } from "react";

/** Filet de sécurité : si un écran plante, on affiche un message lisible (et l'erreur, pour la signaler)
 * au lieu d'une page blanche ; le menu reste utilisable. */
export class ErrorBoundary extends Component<{ children: ReactNode; resetKey?: string }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidUpdate(prev: { resetKey?: string }) {
    if (prev.resetKey !== this.props.resetKey && this.state.error) this.setState({ error: null });
  }

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="rounded-lg border border-rose-200 bg-rose-50 p-4 text-sm text-rose-900">
        <p className="font-medium">Cet écran a rencontré un problème.</p>
        <p className="mt-1">Recharge la page. Si le problème revient, signale ce message :</p>
        <pre className="mt-2 whitespace-pre-wrap rounded bg-white/70 p-2 font-mono text-xs">{this.state.error.message}</pre>
        <button type="button" onClick={() => window.location.reload()} className="mt-3 rounded-md bg-rose-600 px-3 py-1.5 font-medium text-white hover:bg-rose-700">
          Recharger la page
        </button>
      </div>
    );
  }
}
