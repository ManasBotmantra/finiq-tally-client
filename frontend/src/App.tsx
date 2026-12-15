import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import {
  BookOpen,
  Building2,
  Download,
  History,
  Loader2,
  Plug,
  RefreshCw,
  Clock,
} from 'lucide-react';
import { toast } from 'sonner';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Progress } from '@/components/ui/progress';
import { Skeleton } from '@/components/ui/skeleton';
import ExportDialog from '@/components/export-dialog';
import PeriodDialog from '@/components/period-dialog';
import ViewDialog from '@/components/view-dialog';
import TallyStatus from '@/components/tally-status';
import CompanySelect from '@/components/company-select';
import DatasetCard, { type CardState } from '@/components/dataset-card';
import {
  connectTally,
  downloadZip,
  fetchDatasets,
  getDatasetText,
  getStatus,
  type DatasetKey,
  type DateRange,
  type DateSelection,
  type DatasetMap,
} from '@/lib/api';
import { formatDateTime } from '@/lib/utils';
import logoWhite from '@/assets/logo_white.png';
import logo from '@/assets/logo.png';

const STALE_AFTER_MS = 7 * 24 * 60 * 60 * 1000;
const ALL_KEYS: DatasetKey[] = ['ledger_master', 'bank_statement_history', 'purchase_history_ledger'];

// What each dataset card looks like.
const CARD_META: Record<
  DatasetKey,
  { icon: ReactNode; title: string; countLabel: string }
> = {
  ledger_master: { icon: <BookOpen className="size-5" />, title: 'Ledger Master', countLabel: 'ledgers' },
  bank_statement_history: {
    icon: <History className="size-5" />,
    title: 'Bank Statement History',
    countLabel: 'vouchers',
  },
  purchase_history_ledger: {
    icon: <History className="size-5" />,
    title: 'Purchase History Ledger',
    countLabel: 'vouchers',
  },
};

// Datasets limited by a date range: the user must pick the range before fetching.
const DATED_KEYS: DatasetKey[] = ['bank_statement_history', 'purchase_history_ledger'];

const RANGE_LABEL: Record<DateRange, string> = {
  '1m': 'Last 1 month',
  '3m': 'Last 3 months',
  '6m': 'Last 6 months',
  '1y': 'Last 1 year',
  custom: 'Custom range',
};

const fmtDay = (iso: string) =>
  new Date(`${iso}T00:00:00`).toLocaleDateString(undefined, { day: '2-digit', month: 'short', year: 'numeric' });

const periodLabel = (p: { range: DateRange; from: string; to: string }) =>
  p.range === 'custom' ? `${fmtDay(p.from)} – ${fmtDay(p.to)}` : RANGE_LABEL[p.range];

const LAST_COMPANY_KEY = 'tallyClient:lastCompany';

function getGreeting(): string {
  const hour = new Date().getHours();
  if (hour < 12) return 'Good morning';
  if (hour < 17) return 'Good afternoon';
  return 'Good evening';
}

type Conn =
  | { state: 'idle' }
  | { state: 'connecting' }
  | { state: 'connected'; endpoint: string; companies: string[]; message: string }
  | { state: 'error'; message: string };

