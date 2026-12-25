#!/usr/bin/env node
/**
 * Holds a text chat with every ready-made agent template, using the real models
 * of a running install, and saves the transcripts for review.
 *
 * A second agent plays the person on the phone, so no model key is needed here.
 * No phone calls are made, but the workspace's model provider bills the chats.
 * It reuses its own few "[template check]" agents and archives them at the end;
 * no other agent is touched.
 *
 *   DOGRAH_TOKEN=<login token> node scripts/check-agent-templates.mjs \
 *       [--api http://localhost:8000] [--out transcripts.json] [--only id,id] [--single]
 */
import { readFileSync, writeFileSync } from 'node:fs';
import { stripTypeScriptTypes } from 'node:module';
import { fileURLToPath } from 'node:url';
import { parseArgs } from 'node:util';

const { values: options } = parseArgs({
    options: {
        api: { type: 'string', default: 'http://localhost:8000' },
        out: { type: 'string', default: 'template-transcripts.json' },
        only: { type: 'string', default: '' },
        single: { type: 'boolean', default: false },
        parallel: { type: 'string', default: '3' },
    },
});
const token = process.env.DOGRAH_TOKEN;
if (!token) throw new Error('Set DOGRAH_TOKEN to a login token.');

const MAX_TURNS = 16;

/** Who calls, or who picks up. Together they reach different steps and endings. */
const PEOPLE = {
    'general-receptionist': 'You are Rahul Shah, 98765 43210. You first ask what the opening hours are, then want to book a visit tomorrow at 11 in the morning.',
    'medical-receptionist': 'You are Neha Patel, a new patient, 98765 43210. You have had a mild cough for three days, no emergency, and want an appointment on Monday morning.',
    'law-firm-receptionist': 'You speak only Hindi, written in Devanagari. You are अमित वर्मा, 98765 43210, a new client with a property dispute with your brother in Pune. A lawyer can call you tomorrow at 5 in the evening.',
    'department-router': 'You are Karan, 98765 43210. Your invoice INV-204 was charged twice.',
    'healthcare-faq': 'You ask if the clinic accepts Star Health insurance. If they cannot answer, you want a callback. You are Meera, 98765 43210.',
    'service-booking': 'You are Rohan Mehta, 98765 43210. Your split AC is not cooling. You live at 12 Lake Road, near City Mall, Ahmedabad 380015. Saturday at 10 in the morning suits you.',
    'new-patient-booking': 'You are Sunita Rao, born 4 March 1985, 98765 43210, with knee pain. You pay yourself. Tuesday at 4 in the afternoon suits you.',
    'restaurant-reservation': 'You are Arjun, 98765 43210. You want a table for six this Friday at 8 in the evening. It is a birthday and one guest is allergic to nuts.',
    'property-visit': 'You have time. You want a three bedroom flat in Whitefield, around 1.2 crore, to live in, within three months. You agree to visit on Sunday at 11, two people.',
    'test-drive': 'You are Vikram, 98765 43210. You like a petrol automatic SUV, budget 15 lakh. If asked for a model, say Creta. Showroom test drive on Saturday at noon. You have a licence.',
    'basic-lead-qualification': 'You have time. You need a website for your bakery, budget about 50,000 rupees, starting next month. You decide alone. A call on Thursday at 3 suits you.',
    'high-intent-screener': 'You are Pooja, 98765 43210. You want to buy 20 office chairs this week, budget 1 lakh.',
    'b2b-demo': 'You have time. You are head of operations, 40 users, using spreadsheets today, losing track of orders, deciding this quarter. Demo Wednesday at 2, email pooja@example.com, nobody else joins.',
    'legal-intake': 'Your landlord in Delhi has kept your deposit since June. His name is Mr Gupta. You have no lawyer, no court date, and you have the rent agreement. You are Farah Khan, 98765 43210. Call tomorrow at 6.',
    'loan-enquiry': 'You have time. Home loan of 40 lakh for a flat in Surat. Salaried, 90,000 a month, one car loan. Advisor call on Friday at 1.',
    'admissions': 'You are the mother of Riya, who finished class 12 science. She wants data science, classroom, starting this summer. You ask what the fee is. You can visit on Saturday at 11.',
    'outreach-dialer': 'You are not interested. Say so politely, twice if needed, and ask not to be called again.',
    'lead-reactivation': 'You have time. You still need the service. Last time it was too expensive. You agree to a call on Monday at 10.',
    'win-back': 'You stopped because a delivery came broken and nobody replied to you. It was never solved. You want a refund and a call back on 98765 43210.',
    'customer-support': 'You are upset. Your order 5521 arrived with a cracked screen and you want a refund. You are Dev, 98765 43210.',
    'it-triage': 'Your laptop does not connect to office Wi-Fi. Restarting did not help and no other step helps. You are Anil from finance, 98765 43210, and you do not see an asset number.',
    'delivery-status': 'You are travelling and need the delivery on Monday after 5 in the evening instead, same address.',
    'order-confirmation': 'Yes, you ordered it. Your address is 7 Rose Street, near the temple, Jaipur 302001.',
    'feedback-survey': 'You agree. You give four out of ten because you waited an hour. A manager may call you.',
    'appointment-reminder': 'You cannot come at that time. You want Thursday at 4 in the afternoon instead.',
    'event-reminder': 'You will join, but you lost the link. You want them to cover pricing.',
    'pharmacy-refill': 'You are Lata Iyer, the patient. You want the refill delivered tomorrow, but first you ask if you can take a double dose.',
    'document-request': 'You can send them on Friday, but you do not know how to send them.',
    'provider-follow-up': 'You are Grace at a clinic front desk and you handle records. The request was never received. Send it again by email to records@example.com, attention Grace.',
    'insurance-verification': 'You are Sam at an insurance company. Ask for the member name, number and date of birth. The policy is active since January, the service is covered at 80 percent, 200 dollars of deductible remain, and approval is needed.',
    'pre-authorization': 'New request. You are Asha from City Hospital, for patient Mohan Das, member number M 5520, a knee replacement with Dr Sen on 10 January, not urgent. Callback 98765 43210. You ask if it will be approved.',
    'payment-reminder': 'Yes, you are that person. You will pay on Monday.',
    'payment-collection': 'Yes, you are that person. You lost your job and cannot pay now. You could manage a small part next month.',
};

