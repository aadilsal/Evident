import { Page } from "@/components/SiteChrome";
import { ButtonLink } from "@/components/ui";

export default function NotFound() {
  return (
    <Page>
      <section className="max-w-[36rem] pt-3xl pb-2xl">
        <p className="font-condensed text-label-sm uppercase text-on-surface-muted">404</p>
        <h1 className="mt-md text-headline-lg">There&apos;s no page at this address.</h1>
        <p className="mt-lg text-body-lg text-on-surface-muted">
          The link may be old, or mistyped. Shared maps also stop working when they expire.
        </p>
        <div className="mt-xl flex flex-wrap gap-md">
          <ButtonLink href="/" variant="primary">
            Go to the home page
          </ButtonLink>
          <ButtonLink href="/gallery/">Open the gallery</ButtonLink>
        </div>
      </section>
    </Page>
  );
}
