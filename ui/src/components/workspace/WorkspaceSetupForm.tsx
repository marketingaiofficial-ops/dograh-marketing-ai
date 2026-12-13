'use client';

import { ArrowLeft, Briefcase, Code2, Compass, Loader2, Users } from 'lucide-react';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import { toast } from 'sonner';

import {
    getProfileApiV1WorkspaceProfileGet,
    putProfileApiV1WorkspaceProfilePut,
    skipProfileApiV1WorkspaceProfileSkipPost,
} from '@/client/sdk.gen';
import type { WorkspaceProfileUpdate } from '@/client/types.gen';
import { BrandLogo } from '@/components/BrandLogo';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
    Select,
    SelectContent,
    SelectItem,
    SelectTrigger,
    SelectValue,
} from '@/components/ui/select';
import { useAuth } from '@/lib/auth';
import { cn } from '@/lib/utils';

import {
    HEARD_FROM,
    HUMAN_AGENTS,
    LANGUAGES,
    MONTHLY_MINUTES,
    type Persona,
    PERSONAS,
    voiceTip,
    workspaceInitials,
} from './workspaceOptions';

const PERSONA_ICONS: Record<Persona, typeof Briefcase> = {
    business: Briefcase,
    agency: Users,
    developer: Code2,
    other: Compass,
};

type Minutes = NonNullable<WorkspaceProfileUpdate['monthly_minutes']>;
type Agents = NonNullable<WorkspaceProfileUpdate['human_agents']>;

function detectTimezone(): string | undefined {
    try {
        return Intl.DateTimeFormat().resolvedOptions().timeZone || undefined;
    } catch {
        return undefined;
    }
}

/**
 * "Create your workspace" screen for brand-new sign-ups. One page: name,
 * who you are, expected call volume and the languages your agents speak,
 * with a live preview of the workspace on the right.
 */
