import type { ReactNode } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  CircleDashed,
  Eye,
  Loader2,
  RefreshCw,
  XCircle,
} from 'lucide-react';
import { cn, formatDateTime } from '@/lib/utils';

export type CardState = 'configured' | 'stale' | 'empty' | 'fetching' | 'failed';

const STYLES: Record<CardState, { box: string; badge: string; label: string; icon: ReactNode }> = {
  configured: {
    box: 'border-emerald-500/30 bg-emerald-500/[0.06]',
    badge: 'bg-emerald-500/15 text-emerald-400',
    label: 'Configured',
    icon: <CheckCircle2 className="size-3.5" />,
  },
  stale: {
    box: 'border-amber-500/40 bg-amber-500/[0.07]',
    badge: 'bg-amber-500/15 text-amber-400',
    label: 'Re-configure',
    icon: <AlertTriangle className="size-3.5" />,
  },
  empty: {
    box: '',
    badge: 'bg-white/10 text-muted-foreground',
    label: 'Not fetched',
    icon: <CircleDashed className="size-3.5" />,
  },
  fetching: {
    box: 'border-sky-500/30',
    badge: 'bg-sky-500/15 text-sky-400',
    label: 'Fetching…',
    icon: <Loader2 className="size-3.5 animate-spin" />,
  },
  failed: {
    box: 'border-red-500/40',
    badge: 'bg-red-500/15 text-red-400',
    label: 'Failed',
    icon: <XCircle className="size-3.5" />,
  },
};

interface Props {
  icon: ReactNode;
  title: string;
  description?: string;
  state: CardState;
  fetchedAt?: string | null;
  count?: number | null;
  countLabel?: string;
  /** Date range the data was fetched for, e.g. "Last 3 months". */
  period?: string;
  error?: string | null;
  /** Never shown as configured: amber with a "Not configured" badge (history cards). */
  amber?: boolean;
  /** Fixed text instead of the fetched-at line (for hardcoded cards). */
  note?: string;
  /** When set, a View button is shown. */
  onView?: () => void;
  viewDisabled?: boolean;
  /** When set, a Refresh button re-fetches just this card from Tally. */
  onRefresh?: () => void;
  refreshing?: boolean;
  refreshDisabled?: boolean;
}

const btn =
  'inline-flex items-center gap-1.5 rounded-lg bg-white/[0.07] px-3 py-1.5 text-xs font-medium hover:bg-white/[0.12] disabled:cursor-not-allowed disabled:opacity-40';

export default function DatasetCard({
  icon,
  title,
  description,
  state,
  fetchedAt,
  count,
  countLabel,
  period,
  error,
  amber,
  note,
  onView,
  viewDisabled,
  onRefresh,
  refreshing,
  refreshDisabled,
}: Props) {
  const base = STYLES[state];
  // Amber cards are never "Configured": same amber look, labelled "Not configured".
  const s =
    amber && state === 'configured'
      ? {
          ...base,
          box: STYLES.stale.box,
          badge: STYLES.stale.badge,
          label: 'Not configured',
          icon: STYLES.stale.icon,
        }
      : base;
  const hasCount = !note && fetchedAt && count != null;
  return (
    <div className={cn('panel-inner flex flex-col p-5 transition-colors', s.box)}>
      <div className="flex items-start justify-between">
        <p className="section-label">{title}</p>
        <div className="flex size-11 items-center justify-center rounded-xl bg-white/[0.06]">{icon}</div>
      </div>

      <p className="mt-1 text-3xl font-bold leading-none">
        {hasCount ? count : '—'}
        {hasCount && countLabel && (
          <span className="ml-2 text-sm font-normal text-muted-foreground">{countLabel}</span>
        )}
      </p>

      {description && <p className="mt-3 text-sm text-muted-foreground">{description}</p>}
      <p className="mt-3 text-sm text-muted-foreground">
        {note ?? (fetchedAt ? `Last fetched ${formatDateTime(fetchedAt)}` : 'Never fetched')}
      </p>
      {period && fetchedAt && <p className="mt-1 text-xs text-muted-foreground">{period}</p>}
      {error && <p className="mt-2 text-xs text-red-400">{error}</p>}

      <div className="mt-5 flex flex-wrap items-center gap-2">
        {state !== 'configured' && (
          <span
            className={cn(
              'inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-medium',
              s.badge
            )}
          >
            {s.icon}
            {s.label}
          </span>
        )}
        {onView && (
          <button onClick={onView} disabled={viewDisabled} className={cn(btn, 'ml-auto')}>
            <Eye className="size-3.5" />
            View
          </button>
        )}
        {onRefresh && (
          <button
            onClick={onRefresh}
            disabled={refreshDisabled}
            title="Re-fetch this from Tally"
            className={cn(btn, state === 'stale' && 'bg-amber-500/20 text-amber-300 hover:bg-amber-500/30')}
          >
            <RefreshCw className={cn('size-3.5', refreshing && 'animate-spin')} />
            {state === 'stale' ? 'Re-configure' : 'Refresh'}
          </button>
        )}
      </div>
    </div>
  );
}
