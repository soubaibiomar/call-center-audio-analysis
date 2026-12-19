import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Suspense } from "react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { lazyPage } from "./lazyPage";

function Ready() {
    return <h1>Dashboard ready</h1>;
}

describe("lazyPage", () => {
    it("shows an alert when the download fails and recovers in place on retry", async () => {
        const load = vi
            .fn<() => Promise<typeof Ready>>()
            .mockRejectedValueOnce(new TypeError("Failed to fetch"))
            .mockRejectedValueOnce(new TypeError("Failed to fetch"))
            .mockResolvedValue(Ready);
        const Page = lazyPage("Dashboard", load);
        render(
            <MemoryRouter>
                <Suspense fallback="loading">
                    <Page />
                </Suspense>
            </MemoryRouter>,
        );
        const alert = await screen.findByRole("alert");
        expect(alert).toHaveTextContent("This view could not be loaded");
        expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
            "Dashboard",
        );
        await userEvent.click(
            screen.getByRole("button", { name: "Try again" }),
        );
        expect(
            await screen.findByText(/Still unable to download/),
        ).toBeInTheDocument();
        await userEvent.click(
            screen.getByRole("button", { name: "Try again" }),
        );
        expect(
            await screen.findByRole("heading", { name: "Dashboard ready" }),
        ).toBeInTheDocument();
        expect(screen.queryByRole("alert")).toBeNull();
        expect(load).toHaveBeenCalledTimes(3);
    });

    it("renders the page directly when the first download works", async () => {
        const Page = lazyPage("Dashboard", () => Promise.resolve(Ready));
        render(
            <Suspense fallback="loading">
                <Page />
            </Suspense>,
        );
        expect(
            await screen.findByRole("heading", { name: "Dashboard ready" }),
        ).toBeInTheDocument();
    });
});
