import { ChevronDown, Loader2, Plug, Unplug } from 'lucide-react';
import { cn } from '@/lib/utils';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';

export type TallyConnState = 'connected' | 'connecting' | 'disconnected';

interface Props {
  state: TallyConnState;
  endpoint?: string;
  onConnect: () => void;
  onDisconnect: () => void;
}

const DOT: Record<TallyConnState, string> = {
  connected: 'bg-success pulse-ring',
  connecting: 'bg-amber-400 animate-pulse',
  disconnected: 'bg-danger',
};

const BADGE: Record<TallyConnState, string> = {
  connected: 'border-emerald-400/40 bg-emerald-500/15 text-emerald-300',
  connecting: 'border-amber-400/40 bg-amber-500/15 text-amber-300',
  disconnected: 'border-red-400/40 bg-red-500/15 text-red-300',
};

const card = 'rounded-2xl border border-white/10 bg-popover shadow-[0_12px_32px_-10px_rgba(0,0,0,0.7)]';

// Two floating cards: who/what you're connected to, then the actions.
export default function TallyStatus({
  state,
  endpoint,
  onConnect,
  onDisconnect,
}: Props) {
  const label = state === 'connected' ? 'Online' : state === 'connecting' ? 'Connecting…' : 'Offline';

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="secondary"
          aria-label={`Tally: ${label}`}
          className="h-11 rounded-full py-1 pl-1 pr-3 hover:bg-white/10 data-[state=open]:bg-white/10"
        >
          <span className="relative flex size-9 items-center justify-center rounded-full bg-white text-sm font-semibold text-black">
            T
            <span className={cn('absolute -bottom-0.5 -right-0.5 size-3.5 rounded-full border-2 border-[#1a1714]', DOT[state])} />
          </span>
          Tally
          <ChevronDown className="text-muted-foreground transition-transform duration-300 [[data-state=open]_&]:rotate-180" />
        </Button>
      </DropdownMenuTrigger>

      <DropdownMenuContent
        align="end"
        sideOffset={10}
        className="flex w-72 flex-col gap-2 border-0 bg-transparent p-0 shadow-none"
      >
        <div className={cn(card, 'flex items-center gap-3 p-2.5 pr-3')}>
          <span className="relative flex size-11 shrink-0 items-center justify-center rounded-full bg-white text-base font-semibold text-black">
            T
            <span className={cn('absolute -bottom-0.5 -right-0.5 size-3.5 rounded-full border-2 border-popover', DOT[state])} />
          </span>
          <div className="min-w-0 flex-1 leading-tight">
            <p className="font-semibold">Tally</p>
            <p className="truncate text-sm text-muted-foreground">
              {state === 'connected' && endpoint ? endpoint : 'Not connected'}
            </p>
          </div>
          <Badge variant="outline" className={cn('rounded-md px-2 py-0.5 text-xs font-semibold', BADGE[state])}>
            {label}
          </Badge>
        </div>

        <div className={cn(card, 'p-1.5')}>
          <div className="flex items-center justify-between py-0.5 pl-2.5">
            <span className="text-sm text-muted-foreground">
              {state === 'connected' ? 'Data stays on this machine' : 'Tally must be open'}
            </span>
            {state === 'connected' ? (
              <DropdownMenuItem
                onSelect={onDisconnect}
                className="h-9 cursor-pointer gap-2 rounded-lg border border-white/15 px-3.5 font-medium focus:bg-white/[0.07]"
              >
                <Unplug /> Disconnect
              </DropdownMenuItem>
            ) : (
              <DropdownMenuItem
                disabled={state === 'connecting'}
                onSelect={onConnect}
                className="h-9 cursor-pointer gap-2 rounded-lg border border-white/15 px-3.5 font-medium focus:bg-white/[0.07]"
              >
                {state === 'connecting' ? <Loader2 className="animate-spin" /> : <Plug />} Connect
              </DropdownMenuItem>
            )}
          </div>
        </div>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
