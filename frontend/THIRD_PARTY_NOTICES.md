# Third-party notices

No code was copied and no package was installed from the projects below. Session 005 studied them and re-implemented a few interface patterns in this project's own React and CSS. They are listed because the design follows their ideas.

| Project                                                                                                   | Commit inspected                           | Licence                                  | Patterns adapted                                                                                                 | Where                                        |
| --------------------------------------------------------------------------------------------------------- | ------------------------------------------ | ---------------------------------------- | ---------------------------------------------------------------------------------------------------------------- | -------------------------------------------- |
| [assistant-ui/assistant-ui](https://github.com/assistant-ui/assistant-ui) (`@assistant-ui/react` 0.15.40) | `94dcc2030409dd270300b0f078b88cf72f4b0dd1` | MIT, Copyright (c) 2026 AgentbaseAI Inc. | Message viewport that follows the newest message; "jump to latest" button; starter suggestions; typing indicator | `src/chat.tsx`, `src/pages/Support.tsx`      |
| [satnaing/shadcn-admin](https://github.com/satnaing/shadcn-admin) 2.2.1                                   | `de00d9aecf83d50a2aba9770fdf25c4811b39281` | MIT, Copyright (c) 2024 Sat Naing        | Two-pane inbox with a searchable list; day separators; initials avatars; bubble shapes                           | `src/chat.tsx`, `src/pages/StaffSupport.tsx` |

Session 010 read both again (assistant-ui at commit `7cd3559dd666731848c327baaa82cae28ad177cd`, shadcn-admin at the same commit as above) and adapted three more ideas, again without copying code: filters with counts in the staff case list (shadcn-admin), and the copy action and sending with Ctrl and Enter (assistant-ui).

Session 020 read [magicuidesign/magicui](https://github.com/magicuidesign/magicui) (MIT, Copyright (c) Magic UI, commit `d14087cfba7c74ad9ac8d2bc5a4f161292269578`) and took two ideas without copying code: content that appears while scrolling, and list items that enter and leave (`src/styles.css`, `src/pages/Commerce.tsx`).

Not adopted: assistant-ui's Enter-to-send composer (the WP1 acceptance tests require Enter to add a new line), its runtime and state store, and shadcn-admin's Tailwind, Radix and TanStack stack. See `docs/engineering-sessions/SESSION_005/UI_REFERENCE_EVALUATION.md`.
