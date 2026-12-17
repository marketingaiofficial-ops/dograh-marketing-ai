import type { ReactNode } from "react";

import { AdminShell } from "@/components/yvos/admin/AdminShell";

// YourVoiceOS (fork add-on): the separate platform admin panel.
export default function AdminLayout({ children }: { children: ReactNode }) {
    return <AdminShell>{children}</AdminShell>;
}
