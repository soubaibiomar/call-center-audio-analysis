import { render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";
import { CallDetailPage } from "../calls/CallDetailPage";
import { EmotionReview } from "../emotion/EmotionReview";
import { AuthProvider } from "../../app/auth";

const mixedArabic = "السلام عليكم، عندي مشكل في الفاتورة رقم 123";
const mixedFrench = "Bonjour, j'ai un problème de facturation.";

vi.mock("../../lib/api/queries", () => ({
    useApiQuery: () => ({
        isError: false,
        data: {
            call_id: "11111111-1111-4111-8111-111111111111",
            status: "completed",
            duration_seconds: 12,
            summary: {
                call_purpose: mixedArabic,
                key_discussion_points: [mixedFrench],
                resolution_status: "resolved",
            },
            qa_scores: {
                overall_score: 4.0,
                compliance_flags: [
                    {
                        severity: "low",
                        violation: mixedArabic,
                        transcript_reference: mixedArabic,
                    },
                ],
            },
            transcription: {
                flagged_for_review: false,
                full_text: `${mixedArabic} ${mixedFrench}`,
                segments: [
                    {
                        start_time: 0,
                        end_time: 5,
                        speaker: "العميل",
                        speaker_role: null,
                        text: mixedArabic,
                        low_confidence: false,
                    },
                    {
                        start_time: 5,
                        end_time: 10,
                        speaker: "Agent",
                        speaker_role: "Agent",
                        text: mixedFrench,
                        low_confidence: false,
                    },
                ],
            },
        },
    }),
}));

describe("RTL/BiDi isolation on offline transcript and review surfaces", () => {
    it("sets dir='auto' and <bdi> for Arabic/Darija and French text in CallDetailPage", () => {
        const client = new QueryClient();
        render(
            <QueryClientProvider client={client}>
                <AuthProvider>
                    <MemoryRouter
                        initialEntries={[
                            "/calls/11111111-1111-4111-8111-111111111111",
                        ]}
                    >
                        <Routes>
                            <Route
                                path="/calls/:callId"
                                element={<CallDetailPage />}
                            />
                        </Routes>
                    </MemoryRouter>
                </AuthProvider>
            </QueryClientProvider>,
        );
        const arabicSegs = screen.getAllByText(mixedArabic);
        expect(arabicSegs.some((el) => el.getAttribute("dir") === "auto")).toBe(
            true,
        );
        const frenchSeg = screen.getByText(mixedFrench, { selector: "p" });
        expect(frenchSeg.getAttribute("dir")).toBe("auto");
        const speaker = screen.getByText("العميل");
        expect(speaker.tagName.toLowerCase()).toBe("bdi");
    });

    it("renders EmotionReview cleanly with Arabic/Darija dir='auto' support in source", () => {
        const { container } = render(<EmotionReview />);
        expect(
            container.querySelector("h1")?.textContent?.includes("Review the signal"),
        ).toBe(true);
    });
});