export default function App() {
  const [conn, setConn] = useState<Conn>({ state: 'idle' });
  const [company, setCompany] = useState<string>(() => localStorage.getItem(LAST_COMPANY_KEY) ?? '');
  const [datasets, setDatasets] = useState<DatasetMap | null>(null);
  // Which datasets are being fetched right now (Tally is queried one at a time).
  const [fetchingKeys, setFetchingKeys] = useState<DatasetKey[]>([]);
  const fetching = fetchingKeys.length > 0;
  const [exporting, setExporting] = useState(false);
  const [exportOpen, setExportOpen] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  // A fetch waiting for the user to choose a date range.
  const [pendingFetch, setPendingFetch] = useState<{ ep: string; name: string; keys: DatasetKey[] } | null>(null);
  const [viewing, setViewing] = useState<DatasetKey | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [showManual, setShowManual] = useState(false);
  const [host, setHost] = useState('localhost');
  const [port, setPort] = useState('');
  const [pickerOpen, setPickerOpen] = useState(false);

  const endpoint = conn.state === 'connected' ? conn.endpoint : '';

  // Show what was fetched last time, even before connecting.
  useEffect(() => {
    if (!company) {
      setDatasets(null);
      return;
    }
    getStatus(company)
      .then((r) => setDatasets(r.datasets))
      .catch((e: Error) => setNotice(e.message));
  }, [company]);

  const runFetch = useCallback(
    async (ep: string, name: string, keys: DatasetKey[] = ALL_KEYS, range?: DateSelection) => {
    setFetchingKeys(keys);
    setNotice(null);
    try {
      const r = await fetchDatasets(ep, name, keys, range);
      setDatasets(r.datasets);
      toast.success('Fetched from Tally');
      if (r.company_name !== name) setCompany(r.company_name);
    } catch (e) {
      setNotice((e as Error).message);
    } finally {
      setFetchingKeys([]);
    }
  },
  []);

  // Only the history cards need a date range; Ledger Master fetches straight away.
  const requestFetch = useCallback(
    (ep: string, name: string, keys: DatasetKey[] = ALL_KEYS) => {
      if (keys.some((k) => DATED_KEYS.includes(k))) setPendingFetch({ ep, name, keys });
      else runFetch(ep, name, keys);
    },
    [runFetch]
  );

  const selectCompany = useCallback(
    async (name: string, ep: string) => {
      setCompany(name);
      localStorage.setItem(LAST_COMPANY_KEY, name);
      if (!name || !ep) return;
      // Only fetch what has never been fetched for this company. Existing data is kept
      // until its card expires (7 days) and the user clicks Re-configure.
      try {
        const st = await getStatus(name);
        setDatasets(st.datasets);
        // Date-based cards are never fetched automatically: they ask for a range on Refresh.
        const missing = ALL_KEYS.filter((k) => !DATED_KEYS.includes(k) && !st.datasets[k]?.fetched_at);
        if (missing.length) await runFetch(ep, name, missing);
      } catch (e) {
        setNotice((e as Error).message);
      }
    },
    [runFetch]
  );

  const connectInternal = async (silent: boolean) => {
    if (!silent) {
      userDisconnected.current = false;
      setConn({ state: 'connecting' });
      setNotice(null);
    }
    try {
      const r = await connectTally(host, port ? Number(port) : undefined);
      setConn({
        state: 'connected',
        endpoint: r.tally_endpoint,
        companies: r.companies,
        message: r.message,
      });
      // One company: select it. Several: select the first one.
      if (r.companies.length) selectCompany(r.companies[0], r.tally_endpoint);
      else setCompany('');
    } catch (e) {
      setConn({ state: 'error', message: (e as Error).message });
    }
  };

  const handleConnect = () => connectInternal(false);

  // Refresh only re-reads the company list from Tally; it never touches the JSONs.
  const refreshCompanies = async () => {
    setRefreshing(true);
    setNotice(null);
    try {
      const r = await connectTally(host, port ? Number(port) : undefined);
      setConn({
        state: 'connected',
        endpoint: r.tally_endpoint,
        companies: r.companies,
        message: r.message,
      });
      // Keep the current company while it is open; otherwise select the first one.
      if (r.companies.length && (!company || !r.companies.includes(company))) {
        selectCompany(r.companies[0], r.tally_endpoint);
      } else if (!r.companies.length && company) {
        setCompany('');
        localStorage.removeItem(LAST_COMPANY_KEY);
      }
    } catch (e) {
      setConn({ state: 'error', message: (e as Error).message });
    } finally {
      setRefreshing(false);
    }
  };

  // Disconnect only drops the connection; fetched data stays on disk.
  const handleDisconnect = () => {
    userDisconnected.current = true; // stop auto-connecting until the user connects again
    setConn({ state: 'idle' });
    setNotice(null);
  };

  const handleExport = async (keys: DatasetKey[]) => {
    setExporting(true);
    try {
      await downloadZip(company, keys);
      setExportOpen(false);
      toast.success('ZIP exported');
    } catch (e) {
      setNotice((e as Error).message);
    } finally {
      setExporting(false);
    }
  };

  // Fresh = fetched within the last 7 days and without error. Older = expired (Re-configure).
  const isFresh = (key: DatasetKey): boolean => {
    const d = datasets?.[key];
    return (
      !!d?.fetched_at &&
      !d.last_error &&
      Date.now() - new Date(d.fetched_at).getTime() <= STALE_AFTER_MS
    );
  };

  const cardState = (key: DatasetKey): CardState => {
    const d = datasets?.[key];
    if (fetchingKeys.includes(key)) return 'fetching';
    if (!d) return 'empty';
    if (!d.fetched_at) return d.last_error ? 'failed' : 'empty';
    if (d.last_error) return 'failed';
    return Date.now() - new Date(d.fetched_at).getTime() > STALE_AFTER_MS ? 'stale' : 'configured';
  };

  const pageKeys = ALL_KEYS;
  // Cards on this page that have data (export uses everything fetched for the company).
  const fetchedCount = useMemo(
    () => pageKeys.filter((k) => isFresh(k)).length,
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [datasets, pageKeys]
  );
  const anyFetched = useMemo(
    () => (datasets ? Object.values(datasets).some((d) => d.fetched_at) : false),
    [datasets]
  );
  const total = pageKeys.length;
  const done = fetchedCount;
  const lastActivity = useMemo(() => {
    const times = datasets
      ? pageKeys.map((k) => datasets[k]?.fetched_at).filter((t): t is string => !!t)
      : [];
    return times.length ? times.sort().at(-1)! : null;
  }, [datasets, pageKeys]);

  // Connect automatically when Tally is reachable, and keep the company list current
  // while connected, so the user never has to press Connect or Refresh.
  const userDisconnected = useRef(false);
  const failures = useRef(0);
  const tick = useRef<() => void>(() => {});
  tick.current = async () => {
    if (fetching || refreshing || conn.state === 'connecting') return;
    if (conn.state !== 'connected') {
      if (!userDisconnected.current) await connectInternal(true);
      return;
    }
    try {
      const r = await connectTally(host, port ? Number(port) : undefined);
      failures.current = 0;
      const same =
        r.companies.length === conn.companies.length && r.companies.every((c, i) => c === conn.companies[i]);
      if (same && company) return;
      setConn({ state: 'connected', endpoint: r.tally_endpoint, companies: r.companies, message: r.message });
      if (r.companies.length && (!company || !r.companies.includes(company))) {
        selectCompany(r.companies[0], r.tally_endpoint);
      } else if (!r.companies.length && company) {
        setCompany('');
        localStorage.removeItem(LAST_COMPANY_KEY);
      }
    } catch (e) {
      // Tolerate one failed probe (Tally can be busy); two in a row means it is gone.
      if (++failures.current >= 2) {
        failures.current = 0;
        setConn({ state: 'error', message: (e as Error).message });
      }
    }
  };
  useEffect(() => {
    tick.current();
    const id = setInterval(() => tick.current(), 5000);
    return () => clearInterval(id);
  }, []);

  const manualInputs = showManual && (
    <div className="mt-3 flex items-center justify-center gap-2 animate-in fade-in slide-in-from-top-1 duration-300">
      <Input
        value={host}
        onChange={(e) => setHost(e.target.value)}
        placeholder="localhost"
        aria-label="Tally host"
        className="h-10 w-44 bg-white/5"
      />
      <Input
        value={port}
        onChange={(e) => setPort(e.target.value.replace(/\D/g, ''))}
        placeholder="auto (9000, 9001)"
        aria-label="Tally port"
        className="h-10 w-44 bg-white/5"
      />
    </div>
  );

  const connected = conn.state === 'connected';
  const canExport = !!company && anyFetched && !fetching;
  const tallyStatus = (
    <TallyStatus
      state={conn.state === 'connected' ? 'connected' : conn.state === 'connecting' ? 'connecting' : 'disconnected'}
      endpoint={conn.state === 'connected' ? conn.endpoint : undefined}
      onConnect={handleConnect}
      onDisconnect={handleDisconnect}
    />
  );

  if (!connected) {
    return (
      <div className="app-bg relative flex h-screen flex-col items-center justify-center gap-6 px-6 text-center">
        <div className="absolute right-6 top-4">{tallyStatus}</div>
        <img src={logoWhite} alt="BotMantra" className="rise-in hidden h-10 dark:block" />
        <img src={logo} alt="BotMantra" className="rise-in h-10 dark:hidden" />
        <div className="rise-in" style={{ '--i': 1 } as React.CSSProperties}>
          <h1 className="text-3xl font-bold">Hello</h1>
          <p className="mt-1 text-xl text-muted-foreground">{getGreeting()}</p>
        </div>
        <Button
          size="lg"
          onClick={handleConnect}
          disabled={conn.state === 'connecting'}
          className="rise-in h-12 rounded-xl px-7 text-base font-semibold active:scale-[0.97]"
          style={{ '--i': 2 } as React.CSSProperties}
        >
          {conn.state === 'connecting' ? <Loader2 className="animate-spin" /> : <Plug />}
          {conn.state === 'connecting' ? 'Connecting…' : 'Connect to Tally'}
        </Button>
        {conn.state === 'error' && (
          <Alert variant="destructive" className="max-w-md animate-in fade-in slide-in-from-bottom-1 text-left duration-300">
            <AlertDescription>{conn.message}</AlertDescription>
          </Alert>
        )}
        <div className="rise-in text-sm" style={{ '--i': 3 } as React.CSSProperties}>
          <Button variant="link" size="sm" onClick={() => setShowManual((v) => !v)} className="text-xs text-muted-foreground">
            {showManual ? 'Hide' : 'Tally on another machine or port?'}
          </Button>
          {manualInputs}
        </div>
      </div>
    );
  }

  return (
    <div className="app-bg flex h-screen gap-3 p-3">
      <div className="flex min-w-0 flex-1 flex-col gap-3">
        <header className="panel relative z-30 flex h-16 shrink-0 items-center justify-between px-6">
          <h1 className="text-xl font-bold">
            <span className="text-btn-primary">BM</span> Agents
          </h1>
          {tallyStatus}
        </header>

        <main className="panel no-scrollbar flex-1 space-y-5 overflow-y-auto p-5">
          {/* Toolbar */}
          <div className="relative z-20 flex flex-wrap items-center gap-3">
            <CompanySelect
              value={company}
              options={conn.companies}
              disabled={fetching || refreshing}
              onChange={(name) => selectCompany(name, endpoint)}
              open={pickerOpen}
              onOpenChange={setPickerOpen}
            />

            <Button
              variant="secondary"
              onClick={refreshCompanies}
              disabled={refreshing || fetching}
              title="Reload the list of companies open in Tally"
              className="h-11 rounded-xl px-5"
            >
              <RefreshCw className={refreshing ? 'animate-spin' : ''} />
              Refresh
            </Button>

            <Button
              onClick={() => setExportOpen(true)}
              disabled={!canExport || exporting}
              className="ml-auto h-11 rounded-xl px-5 font-semibold active:scale-[0.97]"
            >
              {exporting ? <Loader2 className="animate-spin" /> : <Download />}
              Export ZIP
            </Button>
          </div>

          {/* Connection message */}
          {notice && (
            <Alert variant="destructive" className="animate-in fade-in slide-in-from-top-1 duration-300">
              <AlertDescription>{notice}</AlertDescription>
            </Alert>
          )}

          {!company ? (
            <section className="panel-inner flex flex-col items-center gap-4 px-6 py-14 text-center animate-in fade-in duration-300">
              <span className="flex size-12 items-center justify-center rounded-xl border border-primary/30 bg-primary/10 text-primary">
                <Building2 className="size-6" />
              </span>
              <div>
                <h2 className="text-lg font-semibold">Select a company first</h2>
                <p className="mt-1 max-w-md text-sm text-muted-foreground">
                  {conn.companies.length
                    ? `${conn.companies.length} companies found in Tally. Choose one to see and fetch its data.`
                    : 'No company is open in Tally. Open one in Tally, then click Refresh.'}
                </p>
              </div>
              {conn.companies.length > 0 && (
                <Button
                  onClick={() => setPickerOpen(true)}
                  disabled={refreshing}
                  className="h-11 rounded-xl px-5 font-semibold active:scale-[0.97]"
                >
                  <Building2 />
                  Choose company
                </Button>
              )}
            </section>
          ) : (
            <>
            {/* Progress */}
            <section className="panel-inner p-5">
              <div className="flex items-center justify-between text-sm">
                <h2 className="section-label flex items-center gap-2">
                  <Plug className="size-4" />
                  Setup Progress
                </h2>
                <span className="text-muted-foreground">
                  {done} / {total} sections configured
                </span>
              </div>
              <Progress
                value={(done / total) * 100}
                className="mt-3 h-2 bg-white/10 [&>div]:bg-success [&>div]:duration-700 [&>div]:ease-out"
              />
              <div className="mt-3 flex items-center justify-end gap-1.5 text-xs text-muted-foreground">
                <Clock className="size-3.5" />
                Last activity: {lastActivity ? formatDateTime(lastActivity) : '—'}
              </div>
            </section>

            {/* Cards */}
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {company && datasets === null
                ? pageKeys.map((k) => <Skeleton key={k} className="h-48 rounded-[1.25rem]" />)
                : pageKeys.map((key, idx) => {
                const meta = CARD_META[key];
                const d = datasets?.[key];
                return (
                  <DatasetCard
                    key={key}
                    index={idx}
                    icon={meta.icon}
                    title={meta.title}
                    state={cardState(key)}
                    fetchedAt={d?.fetched_at}
                    count={d?.count}
                    countLabel={meta.countLabel}
                    period={d?.period ? periodLabel(d.period) : undefined}
                    error={d?.last_error}
                    onView={() => setViewing(key)}
                    viewDisabled={!d?.fetched_at}
                    onRefresh={() => requestFetch(endpoint, company, [key])}
                    refreshing={fetchingKeys.includes(key)}
                    refreshDisabled={!company || fetching || refreshing}
                  />
                );
              })}
            </div>
            </>
          )}
        </main>
      </div>
      {pendingFetch && (
        <PeriodDialog
          titles={pendingFetch.keys.map((k) => CARD_META[k].title)}
          onClose={() => setPendingFetch(null)}
          onConfirm={(range) => {
            const p = pendingFetch;
            setPendingFetch(null);
            runFetch(p.ep, p.name, p.keys, range);
          }}
        />
      )}
      {exportOpen && (
        <ExportDialog
          company={company}
          exporting={exporting}
          items={ALL_KEYS.map((k) => ({
            key: k,
            title: CARD_META[k].title,
            fetchedAt: datasets?.[k]?.fetched_at,
            count: datasets?.[k]?.count,
            countLabel: CARD_META[k].countLabel,
          }))}
          onExport={(keys) => handleExport(keys as DatasetKey[])}
          onClose={() => setExportOpen(false)}
        />
      )}
      {viewing && (
        <ViewDialog
          key={viewing}
          title={CARD_META[viewing].title}
          subtitle={`${company} · last fetched ${formatDateTime(datasets?.[viewing]?.fetched_at)}`}
          load={() => getDatasetText(company, viewing)}
          onClose={() => setViewing(null)}
        />
      )}
    </div>
  );
}
