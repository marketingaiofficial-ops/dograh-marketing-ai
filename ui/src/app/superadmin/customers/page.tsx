import { redirect } from "next/navigation";

// YourVoiceOS: customers moved into the admin panel.
export default function CustomersRedirect() {
    redirect("/admin/customers");
}
