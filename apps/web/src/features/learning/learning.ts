export const SIGNALS = [
    "uncertainty",
    "disagreement",
    "language",
    "novelty",
] as const;
export type SignalKey = (typeof SIGNALS)[number];

export const SIGNAL_LABEL: Record<SignalKey, string> = {
    uncertainty: "Low ASR confidence",
    disagreement: "ASR disagreement",
    language: "Language coverage",
    novelty: "Novel content",
};

export const RESTRICTION_LABEL: Record<string, string> = {
    no_training_permission: "No training permission",
    permission_revoked: "Permission revoked",
    legal_hold: "Legal hold",
    evaluation_partition: "Evaluation partition",
    retention_expired: "Retention expired",
};

export const MIN_BUDGET = 0.5;
export const MAX_BUDGET = 40;

/** Queue URL for a budget; null when the budget is outside the API's accepted range. */
export function queuePath(hours: number): string | null {
    if (!Number.isFinite(hours) || hours < MIN_BUDGET || hours > MAX_BUDGET)
        return null;
    return `/api/v1/active-learning/queue?budget_hours=${hours}&limit=50`;
}

export function hours(minutes: number): string {
    return minutes >= 60
        ? `${(minutes / 60).toFixed(1)} h`
        : `${Math.round(minutes)} min`;
}

export function duration(seconds: number): string {
    const m = Math.floor(seconds / 60);
    const s = Math.round(seconds % 60);
    return `${m}:${String(s).padStart(2, "0")}`;
}

export function excludedTotal(excluded: Record<string, number>): number {
    return Object.values(excluded).reduce((sum, n) => sum + n, 0);
}

export function signalValue(value: number | null | undefined): string {
    return value === null || value === undefined
        ? "Not available"
        : value.toFixed(2);
}
