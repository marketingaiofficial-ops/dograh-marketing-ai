'use client';

import { Settings2 } from 'lucide-react';
import { useEffect, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover';
import { RadioGroup, RadioGroupItem } from '@/components/ui/radio-group';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import type { FieldSummary, SuccessMode } from '@/lib/analyticsApi';

export type RangePreset = 'today' | 'yesterday' | '7d' | '30d' | '90d' | 'mtd' | 'lastmonth' | 'custom';

export const RANGE_LABELS: Record<RangePreset, string> = {
  today: 'Today',
  yesterday: 'Yesterday',
  '7d': 'Last 7 days',
  '30d': 'Last 30 days',
  '90d': 'Last 90 days',
  mtd: 'This month',
  lastmonth: 'Last month',
  custom: 'Custom range',
};

/** Today's date (YYYY-MM-DD) as seen in ``timezone``. */
export function todayIn(timezone: string, now = new Date()): string {
  return new Intl.DateTimeFormat('en-CA', {
    timeZone: timezone,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(now);
}

function shift(day: string, days: number): string {
  const d = new Date(`${day}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

export function presetRange(preset: RangePreset, timezone: string, now = new Date()): { start: string; end: string } | null {
  const today = todayIn(timezone, now);
  switch (preset) {
    case 'today':
      return { start: today, end: today };
    case 'yesterday':
      return { start: shift(today, -1), end: shift(today, -1) };
    case '7d':
      return { start: shift(today, -6), end: today };
    case '30d':
      return { start: shift(today, -29), end: today };
    case '90d':
      return { start: shift(today, -89), end: today };
    case 'mtd':
      return { start: `${today.slice(0, 8)}01`, end: today };
    case 'lastmonth': {
      const firstThis = `${today.slice(0, 8)}01`;
      const lastPrev = shift(firstThis, -1);
      return { start: `${lastPrev.slice(0, 8)}01`, end: lastPrev };
    }
    default:
      return null;
  }
}

export interface SuccessSettings {
  mode: SuccessMode;
  values: string[];
  field: string;
  minSeconds: number;
}

export const DEFAULT_SUCCESS: SuccessSettings = { mode: 'auto', values: [], field: '', minSeconds: 30 };

export function SuccessRuleButton({
  value,
  onChange,
  dispositions,
  fields,
  description,
}: {
  value: SuccessSettings;
  onChange: (v: SuccessSettings) => void;
  dispositions: string[];
  fields: FieldSummary[];
  description: string;
}) {
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<SuccessSettings>(value);
  useEffect(() => {
    if (open) setDraft(value);
  }, [open, value]);
  const knownDispositions = Array.from(new Set([...dispositions, ...draft.values])).filter((d) => d && d !== 'UNKNOWN');
  const yesNoFields = fields.filter((f) => f.type !== 'number' && f.distinct_values <= 10);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button variant="outline" size="sm" title={`Successful call = ${description}`}>
          <Settings2 className="mr-1.5 h-4 w-4" />
          Success rule
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-[340px] space-y-4" align="end">
        <div>
          <p className="text-sm font-medium">What counts as a successful call?</p>
          <p className="text-xs text-muted-foreground">Used for the success rate everywhere on this page.</p>
        </div>
        <RadioGroup value={draft.mode} onValueChange={(m) => setDraft({ ...draft, mode: m as SuccessMode })} className="space-y-3">
          <div className="space-y-2">
            <div className="flex items-center gap-2">
              <RadioGroupItem value="auto" id="sr-auto" />
              <Label htmlFor="sr-auto">Connected and lasted long enough</Label>
            </div>
            {draft.mode === 'auto' && (
              <div className="flex items-center gap-2 pl-6 text-sm">
                <span>At least</span>
                <Input
                  type="number"
                  min={0}
                  max={3600}
                  className="h-8 w-20"
                  value={draft.minSeconds}
                  onChange={(e) => setDraft({ ...draft, minSeconds: Math.max(0, Number(e.target.value) || 0) })}
                />
                <span>seconds, not voicemail, no error</span>
              </div>
            )}
          </div>
          <div className="space-y-2">
            <div className="flex items-center gap-2">
              <RadioGroupItem value="dispositions" id="sr-disp" />
              <Label htmlFor="sr-disp">Call ended with one of these dispositions</Label>
            </div>
            {draft.mode === 'dispositions' && (
              <div className="max-h-40 space-y-1.5 overflow-y-auto pl-6">
                {knownDispositions.length === 0 && <p className="text-xs text-muted-foreground">No dispositions in this range yet.</p>}
                {knownDispositions.map((d) => (
                  <label key={d} className="flex items-center gap-2 text-sm">
                    <Checkbox
                      checked={draft.values.includes(d)}
                      onCheckedChange={(c) =>
                        setDraft({
                          ...draft,
                          values: c ? [...draft.values, d] : draft.values.filter((v) => v !== d),
                        })
                      }
                    />
                    {d}
                  </label>
                ))}
              </div>
            )}
          </div>
          <div className="space-y-2">
            <div className="flex items-center gap-2">
              <RadioGroupItem value="field" id="sr-field" />
              <Label htmlFor="sr-field">An extracted field is yes/true</Label>
            </div>
            {draft.mode === 'field' && (
              <div className="pl-6">
                {yesNoFields.length === 0 ? (
                  <p className="text-xs text-muted-foreground">No yes/no fields extracted in this range yet.</p>
                ) : (
                  <Select value={draft.field} onValueChange={(f) => setDraft({ ...draft, field: f })}>
                    <SelectTrigger className="h-8">
                      <SelectValue placeholder="Pick a field" />
                    </SelectTrigger>
                    <SelectContent>
                      {yesNoFields.map((f) => (
                        <SelectItem key={f.name} value={f.name}>
                          {f.name}
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                )}
              </div>
            )}
          </div>
        </RadioGroup>
        <div className="flex justify-end gap-2">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => {
              onChange(DEFAULT_SUCCESS);
              setOpen(false);
            }}
          >
            Reset
          </Button>
          <Button
            size="sm"
            disabled={(draft.mode === 'dispositions' && !draft.values.length) || (draft.mode === 'field' && !draft.field)}
            onClick={() => {
              onChange(draft);
              setOpen(false);
            }}
          >
            Apply
          </Button>
        </div>
      </PopoverContent>
    </Popover>
  );
}
