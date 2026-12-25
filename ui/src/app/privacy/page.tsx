import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { LegalPage, LegalSection } from "@/components/yvos/site/PublicPage";
import { getPublicSite } from "@/lib/yvosSite";

export const dynamic = "force-dynamic";
export const metadata: Metadata = { title: "Privacy notice · YourVoiceOS" };

export default async function PrivacyPage() {
    const site = await getPublicSite();
    if (!site) notFound();
    const company = site.company || "YourVoiceOS";
    const contact = site.email ? <a href={`mailto:${site.email}`}>{site.email}</a> : "us";
    return (
        <LegalPage site={site} title="Privacy notice" updated="25 December 2026">
            <LegalSection title="Who we are">
                <p>
                    {company} runs YourVoiceOS, a platform businesses use to build AI voice agents that make and answer
                    phone calls. This notice says what personal data we handle, why, and what you can ask us to do. It is
                    written with India&apos;s Digital Personal Data Protection Act, 2023 in mind.
                </p>
            </LegalSection>
            <LegalSection title="If a business called you using YourVoiceOS">
                <p>
                    That business decides who is called, why, and what is recorded. It is responsible for your data (the
                    Data Fiduciary) and we process it on its instructions. Please ask that business first about a call you
                    received. If you cannot reach it, write to {contact} and we will pass your request on.
                </p>
            </LegalSection>
            <LegalSection title="What we handle">
                <ul className="space-y-2">
                    <li><strong>Account details:</strong> name, email, password (stored only in hashed form) and team role.</li>
                    <li><strong>Billing details:</strong> business name, address, GSTIN, top-ups and invoices. We do not store card or UPI details.</li>
                    <li><strong>Call data:</strong> phone numbers, call time and length, recordings, transcripts, and details an agent collects during a call.</li>
                    <li><strong>What you upload:</strong> agent instructions, documents and contact lists.</li>
                    <li><strong>Technical data:</strong> IP address, sign-in attempts and error logs, used to keep accounts safe.</li>
                </ul>
            </LegalSection>
            <LegalSection title="Why we use it">
                <p>
                    To run your agents and calls, show you recordings and reports, bill you, give support, keep the service
                    secure and meet legal duties. We do not sell personal data.
                </p>
            </LegalSection>
            <LegalSection title="Who else processes it">
                <p>Calls need other companies to work. Depending on how a customer sets up an agent, data goes to:</p>
                <ul className="space-y-2">
                    <li>the phone company that carries the call;</li>
                    <li>the speech recognition, AI model and voice companies chosen for that agent;</li>
                    <li>tools the customer connects, such as a CRM or calendar;</li>
                    <li>our network, payment, email and backup storage companies.</li>
                </ul>
                <p>
                    Some of these companies process data outside India. Write to {contact} for the current list.
                </p>
            </LegalSection>
            <LegalSection title="Where it is kept and for how long">
                <p>
                    {site.hosting ? `Our main systems are in ${site.hosting}. ` : ""}
                    We keep call data while the customer&apos;s account is open, unless the customer deletes it sooner.
                    Customers can delete single calls, with their recording and transcript, from the dashboard. Deleted
                    data can stay in encrypted backups until those backups are replaced. Invoices are kept for as long as
                    tax law requires.
                </p>
            </LegalSection>
            <LegalSection title="How we protect it">
                <p>
                    Connections to the dashboard are encrypted, backups are encrypted, access is limited by role, and
                    repeated wrong passwords are blocked. No system is perfectly safe. If a breach affects your data, we
                    will tell the customers concerned and the authorities as the law requires.
                </p>
            </LegalSection>
            <LegalSection title="Your rights">
                <p>
                    You can ask for a summary of your data, a correction, or erasure, withdraw consent, and name someone to
                    act for you. Write to {contact}. We may need to check who you are first.
                </p>
                <p>
                    {site.grievance_officer ? <><strong>Grievance officer:</strong> {site.grievance_officer}. </> : null}
                    If we do not resolve your complaint, you can take it to the Data Protection Board of India.
                </p>
            </LegalSection>
            <LegalSection title="Children">
                <p>YourVoiceOS accounts are for businesses and for people aged 18 or over.</p>
            </LegalSection>
            <LegalSection title="Changes">
                <p>We will update this page when something changes, and email account owners about important changes.</p>
            </LegalSection>
        </LegalPage>
    );
}
