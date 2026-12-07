import { render, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { getModelsApiV1UserConfigurationsModelsProviderGet } from "@/client/sdk.gen";
import { AuthContext, type AuthContextType } from "@/lib/auth/providers/AuthProvider";

import { SchemaFields } from "./SchemaFields";
import { selectOptions } from "./test-helpers";
import type { FieldSchema } from "./types";

vi.mock("@/client/sdk.gen", () => ({ getModelsApiV1UserConfigurationsModelsProviderGet: vi.fn() }));

const listModels = vi.mocked(getModelsApiV1UserConfigurationsModelsProviderGet);
const auth = { user: { id: "user" }, loading: false } as unknown as AuthContextType;
const schema: FieldSchema = { properties: {
    model: { type: "string", title: "Model", default: "sarvam-105b", examples: ["sarvam-105b-conversations", "sarvam-105b"], allow_custom_input: true },
} };

function renderFields(uuid: string, revision = 1) {
    return render(<AuthContext.Provider value={auth}>
        <SchemaFields schema={schema} values={{}} onChange={vi.fn()} provider="sarvam" role="llm" providerConnectionUuid={uuid} connectionRevision={revision} />
    </AuthContext.Provider>);
}

describe("live model lists", () => {
    beforeEach(() => listModels.mockReset());

    it("offers every model the connection's key can use", async () => {
        listModels.mockResolvedValue({ data: { provider: "sarvam", role: "llm", source: "live", models: [
            { model_id: "sarvam-105b-conversations" }, { model_id: "sarvam-105b" }, { model_id: "gemma4" }, { model_id: "glm5.3" },
        ] } } as never);
        renderFields("conn-live");
        await waitFor(() => expect(listModels).toHaveBeenCalledWith(expect.objectContaining({
            path: { provider: "sarvam" }, query: { role: "llm", provider_connection_uuid: "conn-live" },
        })));
        await waitFor(() => expect(selectOptions("Model")).toEqual(["sarvam-105b-conversations", "sarvam-105b", "gemma4", "glm5.3"]));
    });

    it("keeps the built-in list when the provider can't be asked", async () => {
        listModels.mockResolvedValue({ data: { provider: "sarvam", role: "llm", source: "static", models: [{ model_id: "sarvam-105b" }] } } as never);
        renderFields("conn-static");
        await waitFor(() => expect(listModels).toHaveBeenCalled());
        expect(selectOptions("Model")).toEqual(["sarvam-105b-conversations", "sarvam-105b"]);
    });
});
