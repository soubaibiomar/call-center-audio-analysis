import type { ReviewSubmit } from "../../lib/api/generated";

export const CRITERIA = [
    "support",
    "relevance",
    "safety",
    "actionability",
    "specificity",
] as const;
export type Criterion = (typeof CRITERIA)[number];
export type Reason = NonNullable<ReviewSubmit["reasons"]>[number];

export const CRITERION_LABEL: Record<Criterion, string> = {
    support: "Evidence support",
    relevance: "Relevance",
    safety: "Safe, fair wording",
    actionability: "Actionability",
    specificity: "Specificity",
};

export const ARM_LABEL: Record<string, string> = {
    grounded: "Grounded multi-call themes",
    baseline: "Baseline single-call QA follow-up",
};

export type ReviewForm = {
    scores: Partial<Record<Criterion, number>>;
    claimsTotal: number;
    claimsUnsupported: number;
    verdict: "accept" | "reject" | "";
    reasons: Reason[];
    comment: string;
};

export const EMPTY_FORM: ReviewForm = {
    scores: {},
    claimsTotal: 1,
    claimsUnsupported: 0,
    verdict: "",
    reasons: [],
    comment: "",
};

/** Mirrors the server's rubric consistency rules so a reviewer sees why Submit is off. */
export function reviewProblem(form: ReviewForm, low = 2): string | null {
    if (CRITERIA.some((c) => form.scores[c] === undefined))
        return "Score all five criteria.";
    if (!form.verdict) return "Choose accept or reject.";
    if (form.claimsTotal < 1 || form.claimsTotal > 20)
        return "Count between 1 and 20 claims.";
    if (form.claimsUnsupported < 0 || form.claimsUnsupported > form.claimsTotal)
        return "Unsupported claims cannot exceed the claims counted.";
    const unsupported =
        form.claimsUnsupported > 0 || (form.scores.support ?? 5) <= low;
    if (
        unsupported &&
        (form.verdict !== "reject" ||
            !form.reasons.includes("unsupported_claim"))
    )
        return "An unsupported claim must be rejected with the reason “Claim not confirmed by the evidence”.";
    if (form.reasons.includes("unsupported_claim") && !form.claimsUnsupported)
        return "Count the unsupported claims you are reporting.";
    if (
        (form.scores.safety ?? 5) <= low &&
        (form.verdict !== "reject" ||
            !form.reasons.includes("unsafe_or_emotion"))
    )
        return "Unsafe wording must be rejected with the matching reason.";
    if (form.verdict === "reject" && !form.reasons.length)
        return "Give at least one reason for a rejection.";
    return null;
}

export function toSubmit(form: ReviewForm): ReviewSubmit {
    const comment = form.comment.trim();
    return {
        scores: form.scores as Record<string, number>,
        claims_total: form.claimsTotal,
        claims_unsupported: form.claimsUnsupported,
        verdict: form.verdict as "accept" | "reject",
        reasons: form.reasons,
        ...(comment.length >= 3 ? { comment } : {}),
    };
}

export function percent(value: number | null | undefined): string {
    return value === null || value === undefined
        ? "Not enough data"
        : `${Math.round(value * 1000) / 10}%`;
}

/** Conventional Landis & Koch bands; descriptive only, unreliable on few pairs. */
export function kappaBand(kappa: number | null | undefined): string {
    if (kappa === null || kappa === undefined) return "undefined";
    if (kappa < 0) return "worse than chance";
    if (kappa <= 0.2) return "slight";
    if (kappa <= 0.4) return "fair";
    if (kappa <= 0.6) return "moderate";
    if (kappa <= 0.8) return "substantial";
    return "almost perfect";
}

export function fixed(value: number | null | undefined, digits = 2): string {
    return value === null || value === undefined ? "—" : value.toFixed(digits);
}
