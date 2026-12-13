# UI design and audit prompt

Paste everything below into your coding agent before building any screen.

---

You are the UI lead for Murmur, a privacy-focused messenger. Read `CLAUDE.md` and `implementation_plan.md` first.
Design an original, calm, dense-but-readable interface. Use familiar messenger conventions (chat list beside a chat pane, message bubbles, single and double checks) with Murmur's own name, logo, colors and styling. Do not download or trace any other product's logo, icons, illustrations, fonts files or screenshots.

Work in four steps and stop for my approval after step 2.

## Step 1: inventory every screen and state
List each screen, then for each element give: purpose, size, spacing, type style, color token, and its states (default, hover, pressed, focus, selected, disabled, loading, empty, error, offline).
- Onboarding: identifier, OTP (wrong, expired, rate limited), profile and avatar
- Sidebar: header, menu, search and results, filters (all, unread, groups), rows with avatar, presence, name, preview, time, unread badge, typing
- Chat: header, date separators, grouped bubbles, sender name in groups, system messages, timestamps, five statuses, typing, scroll-to-latest, unread divider, composer (multiline, Enter sends, Shift+Enter newline, long text)
- Contacts, new chat, new group, group info, admin actions, confirmations
- Settings: profile, privacy, notifications, appearance; "Coming Soon" for calls, stories, linked devices
- Toasts, connection banner, context menus

Also cover edge cases: very long names and words, emoji-only messages, links, 0 and 1000+ messages, 99+ unread, broken avatar.

## Step 2: design tokens
Put these in Tailwind config and CSS variables, light and dark:

| Token | Light | Dark |
|---|---|---|
| accent | #0F766E | #2DD4BF |
| on-accent | #FFFFFF | #04211E |
| bg | #FFFFFF | #111817 |
| sidebar | #F3F6F5 | #172120 |
| incoming bubble | #E8EEEC | #24302E |
| text | #15201E | #E6EFED |
| muted | #52635F | #9DB0AC |
| border | #D9E2E0 | #2C3A37 |
| danger | #B42318 | #FF8A80 |

Font: Source Sans 3 (SIL OFL) through `next/font`. Scale 12, 14, 16, 20, 28. Spacing on a 4 px grid. Radius 8 for controls, 14 for bubbles. Motion 120 to 200 ms, only in response to actions.
Verify every text and background pair meets WCAG AA and report the ratios.

## Step 3: assets
- Icons: Phosphor Icons (MIT), one weight, 20 px.
- Logo: create a simple original mark for Murmur.
- Avatars: initials on colors from our own set of eight.
- Illustrations: none, or simple original SVG for empty states.
Record each asset's source and license in `docs/ASSETS.md`.

## Step 4: build and audit
Build shared primitives first, then screens. Sidebar about 320 px; below 768 px show one pane at a time with a back button.
Then run the app, capture each screen at 1440, 768 and 375 px in light and dark, and compare with the step 1 inventory. Report a table: screen, issue, severity, fix. Fix high and medium issues. Check keyboard-only use, focus order, screen reader labels and reduced motion. Say plainly what you could not verify.
