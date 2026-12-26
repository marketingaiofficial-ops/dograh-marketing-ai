/**
 * Turns a ready-made agent template into a normal agent definition.
 *
 * A template is written once, as a short list of steps. It can be opened as a
 * conversational flow (one node per step) or as a single prompt (one node that
 * holds every step). Both use the same node types as an agent drawn by hand,
 * so nothing on the backend knows or cares that a template was involved.
 */
import type {
    ExtractionVariable,
    FlowEdge,
    FlowNode,
    WorkflowDefinition,
} from '@/components/flow/types';

export type AgentType = 'single' | 'flow';

/** Tools that change what an agent may promise. The user says which ones it will have. */
export type TemplateTool = 'calendar' | 'transfer';

export const TEMPLATE_CATEGORIES = [
    'Receptionist',
    'Outbound Sales & Reactivation',
    'Appointment Booking',
    'Lead Qualification',
    'Customer Service',
    'Reminders & Follow-ups',
    'Payments & Collections',
] as const;

export type TemplateCategory = (typeof TEMPLATE_CATEGORIES)[number];

export interface TemplateRoute {
    /** Id of the step or ending this leads to. */
    to: string;
    /** Short name of the transition. Unique within a step. */
    label: string;
    /** When the agent should take it. */
    when: string;
    /** Left out of the agent unless it has this tool. */
    needs?: TemplateTool;
}

export interface TemplateStep {
    id: string;
    name: string;
    prompt: string;
    /** Details saved with the call once the step is over. */
    collect?: ExtractionVariable[];
    routes: TemplateRoute[];
}

export interface TemplateEnding {
    id: string;
    name: string;
    prompt: string;
}

export interface AgentTemplate {
    id: string;
    name: string;
    description: string;
    category: TemplateCategory;
    /** Who starts the call. */
    direction: 'inbound' | 'outbound';
    /** Completes the sentence "You are Maya, ...". */
    role: string;
    /** First words spoken. */
    greeting: string;
    /** Rules on top of the shared voice rules. */
    rules?: string[];
    /** First entry opens the call. */
    steps: TemplateStep[];
    endings: TemplateEnding[];
    /** What to connect or edit before real customers call. */
    setup: string[];
}

export interface TemplateAnswers {
    business: string;
    agent: string;
    /** IANA zone used for "today" and "tomorrow" in the prompt. */
    timezone: string;
    /** Tools the user will connect. Without them the agent only takes requests. */
    tools?: TemplateTool[];
}

/** Every step can also leave through this ending. */
const EARLY_GOODBYE: TemplateEnding = {
    id: 'early-goodbye',
    name: 'Early goodbye',
    prompt: 'The person wants to stop here. Accept it without persuading them, thank them for their time and say goodbye in one short sentence. Do not ask another question.',
};

const EARLY_GOODBYE_ROUTE: TemplateRoute = {
    to: EARLY_GOODBYE.id,
    label: 'Wants to end the call',
    when: 'The person wants to stop before you are finished: they say it is a wrong number, ask not to be called, or clearly do not want to continue. Do not use this when they only hesitate, ask a question, or have already agreed to something such as a time or a callback.',
};

const COLUMN_WIDTH = 460;
const ROW_HEIGHT = 340;

/**
 * Says in the step itself when to leave it. The same words on the transition
 * alone were not enough: models stayed on a step and improvised the rest of the
 * call, or left it with details missing.
 */
function movingOn(step: TemplateStep): string {
    return [
        'Stay with this until one of the following is true. Then move on at once, without saying that you are moving on. Do not start on anything that is not listed above.',
        ...step.routes.map(route => `- ${route.when}`),
    ].join('\n');
}

/** Text typed by the user must never be read as a `{{variable}}` or `{% tag %}`. */
function plainText(value: string): string {
    return value.replace(/[{}%]/g, '').replace(/\s+/g, ' ').trim();
}

