import type { CoachingPlanView } from "../../lib/api/generated";

export type Theme = CoachingPlanView["themes"][number];
export type Evidence = CoachingPlanView["evidence"][number];

export const DIMENSION_LABEL: Record<string, string> = {
    professionalism: "Professionalism",
    empathy: "Acknowledging the customer's situation",
    problem_resolution: "Problem resolution",
    compliance: "Compliance",
    communication_clarity: "Communication clarity",
};

export const STATE_LABEL: Record<CoachingPlanView["state"], string> = {
    draft: "Draft · awaiting supervisor",
    approved: "Approved",
    rejected: "Rejected",
};

export const TASK_LABEL: Record<string, string> = {
    not_started: "Not started",
    in_progress: "In progress",
    done: "Done",
};

/** Cited calls resolved against the plan's frozen evidence, newest first. */
export function citedEvidence(
    plan: CoachingPlanView,
    theme: Theme,
): Evidence[] {
    const cited = new Set(theme.cited_call_ids);
    return plan.evidence
        .filter((e) => cited.has(e.call_id))
        .sort((a, b) => b.processed_at.localeCompare(a.processed_at));
}

export function supportLabel(theme: Theme): string {
    return `${theme.support} of ${theme.reviewed_calls} reviewed calls`;
}

export function windowLabel(plan: {
    window_start: string;
    window_end: string;
}) {
    return `${plan.window_start} to ${plan.window_end}`;
}