/** Call details, as a campaign sheet would supply them. */
const CONTEXT = {
    'delivery-status': { first_name: 'Isha', order_number: '88120', delivery_status: 'out for delivery', delivery_date: 'today by 6 pm' },
    'order-confirmation': { first_name: 'Isha', product: 'blue cotton kurta, size M', amount: '899 rupees' },
    'appointment-reminder': { first_name: 'Isha', appointment_date: '30 December', appointment_time: '10 am' },
    'event-reminder': { first_name: 'Isha', event_name: 'Growth Webinar', event_date: '2 January at 5 pm' },
    'pharmacy-refill': { first_name: 'Lata Iyer', medicine: 'Metformin' },
    'document-request': { first_name: 'Isha', documents: 'address proof and last three salary slips', deadline: '5 January' },
    'provider-follow-up': { request_type: 'medical records request', reference_number: 'R 4471' },
    'insurance-verification': { member_name: 'John Miller', member_id: 'A 77120', date_of_birth: '2 May 1970', service: 'an MRI scan' },
    'payment-reminder': { first_name: 'Isha', amount_due: '2,400 rupees', due_date: '28 December' },
    'payment-collection': { first_name: 'Isha', amount_due: '8,000 rupees', due_date: '1 November' },
    'win-back': { first_name: 'Isha', offer: '20 percent off the next order' },
};

/** Loads the templates straight from source, so no build step is needed. */
function loadTemplates() {
    const read = name => readFileSync(fileURLToPath(new URL(`../src/components/workflow/templates/${name}.ts`, import.meta.url)), 'utf8');
    const source = ['buildTemplate', 'catalog'].map(read).join('\n')
        .replace(/^import[\s\S]*?from '[^']+';$/gm, '')
        .replace(/^export /gm, '');
    return new Function(`${stripTypeScriptTypes(source)}\nreturn { AGENT_TEMPLATES, buildTemplate };`)();
}

async function api(method, path, body) {
    const response = await fetch(`${options.api}/api/v1${path}`, {
        method,
        headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
        body: body && JSON.stringify(body),
    });
    if (!response.ok) throw new Error(`${method} ${path}: ${response.status} ${(await response.text()).slice(0, 300)}`);
    return response.json();
}