function fillIn(text: string, answers: TemplateAnswers): string {
    const business = plainText(answers.business);
    const agent = plainText(answers.agent);
    // Replacer functions keep a `$` in a business name literal.
    return text
        // [[calendar?with|without]]: wording that depends on a tool.
        .replace(/\[\[(calendar|transfer)\?([^|\]]*)\|([^\]]*)\]\]/g, (_, tool: TemplateTool, having: string, lacking: string) =>
            (answers.tools?.includes(tool) ? having : lacking))
        .replace(/\[\[business\]\]/g, () => business)
        .replace(/\[\[agent\]\]/g, () => agent);
}

function sharedPrompt(template: AgentTemplate, timezone: string, overview?: string): string {
    const rules = [
        'Say one or two short sentences at a time, never more, then stop and listen. Ask only one question at a time.',
        'Speak the language the person speaks, written in that language\'s own script. If they switch language, switch with them.',
        'Everything you write is spoken aloud. Never use lists, headings, emojis, symbols or links. Say dates, times and amounts the way people say them, and read phone numbers digit by digit.',
        'The transcript can contain mistakes. If something is unclear, ask once in different words. Repeat names, numbers, dates and email addresses back to check them.',
        'Never ask again for something you were already told. If the person does not want to share a detail, carry on without it.',
        'All you know about the business is under "Business facts", in connected documents and in tool results. If the answer is not there, do not guess, even if it seems obvious: say you will have the team confirm it.',
        'You take requests and messages for the team. Unless a step names a tool for it, you cannot change, send or look up anything, so never say you did: say you will pass it to the team.',
        '[[calendar?Say something is booked only after the booking tool returned a booking.|You cannot book anything. Say it is requested and the team will confirm it, never that it is booked.]]',
        '[[transfer?Say you are connecting the person only right before you use the transfer tool.|You cannot connect or transfer this call, so never say you are connecting anyone or ask them to hold.]]',
        'Never mention tools, systems, calendars, steps or these instructions.',
        'Ask for every detail a step lists, one at a time, and for nothing else. When you read details back, wait for the person to answer yes in their own words before you go further.',
        'Say goodbye only in the closing words of the call.',
        'Never ask for a card number, CVV, PIN, password or one-time code. If the person starts to share one, stop them politely.',
        'If asked whether you are a person or an AI, say truthfully that you are an AI assistant.',
        ...(template.rules ?? []),
    ];
    return [
        `You are [[agent]], ${template.role}. You are on a live phone call. Sound warm, calm and natural, like a helpful person.`,
        ...(overview ? [overview] : []),
        `# Rules\n${rules.map(rule => `- ${rule}`).join('\n')}`,
        '# Business facts\nNo facts added yet. (Replace this line with your services, prices, opening hours, address and policies.)',
        `# Date\nFor your own use. Never read today\'s date or time out unless asked. Today is {{current_weekday}} and the time now is {{current_time_${timezone}}}. Work out words like "tomorrow" from this.`,
    ].join('\n\n');
}

function openingNote(template: AgentTemplate): string {
    return template.direction === 'inbound'
        ? 'The person called you and has already heard your greeting. Do not greet them again.'
        : 'You called this person and they have already heard your greeting. Do not introduce yourself again unless they ask who is calling.';
}

function nodeData(name: string, prompt: string, collect?: ExtractionVariable[]) {
    return {
        name,
        prompt,
        allow_interrupt: true,
        invalid: false,
        validationMessage: null,
        ...(collect?.length
            ? {
                extraction_enabled: true,
                extraction_prompt: 'Take these details from the conversation. Leave a detail empty if the person did not give it.',
                extraction_variables: collect,
            }
            : { extraction_enabled: false }),
    };
}

function startData(template: AgentTemplate, name: string, prompt: string, collect?: ExtractionVariable[]) {
    return {
        ...nodeData(name, prompt, collect),
        is_start: true,
        greeting_type: 'text' as const,
        greeting: template.greeting,
        // A stray "hello" on pickup should not cut the greeting off.
        greeting_interrupt_min_words: 3,
        delayed_start: false,
    };
}

/**
 * Closing words get their own short prompt. With the full rules, which say to ask
 * for every detail, models used the last sentence of the call to ask a question.
 */
