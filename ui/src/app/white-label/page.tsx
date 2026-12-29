'use client';

/**
 * YourVoiceOS (fork add-on): a customer's own white-label page. It is in the
 * menu only after a platform admin gave white label to the workspace.
 */

import { PageLayout } from '@/components/layout/PageLayout';
import { useBrand } from '@/components/yvos/BrandingContext';
import { BrandingSection } from '@/components/yvos/BrandingSection';

export default function WhiteLabelPage() {
    const { brand, ready } = useBrand();
    return (
        <PageLayout eyebrow="manage" title="White label" description="Show your own brand to your team instead of ours.">
            <div className="space-y-6">
                <BrandingSection />
                {ready && !brand?.white_label_enabled && (
                    <p className="text-sm text-muted-foreground">White label is not part of this workspace yet. Ask us if you want it.</p>
                )}
            </div>
        </PageLayout>
    );
}
