import { useState } from 'react';
import { Loader2, X } from 'lucide-react';
import { cn } from '@/lib/utils';
import type { DateRange } from '@/lib/api';

export const RANGE_OPTIONS: { key: DateRange; label: string }[] = [
  { key: '1m', label: '1 month' },
  { key: '3m', label: '3 months' },
  { key: '6m', label: '6 months' },
  { key: '1y', label: '1 year' },
];

interface Props {
  titles: string[];
  onConfirm: (range: DateRange) => void;
  onClose: () => void;
}

// Asked before every fetch of date-based data. Nothing is preselected on purpose.
export default function PeriodDialog({ titles, onConfirm, onClose }: Props) {
  const [range, setRange] = useState<DateRange | null>(null);
  const [busy, setBusy] = useState(false);

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      onClick={onClose}
      onKeyDown={(e) => e.key === 'Escape' && onClose()}
    >
      <div
        className="w-full max-w-sm rounded-2xl border border-white/10 bg-[#1a1714] p-5 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between">
          <div>
            <h3 className="text-lg font-bold">Select date range</h3>
            <p className="text-sm text-muted-foreground">
              How far back should Tally data be fetched for {titles.join(', ')}?
            </p>
          </div>
          <button onClick={onClose} className="rounded-md p-1 hover:bg-white/10" aria-label="Close">
            <X className="size-4" />
          </button>
        </div>

        <div className="mt-4 grid grid-cols-2 gap-2">
          {RANGE_OPTIONS.map((o) => (
            <button
              key={o.key}
              type="button"
              onClick={() => setRange(o.key)}
              className={cn(
                'rounded-xl border px-3 py-3 text-sm font-medium transition-colors',
                range === o.key ? 'border-btn-primary/60 bg-btn-primary/10' : 'border-white/10 hover:bg-white/5'
              )}
            >
              {o.label}
            </button>
          ))}
        </div>

        <div className="mt-5 flex justify-end gap-2">
          <button
            onClick={onClose}
            className="h-10 rounded-xl bg-white/[0.07] px-4 text-sm font-medium hover:bg-white/[0.12]"
          >
            Cancel
          </button>
          <button
            onClick={() => {
              if (!range) return;
              setBusy(true);
              onConfirm(range);
            }}
            disabled={!range || busy}
            className="inline-flex h-10 items-center gap-2 rounded-xl bg-btn-primary px-4 text-sm font-semibold text-black hover:opacity-90 disabled:opacity-50"
          >
            {busy && <Loader2 className="size-4 animate-spin" />}
            Fetch
          </button>
        </div>
      </div>
    </div>
  );
}