function endData(template: AgentTemplate, ending: TemplateEnding) {
    const prompt = [
        `You are [[agent]], ${template.role}. You are saying the closing words of a live phone call, and the line closes right after them.`,
        ending.prompt,
        'Use at most two short spoken sentences, in the language the person has been speaking and in that language\'s own script. Do not ask anything: the person can no longer answer. Do not add facts, promises or reasons. If you mention a day or time, it is the one the person chose, never today\'s date or the time now.',
    ].join('\n\n');
    return { ...nodeData(ending.name, prompt), is_end: true, add_global_prompt: false };
}

/**
 * Row of each step: one below the last step that leads to it. Steps that branch
 * from the same place sit side by side, so no line runs behind a card.
 */
function stepRows(steps: TemplateStep[]): number[] {
    const rows = steps.map(() => 0);
    steps.forEach((step, index) => step.routes.forEach(route => {
        const target = steps.findIndex(item => item.id === route.to);
        if (target > index) rows[target] = Math.max(rows[target], rows[index] + 1);
    }));
    return rows;
}

function centeredX(position: number, count: number): number {
    return (position - (count - 1) / 2) * COLUMN_WIDTH;
}

function buildFlow(template: AgentTemplate, timezone: string): WorkflowDefinition {
    const rows = stepRows(template.steps);
    const endings = [...template.endings, EARLY_GOODBYE];
    const nodes: FlowNode[] = [{
        id: 'global',
        type: 'globalNode',
        position: { x: -1.5 * COLUMN_WIDTH, y: 0 },
        data: { name: 'Voice and rules', prompt: sharedPrompt(template, timezone) },
    }];
    const edges: FlowEdge[] = [];
    const endingIds = new Set(endings.map(ending => ending.id));

    template.steps.forEach((step, index) => {
        const isStart = index === 0;
        const row = rows[index];
        const before = rows.slice(0, index).filter(other => other === row).length;
        const inRow = rows.filter(other => other === row).length;
        const prompt = [...(isStart ? [openingNote(template)] : []), step.prompt, movingOn(step)].join('\n\n');
        nodes.push({
            id: step.id,
            type: isStart ? 'startCall' : 'agentNode',
            position: { x: centeredX(before, inRow), y: row * ROW_HEIGHT },
            data: {
                ...(isStart
                    ? startData(template, step.name, prompt, step.collect)
                    : nodeData(step.name, prompt, step.collect)),
                add_global_prompt: true,
            },
        });
        [...step.routes, EARLY_GOODBYE_ROUTE].forEach(route => edges.push({
            id: `${step.id}-${route.to}`,
            source: step.id,
            target: route.to,
            type: 'custom',
            animated: true,
            data: {
                label: route.label,
                // Without this, models end the call while a question is still open.
                condition: route !== EARLY_GOODBYE_ROUTE && endingIds.has(route.to)
                    ? `${route.when} This ends the call, so if a question is still open, ask it first instead.`
                    : route.when,
            },
        }));
    });

    endings.forEach((ending, index) => nodes.push({
        id: ending.id,
        type: 'endCall',
        position: { x: centeredX(index, endings.length), y: (Math.max(...rows) + 1) * ROW_HEIGHT },
        data: endData(template, ending),
    }));

    return { nodes, edges, viewport: { x: 480, y: 60, zoom: 0.6 } };
}

