import { useRouter } from 'next/navigation';
import { useState, useTransition } from 'react';
import { toast } from 'sonner';

import { createWorkflowApiV1WorkflowCreateDefinitionPost } from '@/client/sdk.gen';
import { detailFromError } from '@/lib/apiError';
import { useAuth } from '@/lib/auth';
import logger from '@/lib/logger';

import { type AgentTemplate, type AgentType, buildTemplate, type TemplateAnswers } from './buildTemplate';

/** Creates an agent from a ready-made template and opens it in the editor. */
export function useCreateFromTemplate() {
    const router = useRouter();
    const { user, loading: authLoading, getAccessToken } = useAuth();
    const [isCreating, setIsCreating] = useState(false);
    const [isOpening, startOpening] = useTransition();
    const ready = !authLoading && Boolean(user);

    const createFromTemplate = async (template: AgentTemplate, type: AgentType, answers: TemplateAnswers) => {
        if (isCreating || isOpening || !ready) return;
        setIsCreating(true);
        try {
            const accessToken = await getAccessToken();
            const response = await createWorkflowApiV1WorkflowCreateDefinitionPost({
                body: {
                    name: template.name,
                    workflow_definition: buildTemplate(template, type, answers) as unknown as { [key: string]: unknown },
                },
                headers: { 'Authorization': `Bearer ${accessToken}` },
            });
            if (response.error || !response.data?.id) {
                toast.error(detailFromError(response.error, 'Failed to create the agent'));
                return;
            }
            const workflowId = response.data.id;
            startOpening(() => router.push(`/workflow/${workflowId}`));
        } catch (err) {
            logger.error(`Error creating agent from template: ${err}`);
            toast.error('Failed to create the agent');
        } finally {
            setIsCreating(false);
        }
    };

    const pendingLabel = isCreating ? 'Creating Agent…' : isOpening ? 'Opening Agent…' : null;
    return { createFromTemplate, pendingLabel, ready };
}
