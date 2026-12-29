'use client';

import { Button } from '@/components/ui/button';

export function Pager({ offset, pageSize, total, onChange }: {
    offset: number;
    pageSize: number;
    total: number;
    onChange: (offset: number) => void;
}) {
    return (
        <div className="mt-4 flex items-center justify-between text-sm text-muted-foreground">
            <span>{total === 0 ? '0' : `${offset + 1}–${Math.min(offset + pageSize, total)}`} of {total}</span>
            <div className="flex gap-2">
                <Button size="sm" variant="outline" disabled={offset === 0} onClick={() => onChange(Math.max(0, offset - pageSize))}>Previous</Button>
                <Button size="sm" variant="outline" disabled={offset + pageSize >= total} onClick={() => onChange(offset + pageSize)}>Next</Button>
            </div>
        </div>
    );
}
