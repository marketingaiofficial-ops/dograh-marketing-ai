'use client';

// YourVoiceOS (fork add-on): pick the customer who gets white label.

import { Plus } from 'lucide-react';
import { useEffect, useState } from 'react';

import type { CustomerOut } from '@/client/types.gen';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';

const SHOWN = 30;

export function GiveWhiteLabelDialog({ open, customers, busy, onGive, onNew, onClose }: {
    open: boolean;
    customers: CustomerOut[];
    /** The customer being saved. */
    busy: number | null;
    onGive: (customer: CustomerOut) => void;
    onNew: () => void;
    onClose: () => void;
}) {
    const [search, setSearch] = useState('');
    useEffect(() => {
        if (open) setSearch('');
    }, [open]);

    const q = search.trim().toLowerCase();
    const found = customers.filter(
        (c) => !c.deleted && !c.white_label
            && (!q || [c.name, c.owner_email, c.invited_owner_email, String(c.organization_id)].some((v) => v?.toLowerCase().includes(q))),
    );

    return (
        <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
            <DialogContent>
                <DialogHeader>
                    <DialogTitle>Give white label</DialogTitle>
                    <DialogDescription>
                        The customer gets a White label page in their own menu, where they set their name, logo, colour and domain.
                    </DialogDescription>
                </DialogHeader>
                <Input aria-label="Search customers" placeholder="Search name, email or id" value={search} onChange={(e) => setSearch(e.target.value)} />
                <ul className="max-h-72 divide-y overflow-y-auto rounded-md border">
                    {found.slice(0, SHOWN).map((c) => {
                        const name = c.name || `Workspace ${c.organization_id}`;
                        return (
                            <li key={c.organization_id} className="flex items-center justify-between gap-3 px-3 py-2">
                                <div className="min-w-0">
                                    <div className="truncate text-sm font-medium">{name}</div>
                                    <div className="truncate text-xs text-muted-foreground">
                                        #{c.organization_id} · {c.owner_email ?? (c.invited_owner_email ? `Invited: ${c.invited_owner_email}` : 'No owner')}
                                    </div>
                                </div>
                                <Button size="sm" variant="outline" disabled={busy !== null} aria-label={`Give white label to ${name}`} onClick={() => onGive(c)}>
                                    {busy === c.organization_id ? 'Saving…' : 'Give'}
                                </Button>
                            </li>
                        );
                    })}
                    {found.length === 0 && <li className="px-3 py-6 text-center text-sm text-muted-foreground">{q ? 'No customer matches.' : 'Every customer has white label already.'}</li>}
                    {found.length > SHOWN && <li className="px-3 py-2 text-center text-xs text-muted-foreground">{found.length - SHOWN} more. Search to find them.</li>}
                </ul>
                <Button variant="outline" onClick={onNew}><Plus className="mr-1 h-4 w-4" />Add a new customer with white label</Button>
            </DialogContent>
        </Dialog>
    );
}