export function WorkspaceSetupForm({ afterSave = '/after-sign-in' }: { afterSave?: string }) {
    const router = useRouter();
    const [name, setName] = useState('');
    const [persona, setPersona] = useState<Persona | null>(null);
    const [minutes, setMinutes] = useState<Minutes | ''>('');
    const [agents, setAgents] = useState<Agents | ''>('');
    const [languages, setLanguages] = useState<string[]>(['English', 'Hindi']);
    const [heardFrom, setHeardFrom] = useState<string[]>([]);
    const [step, setStep] = useState<1 | 2>(1);
    const [saving, setSaving] = useState(false);

    const { user, loading } = useAuth();

    // Pre-fill when the workspace was already set up (editing again). Waits
    // for sign-in to settle so the request carries the user's token.
    useEffect(() => {
        if (loading || !user) return;
        void getProfileApiV1WorkspaceProfileGet().then((res) => {
            const p = res.data?.profile;
            if (!p || p.skipped) return;
            setName(p.name ?? '');
            setPersona((p.persona as Persona | null | undefined) ?? null);
            setMinutes((p.monthly_minutes as Minutes | null | undefined) ?? '');
            setAgents((p.human_agents as Agents | null | undefined) ?? '');
            if (p.languages?.length) setLanguages(p.languages);
            if (p.heard_from?.length) setHeardFrom(p.heard_from);
        }).catch(() => undefined);
    }, [loading, user]);

    const trimmed = name.trim();
    const needsAgents = persona === 'business';
    const canContinue =
        trimmed.length > 0 &&
        trimmed.length <= 60 &&
        persona !== null &&
        minutes !== '' &&
        (!needsAgents || agents !== '') &&
        languages.length > 0 &&
        !saving;
    const canSubmit = canContinue && (step === 1 || heardFrom.length > 0);

    const toggle = (setter: React.Dispatch<React.SetStateAction<string[]>>) => (item: string) =>
        setter((prev) =>
            prev.includes(item) ? prev.filter((l) => l !== item) : [...prev, item],
        );
    const toggleLanguage = toggle(setLanguages);
    const toggleHeardFrom = toggle(setHeardFrom);

    // Step 1 only moves on; step 2 saves everything (Skip saves without it).
    const submit = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!canSubmit) return;
        if (step === 1) {
            setStep(2);
            return;
        }
        await save(heardFrom);
    };

    const save = async (sources: string[]) => {
        if (!canContinue || !persona || !minutes) return;
        setSaving(true);
        const body: WorkspaceProfileUpdate = {
            name: trimmed,
            persona,
            monthly_minutes: minutes,
            human_agents: needsAgents && agents ? agents : null,
            languages,
            heard_from: sources,
            timezone: detectTimezone(),
        };
        const res = await putProfileApiV1WorkspaceProfilePut({ body }).catch(() => null);
        if (!res || res.error) {
            setSaving(false);
            toast.error('Could not save your workspace. Please try again.');
            return;
        }
        router.replace(afterSave);
    };

    const skip = async () => {
        setSaving(true);
        await skipProfileApiV1WorkspaceProfileSkipPost().catch(() => null);
        router.replace(afterSave);
    };

    return (
        <div className="grid min-h-screen w-full bg-background lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <main className="flex min-h-screen flex-col overflow-y-auto">
                <div className="flex min-h-full items-center justify-center p-6 sm:p-10">
                    <form onSubmit={submit} className="w-full max-w-lg space-y-7" aria-label="Create your workspace">
                        {step === 2 ? (
                            <HeardFromStep
                                selected={heardFrom}
                                onToggle={toggleHeardFrom}
                                onBack={() => setStep(1)}
                                onSkip={() => void save([])}
                                saving={saving}
                            />
                        ) : (<>
                        <div className="space-y-2">
                            <BrandLogo className="h-7" />
                            <p className="label-mono pt-4">step 1 of 2 · workspace</p>
                            <h1 className="text-2xl font-semibold tracking-tight">Create your workspace</h1>
                            <p className="text-sm text-muted-foreground">
                                Your agents, phone numbers and call history live here. You can change this later in Settings.
                            </p>
                        </div>

                        <div className="space-y-2">
                            <Label htmlFor="workspace-name">Workspace name</Label>
                            <Input
                                id="workspace-name"
                                placeholder="e.g. Sharma Dental Clinic"
                                value={name}
                                maxLength={60}
                                autoFocus
                                onChange={(e) => setName(e.target.value)}
                            />
                        </div>

                        <fieldset className="space-y-2">
                            <legend className="text-sm font-medium">What best describes you?</legend>
                            <p className="text-xs text-muted-foreground">We&apos;ll tailor your workspace to it.</p>
                            <div className="grid grid-cols-2 gap-3 pt-1">
                                {PERSONAS.map((p) => {
                                    const Icon = PERSONA_ICONS[p.value];
                                    const active = persona === p.value;
                                    return (
                                        <button
                                            key={p.value}
                                            type="button"
                                            aria-pressed={active}
                                            onClick={() => setPersona(p.value)}
                                            className={cn(
                                                'flex flex-col items-start gap-2 rounded-xl border p-4 text-left transition-colors',
                                                active
                                                    ? 'border-cta bg-cta/5 ring-1 ring-cta'
                                                    : 'border-border hover:border-foreground/30 hover:bg-muted/40',
                                            )}
                                        >
                                            <Icon className={cn('h-5 w-5', active ? 'text-cta' : 'text-muted-foreground')} />
                                            <span className="text-sm font-medium">{p.title}</span>
                                            <span className="text-xs text-muted-foreground">{p.hint}</span>
                                        </button>
                                    );
                                })}
                            </div>
                        </fieldset>

                        <div className="space-y-2">
                            <Label htmlFor="monthly-minutes">How many call minutes do you expect each month?</Label>
                            <Select value={minutes} onValueChange={(v) => setMinutes(v as Minutes)}>
                                <SelectTrigger id="monthly-minutes" className="w-full">
                                    <SelectValue placeholder="Select" />
                                </SelectTrigger>
                                <SelectContent>
                                    {MONTHLY_MINUTES.map((m) => (
                                        <SelectItem key={m.value} value={m.value}>{m.label}</SelectItem>
                                    ))}
                                </SelectContent>
                            </Select>
                        </div>

                        {needsAgents && (
                            <div className="space-y-2">
                                <Label htmlFor="human-agents">How big is your calling team today?</Label>
                                <Select value={agents} onValueChange={(v) => setAgents(v as Agents)}>
                                    <SelectTrigger id="human-agents" className="w-full">
                                        <SelectValue placeholder="Select" />
                                    </SelectTrigger>
                                    <SelectContent>
                                        {HUMAN_AGENTS.map((a) => (
                                            <SelectItem key={a.value} value={a.value}>{a.label}</SelectItem>
                                        ))}
                                    </SelectContent>
                                </Select>
                            </div>
                        )}

                        <fieldset className="space-y-2">
                            <legend className="text-sm font-medium">Which languages will your agents speak?</legend>
                            <div className="flex flex-wrap gap-2 pt-1">
                                {LANGUAGES.map((lang) => {
                                    const active = languages.includes(lang);
                                    return (
                                        <button
                                            key={lang}
                                            type="button"
                                            aria-pressed={active}
                                            onClick={() => toggleLanguage(lang)}
                                            className={cn(
                                                'rounded-full border px-3 py-1.5 text-xs font-medium transition-colors',
                                                active
                                                    ? 'border-cta bg-cta text-cta-foreground'
                                                    : 'border-border text-muted-foreground hover:border-foreground/30',
                                            )}
                                        >
                                            {lang}
                                        </button>
                                    );
                                })}
                            </div>
                            <p className="text-xs text-muted-foreground">{voiceTip(languages)}</p>
                        </fieldset>

                        </>)}

                        <div className="space-y-3">
                            <Button type="submit" className="w-full" disabled={!canSubmit}>
                                {saving && <Loader2 className="h-4 w-4 animate-spin" />}
                                Continue
                            </Button>
                            {step === 1 && <button
                                type="button"
                                onClick={() => void skip()}
                                disabled={saving}
                                className="w-full text-center text-xs text-muted-foreground underline-offset-4 hover:underline"
                            >
                                Skip for now
                            </button>}
                        </div>
                    </form>
                </div>
            </main>

            <WorkspacePreview name={trimmed} persona={persona} languages={languages} />
        </div>
    );
}

