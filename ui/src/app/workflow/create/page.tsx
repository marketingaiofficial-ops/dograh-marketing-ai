"use client";

import { LayoutTemplate } from 'lucide-react';
import { useState } from 'react';

import { PageShell } from '@/components/layout/PageShell';
import { Button } from '@/components/ui/button';
import { CreateAgentDialog } from '@/components/workflow/templates/CreateAgentDialog';
import { WorkflowBuilder } from '@/components/workflow-builder/WorkflowBuilder';

export default function CreateWorkflowPage() {
    const [showTemplates, setShowTemplates] = useState(false);

    return <PageShell className="flex min-h-[calc(100vh-80px)] max-w-[1500px] flex-col py-6 md:px-8">
        <div className="mb-4 flex justify-end">
            <Button variant="outline" size="sm" onClick={() => setShowTemplates(true)}>
                <LayoutTemplate className="h-4 w-4" />Start from a template
            </Button>
        </div>
        <WorkflowBuilder />
        <CreateAgentDialog open={showTemplates} onOpenChange={setShowTemplates} />
    </PageShell>;
}
