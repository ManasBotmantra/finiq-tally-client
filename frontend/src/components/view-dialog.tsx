import { useEffect, useState } from 'react';
import { Check, Copy, Loader2 } from 'lucide-react';
import { xmlToJson } from '@/lib/xml-to-json';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { ScrollArea } from '@/components/ui/scroll-area';
import { Skeleton } from '@/components/ui/skeleton';
import { Tabs, TabsList, TabsTrigger } from '@/components/ui/tabs';

const MAX_CHARS = 300_000; // keep the browser responsive on very large ledgers

interface Props {
  title: string;
  subtitle?: string;
  /** Resolves to the XML text to display. */
  load: () => Promise<string>;
  onClose: () => void;
}

export default function ViewDialog({ title, subtitle, load, onClose }: Props) {
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<'xml' | 'json'>('xml');
  const [jsonText, setJsonText] = useState<string | null>(null);
  const [jsonError, setJsonError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  // JSON is built from the XML the first time its tab is opened.
  useEffect(() => {
    if (tab !== 'json' || text === null || jsonText !== null || jsonError) return;
    try {
      setJsonText(xmlToJson(text));
    } catch (e) {
      setJsonError((e as Error).message);
    }
  }, [tab, text, jsonText, jsonError]);

  useEffect(() => {
    let cancelled = false;
    load()
      .then((t) => !cancelled && setText(t))
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const active = tab === 'xml' ? text : jsonText;
  const truncated = active !== null && active.length > MAX_CHARS;
  const shown = active === null ? '' : truncated ? active.slice(0, MAX_CHARS) : active;

  const copy = () => {
    if (active === null) return;
    navigator.clipboard.writeText(active);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="flex max-h-[85vh] max-w-4xl flex-col gap-4 rounded-2xl sm:max-w-4xl">
        <DialogHeader className="pr-8">
          <DialogTitle>{title}</DialogTitle>
          {subtitle && <DialogDescription>{subtitle}</DialogDescription>}
        </DialogHeader>

        <div className="flex items-center justify-between gap-2">
          <Tabs value={tab} onValueChange={(v) => setTab(v as 'xml' | 'json')}>
            <TabsList>
              <TabsTrigger value="xml">XML</TabsTrigger>
              <TabsTrigger value="json">JSON</TabsTrigger>
            </TabsList>
          </Tabs>
          <Button variant="secondary" size="sm" onClick={copy} disabled={active === null}>
            {copied ? <Check /> : <Copy />}
            {copied ? 'Copied' : 'Copy'}
          </Button>
        </div>

        <ScrollArea className="min-h-0 flex-1 rounded-xl border border-white/10 bg-black/30">
          <div className="max-h-[55vh] p-4">
            {error || (tab === 'json' && jsonError) ? (
              <p className="text-sm text-destructive">{error ?? jsonError}</p>
            ) : active === null ? (
              <div className="flex flex-col gap-2" aria-label="Loading">
                <Loader2 className="size-4 animate-spin text-muted-foreground" />
                {[90, 70, 80, 50, 65].map((w, i) => (
                  <Skeleton key={i} className="h-3" style={{ width: `${w}%` }} />
                ))}
              </div>
            ) : (
              <pre className="whitespace-pre-wrap break-words font-mono text-xs leading-relaxed">{shown}</pre>
            )}
            {truncated && (
              <p className="mt-3 text-xs text-amber-400">
                Showing the first {MAX_CHARS.toLocaleString()} characters. Export the ZIP for the full XML file.
              </p>
            )}
          </div>
        </ScrollArea>
      </DialogContent>
    </Dialog>
  );
}
