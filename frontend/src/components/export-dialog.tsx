import { useState } from 'react';
import { Download, Loader2 } from 'lucide-react';
import { cn, formatDateTime } from '@/lib/utils';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog';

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
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="max-w-md rounded-2xl">
        <DialogHeader>
          <DialogTitle>Export ZIP</DialogTitle>
          <DialogDescription>{company}</DialogDescription>
        </DialogHeader>

        <ul className="flex flex-col gap-2">
          {items.map((i) => {
            const has = !!i.fetchedAt;
            const on = selected.includes(i.key);
            return (
              <li key={i.key}>
                <label
                  className={cn(
                    'flex cursor-pointer items-center gap-3 rounded-xl border px-3 py-3 transition-colors duration-200',
                    on ? 'border-primary/60 bg-primary/10' : 'border-white/10 hover:bg-white/5',
                    !has && 'cursor-not-allowed opacity-50 hover:bg-transparent'
                  )}
                >
                  <Checkbox checked={on} disabled={!has} onCheckedChange={() => toggle(i.key)} />
                  <span className="min-w-0 flex-1">
                    <span className="flex items-center gap-2 text-sm font-medium">
                      {i.title}
                      <Badge variant="secondary" className="px-1.5 py-0 text-[10px]">XML</Badge>
                    </span>
                    <span className="block text-xs text-muted-foreground">
                      {has ? `${i.count ?? 0} ${i.countLabel} · fetched ${formatDateTime(i.fetchedAt)}` : 'Not fetched yet'}
                    </span>
                  </span>
                </label>
              </li>
            );
          })}
        </ul>

        <DialogFooter>
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button disabled={!selected.length || exporting} onClick={() => onExport(selected)}>
            {exporting ? <Loader2 className="animate-spin" /> : <Download />}
            Export {selected.length} {selected.length === 1 ? 'file' : 'files'}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
