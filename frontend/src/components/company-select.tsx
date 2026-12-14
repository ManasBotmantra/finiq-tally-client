import { useState } from 'react';
import { Command as CommandPrimitive } from 'cmdk';
import { Building2, Check, ChevronsUpDown, Search } from 'lucide-react';
import { cn } from '@/lib/utils';
import { Button } from '@/components/ui/button';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import {
  Command,
  CommandEmpty,
  CommandGroup,
  CommandItem,
  CommandList,
} from '@/components/ui/command';

interface Props {
  value: string;
  options: string[];
  onChange: (value: string) => void;
  disabled?: boolean;
  placeholder?: string;
  /** Optional controlled open state, so the page can open the picker from elsewhere. */
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
}

const card = 'rounded-2xl border border-white/10 bg-popover shadow-[0_12px_32px_-10px_rgba(0,0,0,0.7)]';

// Searchable company picker: shadcn Popover + Command.
export default function CompanySelect({
  value,
  options,
  onChange,
  disabled,
  placeholder = 'Select company…',
  open: openProp,
  onOpenChange,
}: Props) {
  const [openState, setOpenState] = useState(false);
  const open = openProp ?? openState;
  const setOpen = (next: boolean) => {
    setOpenState(next);
    onOpenChange?.(next);
  };

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          variant="outline"
          role="combobox"
          aria-expanded={open}
          disabled={disabled}
          className="h-11 w-80 justify-between rounded-xl border-white/10 bg-white/5 px-3.5 text-base font-normal hover:bg-white/[0.09]"
        >
          <span className="flex min-w-0 items-center gap-2.5">
            <Building2 className="text-muted-foreground" />
            <span className={cn('truncate', !value && 'text-muted-foreground')}>{value || placeholder}</span>
          </span>
          <ChevronsUpDown className="text-muted-foreground" />
        </Button>
      </PopoverTrigger>
      <PopoverContent
        align="start"
        sideOffset={10}
        className="w-80 border-0 bg-transparent p-0 shadow-none"
      >
        <Command className="flex flex-col gap-2 bg-transparent">
          <div className={cn(card, 'flex items-center gap-2.5 px-3.5')}>
            <Search className="size-4 shrink-0 text-muted-foreground" />
            <CommandPrimitive.Input
              placeholder="Search companies…"
              className="h-11 w-full bg-transparent text-[0.95rem] outline-none placeholder:text-muted-foreground"
            />
          </div>

          <div className={cn(card, 'p-1.5')}>
            <CommandList className="max-h-64">
              <CommandEmpty className="py-5 text-center text-sm text-muted-foreground">
                No companies found.
              </CommandEmpty>
              <CommandGroup className="p-0">
                {options.map((name) => {
                  const selected = name === value;
                  return (
                    <CommandItem
                      key={name}
                      value={name}
                      onSelect={() => {
                        setOpen(false);
                        if (!selected) onChange(name);
                      }}
                      className="gap-3 rounded-xl px-2 py-2 data-[selected=true]:bg-white/[0.07]"
                    >
                      <span
                        className={cn(
                          'flex size-9 shrink-0 items-center justify-center rounded-lg text-sm font-bold transition-colors',
                          selected
                            ? 'bg-primary text-primary-foreground'
                            : 'border border-primary/30 bg-primary/10 text-primary'
                        )}
                      >
                        {name.charAt(0).toUpperCase()}
                      </span>
                      <span className="flex-1 truncate font-medium">{name}</span>
                      {selected && <Check className="size-4 text-primary" />}
                    </CommandItem>
                  );
                })}
              </CommandGroup>
            </CommandList>
          </div>
        </Command>
      </PopoverContent>
    </Popover>
  );
}
