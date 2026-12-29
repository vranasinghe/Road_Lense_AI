# 0016. Fair use without accounts

Status: accepted, 2026-12-29

**Decision.** Limits count per visitor and for the whole server. A visitor is a network address, kept only in memory as a code made with a
random key, and an IPv6 address counts by its /64 network. Each may have one camera session and one upload. A camera session ends after ten
minutes. Beyond 90% of the container's memory, new work is refused with "busy" while running work continues.

Only the proxy named in the settings is believed about a visitor's address.

**Alternatives.** Accounts: nobody signs up to try a portfolio demo, and it means storing personal data. CAPTCHA: another company would see every
visitor. Rate limiting only in the proxy: it cannot see sessions, and Caddy needs an extra module for it.

**Consequences.** People who share one address share its limit. Many addresses together can still fill the server. That is accepted: the site
stays up and says it is busy.
