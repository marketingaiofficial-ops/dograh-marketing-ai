import { WorkspaceSetupForm } from '@/components/workspace/WorkspaceSetupForm';

export default async function WorkspaceSetupPage({
    searchParams,
}: {
    searchParams: Promise<{ return?: string }>;
}) {
    const { return: returnTo } = await searchParams;
    // Only allow returning to Settings; everything else goes through the
    // normal post-sign-in redirect.
    const afterSave = returnTo === '/settings' ? '/settings' : '/after-sign-in';
    return <WorkspaceSetupForm afterSave={afterSave} />;
}
