// YourVoiceOS (fork, add-only): cookie names for the admin "Log in as" session.
export const ADMIN_TOKEN_COOKIE = 'yvos_admin_token';
export const ADMIN_USER_COOKIE = 'yvos_admin_user';
// Readable by the page (not a secret): who the admin is looking at.
export const LOGIN_AS_COOKIE = 'yvos_login_as';

/** Where an admin lands when a "Log in as" session is over. */
export const ADMIN_LOGIN_AS_ENDED_PATH = '/admin/users';
