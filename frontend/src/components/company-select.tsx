import { useEffect, useMemo, useRef, useState } from 'react';
import { Building2, Check, ChevronDown } from 'lucide-react';
import { cn } from '@/lib/utils';

interface Props {
  value: string;
  options: string[];
  onChange: (value: string) => void;
  disabled?: boolean;
  placeholder?: string;
}

// Searchable dropdown: orange outline when open, letter badges, check on the selected item.
export default function CompanySelect({
  value,
  options,
  onChange,
  disabled,
  placeholder = 'Select company…',
}: Props) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const rootRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return q ? options.filter((o) => o.toLowerCase().includes(q)) : options;
  }, [options, query]);

  const close = () => {
    setOpen(false);
    setQuery('');
  };

  useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (!rootRef.current?.contains(e.target as Node)) close();
    };
    document.addEventListener('mousedown', onDown);
    return () => document.removeEventListener('mousedown', onDown);
  }, [open]);

  const openMenu = () => {
    if (disabled) return;
    setOpen(true);
    setActive(Math.max(0, options.indexOf(value)));
    requestAnimationFrame(() => inputRef.current?.focus());
  };

  const pick = (name: string) => {
    close();
    if (name !== value) onChange(name);
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'Escape') close();
    else if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActive((i) => Math.min(i + 1, filtered.length - 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive((i) => Math.max(i - 1, 0));
    } else if (e.key === 'Enter' && filtered[active]) {
      e.preventDefault();
      pick(filtered[active]);
    }
  };

  return (
    <div ref={rootRef} className="relative w-72" onKeyDown={onKeyDown}>
      <div
        onClick={() => (open ? close() : openMenu())}
        className={cn(
          'flex h-11 items-center gap-3 rounded-2xl border bg-white/5 px-4 text-sm transition-colors',
          open ? 'border-btn-primary' : 'border-white/10 hover:bg-white/[0.08]',
          disabled ? 'cursor-not-allowed opacity-60' : 'cursor-pointer'
        )}
      >
        <Building2 className="size-4 shrink-0 text-muted-foreground" />
        {open ? (
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActive(0);
            }}
            placeholder={value || placeholder}
            onClick={(e) => e.stopPropagation()} // typing/clicking in the search box keeps it open
            className="min-w-0 flex-1 bg-transparent text-base outline-none placeholder:text-foreground"
          />
        ) : (
          <span className={cn('min-w-0 flex-1 truncate text-base', !value && 'text-muted-foreground')}>
            {value || placeholder}
          </span>
        )}
        <ChevronDown
          className={cn('size-4 shrink-0 text-muted-foreground transition-transform', open && 'rotate-180')}
        />
      </div>

      {open && (
        <div className="absolute left-0 top-full z-40 mt-2 w-full overflow-hidden rounded-2xl border border-white/10 bg-[#1a1714] p-1.5 shadow-2xl">
          <ul className="max-h-64 space-y-1 overflow-y-auto">
            {filtered.length === 0 && (
              <li className="px-3 py-3 text-sm text-muted-foreground">No companies found</li>
            )}
            {filtered.map((name, i) => {
              const selected = name === value;
              return (
                <li key={name}>
                  <button
                    type="button"
                    onClick={() => pick(name)}
                    onMouseEnter={() => setActive(i)}
                    className={cn(
                      'flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left',
                      (i === active || selected) && 'bg-white/10'
                    )}
                  >
                    <span
                      className={cn(
                        'flex size-9 shrink-0 items-center justify-center rounded-lg text-sm font-bold',
                        selected
                          ? 'bg-btn-primary text-black'
                          : 'border border-btn-primary/30 bg-btn-primary/10 text-btn-primary'
                      )}
                    >
                      {name.charAt(0).toUpperCase()}
                    </span>
                    <span className="flex-1 truncate font-semibold">{name}</span>
                    {selected && <Check className="size-4 shrink-0" />}
                  </button>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}
