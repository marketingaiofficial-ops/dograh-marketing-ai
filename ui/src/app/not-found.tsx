import Link from "next/link";

import { Button } from "@/components/ui/button";

export default function NotFound() {
    return (
        <div className="flex min-h-[60vh] flex-col items-center justify-center gap-3 px-4 text-center">
            <p className="label-mono">error 404</p>
            <h1 className="text-2xl font-semibold tracking-tight">This page could not be found</h1>
            <p className="max-w-md text-sm text-muted-foreground">
                The link may be old, or the page may have moved.
            </p>
            <Button asChild className="mt-2">
                <Link href="/overview">Back to overview</Link>
            </Button>
        </div>
    );
}