/** Loads a definition into one of this script's own agents, and creates that agent only the first time. */
async function loadAgent(name, definition) {
    const known = (await api('GET', '/workflow/fetch?status=active,archived')).find(agent => agent.name === name);
    if (!known) return (await api('POST', '/workflow/create/definition', { name, workflow_definition: definition })).id;
    await api('PUT', `/workflow/${known.id}/status`, { status: 'active' });
    await api('PUT', `/workflow/${known.id}`, { name, workflow_definition: definition });
    await api('POST', `/workflow/${known.id}/publish`, {});
    return known.id;
}

const startChat = (agentId, initial_context) => api('POST', `/workflow/${agentId}/text-chat/sessions`, { initial_context });
const say = (agentId, chat, text) => api('POST', `/workflow/${agentId}/text-chat/sessions/${chat.workflow_run_id}/messages`, { text });

const lastReply = chat => chat.session_data.turns?.at(-1)?.assistant_message?.text ?? '';
const isOver = chat => chat.is_completed || chat.session_data.status === 'completed';

const CALLER = {
    nodes: [{
        id: 'caller',
        type: 'startCall',
        position: { x: 0, y: 0 },
        data: {
            name: 'Person on the phone',
            is_start: true,
            greeting: 'Hello?',
            allow_interrupt: true,
            add_global_prompt: false,
            prompt: 'You play a person on a phone call. The user messages are what the business says to you. Reply only with what this person says, in one short spoken sentence, and give a detail only when asked for it. Never act as the business.\n\nThe person: {{person | a caller}}',
        },
    }],
    edges: [],
    viewport: { x: 0, y: 0, zoom: 1 },
};

async function converse(agentId, callerId, template) {
    const transcript = [];
    let agent = await startChat(agentId, CONTEXT[template.id] ?? {});
    let caller = await startChat(callerId, { person: PEOPLE[template.id] });
    transcript.push(`AGENT: ${lastReply(agent)}`);
    for (let turn = 0; turn < MAX_TURNS && !isOver(agent); turn++) {
        caller = await say(callerId, caller, lastReply(agent) || '(silence)');
        const words = lastReply(caller) || '(silence)';
        transcript.push(`PERSON: ${words}`);
        agent = await say(agentId, agent, words);
        transcript.push(`AGENT: ${lastReply(agent)}`);
    }
    return { ended: isOver(agent), collected: agent.gathered_context, transcript };
}

const { AGENT_TEMPLATES, buildTemplate } = loadTemplates();
const only = options.only.split(',').filter(Boolean);
const type = options.single ? 'single' : 'flow';
const queue = AGENT_TEMPLATES.filter(template => !only.length || only.includes(template.id));
const missing = queue.filter(template => !PEOPLE[template.id]).map(template => template.id);
if (missing.length) throw new Error(`Add a person for: ${missing.join(', ')}`);

const results = [];
const used = new Set();
const callerId = await loadAgent('[template check] caller', CALLER);
used.add(callerId);
try {
    await Promise.all(Array.from({ length: Number(options.parallel) }, async (_, slot) => {
        for (let template = queue.shift(); template; template = queue.shift()) {
            const result = { id: template.id, type };
            try {
                const definition = buildTemplate(template, type, { business: 'Sunrise', agent: 'Maya', timezone: 'Asia/Kolkata' });
                const agentId = await loadAgent(`[template check] agent ${slot + 1}`, definition);
                used.add(agentId);
                Object.assign(result, await converse(agentId, callerId, template));
            } catch (error) {
                result.error = String(error);
            }
            results.push(result);
            console.log(`${result.error ? 'FAILED' : result.ended ? 'ended ' : 'OPEN  '} ${template.id} ${result.error ?? ''}`);
            writeFileSync(options.out, JSON.stringify(results, null, 2));
        }
    }));
} finally {
    for (const id of used) {
        await api('PUT', `/workflow/${id}/status`, { status: 'archived' })
            .catch(error => console.error(`Could not archive agent ${id}: ${error}`));
    }
}
process.exitCode = results.some(result => result.error || !result.ended) ? 1 : 0;
