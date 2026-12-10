import { useEffect, useState } from 'react';
import { Copy, Loader2, X } from 'lucide-react';

const MAX_CHARS = 300_000; // keep the browser responsive on very large ledgers

interface Props {
  title: string;
  subtitle?: string;
  /** Resolves to the text to display. */
  load: () => Promise<string>;
  onClose: () => void;
}

export default function ViewDialog({ title, subtitle, load, onClose }: Props) {
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    load()
      .then((t) => !cancelled && setText(t))
      .catch((e: Error) => !cancelled && setError(e.message));
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => {
      cancelled = true;
      window.removeEventListener('keydown', onKey);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const truncated = text !== null && text.length > MAX_CHARS;
  const shown = text === null ? '' : truncated ? text.slice(0, MAX_CHARS) : text;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-6"
      onClick={onClose}
    >
      <div
        className="flex max-h-full w-full max-w-4xl flex-col rounded-xl border border-border bg-card"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between border-b border-border px-5 py-3">
          <div>
            <h2 className="font-semibold">{title}</h2>
            {subtitle && <p className="text-xs text-muted-foreground">{subtitle}</p>}
          </div>
          <div className="flex items-center gap-2">
            {text !== null && (
              <button
                onClick={() => navigator.clipboard.writeText(text)}
                className="inline-flex items-center gap-1.5 rounded-md border border-border px-2.5 py-1.5 text-xs hover:bg-accent"
              >
                <Copy className="size-3.5" /> Copy
              </button>
            )}
            <button onClick={onClose} className="rounded-md p-1.5 hover:bg-accent" aria-label="Close">
              <X className="size-4" />
            </button>
          </div>
        </div>
        <div className="min-h-0 flex-1 overflow-auto p-5">
          {error ? (
            <p className="text-sm text-red-400">{error}</p>
          ) : text === null ? (
            <Loader2 className="size-5 animate-spin text-muted-foreground" />
          ) : (
            <pre className="whitespace-pre-wrap break-words font-mono text-xs leading-relaxed">
              {shown}
            </pre>
          )}
          {truncated && (
            <p className="mt-3 text-xs text-amber-400">
              Showing the first {MAX_CHARS.toLocaleString()} characters. Export the ZIP for the full file.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
