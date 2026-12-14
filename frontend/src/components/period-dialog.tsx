import { Fragment, useState } from "react";
import { ArrowRight, CalendarRange, Loader2 } from "lucide-react";
import type { DateRange as DayRange } from "react-day-picker";
import type { DateRange, DateSelection } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Calendar } from "@/components/ui/calendar";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { cn } from "@/lib/utils";

export const RANGE_OPTIONS: {
  key: DateRange;
  label: string;
  months: number;
}[] = [
  { key: "1m", label: "1 month", months: 1 },
  { key: "3m", label: "3 months", months: 3 },
  { key: "6m", label: "6 months", months: 6 },
  { key: "1y", label: "1 year", months: 12 },
];

// Same window the backend uses (date_window): from the 1st of the month N months back.
// Shown up to today, since nothing later can exist in Tally yet.
const presetWindow = (key: DateRange): DayRange | undefined => {
  const opt = RANGE_OPTIONS.find((o) => o.key === key);
  if (!opt) return undefined;
  const today = new Date();
  return {
    from: new Date(today.getFullYear(), today.getMonth() - opt.months, 1),
    to: today,
  };
};

// Tally history goes back at most to 1 January, five years before this year.
const YEARS_BACK = 5;
const thisYear = () => new Date().getFullYear();
const minDate = () => new Date(thisYear() - YEARS_BACK, 0, 1);

// Two months on screen, ending with the current month.
const endView = () => {
  const today = new Date();
  return new Date(today.getFullYear(), today.getMonth() - 1, 1);
};

interface Props {
  titles: string[];
  onConfirm: (range: DateSelection) => void;
  onClose: () => void;
}

// Local calendar date -> YYYY-MM-DD (never via UTC, which can shift the day).
const iso = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

const fmt = (d: Date) =>
  d.toLocaleDateString(undefined, {
    day: "2-digit",
    month: "short",
    year: "numeric",
  });