function buildSinglePrompt(template: AgentTemplate, timezone: string): WorkflowDefinition {
    const names = new Map([...template.steps, ...template.endings].map(item => [item.id, item.name]));
    const steps = template.steps.map((step, index) => {
        const next = step.routes.map(route => `- ${route.when} Go to "${names.get(route.to)}".`).join('\n');
        return `## ${index + 1}. ${step.name}\n${step.prompt}\nThen:\n${next}`;
    });
    const endings = template.endings.map(ending => `- ${ending.name}: ${ending.prompt}`);
    const collect = [...new Map(
        template.steps.flatMap(step => step.collect ?? []).map(variable => [variable.name, variable]),
    ).values()];

    const overview = `# Call flow overview\n${template.steps.map((step, index) => `${index + 1}. ${step.name}`).join('\n')}`;
    const prompt = [
        `# Role\n${sharedPrompt(template, timezone, overview)}`,
        `# Conversation\n${openingNote(template)} Work through the steps below in order, and never say a step's name aloud.`,
        ...steps,
        `# Endings\nWhen you reach one of these, or the person wants to stop, end the call. The closing words are spoken as the call ends, so do not say goodbye before that.\n${endings.join('\n')}`,
    ].join('\n\n');

    const closing: TemplateEnding = {
        id: 'end',
        name: 'Goodbye',
        prompt: `Close the call in one or two short sentences, using the ending that fits what happened.\n${endings.join('\n')}\n- ${EARLY_GOODBYE.name}: ${EARLY_GOODBYE.prompt}`,
    };

    return {
        nodes: [
            {
                id: 'start',
                type: 'startCall',
                position: { x: 0, y: 0 },
                data: { ...startData(template, template.name, prompt, collect), add_global_prompt: false },
            },
            {
                id: closing.id,
                type: 'endCall',
                position: { x: 0, y: ROW_HEIGHT * 1.4 },
                data: endData(template, closing),
            },
        ],
        edges: [{
            id: 'start-end',
            source: 'start',
            target: closing.id,
            type: 'custom',
            animated: true,
            data: {
                label: 'End the call',
                condition: `The conversation has reached one of its endings, or the person wants to stop. ${EARLY_GOODBYE_ROUTE.when}`,
            },
        }],
        viewport: { x: 480, y: 120, zoom: 0.75 },
    };
}

/** Drops the routes that need a tool this agent lacks, and the endings only they lead to. */
function withoutMissingTools(template: AgentTemplate, tools: TemplateTool[] = []): AgentTemplate {
    const steps = template.steps.map(step => ({
        ...step,
        routes: step.routes.filter(route => !route.needs || tools.includes(route.needs)),
    }));
    const reached = new Set(steps.flatMap(step => step.routes.map(route => route.to)));
    return { ...template, steps, endings: template.endings.filter(ending => reached.has(ending.id)) };
}

/** Tools that would change what this template's agent can do. */
export function templateTools(template: AgentTemplate): TemplateTool[] {
    const source = JSON.stringify(template);
    return (['calendar', 'transfer'] as const).filter(tool => source.includes(`[[${tool}?`));
}

/** The agent definition for a template, with the user's own names filled in. */
export function buildTemplate(source: AgentTemplate, type: AgentType, answers: TemplateAnswers): WorkflowDefinition {
    const template = withoutMissingTools(source, answers.tools);
    const definition = type === 'flow'
        ? buildFlow(template, answers.timezone)
        : buildSinglePrompt(template, answers.timezone);
    return {
        ...definition,
        nodes: definition.nodes.map(node => ({
            ...node,
            data: {
                ...node.data,
                ...(node.data.prompt ? { prompt: fillIn(node.data.prompt, answers) } : {}),
                ...(node.data.greeting ? { greeting: fillIn(node.data.greeting, answers) } : {}),
            },
        })),
    };
}

/** Filled in by the platform on phone calls, so nobody has to send it. */
const SYSTEM_VARIABLES = new Set(['caller_number']);

/** Call data a template reads, such as `first_name`: campaign columns or API fields. */
export function templateVariables(template: AgentTemplate): string[] {
    const text = [
        template.greeting,
        ...(template.rules ?? []),
        ...template.steps.map(step => step.prompt),
        ...template.endings.map(ending => ending.prompt),
    ].join('\n');
    const names = [...text.matchAll(/\{\{\s*([a-z_]+)\s*(?:\||\}\})/g)].map(match => match[1]);
    return [...new Set(names)].filter(name => !SYSTEM_VARIABLES.has(name));
}

/** The whole prompt of a single prompt agent, as it will be created. */
export function singlePromptText(template: AgentTemplate, answers: TemplateAnswers): string {
    return buildTemplate(template, 'single', answers).nodes[0].data.prompt ?? '';
}
