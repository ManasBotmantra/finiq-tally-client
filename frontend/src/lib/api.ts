// All calls go to /api (proxied to the local Python service in dev).

export type DatasetKey = 'ledger_master' | 'bank_statement_history' | 'purchase_history_ledger';

export type DateRange = '1m' | '3m' | '6m' | '1y' | 'custom';

/** What the date dialog hands back: a preset, or custom ISO dates (inclusive). */
export interface DateSelection {
  range: DateRange;
  from?: string;
  to?: string;
}

export interface DatasetStatus {
  title: string;
  fetched_at: string | null;
  count: number | null;
  period: { range: DateRange; from: string; to: string } | null;
  last_error: string | null;
  last_error_at: string | null;
}

export type DatasetMap = Record<DatasetKey, DatasetStatus>;

export interface ConnectResult {
  connected: boolean;
  tally_endpoint: string;
  companies: string[];
  /** Companies in Tally's data folder that are not open (cannot be fetched until opened). */
  not_open?: string[];
  message: string;
}

export interface FetchResult {
  company_name: string;
  results: Record<string, { ok: boolean; error?: string }>;
  datasets: DatasetMap;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, init);
  } catch {
    throw new Error('Local service is not running. Start it with "npm run dev" and retry.');
  }
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(body?.detail || body?.error_message || `Request failed (${res.status})`);
  }
  return res.json() as Promise<T>;
}

const post = (body: unknown): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
});

export const connectTally = (host?: string, port?: number) =>
  request<ConnectResult>('/api/connect', post({ host: host || 'localhost', port: port || null }));

export const getStatus = (company: string) =>
  request<{ company_name: string; datasets: DatasetMap }>(
    `/api/status?company_name=${encodeURIComponent(company)}`
  );

/** Fetch the given datasets (default: all) from Tally, sequentially on the server. */
export const fetchDatasets = (
  endpoint: string,
  company: string,
  datasets: DatasetKey[] | undefined,
  dateRange?: DateSelection
) =>
  request<FetchResult>(
    '/api/fetch',
    post({ tally_endpoint: endpoint, company_name: company, datasets: datasets ?? null, date_range: dateRange?.range ?? null, date_from: dateRange?.from ?? null, date_to: dateRange?.to ?? null })
  );

export async function downloadZip(company: string, datasets?: string[]): Promise<void> {
  const res = await fetch(`/api/export?company_name=${encodeURIComponent(company)}${datasets ? `&datasets=${encodeURIComponent(datasets.join(","))}` : ""}`);
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(body?.detail || 'Export failed');
  }
  const cd = res.headers.get('Content-Disposition') ?? '';
  const name = /filename="?([^"]+)"?/.exec(cd)?.[1] ?? 'tally-export.zip';
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

export async function getDatasetText(company: string, key: DatasetKey): Promise<string> {
  const res = await fetch(
    `/api/dataset?company_name=${encodeURIComponent(company)}&key=${encodeURIComponent(key)}`
  );
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(body?.detail || 'Could not load data');
  }
  return res.text();
}
