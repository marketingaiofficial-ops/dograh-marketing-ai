import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { LegalPage, LegalSection } from "@/components/yvos/site/PublicPage";
import { getPublicSite } from "@/lib/yvosSite";

export const dynamic = "force-dynamic";
export const metadata: Metadata = { title: "Terms of service · YourVoiceOS" };

export default async function TermsPage() {
    const site = await getPublicSite();
    if (!site) notFound();
    const company = site.company || "YourVoiceOS";
    const contact = site.email ? <a href={`mailto:${site.email}`}>{site.email}</a> : "us";
    return (
        <LegalPage site={site} title="Terms of service" updated="25 December 2026">
            <LegalSection title="The agreement">
                <p>
                    These terms are between you, the business using YourVoiceOS, and {company}. By creating an account you
                    accept them for your business. You must be 18 or over and allowed to act for that business.
                </p>
            </LegalSection>
            <LegalSection title="Your account">
                <p>
                    Keep your password safe and give team members their own sign-in. You are responsible for what happens
                    under your account. Tell us at once if you think someone else has used it.
                </p>
            </LegalSection>
            <LegalSection title="Calling people lawfully">
                <p>You decide who your agents call and what they say. You agree to:</p>
                <ul className="space-y-2">
                    <li>follow the Telecom Regulatory Authority of India&apos;s rules on commercial calls, including sender registration, the right number series and Do Not Disturb preferences;</li>
                    <li>have the consent or other legal ground that the law requires before you call someone or record them;</li>
                    <li>tell people that they are speaking with an AI agent and that the call is recorded, where the law requires it;</li>
                    <li>stop calling anyone who asks you to stop.</li>
                </ul>
            </LegalSection>
            <LegalSection title="What is not allowed">
                <p>
                    No fraud, impersonation of a real person or organisation, harassment, threats, collecting passwords or
                    one-time codes, or calls to emergency services. Do not try to break, overload or copy the service. We
                    can suspend an account that does this, straight away if people are at risk.
                </p>
            </LegalSection>
            <LegalSection title="Prices and payment">
                <p>
                    {site.pricing ? <>Prices are on the <a href="/pricing">pricing page</a>.</> : <>Your price is the one agreed with you or shown in your account.</>}{" "}
                    Prices do not include GST. Calls are charged to your
                    wallet when they end. If your balance runs out, new calls can be stopped until you top up. If a charge
                    looks wrong, write to {contact} within 30 days and we will check it and return anything charged by
                    mistake.
                </p>
            </LegalSection>
            <LegalSection title="Your content and data">
                <p>
                    Your agents, documents, recordings and contact lists stay yours. You let us process them only to run
                    the service for you. The <a href="/privacy">privacy notice</a> says how personal data is handled.
                </p>
            </LegalSection>
            <LegalSection title="AI and availability">
                <p>
                    AI agents can mishear or say something wrong. Test your agents before you use them with customers, and
                    do not rely on them for medical, legal, financial or emergency decisions. We work to keep the service
                    running, but it depends on phone and AI companies, and we do not promise it will never stop.
                </p>
            </LegalSection>
            <LegalSection title="Liability">
                <p>
                    As far as the law allows, neither side is liable for indirect losses such as lost profit, and our total
                    liability in any 12 months is limited to what you paid us in those 12 months. This does not limit
                    liability that the law says cannot be limited.
                </p>
            </LegalSection>
            <LegalSection title="Ending the agreement">
                <p>
                    You can stop using YourVoiceOS at any time and ask us to close your account. We can end the agreement
                    with 30 days&apos; notice, or sooner if these terms are seriously broken.
                </p>
            </LegalSection>
            <LegalSection title="Law and changes">
                <p>
                    Indian law applies{site.city ? ` and the courts in ${site.city} have jurisdiction` : ""}. If we change
                    these terms in an important way, we will email account owners before the change applies.
                </p>
            </LegalSection>
        </LegalPage>
    );
}
