# Security Policy: Online Banking Portal (fictional sample)

## 1 Login protection
An account is locked after 3 failed login attempts within 10 minutes. The lock lasts 15 minutes.
The failed attempt counter is reset after a successful login. Locked accounts can be unlocked early by the service desk.

## 2 Passwords
Passwords have at least 8 and at most 64 characters. They must contain at least one digit and at least one
uppercase letter or special character. The last 5 passwords may not be reused.

## 3 Sessions
A session ends after 10 minutes without user activity. One minute before the end, a warning dialog is shown.

## 4 Two-factor authentication
One-time codes have 6 digits and are valid for 5 minutes. After 3 wrong codes, a new code must be requested.
