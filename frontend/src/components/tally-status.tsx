import { useEffect, useRef, useState } from 'react';
import { ChevronDown, Loader2, Plug, Unplug } from 'lucide-react';
import { cn } from '@/lib/utils';

export type TallyConnState = 'connected' | 'connecting' | 'disconnected';

interface Props {
  state: TallyConnState;
  endpoint?: string;
  onConnect: () => void;
  onDisconnect: () => void;
}

const DOT: Record<TallyConnState, string> = {
  connected: 'bg-success',
  connecting: 'bg-amber-400 animate-pulse',
  disconnected: 'bg-danger',
};

// Profile-style button: "T" avatar with a status dot (green online, red offline).
// Clicking it opens a small menu with Connect or Disconnect.
export default function TallyStatus({ state, endpoint, onConnect, onDisconnect }: Props) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false);
    document.addEventListener('mousedown', onDown);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onDown);
      document.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const label =
    state === 'connected' ? 'Online' : state === 'connecting' ? 'Connecting…' : 'Not connected';

  return (
    <div ref={ref} className="relative">
      <button
        onClick={() => setOpen((v) => !v)}
        title={`Tally: ${label}`}
        aria-label={`Tally: ${label}`}
        className="flex items-center gap-2 rounded-full bg-white/5 py-1 pl-1 pr-3 text-sm font-medium hover:bg-white/10"
      >
        <span className="relative flex size-9 items-center justify-center rounded-full bg-white text-sm font-semibold text-black">
          T
          <span
            className={cn(
              'absolute -bottom-0.5 -right-0.5 size-3.5 rounded-full border-2 border-[#1a1714]',
              DOT[state]
            )}
          />
        </span>
        Tally
        <ChevronDown className="size-4 text-muted-foreground" />
      </button>

      {open && (
        <div className="absolute right-0 top-14 z-40 w-64 rounded-xl border border-white/10 bg-[#1a1714] p-1 text-left shadow-xl">
          <div className="px-3 py-2">
            <p className="text-sm font-medium">Tally</p>
            <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
              <span className={cn('size-2 rounded-full', DOT[state])} />
              {label}
              {state === 'connected' && endpoint ? ` · ${endpoint}` : ''}
            </p>
          </div>
          <div className="my-1 border-t border-border" />
          {state === 'connected' ? (
            <button
              onClick={() => {
                setOpen(false);
                onDisconnect();
              }}
              className="flex w-full items-center gap-2 rounded-md px-3 py-2 text-sm hover:bg-accent"
            >
              <Unplug className="size-4" />
              Disconnect
            </button>
          ) : (
            <button
              disabled={state === 'connecting'}
              onClick={() => {
                setOpen(false);
                onConnect();
              }}
              className="flex w-full items-center gap-2 rounded-md px-3 py-2 text-sm hover:bg-accent disabled:opacity-60"
            >
              {state === 'connecting' ? (
                <Loader2 className="size-4 animate-spin" />
              ) : (
                <Plug className="size-4" />
              )}
              Connect
            </button>
          )}
        </div>
      )}
    </div>
  );
}
