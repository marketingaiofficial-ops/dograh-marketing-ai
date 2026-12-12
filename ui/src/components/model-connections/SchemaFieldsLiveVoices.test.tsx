import { render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getModelsApiV1UserConfigurationsModelsProviderGet, getVoicesApiV1UserConfigurationsVoicesProviderGet } from "@/client/sdk.gen";
import { AuthContext, type AuthContextType } from "@/lib/auth/providers/AuthProvider";

import { SchemaFields } from "./SchemaFields";
import { selectOptions } from "./test-helpers";
import type { FieldSchema } from "./types";

vi.mock("@/client/sdk.gen", () => ({
    getModelsApiV1UserConfigurationsModelsProviderGet: vi.fn(),
    getVoicesApiV1UserConfigurationsVoicesProviderGet: vi.fn(),
}));

const listModels = vi.mocked(getModelsApiV1UserConfigurationsModelsProviderGet);
const listVoices = vi.mocked(getVoicesApiV1UserConfigurationsVoicesProviderGet);
const auth = { user: { id: "user" }, loading: false } as unknown as AuthContextType;
const schema: FieldSchema = { properties: {
    voice: { type: "string", title: "Voice", default: "Ashley", examples: ["Ashley"], allow_custom_input: true },
} };

function renderFields(provider: string, uuid: string, fields = schema, values: Record<string, unknown> = {}) {
    return render(<AuthContext.Provider value={auth}>
        <SchemaFields schema={fields} values={values} onChange={vi.fn()} provider={provider} role="tts" providerConnectionUuid={uuid} connectionRevision={1} />
    </AuthContext.Provider>);
}

describe("live voice lists", () => {
    beforeEach(() => {
        listVoices.mockReset();
        listModels.mockReset();
        listModels.mockResolvedValue({ data: { source: "static", models: [] } } as never);
    });

    it("adds every voice the connection's key can use after the built-in voices", async () => {
        listVoices.mockResolvedValue({ data: { provider: "inworld", voices: [
            { voice_id: "Ashley", name: "Ashley" }, { voice_id: "Riya", name: "Riya", language: "hi", gender: "female" },
        ] } } as never);
        renderFields("inworld", "conn-a");
        await waitFor(() => expect(listVoices).toHaveBeenCalledWith(expect.objectContaining({
            path: { provider: "inworld" }, query: expect.objectContaining({ provider_connection_uuid: "conn-a" }),
        })));
        await waitFor(() => expect(selectOptions("Voice")).toEqual(["Ashley", "Riya · hi, female"]));
    });

    it("keeps the built-in voices when the provider can't be asked", async () => {
        listVoices.mockResolvedValue({ error: { detail: "bad key" } } as never);
        renderFields("inworld", "conn-b");
        await waitFor(() => expect(listVoices).toHaveBeenCalled());
        expect(selectOptions("Voice")).toEqual(["Ashley"]);
    });

    it("does not ask for voices for providers outside the live list", async () => {
        renderFields("openai", "conn-c");
        await waitFor(() => expect(screen.getByText("Voice")).toBeTruthy());
        expect(listVoices).not.toHaveBeenCalled();
    });

    it("keeps a saved custom voice as typed text", async () => {
        listVoices.mockResolvedValue({ data: { provider: "ultravox_realtime", voices: [{ voice_id: "v1", name: "Riya" }] } } as never);
        const fields: FieldSchema = { properties: { voice: { type: "string", title: "Voice", default: "Mark", allow_custom_input: true } } };
        renderFields("ultravox_realtime", "conn-d", fields, { voice: "Mark" });
        await waitFor(() => expect(listVoices).toHaveBeenCalled());
        await waitFor(() => expect((screen.getByDisplayValue("Mark") as HTMLInputElement).value).toBe("Mark"));
    });
});
