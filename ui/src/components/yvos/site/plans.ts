// Prices shown on /pricing, in rupees and before GST. Yearly billing charges
// ten months, so two are free.

export interface Plan {
    name: string;
    monthly: number;
    minutes: number;
    extraMinute: number;
    popular?: boolean;
    features: string[];
}

export const YEARLY_MONTHS_CHARGED = 10;

export const PLANS: Plan[] = [
    {
        name: "Starter",
        monthly: 2999,
        minutes: 600,
        extraMinute: 5.49,
        features: [
            "1 phone number",
            "2 calls at the same time",
            "3 agents",
            "11 Indian languages and English",
            "Recordings and transcripts",
            "Email support",
        ],
    },
    {
        name: "Growth",
        monthly: 7999,
        minutes: 2000,
        extraMinute: 4.49,
        popular: true,
        features: [
            "2 phone numbers",
            "5 calls at the same time",
            "Unlimited agents",
            "GoHighLevel, n8n, Pabbly and webhooks",
            "Calendar booking",
            "Analytics and team members",
            "Priority WhatsApp support",
        ],
    },
    {
        name: "Scale",
        monthly: 19999,
        minutes: 6000,
        extraMinute: 3.79,
        features: [
            "5 phone numbers",
            "15 calls at the same time",
            "Everything in Growth",
            "Outbound campaigns",
            "API access",
            "Call transfer to your team",
            "Onboarding call",
        ],
    },
];

export const PAY_AS_YOU_GO = { perMinute: 6.49, minimumTopUp: 500 };
export const ENTERPRISE = { perMinute: 2.99, minutes: 25000 };
export const ADD_ONS = [
    { name: "Extra phone number", price: "₹499 a month" },
    { name: "One more call at the same time", price: "₹999 a month" },
    { name: "Premium global voices", price: "₹5 more per minute" },
];

export function rupees(value: number, decimals = 0): string {
    return `₹${value.toLocaleString("en-IN", { minimumFractionDigits: decimals, maximumFractionDigits: decimals })}`;
}

/** What a plan costs per month and per included minute for a billing period. */
export function planPrice(plan: Plan, yearly: boolean) {
    const yearlyTotal = plan.monthly * YEARLY_MONTHS_CHARGED;
    const perMonth = yearly ? yearlyTotal / 12 : plan.monthly;
    return { perMonth, yearlyTotal, perMinute: perMonth / plan.minutes };
}
