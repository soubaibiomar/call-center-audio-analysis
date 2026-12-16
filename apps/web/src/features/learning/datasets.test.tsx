import { render, screen, within } from "@testing-library/react";
import { beforeEach, expect, it, vi } from "vitest";
import type { DatasetVersionPage } from "../../lib/api/generated";
import v1 from "../../../../../docs/data/cards/synthetic-v1.json";
import v2 from "../../../../../docs/data/cards/synthetic-v2.json";

const state = vi.hoisted(() => ({
    role: "supervisor",
    requested: 0,
    data: undefined as unknown,
}));
vi.mock("../../app/auth", () => ({
    useSession: () => ({ identity: { data: { role: state.role } } }),
}));
vi.mock("../../lib/api/queries", () => ({
    useApiQuery: (_path: string, _schema: string, enabled = true) => {
        if (enabled) state.requested += 1;
        return {
            data: enabled ? state.data : undefined,
            isError: false,
            refetch: vi.fn(),
        };
    },
}));

import { DatasetVersions, exclusions, splitTotals } from "./DatasetVersions";

// The committed cards of the synthetic DVC pipeline, newest first.
const cards = [v2, v1] as DatasetVersionPage["items"][number]["card"][];
const page = {
    limit: 50,
    offset: 0,
    items: cards.map((card, i) => ({
        id: `${i}1111111-1111-4111-8111-111111111111`,
        card,
        permitted_percent: (100 * card.included) / card.candidates,
        status: i ? "superseded" : "current",
        registered_at: "2026-12-16T10:00:00Z",
    })),
} as DatasetVersionPage;

beforeEach(() => {
    state.role = "supervisor";
    state.requested = 0;
    state.data = page;
});

it("shows version, permission, language, splits and origin for each dataset", () => {
    render(<DatasetVersions />);
    const rows = screen.getAllByTestId("dataset-row");
    expect(rows).toHaveLength(2);
    const newest = within(rows[0]!);
    expect(newest.getByTestId("dataset-status")).toHaveTextContent("Current");
    expect(newest.getByText(v2.dataset_sha256.slice(0, 12))).toBeVisible();
    expect(
        newest.getByText(new RegExp(`From ${v1.dataset_sha256.slice(0, 12)}`)),
    ).toBeVisible();
    expect(newest.getByText(/80\.0% of 60 candidates permitted/)).toBeVisible();
    expect(newest.getByText(/3 consent revoked/)).toBeVisible();
    expect(newest.getByText("Split leakage 0")).toBeVisible();
    expect(splitTotals(cards[0]!).reduce((n, s) => n + s.samples, 0)).toBe(48);
    expect(exclusions({ ...cards[0]!, excluded: {} })).toEqual([]);
    expect(document.body.textContent).not.toContain("\\u00b7");
    expect(document.querySelector("audio")).toBeNull();
});

it("flags expired rights and an empty registry", () => {
    state.data = {
        ...page,
        items: [{ ...page.items[0]!, status: "expired" }],
    };
    const { unmount } = render(<DatasetVersions />);
    expect(screen.getByTestId("dataset-status")).toHaveTextContent(
        "Rights expired",
    );
    unmount();
    state.data = { ...page, items: [] };
    render(<DatasetVersions />);
    expect(screen.getByText("No dataset versions")).toBeVisible();
});

it("asks nothing and shows nothing to agents", () => {
    state.role = "agent";
    const { container } = render(<DatasetVersions />);
    expect(container).toBeEmptyDOMElement();
    expect(state.requested).toBe(0);
});