/** Right-hand live preview: a sketch of the YourVoiceOS sidebar. */
function WorkspacePreview({ name, persona, languages }: { name: string; persona: Persona | null; languages: string[] }) {
    const personaLabel = PERSONAS.find((p) => p.value === persona)?.title;
    return (
        <aside
            aria-label="Workspace preview"
            className="relative hidden overflow-hidden border-l border-border/60 bg-muted/40 lg:block"
        >
            <div
                aria-hidden
                className="pointer-events-none absolute -right-24 top-1/4 size-[28rem] rounded-full opacity-20 blur-3xl"
                style={{ background: 'radial-gradient(circle, var(--cta), transparent 70%)' }}
            />
            <div className="absolute left-16 top-16 bottom-0 right-0 flex overflow-hidden rounded-tl-2xl border-l border-t border-border bg-background shadow-xl">
                <div className="w-72 shrink-0 space-y-5 border-r border-border/70 p-5">
                    <BrandLogo className="h-6" />
                    <div className="flex items-center gap-3 rounded-xl border border-border/70 bg-card p-3">
                        <div className="flex size-10 shrink-0 items-center justify-center rounded-lg bg-cta font-mono text-sm font-semibold text-cta-foreground">
                            {workspaceInitials(name)}
                        </div>
                        <div className="min-w-0">
                            <p className="text-xs text-muted-foreground">Workspace</p>
                            <p className="truncate text-sm font-medium" data-testid="preview-name">
                                {name || 'Your workspace'}
                            </p>
                        </div>
                    </div>
                    {personaLabel && (
                        <p className="label-mono">{personaLabel}</p>
                    )}
                    <div className="space-y-3 pt-1">
                        {['Agents', 'Phone numbers', 'Campaigns', 'Call history', 'Usage'].map((item) => (
                            <div key={item} className="flex items-center gap-3 text-sm text-muted-foreground">
                                <span className="size-4 rounded-full border border-dashed border-muted-foreground/50" />
                                {item}
                            </div>
                        ))}
                    </div>
                    {languages.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-2">
                            {languages.slice(0, 8).map((l) => (
                                <span key={l} className="rounded-full bg-muted px-2 py-0.5 text-[11px] text-muted-foreground">{l}</span>
                            ))}
                        </div>
                    )}
                </div>
                <div className="flex-1 space-y-4 p-6">
                    <div className="h-3 w-40 rounded-full bg-muted" />
                    <div className="h-24 rounded-xl border border-dashed border-border" />
                    <div className="h-3 w-56 rounded-full bg-muted" />
                    <div className="h-3 w-48 rounded-full bg-muted" />
                </div>
            </div>
        </aside>
    );
}

function HeardFromStep({ selected, onToggle, onBack, onSkip, saving }: {
    selected: string[];
    onToggle: (item: string) => void;
    onBack: () => void;
    onSkip: () => void;
    saving: boolean;
}) {
    return (
        <div className="space-y-6">
            <div className="flex items-center justify-between">
                <button
                    type="button"
                    onClick={onBack}
                    aria-label="Back"
                    className="rounded-md p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                >
                    <ArrowLeft className="h-4 w-4" />
                </button>
                <button
                    type="button"
                    onClick={onSkip}
                    disabled={saving}
                    className="text-xs text-muted-foreground underline-offset-4 hover:underline"
                >
                    Skip
                </button>
            </div>
            <div className="space-y-2">
                <p className="label-mono">step 2 of 2 · almost done</p>
                <h1 className="text-2xl font-semibold tracking-tight">How did you hear about us?</h1>
                <p className="text-sm text-muted-foreground">Pick all that apply.</p>
            </div>
            <div className="flex flex-wrap gap-2">
                {HEARD_FROM.map((item) => {
                    const active = selected.includes(item);
                    return (
                        <button
                            key={item}
                            type="button"
                            aria-pressed={active}
                            onClick={() => onToggle(item)}
                            className={cn(
                                'rounded-full border px-3 py-1.5 text-xs font-medium transition-colors',
                                active
                                    ? 'border-cta bg-cta text-cta-foreground'
                                    : 'border-border text-muted-foreground hover:border-foreground/30',
                            )}
                        >
                            {item}
                        </button>
                    );
                })}
            </div>
        </div>
    );
}
