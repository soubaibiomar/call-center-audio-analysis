import { useNavigate } from "react-router-dom";
import { useSession } from "../../app/auth";
import type { SecuritySummary } from "../../lib/api/generated";
import { useApiQuery } from "../../lib/api/queries";
import { Heading, Pending, QueryProblem } from "../workspace/shared";
import "./security.css";

type Role = SecuritySummary["role"];
const ROLES: Role[] = ["agent", "supervisor", "admin"];
const ROLE_LABEL: Record<Role, string> = {
    agent: "Agent",
    supervisor: "Supervisor",
    admin: "Administrator",
};

function Fact({
    label,
    children,
}: {
    label: string;
    children: React.ReactNode;
}) {
    return (
        <div className="security-fact">
            <dt>{label}</dt>
            <dd>{children}</dd>
        </div>
    );
}

export function SecurityPage() {
    const { clear } = useSession();
    const navigate = useNavigate();
    const query = useApiQuery<SecuritySummary>(
        "/api/v1/security/summary",
        "SecuritySummary",
    );
    if (query.isError)
        return <QueryProblem error={query.error} retry={query.refetch} />;
    if (!query.data) return <Pending />;
    const data = query.data;
    const p = data.protection;
    return (
        <div className="security-page">
            <Heading title="Access and privacy">
                Who you are signed in as, what each role can do, and how call
                data is protected. This page only reads the settings; it changes
                nothing.
            </Heading>
            <div className="security-grid">
                <section className="panel" aria-labelledby="access-title">
                    <h2 id="access-title">Your access</h2>
                    <dl>
                        <Fact label="Role">
                            <span
                                className="pill positive"
                                data-testid="my-role"
                            >
                                {ROLE_LABEL[data.role]}
                            </span>
                        </Fact>
                        <Fact label="User">{data.user_id.slice(0, 8)}</Fact>
                        <Fact label="Workspace">
                            {data.tenant_id.slice(0, 8)}
                        </Fact>
                        <Fact label="Sign-in">{data.sign_in.method}</Fact>
                        <Fact label="Identity provider">
                            {data.sign_in.issuer_host || "Not configured"}
                        </Fact>
                        <Fact label="Session">
                            Token valid for at most{" "}
                            {data.sign_in.max_token_minutes} minutes, kept only
                            in this tab&apos;s memory and forgotten when the
                            page reloads.
                        </Fact>
                    </dl>
                    <button
                        className="secondary-button"
                        onClick={() => {
                            clear();
                            navigate("/connect");
                        }}
                    >
                        Disconnect now
                    </button>
                </section>
                <section className="panel" aria-labelledby="protection-title">
                    <h2 id="protection-title">How data is protected</h2>
                    <dl data-testid="protection">
                        <Fact label="Call retention">
                            {p.retention_days} days. Removal is an explicit
                            administrator run (dry run first); calls on legal
                            hold are kept.
                        </Fact>
                        <Fact label="Uploads">
                            Audio only, checked by content, at most{" "}
                            {p.upload_limit_mb} MB
                        </Fact>
                        <Fact label="Request limits">
                            {p.reads_per_minute} reads and {p.writes_per_minute}{" "}
                            changes per person per minute;{" "}
                            {p.failed_sign_ins_per_minute} failed sign-ins per
                            address per minute
                        </Fact>
                        <Fact label="Logs">
                            {p.logs_redacted
                                ? "Tokens, passwords, phone numbers, e-mails, card and bank numbers are removed"
                                : "Not redacted"}
                        </Fact>
                        <Fact label="Model training">
                            {p.training_needs_separate_permission
                                ? "Needs a separate, recorded permission per call; permission to analyse is not enough"
                                : "No separate permission"}
                        </Fact>
                        <Fact label="Backups">
                            {p.backup_encryption}.{" "}
                            <span
                                className={`pill ${p.backup_key_configured ? "positive" : "uncertain"}`}
                                data-testid="backup-key"
                            >
                                {p.backup_key_configured
                                    ? "Key configured"
                                    : "No key configured on this server"}
                            </span>
                        </Fact>
                    </dl>
                </section>
            </div>
            <section className="panel" aria-labelledby="roles-title">
                <h2 id="roles-title">What each role can do</h2>
                <p className="muted">
                    Checked against the running service for every role by the
                    security tests. Your role is highlighted.
                </p>
                <table className="security-roles">
                    <thead>
                        <tr>
                            <th scope="col">Capability</th>
                            {ROLES.map((r) => (
                                <th
                                    scope="col"
                                    key={r}
                                    className={
                                        r === data.role ? "mine" : undefined
                                    }
                                >
                                    {ROLE_LABEL[r]}
                                    {r === data.role ? " (you)" : ""}
                                </th>
                            ))}
                        </tr>
                    </thead>
                    <tbody>
                        {data.permissions.map((perm) => (
                            <tr key={perm.capability}>
                                <th scope="row" data-label="Capability">
                                    {perm.capability}
                                </th>
                                {ROLES.map((r) => (
                                    <td
                                        key={r}
                                        data-label={ROLE_LABEL[r]}
                                        className={
                                            r === data.role ? "mine" : undefined
                                        }
                                    >
                                        {perm.roles.includes(r)
                                            ? "Allowed"
                                            : "Not allowed"}
                                    </td>
                                ))}
                            </tr>
                        ))}
                    </tbody>
                </table>
            </section>
            <section className="panel" aria-labelledby="people-title">
                <h2 id="people-title">People and teams</h2>
                <p>
                    Accounts live in your identity provider
                    {data.sign_in.issuer_host
                        ? ` (${data.sign_in.issuer_host})`
                        : ""}
                    . This workspace stores no passwords. A person can use it
                    only after an administrator enables them here and gives them
                    one role; a disabled person is refused even with a valid
                    token.
                </p>
            </section>
        </div>
    );
}
