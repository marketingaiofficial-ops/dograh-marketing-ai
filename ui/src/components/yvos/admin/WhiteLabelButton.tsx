'use client';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';

/** Gives white label to one customer, or takes it back. */
export function WhiteLabelButton({ name, on, disabled, onChange }: {
    name: string;
    on: boolean;
    disabled?: boolean;
    onChange: (on: boolean) => void;
}) {
    if (!on) {
        return (
            <Button size="sm" variant="outline" disabled={disabled} aria-label={`Give white label to ${name}`} onClick={() => onChange(true)}>
                Give white label
            </Button>
        );
    }
    return (
        <div className="flex items-center gap-1">
            <Badge>On</Badge>
            <Button size="sm" variant="ghost" disabled={disabled} aria-label={`Remove white label from ${name}`} onClick={() => onChange(false)}>
                Remove
            </Button>
        </div>
    );
}
