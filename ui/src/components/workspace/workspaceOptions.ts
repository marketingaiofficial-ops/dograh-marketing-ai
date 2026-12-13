// Options for the YourVoiceOS workspace setup screen (add-only fork feature).
// Values must match api/schemas/workspace_profile.py.

export type Persona = "business" | "agency" | "developer" | "other";

export const PERSONAS: { value: Persona; title: string; hint: string }[] = [
    { value: "business", title: "Business", hint: "Calls for my own business" },
    { value: "agency", title: "Agency", hint: "Building agents for clients" },
    { value: "developer", title: "Developer", hint: "Building on the API" },
    { value: "other", title: "Something else", hint: "Just exploring" },
];

export const MONTHLY_MINUTES = [
    { value: "under_1k", label: "Under 1,000 minutes" },
    { value: "1k_5k", label: "1,000 – 5,000 minutes" },
    { value: "5k_20k", label: "5,000 – 20,000 minutes" },
    { value: "20k_100k", label: "20,000 – 1 lakh minutes" },
    { value: "100k_1m", label: "1 lakh – 10 lakh minutes" },
    { value: "1m_plus", label: "More than 10 lakh minutes" },
] as const;

export const HUMAN_AGENTS = [
    { value: "none", label: "No calling team yet" },
    { value: "under_20", label: "Fewer than 20 people" },
    { value: "21_50", label: "21 – 50 people" },
    { value: "51_200", label: "51 – 200 people" },
    { value: "201_500", label: "201 – 500 people" },
    { value: "500_plus", label: "More than 500 people" },
] as const;

// Indian languages first: that's where YourVoiceOS is strongest.
export const LANGUAGES = [
    "English",
    "Hindi",
    "Hinglish",
    "Gujarati",
    "Marathi",
    "Tamil",
    "Telugu",
    "Kannada",
    "Malayalam",
    "Bengali",
    "Punjabi",
    "Odia",
    "Urdu",
    "Arabic",
    "Spanish",
    "Other",
] as const;

const INDIAN = new Set([
    "Hindi", "Hinglish", "Gujarati", "Marathi", "Tamil", "Telugu",
    "Kannada", "Malayalam", "Bengali", "Punjabi", "Odia", "Urdu",
]);

/** One-line voice tip for the chosen languages (shown, never applied). */
export function voiceTip(languages: string[]): string {
    if (languages.some((l) => INDIAN.has(l))) {
        return "Tip: for Indian languages, Sarvam speech-to-text and Bulbul voices sound the most natural. You can pick them in Models.";
    }
    return "Tip: you can pick any speech, LLM and voice provider for each agent in Models.";
}

export function workspaceInitials(name: string): string {
    const parts = name.trim().split(/\s+/).filter(Boolean);
    if (parts.length === 0) return "W";
    return parts.slice(0, 2).map((p) => p[0]!.toUpperCase()).join("");
}

export const HEARD_FROM = [
    "AI assistant (ChatGPT, Claude…)",
    "Google / search",
    "YouTube",
    "Instagram",
    "LinkedIn",
    "Facebook",
    "WhatsApp",
    "X (Twitter)",
    "Friend / colleague",
    "Event / conference",
    "Blog / article",
    "Another voice AI platform",
    "Other",
] as const;
