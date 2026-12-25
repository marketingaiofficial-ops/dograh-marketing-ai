'use client';

import { PlusIcon } from 'lucide-react';
import { useState } from 'react';

import { Button } from "@/components/ui/button";

import { CreateAgentDialog } from './templates/CreateAgentDialog';

export function CreateWorkflowButton() {
    const [isOpen, setIsOpen] = useState(false);

    return (
        <>
            <Button onClick={() => setIsOpen(true)}>
                <PlusIcon className="w-4 h-4" />
                Create Agent
            </Button>
            <CreateAgentDialog open={isOpen} onOpenChange={setIsOpen} />
        </>
    );
}
