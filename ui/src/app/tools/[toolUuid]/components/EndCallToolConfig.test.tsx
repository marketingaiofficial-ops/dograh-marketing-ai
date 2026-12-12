import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { EndCallToolConfig, type EndCallToolConfigProps } from "./EndCallToolConfig";

const noop = vi.fn();

function props(overrides: Partial<EndCallToolConfigProps> = {}): EndCallToolConfigProps {
    return {
        name: "End Call",
        onNameChange: noop,
        description: "End the call",
        onDescriptionChange: noop,
        messageType: "custom",
        onMessageTypeChange: noop,
        customMessage: "Thank you, bye!",
        onCustomMessageChange: noop,
        audioRecordingId: "",
        onAudioRecordingIdChange: noop,
        endCallReason: false,
        onEndCallReasonChange: noop,
        endCallReasonDescription: "",
        onEndCallReasonDescriptionChange: noop,
        ...overrides,
    };
}

describe("EndCallToolConfig goodbye in caller's language", () => {
    it("is hidden when the page does not offer it", () => {
        render(<EndCallToolConfig {...props()} />);
        expect(screen.queryByLabelText("Say goodbye in the caller's language")).toBeNull();
    });

    it("shows the switch and reports changes", () => {
        const onChange = vi.fn();
        render(
            <EndCallToolConfig
                {...props({ goodbyeInCallerLanguage: false, onGoodbyeInCallerLanguageChange: onChange })}
            />,
        );
        const toggle = screen.getByLabelText("Say goodbye in the caller's language");
        expect(toggle.getAttribute("aria-checked")).toBe("false");
        fireEvent.click(toggle);
        expect(onChange).toHaveBeenCalledWith(true);
    });
});