// Asked before every fetch of date-based data. Nothing is preselected on purpose.
export default function PeriodDialog({ titles, onConfirm, onClose }: Props) {
  const [range, setRange] = useState<DateRange | "">("");
  const [custom, setCustom] = useState<DayRange | undefined>();
  const [busy, setBusy] = useState(false);
  const [month, setMonth] = useState<Date>(endView);

  const isCustom = range === "custom";
  const customReady = !!custom?.from && !!custom?.to;
  const canFetch = !!range && (!isCustom || customReady) && !busy;
  // What the calendar highlights: the preset's window, or the dates picked by hand.
  const shown = isCustom ? custom : range ? presetWindow(range) : undefined;

  const today = new Date();
  const years = Array.from(
    { length: YEARS_BACK + 1 },
    (_, i) => thisYear() - YEARS_BACK + i,
  );
  // Years visible in the two months on screen (two only when the view spans December–January).
  const visibleYears = new Set([
    month.getFullYear(),
    new Date(month.getFullYear(), month.getMonth() + 1, 1).getFullYear(),
  ]);
  // Jump to a year: its first two months, or the latest two for the current year.
  const jumpTo = (y: number) =>
    setMonth(y === thisYear() ? endView() : new Date(y, 0, 1));

  const choose = (v: string) => {
    const next = v as DateRange | "";
    setRange(next);
    if (next) setMonth(endView());
  };

  // Clicking a day while a preset is active starts a fresh custom range from that day.
  const pickDay = (r: DayRange | undefined, day: Date) => {
    if (isCustom) return setCustom(r);
    setRange("custom");
    setCustom({ from: day, to: undefined });
  };

  const submit = () => {
    if (!canFetch) return;
    setBusy(true);
    onConfirm(
      isCustom
        ? { range, from: iso(custom!.from!), to: iso(custom!.to!) }
        : { range: range as DateRange },
    );
  };

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="rounded-2xl sm:max-w-[40rem]">
        <DialogHeader>
          <DialogTitle>Select date range</DialogTitle>
          <DialogDescription>
            How far back should Tally data be fetched for {titles.join(", ")}?
          </DialogDescription>
        </DialogHeader>

        <ToggleGroup
          type="single"
          value={range}
          onValueChange={choose}
          className="grid w-full grid-cols-2 gap-2 sm:grid-cols-[repeat(4,minmax(0,1fr))_minmax(0,1.4fr)]"
        >
          {RANGE_OPTIONS.map((o) => (
            <ToggleGroupItem
              key={o.key}
              value={o.key}
              className="h-12 rounded-xl border border-white/10 data-[state=on]:border-primary/60 data-[state=on]:bg-primary/15 data-[state=on]:text-foreground"
            >
              {o.label}
            </ToggleGroupItem>
          ))}
          <ToggleGroupItem
            value="custom"
            className="col-span-2 h-12 gap-2 sm:col-span-1 rounded-xl border border-white/10 data-[state=on]:border-primary/60 data-[state=on]:bg-primary/15 data-[state=on]:text-foreground"
          >
            <CalendarRange /> Custom dates
          </ToggleGroupItem>
        </ToggleGroup>

        {range && !isCustom && shown?.from && shown?.to && (
          <p className="text-center text-sm text-muted-foreground tabular-nums animate-in fade-in duration-200">
            Fetches{" "}
            <span className="font-medium text-foreground">
              {fmt(shown.from)}
            </span>{" "}
            to{" "}
            <span className="font-medium text-foreground">{fmt(shown.to)}</span>
          </p>
        )}

        {isCustom && (
          <div className="flex flex-col items-center gap-3 rounded-xl border border-white/10 bg-white/[0.03] p-3 animate-in fade-in slide-in-from-top-2 duration-300">
            <div
              role="group"
              aria-label="Jump to year"
              className="flex w-full items-center gap-1.5"
            >
              {years.map((y) => {
                const active = visibleYears.has(y);
                return (
                  <button
                    key={y}
                    type="button"
                    onClick={() => jumpTo(y)}
                    aria-pressed={active}
                    className={cn(
                      "h-8 flex-1 rounded-lg border text-sm font-medium tabular-nums transition-colors outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50",
                      active
                        ? "border-primary/60 bg-primary/15 text-foreground"
                        : "border-white/10 text-muted-foreground hover:bg-white/[0.06] hover:text-foreground",
                    )}
                  >
                    {y}
                  </button>
                );
              })}
            </div>
            <Calendar
              mode="range"
              selected={shown}
              onSelect={pickDay}
              disabled={[{ after: today }, { before: minDate() }]}
              startMonth={minDate()}
              endMonth={today}
              month={month}
              onMonthChange={setMonth}
              numberOfMonths={2}
              showOutsideDays={false}
            />
            {/* Start and end, filled in as soon as a day is clicked; the empty one is next. */}
            <div className="grid w-full grid-cols-[1fr_auto_1fr] items-center gap-2">
              {(["from", "to"] as const).map((edge, i) => {
                const value = shown?.[edge];
                const next = !value && (edge === "from" || !!shown?.from);
                const field = (
                  <div
                    key={edge}
                    aria-live="polite"
                    className={cn(
                      "flex h-12 flex-col justify-center rounded-lg border px-3 transition-colors",
                      next
                        ? "border-primary/60 bg-primary/10"
                        : "border-white/10 bg-white/[0.03]",
                    )}
                  >
                    <span className="text-xs text-muted-foreground">
                      {edge === "from" ? "Start date" : "End date"}
                    </span>
                    <span
                      className={cn(
                        "text-sm font-medium tabular-nums",
                        !value && "text-muted-foreground",
                      )}
                    >
                      {value ? fmt(value) : next ? "Click a date" : "—"}
                    </span>
                  </div>
                );
                return i === 0 ? (
                  field
                ) : (
                  <Fragment key={edge}>
                    <ArrowRight className="size-4 text-muted-foreground" />
                    {field}
                  </Fragment>
                );
              })}
            </div>
          </div>
        )}

        <DialogFooter>
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button disabled={!canFetch} onClick={submit}>
            {busy && <Loader2 className="animate-spin" />}
            Fetch
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
