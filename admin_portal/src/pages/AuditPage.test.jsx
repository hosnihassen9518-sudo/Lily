// @vitest-environment jsdom
import React from "react";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import AuditPage from "./AuditPage";
import { api } from "../services/api";

vi.mock("../services/api", () => ({ api: { auditEvents: vi.fn(), exportAudit: vi.fn() } }));
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const entry = {
  id: 8, username: "operator@example.org", created_at: "2026-01-01T11:00:00Z",
  object_type: "Product", action_type: "Update", affected_objects: "bear",
  before: { name: "Bear" }, after: { name: "Polar bear" },
  description: "Update product", result: "success",
};

it("applies field filters and exports the matching result set", async () => {
  api.auditEvents.mockResolvedValue([entry]);
  api.exportAudit.mockResolvedValue({ blob: async () => new Blob(["audit data"]) });
  vi.stubGlobal("URL", Object.assign(class extends URL {}, {
    createObjectURL: vi.fn(() => "blob:audit-fixture"), revokeObjectURL: vi.fn(),
  }));
  const download = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  render(<AuditPage />);
  await screen.findByText("operator@example.org");
  fireEvent.change(screen.getByLabelText("Username"), { target: { value: "operator" } });
  fireEvent.change(screen.getByLabelText("After"), { target: { value: "Polar bear" } });
  fireEvent.click(screen.getByRole("button", { name: "Apply filters" }));
  await waitFor(() => {
    const [params] = api.auditEvents.mock.lastCall;
    expect(params.get("username")).toBe("operator");
    expect(params.get("after")).toBe("Polar bear");
    expect(params.get("limit")).toBe("51");
  });
  const button = screen.getByRole("button", { name: "Export CSV" });
  await waitFor(() => expect(button.disabled).toBe(false));
  fireEvent.click(button);
  await waitFor(() => expect(download).toHaveBeenCalledOnce());
  const [exported] = api.exportAudit.mock.lastCall;
  expect(exported.get("username")).toBe("operator");
  expect(exported.get("after")).toBe("Polar bear");
  expect(exported.has("limit")).toBe(false);
});
