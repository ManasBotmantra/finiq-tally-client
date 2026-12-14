import { useState } from 'react';
import { Check, Download, Loader2, X } from 'lucide-react';
import { cn, formatDateTime } from '@/lib/utils';

export interface ExportItem {
  key: string;
  title: string;
  fetchedAt?: string | null;
  count?: number | null;
  countLabel: string;
}

interface Props {
  company: string;
  items: ExportItem[];
  exporting: boolean;
  onExport: (keys: string[]) => void;
  onClose: () => void;
}

// Pick which datasets go into the ZIP. Everything that has data starts selected.
export default function ExportDialog({ company, items, exporting, onExport, onClose }: Props) {
  const available = items.filter((i) => i.fetchedAt);
  const [selected, setSelected] = useState<string[]>(available.map((i) => i.key));

  const toggle = (key: string) =>
    setSelected((s) => (s.includes(key) ? s.filter((k) => k !== key) : [...s, key]));

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      onClick={onClose}
      onKeyDown={(e) => e.key === 'Escape' && onClose()}
    >
      <div
        className="w-full max-w-md rounded-2xl border border-white/10 bg-[#1a1714] p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between">
          <div>
            <h3 className="text-lg font-bold">Export ZIP</h3>
            <p className="text-sm text-muted-foreground">{company}</p>
          </div>
          <button onClick={onClose} className="rounded-md p-1 hover:bg-white/10" aria-label="Close">
            <X className="size-4" />
          </button>
        </div>

        <ul className="mt-4 space-y-2">
          {items.map((i) => {
            const has = !!i.fetchedAt;
            const on = selected.includes(i.key);
            return (
              <li key={i.key}>
                <button
                  type="button"
                  disabled={!has}
                  onClick={() => toggle(i.key)}
                  className={cn(
                    'flex w-full items-center gap-3 rounded-xl border px-3 py-3 text-left transition-colors',
                    on ? 'border-btn-primary/60 bg-btn-primary/10' : 'border-white/10 hover:bg-white/5',
                    !has && 'cursor-not-allowed opacity-50 hover:bg-transparent'
                  )}
                >
                  <span
                    className={cn(
                      'flex size-5 shrink-0 items-center justify-center rounded border',
                      on ? 'border-btn-primary bg-btn-primary text-black' : 'border-white/30'
                    )}
                  >
                    {on && <Check className="size-3.5" />}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-2 text-sm font-medium">
                      {i.title}
                      <span className="rounded bg-white/10 px-1.5 py-0.5 text-[10px] font-semibold tracking-wide text-muted-foreground">
                        XML
                      </span>
                    </span>
                    <span className="block text-xs text-muted-foreground">
                      {has
                        ? `${i.count ?? 0} ${i.countLabel} · fetched ${formatDateTime(i.fetchedAt)}`
                        : 'Not fetched yet'}
                    </span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>

        <div className="mt-5 flex justify-end gap-2">
          <button
            onClick={onClose}
            className="h-10 rounded-xl bg-white/[0.07] px-4 text-sm font-medium hover:bg-white/[0.12]"
          >
            Cancel
          </button>
          <button
            onClick={() => onExport(selected)}
            disabled={!selected.length || exporting}
            className="inline-flex h-10 items-center gap-2 rounded-xl bg-btn-primary px-4 text-sm font-semibold text-black hover:opacity-90 disabled:opacity-50"
          >
            {exporting ? <Loader2 className="size-4 animate-spin" /> : <Download className="size-4" />}
            Export {selected.length} {selected.length === 1 ? 'file' : 'files'}
          </button>
        </div>
      </div>
    </div>
  );
}
