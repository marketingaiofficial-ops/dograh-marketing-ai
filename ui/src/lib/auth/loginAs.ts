// YourVoiceOS (fork, add-only): platform admin "Log in as" for local sign-in.
// The admin's own session is kept in backup cookies while they look around
// as the user, and the banner's "Back to my account" restores it.

import { adminLoginAsApiV1YvosAdminUsersUserIdLoginAsPost } from '@/client/sdk.gen';
import { detailFromError } from '@/lib/apiError';

export { ADMIN_TOKEN_COOKIE, ADMIN_USER_COOKIE, LOGIN_AS_COOKIE } from './loginAsCookies';

export async function loginAsUser(userId: number): Promise<void> {
    const res = await adminLoginAsApiV1YvosAdminUsersUserIdLoginAsPost({ path: { user_id: userId } });
    if (res.error || !res.data) {
        throw new Error(detailFromError(res.error, 'Could not log in as this user.'));
    }
    const saved = await fetch('/api/auth/login-as', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(res.data),
    });
    if (!saved.ok) throw new Error('Could not start the session.');
    window.location.href = '/';
}

export async function returnToAdmin(): Promise<void> {
    await fetch('/api/auth/login-as/return', { method: 'POST' });
    window.location.href = '/admin/users';
}
