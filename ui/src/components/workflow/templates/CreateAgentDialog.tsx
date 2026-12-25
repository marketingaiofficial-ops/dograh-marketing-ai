'use client';

import { BellRing, Braces, CalendarCheck, ChevronRight, ConciergeBell, Filter, Headset, Loader2, type LucideIcon, Megaphone, PhoneIncoming, PhoneOutgoing, Plus, Search, Sparkles, Wallet, Workflow } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { type ReactNode, useRef, useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { useOrganizationTimezone } from '@/hooks/useOrganizationTimezone';
import { cn } from '@/lib/utils';

import { useCreateBlankWorkflow } from '../useCreateBlankWorkflow';
import { type AgentTemplate, type AgentType, TEMPLATE_CATEGORIES, type TemplateCategory, type TemplateTool, templateTools, templateVariables } from './buildTemplate';
import { AGENT_TEMPLATES } from './catalog';
import { useCreateFromTemplate } from './useCreateFromTemplate';

const AGENT_TYPES: { value: AgentType; label: string; description: string; icon: LucideIcon; tone: string }[] = [
    { value: 'single', label: 'Single prompt', description: 'Easy to start. One prompt holds the whole conversation.', icon: Braces, tone: 'bg-chart-1/15 text-chart-1' },
    { value: 'flow', label: 'Conversational flow', description: 'Step by step. Best for real calls that must follow a process.', icon: Workflow, tone: 'bg-chart-4/15 text-chart-4' },
];

const CATEGORY_LOOK: Record<TemplateCategory, { icon: LucideIcon; tone: string }> = {
    'Receptionist': { icon: ConciergeBell, tone: 'bg-chart-1/15 text-chart-1' },
    'Outbound Sales & Reactivation': { icon: Megaphone, tone: 'bg-chart-2/15 text-chart-2' },
    'Appointment Booking': { icon: CalendarCheck, tone: 'bg-chart-4/15 text-chart-4' },
    'Lead Qualification': { icon: Filter, tone: 'bg-chart-3/15 text-chart-3' },
    'Customer Service': { icon: Headset, tone: 'bg-chart-1/15 text-chart-1' },
    'Reminders & Follow-ups': { icon: BellRing, tone: 'bg-chart-3/15 text-chart-3' },
    'Payments & Collections': { icon: Wallet, tone: 'bg-chart-5/15 text-chart-5' },
};

const DIRECTIONS: Record<AgentTemplate['direction'], { icon: LucideIcon; label: string }> = {
    inbound: { icon: PhoneIncoming, label: 'Answers calls' },
    outbound: { icon: PhoneOutgoing, label: 'Makes calls' },
};

const TOOL_LABELS: Record<TemplateTool, string> = {
    calendar: 'I will connect a calendar, so it can book during the call',
    transfer: 'I will connect call transfer, so it can pass the call to my team',
};

type Selection = 'blank' | 'generate' | AgentTemplate;

function OptionCard({ selected, dashed, onSelect, children }: { selected: boolean; dashed?: boolean; onSelect: () => void; children: ReactNode }) {
    return <button
        type="button"
        aria-pressed={selected}
        onClick={onSelect}
        className={cn(
            'flex min-w-0 cursor-pointer flex-col items-start gap-1.5 rounded-lg border bg-card p-4 text-left outline-none transition-colors hover:bg-accent/40 focus-visible:ring-[3px] focus-visible:ring-ring/50',
            dashed && 'border-dashed',
            selected && 'border-solid border-primary bg-accent/40',
        )}
    >
        {children}
    </button>;
}

function IconTile({ icon: Icon, tone, label }: { icon: LucideIcon; tone: string; label?: string }) {
    return <span title={label} className={cn('flex size-6 shrink-0 items-center justify-center rounded-md', tone)}>
        <Icon aria-hidden className="size-3.5" />
        {label && <span className="sr-only">{label}</span>}
    </span>;
}

function TemplateDetails({ template }: { template: AgentTemplate }) {
    const variables = templateVariables(template);
    return <div className="max-h-40 space-y-2 overflow-y-auto text-xs leading-5 text-muted-foreground">
        <p className="text-sm font-medium text-foreground">{template.name}<span className="ml-2 text-xs font-normal text-muted-foreground">{DIRECTIONS[template.direction].label}</span></p>
        <p><span className="font-medium text-foreground">Steps: </span>{template.steps.map(step => step.name).join(', ')}</p>
        {variables.length > 0 && <p>
            <span className="font-medium text-foreground">Call details it can use: </span>
            {variables.map((name, index) => <span key={name}>{index > 0 && ', '}<code className="rounded bg-muted px-1">{name}</code></span>)}
        </p>}
        <div>
            <p className="font-medium text-foreground">Before real calls</p>
            <ul className="list-disc space-y-0.5 pl-4">{template.setup.map(item => <li key={item}>{item}</li>)}</ul>
        </div>
    </div>;
}

/** Create agent: start blank, describe it to the builder, or open a ready-made template. */
export function CreateAgentDialog({ open, onOpenChange }: { open: boolean; onOpenChange: (open: boolean) => void }) {
    const router = useRouter();
    const timezone = useOrganizationTimezone();
    const blank = useCreateBlankWorkflow();
    const fromTemplate = useCreateFromTemplate();

    const [type, setType] = useState<AgentType>('flow');
    const [category, setCategory] = useState<TemplateCategory | 'All'>('All');
    const [search, setSearch] = useState('');
    const [selection, setSelection] = useState<Selection | null>(null);
    const [business, setBusiness] = useState('');
    const [agent, setAgent] = useState('Maya');
    const [tools, setTools] = useState<TemplateTool[]>([]);
    const [showMissing, setShowMissing] = useState(false);

    const tabs = useRef<HTMLDivElement>(null);

    const template = typeof selection === 'object' ? selection : null;
    const pendingLabel = blank.pendingLabel ?? fromTemplate.pendingLabel;
    const missingBusiness = showMissing && !business.trim();
    const missingAgent = showMissing && !agent.trim();

    const query = search.trim().toLowerCase();
    const templates = AGENT_TEMPLATES.filter(item =>
        (category === 'All' || item.category === category)
        && (!query || `${item.name} ${item.description} ${item.category}`.toLowerCase().includes(query)));

    // A selection that is filtered out of view must not be what gets created.
    const filterBy = (change: () => void) => { setSelection(null); setTools([]); change(); };

    const create = () => {
        if (selection === 'generate') {
            onOpenChange(false);
            router.push('/workflow/create');
        } else if (selection === 'blank') {
            void blank.createBlankWorkflow();
        } else if (selection) {
            if (!business.trim() || !agent.trim()) { setShowMissing(true); return; }
            void fromTemplate.createFromTemplate(selection, type, { business, agent, timezone, tools });
        }
    };

    return <Dialog open={open} onOpenChange={next => { if (!pendingLabel) onOpenChange(next); }}>
        <DialogContent className="flex max-h-[90vh] flex-col gap-0 p-0 sm:max-w-3xl">
            <DialogHeader className="border-b px-6 py-4">
                <DialogTitle className="text-base">Create agent</DialogTitle>
                <DialogDescription className="sr-only">Choose a type, then start blank, describe your agent, or pick a template.</DialogDescription>
            </DialogHeader>

            <div className="min-h-0 flex-1 space-y-6 overflow-y-auto px-6 py-5">
                <section aria-labelledby="agent-type" className="space-y-3">
                    <h3 id="agent-type" className="text-sm font-medium">Type</h3>
                    <div className="grid gap-3 sm:grid-cols-2">
                        {AGENT_TYPES.map(({ value, label, description, icon, tone }) =>
                            <OptionCard key={value} selected={type === value} onSelect={() => setType(value)}>
                                <span className="flex items-center gap-2 text-sm font-medium"><IconTile icon={icon} tone={tone} />{label}</span>
                                <span className="text-xs text-muted-foreground">{description}</span>
                            </OptionCard>)}
                    </div>
                </section>

                <section aria-labelledby="agent-templates" className="space-y-3">
                    <div className="flex flex-wrap items-center justify-between gap-3">
                        <h3 id="agent-templates" className="text-sm font-medium">Templates</h3>
                        <div className="relative w-full sm:w-56">
                            <Search className="pointer-events-none absolute left-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-foreground" />
                            <Input aria-label="Search templates" placeholder="Search templates" className="h-8 pl-8" value={search}
                                onChange={event => { const { value } = event.target; filterBy(() => setSearch(value)); }} />
                        </div>
                    </div>
                    <div className="flex items-end border-b">
                        <div ref={tabs} role="group" aria-label="Template categories" className="flex min-w-0 flex-1 gap-5 overflow-x-auto [scrollbar-width:none]">
                            {(['All', ...TEMPLATE_CATEGORIES] as const).map(item =>
                                <button key={item} type="button" aria-pressed={category === item} onClick={() => filterBy(() => setCategory(item))}
                                    className={cn(
                                        'cursor-pointer whitespace-nowrap border-b-2 border-transparent pb-2 text-sm text-muted-foreground outline-none hover:text-foreground focus-visible:text-foreground focus-visible:underline',
                                        category === item && 'border-primary font-medium text-foreground',
                                    )}>{item}</button>)}
                        </div>
                        <Button type="button" variant="ghost" size="icon" className="size-8 shrink-0" aria-label="Show more categories"
                            onClick={() => tabs.current?.scrollBy({ left: 240, behavior: 'smooth' })}><ChevronRight className="h-4 w-4" /></Button>
                    </div>
                    <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                        {category === 'All' && !query && <>
                            <OptionCard dashed selected={selection === 'blank'} onSelect={() => setSelection('blank')}>
                                <IconTile icon={Plus} tone="bg-muted text-muted-foreground" />
                                <span className="text-sm font-medium">Build from scratch</span>
                                <span className="text-xs text-muted-foreground">Start with a blank agent</span>
                            </OptionCard>
                            <OptionCard dashed selected={selection === 'generate'} onSelect={() => setSelection('generate')}>
                                <span className="flex w-full items-center justify-between gap-2">
                                    <IconTile icon={Sparkles} tone="bg-chart-4/15 text-chart-4" />
                                    <Badge variant="secondary">Suggested</Badge>
                                </span>
                                <span className="text-sm font-medium">Generate from prompt</span>
                                <span className="text-xs text-muted-foreground">Describe it, AI builds your agent</span>
                            </OptionCard>
                        </>}
                        {templates.map(item => <OptionCard key={item.id} selected={selection === item} onSelect={() => { setSelection(item); setTools([]); }}>
                            <span className="flex gap-1.5">
                                <IconTile {...CATEGORY_LOOK[item.category]} label={item.category} />
                                <IconTile icon={DIRECTIONS[item.direction].icon} tone="bg-muted text-muted-foreground" label={DIRECTIONS[item.direction].label} />
                            </span>
                            <span className="text-sm font-medium">{item.name}</span>
                            <span className="text-xs leading-5 text-muted-foreground">{item.description}</span>
                        </OptionCard>)}
                    </div>
                    {templates.length === 0 && <p className="py-6 text-center text-sm text-muted-foreground">No template matches. Try another word, or generate one from a prompt.</p>}
                </section>
            </div>

            <form className="space-y-4 border-t px-6 py-4" onSubmit={event => { event.preventDefault(); create(); }}>
                {template && <>
                    <TemplateDetails template={template} />
                    <div className="grid gap-3 sm:grid-cols-2">
                        <div className="space-y-1.5">
                            <Label htmlFor="template-business">Business name</Label>
                            <Input id="template-business" value={business} maxLength={80} placeholder="Said in the greeting" aria-invalid={missingBusiness}
                                aria-describedby={missingBusiness ? 'template-business-error' : undefined} onChange={event => setBusiness(event.target.value)} />
                            {missingBusiness && <p id="template-business-error" role="alert" className="text-xs text-destructive">Enter your business name.</p>}
                        </div>
                        <div className="space-y-1.5">
                            <Label htmlFor="template-agent">Agent&apos;s name</Label>
                            <Input id="template-agent" value={agent} maxLength={40} aria-invalid={missingAgent}
                                aria-describedby={missingAgent ? 'template-agent-error' : undefined} onChange={event => setAgent(event.target.value)} />
                            {missingAgent && <p id="template-agent-error" role="alert" className="text-xs text-destructive">Enter a name for the agent.</p>}
                        </div>
                    </div>
                    {templateTools(template).length > 0 && <div role="group" aria-label="Tools for this agent" className="space-y-2">
                        {templateTools(template).map(tool => <div key={tool} className="flex items-center gap-2">
                            <Checkbox id={`template-tool-${tool}`} checked={tools.includes(tool)}
                                onCheckedChange={checked => setTools(current => checked === true ? [...current, tool] : current.filter(item => item !== tool))} />
                            <Label htmlFor={`template-tool-${tool}`} className="text-xs font-normal">{TOOL_LABELS[tool]}</Label>
                        </div>)}
                    </div>}
                </>}
                <div className="flex justify-end">
                    <Button type="submit" disabled={!selection || Boolean(pendingLabel) || !fromTemplate.ready}>
                        {pendingLabel && <Loader2 className="h-4 w-4 motion-safe:animate-spin" />}
                        <span aria-live="polite">{pendingLabel ?? 'Create agent'}</span>
                    </Button>
                </div>
            </form>
        </DialogContent>
    </Dialog>;
}
