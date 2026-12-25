/** Text from the backend that names Dograh, shown with the name people here know. */
export function withOurName(text: string): string {
    return text.replace(/\bDograh\b/g, "YourVoiceOS");
}
