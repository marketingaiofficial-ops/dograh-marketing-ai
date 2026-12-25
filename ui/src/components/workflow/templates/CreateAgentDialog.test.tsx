import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import { createWorkflowApiV1WorkflowCreateDefinitionPost } from '@/client/sdk.gen';

import { CreateWorkflowButton } from '../CreateWorkflowButton';

const { push, error } = vi.hoisted(() => ({ push: vi.fn(), error: vi.fn() }));
vi.mock('next/navigation', () => ({ useRouter: () => ({ push }) }));
vi.mock('sonner', () => ({ toast: { error } }));
vi.mock('@/lib/auth', () => ({
    useAuth: () => ({ user: {}, loading: false, getAccessToken: async () => 'token' }),
}));
vi.mock('@/hooks/useOrganizationTimezone', () => ({ useOrganizationTimezone: () => 'Asia/Kolkata' }));
vi.mock('@/client/sdk.gen', () => ({ createWorkflowApiV1WorkflowCreateDefinitionPost: vi.fn() }));

// The checkbox measures itself, which jsdom cannot do.
vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} });

const createApi = vi.mocked(createWorkflowApiV1WorkflowCreateDefinitionPost);
const respond = (value: object) => createApi.mockResolvedValue(value as Awaited<ReturnType<typeof createWorkflowApiV1WorkflowCreateDefinitionPost>>);
const card = (name: RegExp) => screen.getByRole('button', { name });
const submit = () => fireEvent.click(screen.getByRole('button', { name: 'Create agent' }));
const sentBody = () => createApi.mock.calls[0][0].body as unknown as { name: string; workflow_definition: { nodes: { type: string; data: { greeting?: string } }[] } };

describe('create agent dialog', () => {
    beforeEach(() => {
        vi.clearAllMocks();
        respond({ data: { id: 42 } });
        render(<CreateWorkflowButton />);
        fireEvent.keyDown(screen.getByRole('button', { name: 'Create Agent' }), { key: 'Enter' });
        expect(screen.getAllByRole('menuitem').map(item => item.querySelector('.font-medium')!.textContent))
            .toEqual(['Use Agent Builder', 'Blank Canvas', 'Templates']);
        fireEvent.click(screen.getByRole('menuitem', { name: /Templates/ }));
    });

    it('creates a conversational flow from a template and opens it', async () => {
        fireEvent.click(card(/Restaurant Reservation/));
        fireEvent.change(screen.getByLabelText('Business name'), { target: { value: 'Spice Garden' } });
        submit();
        await waitFor(() => expect(push).toHaveBeenCalledWith('/workflow/42'));
        expect(sentBody().name).toBe('Restaurant Reservation');
        const start = sentBody().workflow_definition.nodes.find(node => node.type === 'startCall')!;
        expect(start.data.greeting).toContain('Spice Garden');
        expect(sentBody().workflow_definition.nodes.length).toBeGreaterThan(4);
    });

    it('lets the agent book only when the user says a calendar will be connected', async () => {
        fireEvent.click(card(/Restaurant Reservation/));
        fireEvent.change(screen.getByLabelText('Business name'), { target: { value: 'Spice Garden' } });
        const calendar = screen.getByRole('checkbox', { name: /connect a calendar/ });
        expect(calendar.getAttribute('aria-checked')).toBe('false');
        fireEvent.click(calendar);
        submit();
        await waitFor(() => expect(createApi).toHaveBeenCalled());
        expect(JSON.stringify(sentBody())).toContain('Check the calendar tool');
    });

    it('creates one prompt when Single prompt is chosen', async () => {
        fireEvent.click(card(/^Single prompt/));
        fireEvent.click(card(/Payment Reminder/));
        fireEvent.change(screen.getByLabelText('Business name'), { target: { value: 'Acme' } });
        submit();
        await waitFor(() => expect(createApi).toHaveBeenCalled());
        expect(sentBody().workflow_definition.nodes.map(node => node.type)).toEqual(['startCall', 'endCall']);
    });

    it('shows the exact prompt a Single prompt agent will get', async () => {
        fireEvent.click(card(/^Single prompt/));
        fireEvent.click(card(/Front Desk Receptionist/));
        const preview = () => screen.getByRole('region', { name: 'Prompt preview' }).textContent!;
        expect(preview()).toContain('[your business]');
        fireEvent.change(screen.getByLabelText('Business name'), { target: { value: 'Acme' } });
        fireEvent.click(screen.getByRole('checkbox', { name: /connect a calendar/ }));
        const shown = preview();
        expect(shown).toMatch(/^# Role\nYou are Maya/);
        submit();
        await waitFor(() => expect(createApi).toHaveBeenCalled());
        expect((sentBody().workflow_definition.nodes[0].data as { prompt: string }).prompt).toBe(shown);
    });

    it('shows the steps instead of a prompt for a conversational flow', () => {
        fireEvent.click(card(/Front Desk Receptionist/));
        expect(screen.getByRole('list', { name: 'Steps' }).children.length).toBeGreaterThan(2);
        expect(screen.queryByRole('region', { name: 'Prompt preview' })).toBeNull();
    });

    it('asks for the business name instead of creating a nameless agent', () => {
        fireEvent.click(card(/Front Desk Receptionist/));
        submit();
        expect(screen.getByRole('alert').textContent).toBe('Enter your business name.');
        expect(document.activeElement).toBe(screen.getByLabelText('Business name'));
        expect(createApi).not.toHaveBeenCalled();
    });

    it('still builds a blank agent and still opens the AI builder', async () => {
        fireEvent.click(card(/Build from scratch/));
        submit();
        await waitFor(() => expect(push).toHaveBeenCalledWith('/workflow/42'));
        expect(sentBody().workflow_definition.nodes).toHaveLength(1);
        expect(sentBody().name).toMatch(/^Workflow-/);
    });

    it('sends "Generate from prompt" to the AI builder', () => {
        fireEvent.click(card(/Generate from prompt/));
        submit();
        expect(push).toHaveBeenCalledWith('/workflow/create');
        expect(createApi).not.toHaveBeenCalled();
    });

    it('filters by category and search, and forgets a hidden choice', () => {
        fireEvent.click(card(/Restaurant Reservation/));
        fireEvent.click(screen.getByRole('button', { name: 'Payments & Collections' }));
        expect(screen.queryByRole('button', { name: /Restaurant Reservation/ })).toBeNull();
        expect(card(/Payment Collection/)).toBeTruthy();
        expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Create agent' }).disabled).toBe(true);
        fireEvent.change(screen.getByLabelText('Search templates'), { target: { value: 'zzz' } });
        expect(screen.getByText(/No template matches/)).toBeTruthy();
    });

    it('shows why creation failed and stays open', async () => {
        respond({ error: { detail: 'Agent limit reached' } });
        fireEvent.click(card(/Build from scratch/));
        submit();
        await waitFor(() => expect(error).toHaveBeenCalledWith('Agent limit reached'));
        expect(screen.getByRole('dialog')).toBeTruthy();
        expect(push).not.toHaveBeenCalled();
    });
});
