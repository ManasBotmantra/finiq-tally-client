import type { ReactNode } from 'react';
import { AlertTriangle, CheckCircle2, CircleDashed, Eye, Loader2, RefreshCw, XCircle } from 'lucide-react';
import { cn, formatDateTime } from '@/lib/utils';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';

export type CardState = 'configured' | 'stale' | 'empty' | 'fetching' | 'failed';

const STYLES: Record<CardState, { box: string; badge: string; label: string; icon: ReactNode }> = {
  configured: {
    box: 'border-emerald-500/30 bg-emerald-500/[0.06]',
    badge: 'border-emerald-500/30 bg-emerald-500/15 text-emerald-400',
    label: 'Configured',
    icon: <CheckCircle2 />,
  },
  stale: {
    box: 'border-amber-500/40 bg-amber-500/[0.07]',
    badge: 'border-amber-500/30 bg-amber-500/15 text-amber-400',
    label: 'Re-configure',
    icon: <AlertTriangle />,
  },
  empty: {
    box: '',
    badge: 'border-white/10 bg-white/10 text-muted-foreground',
    label: 'Not fetched',
    icon: <CircleDashed />,
  },
  fetching: {
    box: 'border-sky-500/30',
    badge: 'border-sky-500/30 bg-sky-500/15 text-sky-400',
    label: 'Fetching…',
    icon: <Loader2 className="animate-spin" />,
  },
  failed: {
    box: 'border-red-500/40',
    badge: 'border-red-500/30 bg-red-500/15 text-red-400',
    label: 'Failed',
    icon: <XCircle />,
  },
};

interface Props {
  icon: ReactNode;
  title: string;
  state: CardState;
  fetchedAt?: string | null;
  count?: number | null;
  countLabel?: string;
  /** Date range the data was fetched for, e.g. "Last 3 months". */
  period?: string;
  error?: string | null;
  onView?: () => void;
  viewDisabled?: boolean;
  onRefresh?: () => void;
  refreshing?: boolean;
  refreshDisabled?: boolean;
  /** Position in the grid, for the staggered entrance. */
  index?: number;
}

export default function DatasetCard({
  icon,
  title,
  state,
  fetchedAt,
  count,
  countLabel,
  period,
  error,
  onView,
  viewDisabled,
  onRefresh,
  refreshing,
  refreshDisabled,
  index = 0,
}: Props) {
  const s = STYLES[state];
  const hasCount = fetchedAt && count != null;
  return (
    <div
      style={{ '--i': index } as React.CSSProperties}
      className={cn(
        'panel-inner rise-in flex flex-col p-5 transition-[border-color,background-color,transform,box-shadow] duration-300 ease-out',
        'hover:-translate-y-0.5 hover:shadow-[0_10px_30px_-12px_rgba(0,0,0,0.6)]',
        s.box
      )}
    >
      <div className="flex items-start justify-between">
        <p className="section-label">{title}</p>
        <div className="flex size-11 items-center justify-center rounded-xl bg-white/[0.06] text-primary">{icon}</div>
      </div>

      <p className="mt-1 text-3xl font-bold leading-none tabular-nums">
        {hasCount ? count!.toLocaleString() : '—'}
        {hasCount && countLabel && (
          <span className="ml-2 text-sm font-normal text-muted-foreground">{countLabel}</span>
        )}
      </p>

      <p className="mt-3 text-sm text-muted-foreground">
        {fetchedAt ? `Last fetched ${formatDateTime(fetchedAt)}` : 'Never fetched'}
      </p>
      {period && fetchedAt && <p className="mt-1 text-xs text-muted-foreground">{period}</p>}
      {error && <p className="mt-2 text-xs text-destructive">{error}</p>}

      <div className="mt-5 flex flex-wrap items-center gap-2">
        {state !== 'configured' && (
          <Badge variant="outline" className={cn('gap-1 rounded-full px-2.5 py-1 text-xs', s.badge)}>
            {s.icon}
            {s.label}
          </Badge>
        )}
        {onView && (
          <Button variant="secondary" size="sm" onClick={onView} disabled={viewDisabled} className="ml-auto">
            <Eye /> View
          </Button>
        )}
        {onRefresh && (
          <Tooltip>
            <TooltipTrigger asChild>
              <span>
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={onRefresh}
                  disabled={refreshDisabled}
                  className={cn(state === 'stale' && 'bg-amber-500/20 text-amber-300 hover:bg-amber-500/30')}
                >
                  <RefreshCw className={cn(refreshing && 'animate-spin')} />
                  {state === 'stale' ? 'Re-configure' : 'Refresh'}
                </Button>
              </span>
            </TooltipTrigger>
            <TooltipContent>Re-fetch this from Tally</TooltipContent>
          </Tooltip>
        )}
      </div>
    </div>
  );
}
