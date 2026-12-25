import { describe, expect, it } from 'vitest';

import { buildTemplate, TEMPLATE_CATEGORIES, templateVariables } from './buildTemplate';
import { AGENT_TEMPLATES } from './catalog';

const answers = { business: 'Sunrise Dental', agent: 'Maya', timezone: 'Asia/Kolkata' };
const byId = (id: string) => AGENT_TEMPLATES.find(template => template.id === id)!;

describe('template catalogue', () => {
    it('has unique ids and names, and something in every category', () => {
        expect(new Set(AGENT_TEMPLATES.map(item => item.id)).size).toBe(AGENT_TEMPLATES.length);
        expect(new Set(AGENT_TEMPLATES.map(item => item.name)).size).toBe(AGENT_TEMPLATES.length);
        for (const category of TEMPLATE_CATEGORIES) {
            expect(AGENT_TEMPLATES.some(item => item.category === category), category).toBe(true);
        }
    });

    describe.each(AGENT_TEMPLATES.map(template => [template.id, template] as const))('%s', (_id, template) => {
        const flow = buildTemplate(template, 'flow', answers);

        it('leads from the first step to every step and ending', () => {
            const reached = new Set([flow.nodes.find(node => node.type === 'startCall')!.id]);
            for (const id of reached) {
                flow.edges.filter(edge => edge.source === id).forEach(edge => reached.add(edge.target));
            }
            const callNodes = flow.nodes.filter(node => node.type !== 'globalNode').map(node => node.id);
            expect(callNodes.filter(id => !reached.has(id))).toEqual([]);
            expect(new Set(flow.nodes.map(node => node.id)).size).toBe(flow.nodes.length);
            expect(new Set(flow.edges.map(edge => edge.id)).size).toBe(flow.edges.length);
        });

        it('lets the caller leave from every step, with distinct transitions', () => {
            for (const step of template.steps) {
                const labels = flow.edges.filter(edge => edge.source === step.id).map(edge => edge.data.label.toLowerCase());
                expect(labels).toContain('wants to end the call');
                expect(new Set(labels).size, step.id).toBe(labels.length);
            }
        });

        it('puts no two cards on the same spot of the canvas', () => {
            const spots = flow.nodes.map(node => `${node.position.x},${node.position.y}`);
            expect(new Set(spots).size).toBe(spots.length);
        });

        it.each(['flow', 'single'] as const)('fills in every name and gives call details a fallback (%s)', type => {
            const definition = buildTemplate(template, type, answers);
            const spoken = JSON.stringify(definition);
            expect(spoken).not.toMatch(/\[\[|\]\]/);
            expect(definition.nodes.find(node => node.type === 'startCall')!.data.greeting).toContain('Sunrise Dental');
            // Without a fallback, a test call or an incomplete sheet leaves a gap in the sentence.
            const bare = [...spoken.matchAll(/\{\{\s*([^}|]+?)\s*\}\}/g)].map(match => match[1]).filter(name => !name.startsWith('current_'));
            expect(bare).toEqual([]);
        });
    });
});

describe('buildTemplate', () => {
    it('keeps the whole conversation in one prompt for a single prompt agent', () => {
        const template = byId('medical-receptionist');
        const { nodes, edges } = buildTemplate(template, 'single', answers);
        expect(nodes.map(node => node.type)).toEqual(['startCall', 'endCall']);
        expect(edges).toHaveLength(1);
        for (const step of template.steps) expect(nodes[0].data.prompt).toContain(step.name);
        const names = nodes[0].data.extraction_variables!.map(variable => variable.name);
        expect(new Set(names).size).toBe(names.length);
    });

    it('never lets a typed name become template syntax', () => {
        const { nodes } = buildTemplate(byId('general-receptionist'), 'flow', { ...answers, business: 'A {{secret}} {% if x %} $& Co' });
        expect(nodes.find(node => node.type === 'startCall')!.data.greeting).toContain('calling A secret if x $& Co, this is Maya');
    });

    it('uses the workspace timezone for today and tomorrow', () => {
        const { nodes } = buildTemplate(byId('service-booking'), 'flow', { ...answers, timezone: 'America/New_York' });
        expect(nodes.find(node => node.type === 'globalNode')!.data.prompt).toContain('{{current_time_America/New_York}}');
    });

    it('lists the call details a template reads', () => {
        expect(templateVariables(byId('payment-reminder'))).toEqual(['first_name', 'amount_due', 'due_date']);
    });

    describe.each(['flow', 'single'] as const)('what the agent may promise (%s)', type => {
        const prompts = (id: string, tools?: ('calendar' | 'transfer')[]) =>
            buildTemplate(byId(id), type, { ...answers, tools }).nodes.map(node => node.data.prompt ?? '').join('\n');

        it('settles every choice of wording and leaves no ending without a way in', () => {
            for (const template of AGENT_TEMPLATES) {
                for (const tools of [[], ['calendar'], ['transfer'], ['calendar', 'transfer']] as const) {
                    const { nodes, edges } = buildTemplate(template, type, { ...answers, tools: [...tools] });
                    expect(JSON.stringify(nodes), template.id).not.toContain('[[');
                    for (const node of nodes.filter(item => item.type === 'endCall')) {
                        expect(edges.some(edge => edge.target === node.id), `${template.id} ${node.id}`).toBe(true);
                    }
                }
            }
        });

        it('never tells an agent without tools how to book or transfer', () => {
            for (const template of AGENT_TEMPLATES) {
                expect(prompts(template.id), template.id).not.toMatch(/booking tool|calendar tool|transfer tool/);
            }
            expect(prompts('restaurant-reservation')).toContain('You cannot see what is free');
            expect(prompts('restaurant-reservation', ['calendar'])).toContain('Check the calendar tool');
            expect(prompts('department-router', ['transfer'])).toContain('use the transfer tool');
        });
    });

    it('only offers a way out for "no free time" to an agent that can see free times', () => {
        const labels = (tools: 'calendar'[]) => buildTemplate(byId('restaurant-reservation'), 'flow', { ...answers, tools }).edges.map(edge => edge.data.label);
        expect(labels([])).not.toContain('No free table');
        expect(labels(['calendar'])).toContain('No free table');
    });

    it('uses the number on the call only when the person is the caller, and never asks the user for it', () => {
        const readers = AGENT_TEMPLATES.filter(item => JSON.stringify(item).includes('caller_number'));
        expect(readers.length).toBeGreaterThan(0);
        for (const template of readers) {
            expect(template.direction, template.id).toBe('inbound');
            expect(templateVariables(template)).not.toContain('caller_number');
        }
    });

    it.each(['flow', 'single'] as const)('has one place to fill in the business facts (%s)', type => {
        for (const template of AGENT_TEMPLATES) {
            const { nodes } = buildTemplate(template, type, answers);
            expect(nodes.filter(node => node.data.prompt?.includes('# Business facts')), template.id).toHaveLength(1);
        }
    });
});
