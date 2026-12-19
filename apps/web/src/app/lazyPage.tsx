import { lazy, useState, type ComponentType } from "react";
import { Heading, QueryProblem } from "../features/workspace/shared";

/**
 * A lazily loaded page that survives a failed download.
 *
 * React keeps a rejected `lazy()` import forever, so one offline click would blank the app
 * until a reload, and a reload signs the user out (the token lives only in memory).
 * Here a failed download resolves to an alert whose "Try again" downloads the page again
 * in place. Once a download succeeds, the page is kept for the rest of the session.
 */
export function lazyPage<P extends object>(
    title: string,
    load: () => Promise<ComponentType<P>>,
) {
    let loaded: ComponentType<P> | null = null;
    const fetchPage = async () => {
        loaded = await load();
        return loaded;
    };
    function PageDownloadProblem(props: P) {
        const [page, setPage] = useState<ComponentType<P> | null>(loaded);
        const [error, setError] = useState(
            new Error(
                "The page could not be downloaded. Check the network connection, then try again.",
            ),
        );
        if (page) {
            const Page = page;
            return <Page {...props} />;
        }
        return (
            <>
                <Heading title={title}>Page unavailable while offline.</Heading>
                <QueryProblem
                    error={error}
                    retry={() =>
                        fetchPage().then(
                            (next) => setPage(() => next),
                            () =>
                                setError(
                                    new Error(
                                        "Still unable to download the page. Check the network connection.",
                                    ),
                                ),
                        )
                    }
                />
            </>
        );
    }
    return lazy(async () => {
        try {
            return { default: await fetchPage() };
        } catch {
            return { default: PageDownloadProblem };
        }
    });
}
